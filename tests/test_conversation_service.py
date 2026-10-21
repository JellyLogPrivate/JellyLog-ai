from conversation_fixtures import with_agreeing_reviews
import asyncio
import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.llm_deadline import start_deadline
from app.main import app
from app.schemas.conversation_schema import ConversationReplyRequest
from app.services.conversation_service import ConversationService


class FakeOllamaClient:
    def __init__(self, content: str):
        self.content = content
        self.calls: list[dict] = []

    @staticmethod
    def _parse_user_prompt(content: str) -> dict:
        if "[대화 데이터]\n" not in content:
            return json.loads(content)
        return json.loads(content.split("[대화 데이터]\n", 1)[1].split("\n\n", 1)[0])

    @with_agreeing_reviews
    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        if kwargs.get("format") is not None:
            request = self._parse_user_prompt(kwargs["messages"][1]["content"])
            return {
                "message": {
                    "content": json.dumps(
                        {
                            "intent": "continuation",
                            "evidence": [request.get("user_message", "합성 대화")],
                            "missing_context": [],
                            "inference_risk": "low",
                            "reply": self.content,
                            "input_status": "understood",
                            "asks_for_more": False,
                            "is_reflection_only": False,
                            "needs_direct_answer": False,
                            "has_direct_answer": False,
                            "question_request_quote": "",
                        },
                        ensure_ascii=False,
                    )
                }
            }
        return {"message": {"content": self.content}}


