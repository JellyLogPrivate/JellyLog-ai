import asyncio
import unittest
from types import SimpleNamespace

from app.clients.gemini_client import GeminiAsyncClient, _simplify_response_schema


class FakeModels:
    def __init__(self):
        self.calls: list[dict] = []

    async def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(text=' {"ok": true} ')


class FakeAsyncClient:
    def __init__(self):
        self.models = FakeModels()
        self.closed = False

    async def aclose(self):
        self.closed = True


class FakeGeminiClient:
    def __init__(self):
        self.aio = FakeAsyncClient()


class GeminiAsyncClientTests(unittest.TestCase):
    def test_transcription_sends_wav_and_rejects_truncated_output(self):
        from unittest.mock import AsyncMock
        fake = FakeGeminiClient()
        fake.aio.models.generate_content = AsyncMock(return_value=SimpleNamespace(
            text='{"transcript":"안녕하세요"}',
            candidates=[SimpleNamespace(finish_reason="STOP")],
        ))
        client = GeminiAsyncClient(api_key="test", client=fake)
        result = asyncio.run(client.transcribe_audio(model="gemini-2.5-flash", audio=b"wav bytes"))
        self.assertIn("안녕하세요", result)
        call = fake.aio.models.generate_content.call_args.kwargs
        part = call['contents'][0].parts[1]
        self.assertEqual(part.inline_data.mime_type, 'audio/wav')
        self.assertEqual(part.inline_data.data, b'wav bytes')
        self.assertEqual(call['config'].max_output_tokens, 8192)
        fake.aio.models.generate_content.assert_awaited_once()
        fake.aio.models.generate_content.return_value.candidates[0].finish_reason = 'MAX_TOKENS'
        with self.assertRaises(RuntimeError):
            asyncio.run(client.transcribe_audio(model="gemini-2.5-flash", audio=b"wav"))
        fake.aio.models.generate_content.return_value.candidates = []
        with self.assertRaisesRegex(RuntimeError, "incomplete or blocked"):
            asyncio.run(client.transcribe_audio(model="gemini-2.5-flash", audio=b"wav"))

    def test_maps_messages_and_structured_output_to_gemini_request(self) -> None:
        fake_client = FakeGeminiClient()
        client = GeminiAsyncClient(api_key="AQ.test", client=fake_client)

        result = asyncio.run(
            client.chat(
                model="gemini-2.5-flash",
                messages=[
                    {"role": "system", "content": "시스템 지시"},
                    {"role": "user", "content": "사용자 입력"},
                ],
                options={
                    "temperature": 0.2,
                    "top_p": 0.8,
                    "max_output_tokens": 64,
                    "stop_sequences": ["STOP"],
                    "seed": 42,
                },
                format={"type": "object", "properties": {"ok": {"type": "boolean"}}},
            )
        )

        self.assertEqual(result, {"message": {"content": '{"ok": true}'}})
        call = fake_client.aio.models.calls[0]
        self.assertEqual(call["model"], "gemini-2.5-flash")
        self.assertEqual(call["contents"][0].role, "user")
        self.assertEqual(call["contents"][0].parts[0].text, "사용자 입력")
        self.assertEqual(call["config"].system_instruction, "시스템 지시")
        self.assertEqual(call["config"].max_output_tokens, 64)
        self.assertEqual(call["config"].response_mime_type, "application/json")
        self.assertEqual(call["config"].response_json_schema["type"], "object")
        self.assertIsNone(call["config"].automatic_function_calling)

    def test_uses_parsed_structured_response_when_text_is_empty(self) -> None:
        class ParsedModels:
            async def generate_content(self, **_kwargs):
                return SimpleNamespace(text="", parsed={"entries": [{"id": "entry-1"}]})

        fake_client = FakeGeminiClient()
        fake_client.aio.models = ParsedModels()
        client = GeminiAsyncClient(api_key="AQ.test", client=fake_client)

        result = asyncio.run(
            client.chat(
                model="gemini-2.5-flash",
                messages=[{"role": "user", "content": "구조화 응답을 만들어줘"}],
                format={"type": "object"},
            )
        )

        self.assertEqual(result, {"message": {"content": '{"entries": [{"id": "entry-1"}]}'}})

    def test_uses_parsed_response_when_text_accessor_is_unavailable(self) -> None:
        class Response:
            parsed = {"ok": True}

            @property
            def text(self):
                raise ValueError("text accessor is unavailable")

        self.assertEqual(
            GeminiAsyncClient._response_content(Response()),
            '{"ok": true}',
        )

    def test_rejects_truncated_response_even_when_text_is_present(self) -> None:
        class TruncatedModels:
            async def generate_content(self, **kwargs):
                return SimpleNamespace(text='{"reply":"끝나지', candidates=[
                    SimpleNamespace(finish_reason="MAX_TOKENS"),
                ])

        fake = FakeGeminiClient()
        fake.aio.models = TruncatedModels()
        client = GeminiAsyncClient(api_key="test", client=fake)
        with self.assertRaisesRegex(RuntimeError, "MAX_TOKENS"):
            asyncio.run(client.chat(model="gemini-2.5-flash", messages=[{"role": "user", "content": "안녕"}]))

    def test_thinking_budget_is_only_sent_to_supported_flash_models(self) -> None:
        for model in ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-3-flash-preview"]:
            fake = FakeGeminiClient()
            client = GeminiAsyncClient(api_key="test", client=fake)
            asyncio.run(client.chat(model=model, messages=[{"role": "user", "content": "안녕"}], options={"thinking_budget": 0}))
            config = fake.aio.models.calls[0]["config"]
            if model == "gemini-2.5-flash":
                self.assertEqual(config.thinking_config.thinking_budget, 0)
            else:
                self.assertIsNone(config.thinking_config)

    def test_closes_underlying_async_client(self) -> None:
        fake_client = FakeGeminiClient()
        client = GeminiAsyncClient(api_key="AQ.test", client=fake_client)

        asyncio.run(client.aclose())
        asyncio.run(client.aclose())

        self.assertTrue(fake_client.aio.closed)

    def test_removes_pydantic_constraints_before_sending_structured_schema(self) -> None:
        schema = {
            "type": "object",
            "properties": {
                "score": {"type": "number", "minimum": 0, "maximum": 1},
                "note": {"type": "string", "maxLength": 120},
                "optional": {"anyOf": [{"type": "string"}, {"type": "null"}]},
            },
            "required": ["score"],
            "additionalProperties": False,
        }

        simplified = _simplify_response_schema(schema)

        self.assertEqual(simplified["properties"]["score"], {"type": "number"})
        self.assertEqual(simplified["properties"]["note"], {"type": "string"})
        self.assertEqual(simplified["properties"]["optional"], {
            "anyOf": [{"type": "string"}, {"type": "null"}],
        })
        self.assertNotIn("additionalProperties", simplified)


if __name__ == "__main__":
    unittest.main()
