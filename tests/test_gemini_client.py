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

    def test_closes_underlying_async_client(self) -> None:
        fake_client = FakeGeminiClient()
        client = GeminiAsyncClient(api_key="AQ.test", client=fake_client)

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
        self.assertEqual(simplified["properties"]["optional"], {"type": "string"})
        self.assertNotIn("additionalProperties", simplified)


if __name__ == "__main__":
    unittest.main()