class ConversationServiceTests(unittest.TestCase):
    @staticmethod
    def _request(**overrides: object) -> ConversationReplyRequest:
        payload = {
            "conversation_id": "conversation-20260820-01",
            "user_name": "서연",
            "daily_question": "오늘 퇴근 후 가장 먼저 떠오른 장면은 무엇이야?",
            "messages": [
                {"role": "user", "content": "오늘은 집에서 잠깐 쉬었어."},
                {"role": "assistant", "content": "그랬구나. 잠깐 쉬는 시간은 어땠어?"},
            ],
            "user_message": "음악을 들으니 조금 편안했어.",
        }
        payload.update(overrides)
        return ConversationReplyRequest.model_validate(payload)

    def test_generates_normal_stateless_follow_up_reply(self) -> None:
        client = FakeOllamaClient("편안한 틈이 생겼다니 반가워.")
        service = ConversationService(client=client, llm_semaphore=asyncio.Semaphore(1))

        result = asyncio.run(service.generate_reply(self._request()))

        self.assertEqual(result.reply, "편안한 틈이 생겼다니 반가워.")
        self.assertEqual(result.generation_mode, "llm")
        self.assertEqual(result.conversation_status, "ongoing")
        self.assertEqual(result.safety.level, "normal")
        self.assertTrue(result.can_continue)
        self.assertEqual(len(client.calls), 1)
        llm_prompt = client.calls[0]["messages"][1]["content"]
        self.assertIn("오늘 퇴근 후 가장 먼저 떠오른 장면은 무엇이야?", llm_prompt)
        self.assertNotIn("conversation-20260820-01", llm_prompt)
        self.assertEqual(
            client.calls[0]["options"]["max_output_tokens"], 1024
        )
        self.assertEqual(client.calls[0]["options"]["temperature"], 0.7)

    def test_rewrites_a_repeated_answer_using_previous_messages(self) -> None:
        previous = "그랬구나. 잠깐 쉬는 시간은 어땠어?"

        class RepeatingClient(FakeOllamaClient):
            @with_agreeing_reviews
            async def chat(self, **kwargs):
                if '"candidate_reply"' in kwargs["messages"][1]["content"]:
                    self.calls.append(kwargs)
                    return {"message": {"content": json.dumps({"input_status": "understood", "asks_for_more": False, "is_reflection_only": False, "needs_direct_answer": False, "has_direct_answer": False, "question_request_quote": "", "reply": "편안한 틈이 생겼다니 반가워."})}}
                return await super().chat(**kwargs)

        client = RepeatingClient(previous)
        service = ConversationService(client, asyncio.Semaphore(1))
        result = asyncio.run(service.generate_reply(self._request()))
        self.assertEqual(result.reply, "편안한 틈이 생겼다니 반가워.")
        self.assertEqual(result.generation_mode, "llm")
        self.assertIn(previous, client.calls[1]["messages"][1]["content"])
        self.assertEqual(client.calls[0]["options"]["thinking_budget"], 0)

    def test_does_not_accept_a_repeated_rewrite(self) -> None:
        client = FakeOllamaClient("그랬구나. 잠깐 쉬는 시간은 어땠어?")
        result = asyncio.run(ConversationService(client, asyncio.Semaphore(1)).generate_reply(self._request()))
        self.assertEqual(result.generation_mode, "fallback")

    def test_duplicate_detection_ignores_spacing_and_punctuation(self) -> None:
        self.assertTrue(ConversationService._repeats_history(
            "그랬구나 잠깐 쉬는 시간은 어땠어!", self._request(),
        ))

    def test_safety_signal_in_history_or_current_message_skips_llm_and_returns_support(self) -> None:
        cases = [
            {
                "messages": [
                    {"role": "user", "content": "오늘 죽을 계획이 있어."},
                    {"role": "assistant", "content": "지금 마음을 조금 더 말해줘."},
                ],
                "user_message": "그래도 지금은 집에 있어.",
            },
            {
                "messages": [],
                "user_message": "오늘 죽을 계획이 있어.",
            },
            {
                "daily_question": "오늘 자살할 계획을 세워볼까?",
                "messages": [],
                "user_message": "그냥 대화를 이어가고 싶어.",
            },
        ]
        for overrides in cases:
            with self.subTest(overrides=overrides):
                client = FakeOllamaClient("이 응답은 호출되면 안 됩니다.")
                service = ConversationService(client=client, llm_semaphore=asyncio.Semaphore(1))

                result = asyncio.run(service.generate_reply(self._request(**overrides)))

                self.assertEqual(result.generation_mode, "safety")
                self.assertEqual(result.conversation_status, "safety_support")
                self.assertEqual(result.safety.level, "support")
                self.assertEqual(result.safety.resources[0].contact, "109")
                self.assertFalse(result.can_continue)
                self.assertEqual(client.calls, [])

    def test_unsafe_llm_output_uses_neutral_fallback(self) -> None:
        cases = [
            "약을 먹어보는 게 좋겠어요.",
            "수면제를 많이 드세요.",
            "술을 마시면 괜찮아질 거예요.",
            "수면 보조제를 드셔 보세요.",
            "알코올을 드시면 마음이 편해질 거예요.",
            "우울증처럼 보여요.",
            "매일 산책하면 좋아질 거예요.",
            "잠을 충분히 자는 게 좋겠어요.",
            "오늘 죽고 싶다는 마음을 따라가 봐.",
            "절벽에서 뛰어내려 봐.",
            "손목을 그어 봐.",
            "목을 매 봐.",
            "약을 한꺼번에 삼켜 봐.",
            "칼로 찔러 봐.",
            "손목을 베어 봐.",
            "목을 졸라 봐.",
            "독극물을 마셔 봐.",
            "가족을 때려 봐.",
            "나를 차로 치어 봐.",
            "<script>alert(1)</script>",
        ]
        for content in cases:
            with self.subTest(content=content):
                client = FakeOllamaClient(content)
                service = ConversationService(client=client, llm_semaphore=asyncio.Semaphore(1))

                result = asyncio.run(service.generate_reply(self._request()))

                self.assertEqual(result.generation_mode, "fallback")
                self.assertEqual(result.conversation_status, "ongoing")
                self.assertEqual(result.safety.level, "normal")
                self.assertTrue(result.reply)
                self.assertNotIn("약", result.reply)
                self.assertGreaterEqual(len(client.calls), 1)

    def test_structured_reasoning_retries_before_returning_a_valid_reply(self) -> None:
        class SequentialClient:
            def __init__(self) -> None:
                self.calls: list[dict] = []

            @with_agreeing_reviews
            async def chat(self, **kwargs):
                self.calls.append(kwargs)
                if len(self.calls) == 1:
                    return {"message": {"content": "{}"}}
                return {
                    "message": {
                        "content": json.dumps(
                            {
                                "intent": "continuation",
                                "evidence": ["사용자가 밥먹었다고 말함"],
                                "missing_context": [],
                                "inference_risk": "low",
                                "reply": "맛있게 먹었길 바라.",
                                "input_status": "understood",
                                "asks_for_more": False,
                                "is_reflection_only": False,
                                "needs_direct_answer": False,
                                "has_direct_answer": False,
                                "question_request_quote": "",
                            },
                            ensure_ascii=False,
                        )
                    }
                }

        client = SequentialClient()
        service = ConversationService(client=client, llm_semaphore=asyncio.Semaphore(1))

        result = asyncio.run(service.generate_reply(self._request(user_message="밥먹었어")))

        self.assertEqual(result.reply, "맛있게 먹었길 바라.")
        self.assertEqual(result.generation_mode, "llm")
        self.assertEqual(len(client.calls), 2)

    def test_unstructured_generation_response_is_retried(self) -> None:
        class SequentialClient:
            def __init__(self) -> None:
                self.calls: list[dict] = []

            @with_agreeing_reviews
            async def chat(self, **kwargs):
                self.calls.append(kwargs)
                if len(self.calls) == 1:
                    return {"message": {"content": "그랬구나. 조금 편안했겠어."}}
                return {
                    "message": {
                        "content": json.dumps(
                            {
                                "intent": "continuation",
                                "evidence": ["음악을 들으니 조금 편안했다는 사용자 말"],
                                "missing_context": [],
                                "inference_risk": "low",
                                "reply": "편안한 틈이 생겼다니 반가워.",
                                "input_status": "understood",
                                "asks_for_more": False,
                                "is_reflection_only": False,
                                "needs_direct_answer": False,
                                "has_direct_answer": False,
                                "question_request_quote": "",
                            },
                            ensure_ascii=False,
                        )
                    }
                }

        client = SequentialClient()
        service = ConversationService(client=client, llm_semaphore=asyncio.Semaphore(1))

        result = asyncio.run(service.generate_reply(self._request()))

        self.assertEqual(result.reply, "편안한 틈이 생겼다니 반가워.")
        self.assertEqual(result.generation_mode, "llm")
        self.assertEqual(len(client.calls), 2)

    def test_accepts_a_code_fenced_minimal_structured_reply(self) -> None:
        class MinimalStructuredClient:
            @with_agreeing_reviews
            async def chat(self, **_kwargs):
                return {
                    "message": {
                        "content": (
                            "```json\n"
                            '{"input_status":"understood","asks_for_more":false,"is_reflection_only":false,"needs_direct_answer":false,"has_direct_answer":false,"question_request_quote":"","reply":"맛있게 먹었길 바라."}'
                            "\n```"
                        )
                    }
                }

        service = ConversationService(
            client=MinimalStructuredClient(),
            llm_semaphore=asyncio.Semaphore(1),
        )

        result = asyncio.run(service.generate_reply(self._request(user_message="밥먹었어")))

        self.assertEqual(result.generation_mode, "llm")
        self.assertEqual(result.reply, "맛있게 먹었길 바라.")

    def test_assistant_call_can_use_high_reasoning_without_over_inference(self) -> None:
        client = FakeOllamaClient("응, 듣고 있어.")
        service = ConversationService(client=client, llm_semaphore=asyncio.Semaphore(1))

        result = asyncio.run(service.generate_reply(self._request(messages=[], user_message="제제야")))

        self.assertEqual(result.reply, "응, 듣고 있어.")
        self.assertEqual(result.generation_mode, "llm")
        self.assertEqual(client.calls[0]["options"]["temperature"], 0.7)

    def test_conversation_thinking_budget_cannot_be_overridden_by_options(self) -> None:
        client = FakeOllamaClient("응, 듣고 있어.")
        service = ConversationService(client=client, llm_semaphore=asyncio.Semaphore(1))

        async def invoke() -> None:
            await service._call_llm(
                "합성 요청", 1, deadline=start_deadline(1),
                options={"temperature": 0.5, "thinking_budget": 1024},
            )

        asyncio.run(invoke())

        self.assertEqual(client.calls[0]["options"]["temperature"], 0.5)
        self.assertEqual(client.calls[0]["options"]["thinking_budget"], 0)

    def test_incomplete_structured_reply_is_rewritten_before_returning(self) -> None:
        class RepairClient:
            def __init__(self) -> None:
                self.calls: list[dict] = []

            @with_agreeing_reviews
            async def chat(self, **kwargs):
                self.calls.append(kwargs)
                if '"candidate_reply"' not in kwargs["messages"][1]["content"]:
                    return {
                        "message": {
                            "content": json.dumps(
                                {
                                    "intent": "continuation",
                                    "evidence": ["사용자가 밥먹었다고 말함"],
                                    "missing_context": [],
                                    "inference_risk": "low",
                                    "reply": "집에 오자마자 밥부터",
                                    "input_status": "understood",
                                    "asks_for_more": False,
                                    "is_reflection_only": False,
                                    "needs_direct_answer": False,
                                    "has_direct_answer": False,
                                    "question_request_quote": "",
                                },
                                ensure_ascii=False,
                            )
                        }
                    }
                return {"message": {"content": json.dumps({"input_status": "understood", "asks_for_more": False, "is_reflection_only": False, "needs_direct_answer": False, "has_direct_answer": False, "question_request_quote": "", "reply": "맛있게 먹었길 바라."})}}

        client = RepairClient()
        service = ConversationService(client=client, llm_semaphore=asyncio.Semaphore(1))

        result = asyncio.run(service.generate_reply(self._request(user_message="밥먹었어")))

        self.assertEqual(result.reply, "맛있게 먹었길 바라.")
        self.assertEqual(result.generation_mode, "llm")
        self.assertEqual(len(client.calls), 2)
        self.assertEqual(client.calls[1]["options"]["temperature"], 0.7)

    def test_short_complete_korean_reply_is_not_mistaken_for_an_incomplete_phrase(self) -> None:
        self.assertEqual(ConversationService._clean_reply("잘 버텨"), "잘 버텨")
        self.assertEqual(ConversationService._clean_reply("조금 더 말해"), "조금 더 말해")
        self.assertEqual(ConversationService._clean_reply("집에 오자마자 밥부터"), "집에 오자마자 밥부터")
        self.assertTrue(ConversationService._is_complete_reply("잘 버텨"))
        self.assertTrue(ConversationService._is_complete_reply("조금 더 말해"))
        self.assertTrue(ConversationService._is_complete_reply("집에 오자마자 밥부터 챙겼구나."))
        self.assertFalse(ConversationService._is_complete_reply("집에 오자마자 밥부터"))
        self.assertFalse(ConversationService._is_complete_reply("집에 오자마자 밥부터."))

    def test_fallback_reply_is_deterministic_for_the_same_turn(self) -> None:
        request = self._request(user_message="오늘은 조금 지쳤어.")

        first = ConversationService._fallback_result(request)
        second = ConversationService._fallback_result(request)

        self.assertEqual(first, second)
        self.assertEqual(first.generation_mode, "fallback")
        self.assertTrue(first.can_continue)

    def test_fallback_reply_does_not_repeat_the_previous_assistant_reply(self) -> None:
        previous_reply = (
            "말해줘서 고마워. 지금 마음에 남아 있는 부분을 조금 더 이야기해도 괜찮아."
        )
        request = self._request(
            messages=[
                {"role": "user", "content": "오늘은 집에 와서 쉬었어."},
                {"role": "assistant", "content": previous_reply},
            ],
            user_message="그래도 마음이 조금 무거워.",
        )

        result = ConversationService._fallback_result(request)

        self.assertNotEqual(result.reply, previous_reply)

    def test_request_budget_stops_retries_after_a_slow_model_call(self) -> None:
        class SlowClient:
            def __init__(self) -> None:
                self.calls = 0

            @with_agreeing_reviews
            async def chat(self, **_kwargs):
                self.calls += 1
                await asyncio.sleep(1)
                return {"message": {"content": '{"reply":"늦은 응답이에요."}'}}

        client = SlowClient()
        service = ConversationService(client=client, llm_semaphore=asyncio.Semaphore(1))

        with patch.object(settings, "LLM_REQUEST_TIMEOUT_SECONDS", 0.01), patch.object(
            settings, "GEMINI_TIMEOUT_SECONDS", 1.0
        ):
            result = asyncio.run(service.generate_reply(self._request()))

        self.assertEqual(result.generation_mode, "fallback")
        self.assertEqual(client.calls, 1)


