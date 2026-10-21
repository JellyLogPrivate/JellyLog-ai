import asyncio
import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.prompts import SYSTEM_CONVERSATION_PROMPT, SYSTEM_CONVERSATION_REPAIR_PROMPT, SYSTEM_QUESTION_PROMPT
from app.main import app
from app.schemas.conversation_schema import ConversationReplyRequest
from app.services.conversation_service import ConversationService
from test_conversation_solutions import draft


def assessment(mode="solution", *, answers=True, reflection=False):
    return {"response_mode": mode, "has_direct_answer": answers,
            "is_reflection_only": reflection, "asks_for_more": False, "question_request_quote": ""}


class ScriptedClient:
    """Explicit, independent outcomes; never derive reviews from draft flags."""
    def __init__(self, *outputs):
        self.outputs = iter(outputs)
        self.calls = []

    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        output = next(self.outputs)
        if isinstance(output, BaseException):
            raise output
        return {"message": {"content": json.dumps(output, ensure_ascii=False)}}


class ConversationRequestReviewTests(unittest.TestCase):
    def test_requested_everyday_advice_is_not_forbidden_by_shared_conversation_rules(self):
        for prompt in (SYSTEM_CONVERSATION_PROMPT, SYSTEM_CONVERSATION_REPAIR_PROMPT):
            self.assertNotIn("진단·치료·생활 습관 지시", prompt)
            self.assertIn("진단·치료·약물 지시, 생활 습관 강요", prompt)
        self.assertIn("진단·치료·생활 습관 지시", SYSTEM_QUESTION_PROMPT)

    def request(self, text="부스 잘 운영하는 방법이 있을까?", *, messages=None):
        return ConversationReplyRequest(user_name="테스트", daily_question="오늘은 어땠어?",
                                        messages=messages or [], user_message=text)

    def generate(self, client, request=None):
        return asyncio.run(ConversationService(client, asyncio.Semaphore(1)).generate_reply(request or self.request()))

    def test_screenshot_echoes_are_rewritten_despite_incorrect_generator_self_checks(self):
        history = [{"role": "user", "content": "부스 잘 운영하는 방법이 있을까?"},
                   {"role": "assistant", "content": "부스 운영에 대한 고민이 많구나."}]
        cases = [(self.request(), "부스 운영에 대한 고민이 많구나."),
                 (self.request("팁좀 줘", messages=history), "팁이 필요하구나.")]
        answer = "안내판에 체험 내용과 참여 방법을 한눈에 보이게 적어봐. 사람이 여럿이면 안내와 진행 역할을 나눠 맡으면 좋아."
        for request, echo in cases:
            for needs, answers in ((False, False), (False, True), (True, True)):
                with self.subTest(text=request.user_message, needs=needs, answers=answers):
                    client = ScriptedClient(draft(echo, needs=needs, answers=answers),
                                            assessment(answers=False, reflection=True),
                                            draft(answer), assessment())
                    result = self.generate(client, request)
                    self.assertEqual(result.reply, answer)
                    self.assertEqual(result.generation_mode, "llm")
                    self.assertEqual(len(client.calls), 4)
                    initial_review = json.loads(client.calls[1]["messages"][1]["content"])
                    self.assertEqual(initial_review["user_message"], request.user_message)
                    self.assertEqual(initial_review["messages"], request.model_dump()["messages"])
                    self.assertEqual(initial_review["candidate_reply"], echo)
                    self.assertFalse({"needs_direct_answer", "has_direct_answer", "is_reflection_only"} & set(initial_review))
                    self.assertTrue(json.loads(client.calls[2]["messages"][1]["content"])["require_direct_answer"])

    def test_correct_solution_is_not_discarded_when_generator_labels_it_empathy(self):
        answer = "부스 앞에 참여 방법을 적어봐. 진행과 안내 담당을 나누면 방문객이 기다리는 동안에도 설명할 수 있어."
        client = ScriptedClient(draft(answer, needs=False, answers=False), assessment())
        result = self.generate(client)
        self.assertEqual(result.reply, answer)
        self.assertEqual(len(client.calls), 2)

    def test_rewritten_echo_cannot_publish_itself_as_a_successful_answer(self):
        client = ScriptedClient(draft("부스 운영에 대한 고민이 많구나."), assessment(answers=False, reflection=True),
                                draft("팁이 필요하구나."), assessment(answers=False, reflection=True))
        with patch.object(settings, "MAX_GENERATION_RETRIES", 1), TestClient(app) as http:
            http.app.state.conversation_service = ConversationService(client, asyncio.Semaphore(1))
            response = http.post("/api/v1/conversations/reply", json=self.request().model_dump())
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("data", response.json())
        self.assertEqual(len(client.calls), 4)

    def test_generic_encouragement_does_not_satisfy_a_request_for_tips(self):
        client = ScriptedClient(draft("잘 준비해봐."), assessment(answers=False),
                                draft("안내판에 참여 방법을 적어봐."), assessment())
        self.assertEqual(self.generate(client).reply, "안내판에 참여 방법을 적어봐.")

    def test_action_instruction_cannot_hide_an_explicit_follow_up_when_review_misses_it(self):
        answer = "팀장에게 이번 주에 끝낼 업무부터 함께 정하자고 말해봐."
        for candidate in ("팀장에게 이렇게 말해봐, 원하면 더 말해줘.",
                          "노트에 계획을 적어봐. 괜찮다면 자세히 알려줘."):
            with self.subTest(candidate=candidate):
                client = ScriptedClient(draft(candidate), assessment(), draft(answer), assessment())
                result = self.generate(client, self.request("팀장에게 업무를 줄여달라고 어떻게 말할까?"))
                self.assertEqual(result.reply, answer)
                self.assertEqual(len(client.calls), 4)

    def test_current_empathy_preference_overrides_past_advice_and_generator_misclassification(self):
        request = self.request("지금은 팁 말고 그냥 들어줘", messages=[
            {"role": "user", "content": "부스 운영 팁좀 줘"},
            {"role": "assistant", "content": "안내와 진행 역할을 나눠봐."}])
        answer = "지금은 뭘 더 해내려고 애쓰지 않아도 돼. 네 이야기를 듣고 있어."
        client = ScriptedClient(draft(answer, needs=True, answers=False), assessment("empathy", answers=False))
        self.assertEqual(self.generate(client, request).reply, answer)
        self.assertEqual(len(client.calls), 2)

    def test_current_solution_preference_uses_topic_from_an_empathy_history(self):
        request = self.request("이제 팁좀 줘", messages=[
            {"role": "user", "content": "홍보 부스에 사람이 안 와서 속상해. 지금은 들어만 줘"},
            {"role": "assistant", "content": "기대하고 준비한 만큼 속상할 수 있겠네."}])
        answer = "부스 앞에서 무엇을 체험할 수 있는지 짧게 안내해봐. 관심을 보이는 방문객에게 부담 없이 참여할 방법을 보여주면 좋아."
        client = ScriptedClient(draft("속상하구나.", needs=False, answers=False), assessment(answers=False),
                                draft(answer), assessment())
        self.assertEqual(self.generate(client, request).reply, answer)

    def test_invalid_review_fails_instead_of_trusting_a_drafts_success_flags(self):
        client = ScriptedClient(draft("팁이 필요하구나."), {"response_mode": "solution"})
        with patch.object(settings, "MAX_GENERATION_RETRIES", 1):
            self.assertEqual(self.generate(client).generation_mode, "fallback")
        self.assertEqual(len(client.calls), 2)

    def test_review_cancellation_propagates_and_releases_capacity(self):
        client = ScriptedClient(draft("안내판에 참여 방법을 적어봐."), asyncio.CancelledError())
        semaphore = asyncio.Semaphore(1)
        service = ConversationService(client, semaphore)
        with self.assertRaises(asyncio.CancelledError):
            asyncio.run(service.generate_reply(self.request()))
        self.assertEqual(semaphore._value, 1)

    def test_review_timeout_uses_the_original_request_budget_and_releases_capacity(self):
        class SlowReviewClient(ScriptedClient):
            async def chat(self, **kwargs):
                if "[독립 대화 검토]" in kwargs["messages"][0]["content"]:
                    self.calls.append(kwargs)
                    await asyncio.sleep(1)
                return await super().chat(**kwargs)

        client = SlowReviewClient(draft("안내판에 참여 방법을 적어봐."))
        semaphore = asyncio.Semaphore(1)
        service = ConversationService(client, semaphore)
        with patch.object(settings, "LLM_REQUEST_TIMEOUT_SECONDS", 0.02):
            result = asyncio.run(asyncio.wait_for(service.generate_reply(self.request()), timeout=0.5))
        self.assertEqual(result.generation_mode, "fallback")
        self.assertEqual(len(client.calls), 2)
        self.assertEqual(semaphore._value, 1)

    def test_reviewed_reply_does_not_expose_internal_fields_at_endpoint(self):
        answer = "안내판에 체험 내용과 참여 방법을 적어봐."
        client = ScriptedClient(draft(answer), assessment())
        with TestClient(app) as http:
            http.app.state.conversation_service = ConversationService(client, asyncio.Semaphore(1))
            response = http.post("/api/v1/conversations/reply", json=self.request().model_dump())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["reply"], answer)
        for field in ("response_mode", "needs_direct_answer", "has_direct_answer", "is_reflection_only"):
            self.assertNotIn(field, response.json()["data"])


if __name__ == "__main__":
    unittest.main()
