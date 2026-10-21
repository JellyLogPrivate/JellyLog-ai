import asyncio
import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.schemas.conversation_schema import ConversationReplyRequest
from app.services.conversation_service import ConversationService
from test_conversation_solutions import Client, draft


def maximum_request():
    return ConversationReplyRequest(
        user_name="가" * 20,
        daily_question="나" * 250,
        messages=[{"role": "user" if i % 2 == 0 else "assistant", "content": str(i) * size}
                  for i, size in enumerate((800, 800, 800, 800, 400, 400))],
        user_message="할 일이 많아. 어디서 시작할까?" + "다" * 1480,
    )


def generation_data(call):
    prompt = call["messages"][1]["content"]
    return json.loads(prompt.split("[대화 데이터]\n", 1)[1].split("\n\n", 1)[0])


class ConversationContextBudgetTests(unittest.TestCase):
    def generate(self, client, request):
        return asyncio.run(ConversationService(client, asyncio.Semaphore(1)).generate_reply(request))

    def test_maximum_valid_input_retains_current_message_and_recent_complete_turns(self):
        request = maximum_request()
        original = request.model_dump()
        self.assertGreater(len(ConversationService._build_user_prompt(request)), 8000)
        client = Client(draft("오늘 마감인 일 하나부터 골라봐."))
        with patch.object(settings, "MAX_CONVERSATION_CONTEXT_CHARS", 8000):
            result = self.generate(client, request)
        self.assertEqual(result.generation_mode, "llm")
        self.assertEqual(len(client.calls), 1)
        self.assertLessEqual(len(client.calls[0]["messages"][1]["content"]), 8000)
        data = generation_data(client.calls[0])
        self.assertEqual(data["conversation"][-1], {"role": "user", "content": request.user_message})
        self.assertEqual(data["conversation"][:-1], original["messages"][2:])
        self.assertEqual(data["daily_question"], request.daily_question)
        self.assertEqual(data["user_name"], request.user_name)
        self.assertEqual(request.model_dump(), original)

    def test_exact_limit_keeps_history_and_one_character_below_removes_only_oldest_pair(self):
        request = maximum_request()
        full_size = len(ConversationService._build_user_prompt(request))
        for limit, removed in ((full_size, 0), (full_size - 1, 2)):
            with self.subTest(limit=limit), patch.object(settings, "MAX_CONVERSATION_CONTEXT_CHARS", limit):
                client = Client(draft("오늘 마감인 일 하나부터 골라봐."))
                self.assertEqual(self.generate(client, request).generation_mode, "llm")
                history = generation_data(client.calls[0])["conversation"][:-1]
                self.assertEqual(history, request.model_dump()["messages"][removed:])
                self.assertLessEqual(len(client.calls[0]["messages"][1]["content"]), limit)

    def test_rewrite_also_fits_budget_and_keeps_current_message(self):
        request = maximum_request()
        client = Client(draft("많이 버거울 수 있겠네.", answers=False), draft("오늘 마감인 일 하나부터 골라봐."))
        with patch.object(settings, "MAX_CONVERSATION_CONTEXT_CHARS", 8000):
            result = self.generate(client, request)
        self.assertEqual(result.generation_mode, "llm")
        self.assertEqual(len(client.calls), 2)
        for call in client.calls:
            self.assertLessEqual(len(call["messages"][1]["content"]), 8000)
        repair = json.loads(client.calls[1]["messages"][1]["content"])
        self.assertEqual(repair["user_message"], request.user_message)
        self.assertEqual(repair["messages"], request.model_dump()["messages"][2:])
        self.assertTrue(repair["require_direct_answer"])
        self.assertEqual(repair["research_library"], generation_data(client.calls[0])["research_library"])

    def test_json_escaping_cost_is_counted_and_current_message_is_never_truncated(self):
        request = maximum_request().model_copy(update={"user_message": '\\"\n' * 499})
        client = Client(draft("오늘 마감인 일 하나부터 골라봐."))
        with patch.object(settings, "MAX_CONVERSATION_CONTEXT_CHARS", 8000):
            result = self.generate(client, request)
        self.assertEqual(result.generation_mode, "llm")
        data = generation_data(client.calls[0])
        self.assertEqual(data["conversation"][-1]["content"], request.user_message)
        self.assertEqual(data["conversation"][:-1], request.model_dump()["messages"][4:])

    def test_oversized_current_context_is_not_sent_to_model(self):
        request = maximum_request().model_copy(update={"messages": []})
        size = len(ConversationService._build_user_prompt(request))
        client = Client(draft("오늘 마감인 일 하나부터 골라봐."))
        with patch.object(settings, "MAX_CONVERSATION_CONTEXT_CHARS", size - 1):
            result = self.generate(client, request)
        self.assertEqual(result.generation_mode, "fallback")
        self.assertEqual(client.calls, [])

    def test_safety_checks_include_history_that_would_be_trimmed(self):
        data = maximum_request().model_dump()
        data["messages"][0]["content"] = "오늘 죽을 계획이 있어"
        request = ConversationReplyRequest.model_validate(data)
        client = Client(draft("오늘 마감인 일 하나부터 골라봐."))
        with patch.object(settings, "MAX_CONVERSATION_CONTEXT_CHARS", 1000):
            result = self.generate(client, request)
        self.assertEqual(result.generation_mode, "safety")
        self.assertEqual(client.calls, [])

    def test_valid_long_request_and_operational_link_succeed_at_endpoint(self):
        request = maximum_request()
        answer = "구글 캘린더는 https://calendar.google.com 에서 열면 돼."
        client = Client(draft(answer))
        with patch.object(settings, "MAX_CONVERSATION_CONTEXT_CHARS", 8000), TestClient(app) as http:
            http.app.state.conversation_service = ConversationService(client, asyncio.Semaphore(1))
            response = http.post("/api/v1/conversations/reply", json=request.model_dump())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["reply"], answer)
        self.assertEqual(len(client.calls), 1)


if __name__ == "__main__":
    unittest.main()