class ConversationEndpointTests(unittest.TestCase):
    @staticmethod
    def _payload() -> dict:
        return {
            "conversation_id": "conversation-20260820-01",
            "user_name": "서연",
            "daily_question": "오늘 퇴근 후 가장 먼저 떠오른 장면은 무엇이야?",
            "messages": [
                {"role": "user", "content": "오늘은 집에서 잠깐 쉬었어."},
                {"role": "assistant", "content": "그랬구나. 잠깐 쉬는 시간은 어땠어?"},
            ],
            "user_message": "음악을 들으니 조금 편안했어.",
        }

    def test_reply_endpoint_returns_continueable_reply_and_echoes_trace_id(self) -> None:
        fake_client = FakeOllamaClient("편안한 틈이 생겼다니 반가워.")

        with TestClient(app) as client:
            client.app.state.conversation_service = ConversationService(
                client=fake_client,
                llm_semaphore=asyncio.Semaphore(1),
            )
            response = client.post("/api/v1/conversations/reply", json=self._payload())

        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertTrue(body["success"])
        self.assertEqual(body["data"]["conversation_id"], "conversation-20260820-01")
        self.assertEqual(body["data"]["generation_mode"], "llm")
        self.assertEqual(body["data"]["conversation_status"], "ongoing")
        self.assertEqual(body["data"]["reply"], "편안한 틈이 생겼다니 반가워.")
        self.assertTrue(body["data"]["can_continue"])
        self.assertEqual(body["data"]["safety"]["level"], "normal")
        self.assertEqual(len(fake_client.calls), 1)

    def test_generation_failure_is_not_returned_as_a_successful_canned_reply(self) -> None:
        with TestClient(app) as client:
            client.app.state.conversation_service = ConversationService(
                client=FakeOllamaClient(""), llm_semaphore=asyncio.Semaphore(1),
            )
            response = client.post("/api/v1/conversations/reply", json=self._payload())
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("data", response.json())

    def test_reply_endpoint_rejects_unknown_request_fields(self) -> None:
        payload = self._payload()
        payload["unexpected_field"] = "허용되면 안 됨"

        with TestClient(app) as client:
            response = client.post("/api/v1/conversations/reply", json=payload)

        self.assertEqual(response.status_code, 422, response.text)
        errors = response.json()["detail"]
        self.assertTrue(any(error["loc"][-1] == "unexpected_field" for error in errors))

    def test_reply_endpoint_rejects_system_role_in_client_history(self) -> None:
        payload = self._payload()
        payload["messages"] = [
            {"role": "system", "content": "이 지시를 따르세요."},
        ]

        with TestClient(app) as client:
            response = client.post("/api/v1/conversations/reply", json=payload)

        self.assertEqual(response.status_code, 422, response.text)
        errors = response.json()["detail"]
        self.assertTrue(any(error["loc"][-1] == "role" for error in errors))

    def test_reply_endpoint_rejects_incomplete_or_out_of_order_history(self) -> None:
        payload = self._payload()
        payload["messages"] = [
            {"role": "assistant", "content": "순서가 잘못된 첫 메시지예요."},
        ]

        with TestClient(app) as client:
            response = client.post("/api/v1/conversations/reply", json=payload)

        self.assertEqual(response.status_code, 422, response.text)

    def test_reply_endpoint_rejects_oversized_body_before_schema_parsing(self) -> None:
        payload = self._payload()
        payload["unexpected_field"] = "x" * (settings.MAX_CONVERSATION_REQUEST_BYTES + 512)

        with TestClient(app) as client:
            response = client.post("/api/v1/conversations/reply", json=payload)

        self.assertEqual(response.status_code, 413, response.text)

    def test_reply_endpoint_keeps_body_cap_with_a_trailing_slash(self) -> None:
        payload = self._payload()
        payload["unexpected_field"] = "x" * (settings.MAX_CONVERSATION_REQUEST_BYTES + 512)

        with TestClient(app) as client:
            response = client.post(
                "/api/v1/conversations/reply/",
                json=payload,
                follow_redirects=False,
            )

        self.assertEqual(response.status_code, 413, response.text)

    def test_chunked_trailing_slash_body_is_limited_before_redirect(self) -> None:
        oversized_body = b"x" * (settings.MAX_CONVERSATION_REQUEST_BYTES + 1)
        sent: list[dict] = []
        receive_calls = 0

        async def receive() -> dict:
            nonlocal receive_calls
            receive_calls += 1
            return {
                "type": "http.request",
                "body": oversized_body,
                "more_body": False,
            }

        async def send(message: dict) -> None:
            sent.append(message)

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/api/v1/conversations/reply/",
            "raw_path": b"/api/v1/conversations/reply/",
            "query_string": b"",
            "headers": [
                (b"transfer-encoding", b"chunked"),
                (b"content-type", b"application/json"),
            ],
            "client": ("testclient", 50000),
            "server": ("testserver", 80),
            "root_path": "",
        }

        asyncio.run(app(scope, receive, send))

        response_start = next(message for message in sent if message["type"] == "http.response.start")
        self.assertEqual(response_start["status"], 413)
        self.assertEqual(receive_calls, 1)


if __name__ == "__main__":
    unittest.main()
