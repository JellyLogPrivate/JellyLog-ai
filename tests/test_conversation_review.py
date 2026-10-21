import asyncio
from dataclasses import FrozenInstanceError
import json
import unittest
from unittest.mock import patch

from app.core.config import settings
from app.schemas.conversation_schema import ConversationReplyRequest
from app.services.conversation_review import (
    CONVERSATION_REVIEW_SCHEMA,
    SYSTEM_CONVERSATION_REVIEW_PROMPT,
    ConversationReview,
    review_conversation_reply,
)


def verdict(mode="solution", *, answers=False, reflection=True, asks=False, quote=""):
    return {
        "response_mode": mode,
        "has_direct_answer": answers,
        "is_reflection_only": reflection,
        "asks_for_more": asks,
        "question_request_quote": quote,
    }


class Call:
    def __init__(self, output):
        self.output = output
        self.calls = []

    async def __call__(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        if isinstance(self.output, BaseException):
            raise self.output
        return self.output if isinstance(self.output, str) or self.output is None else json.dumps(self.output)


class ConversationReviewTests(unittest.TestCase):
    @staticmethod
    def request(text="부스 잘 운영하는 방법이 있을까?", *, messages=None):
        return ConversationReplyRequest(
            conversation_id="private-id", user_name="비공개이름", daily_question="오늘 기억나는 일이 있어?",
            messages=messages or [], user_message=text,
        )

    @staticmethod
    def review(request, candidate, call):
        return asyncio.run(review_conversation_reply(
            request, candidate, call_llm=call, attempt=2, deadline=12345.0,
        ))

    def test_screenshot_echoes_can_be_rejected_independently_of_generator_flags(self):
        cases = (
            (self.request(), "부스 운영에 대한 고민이 많구나."),
            (self.request("팁좀 줘", messages=[
                {"role": "user", "content": "부스 잘 운영하는 방법이 있을까?"},
                {"role": "assistant", "content": "부스 운영에 대한 고민이 많구나."},
            ]), "팁이 필요하구나."),
        )
        for request, candidate in cases:
            with self.subTest(text=request.user_message):
                call = Call(verdict())
                result = self.review(request, candidate, call)
                self.assertTrue(result.needs_direct_answer)
                self.assertFalse(result.has_direct_answer)
                self.assertTrue(result.is_reflection_only)
                data = json.loads(call.calls[0][0][0])
                self.assertEqual(set(data), {"user_message", "daily_question", "messages", "candidate_reply"})
                self.assertEqual(data["candidate_reply"], candidate)
                self.assertEqual(data["user_message"], request.user_message)
                self.assertEqual(data["messages"], [message.model_dump() for message in request.messages])
                for field in ("needs_direct_answer", "has_direct_answer", "is_reflection_only",
                              "conversation_id", "user_name", "research_library"):
                    self.assertNotIn(field, data)

    def test_review_uses_the_callers_attempt_deadline_and_bounded_options(self):
        call = Call(verdict(answers=True, reflection=False))
        self.review(self.request(), "입구 안내판을 두고 대기와 체험 동선을 나눠봐.", call)
        args, kwargs = call.calls[0]
        self.assertEqual(args[1], 2)
        self.assertEqual(kwargs["deadline"], 12345.0)
        self.assertEqual(kwargs["system_prompt"], SYSTEM_CONVERSATION_REVIEW_PROMPT)
        self.assertEqual(kwargs["options"], {"temperature": 0, "top_p": 1, "max_output_tokens": 384})
        self.assertEqual(kwargs["format"], CONVERSATION_REVIEW_SCHEMA)
        self.assertEqual(kwargs["operation"], "Conversation reply review")
        self.assertLessEqual(len(SYSTEM_CONVERSATION_REVIEW_PROMPT), 1200)
        self.assertIn("[독립 대화 검토]", SYSTEM_CONVERSATION_REVIEW_PROMPT)

    def test_each_mode_is_preserved_and_only_practical_modes_require_direct_answers(self):
        for mode in ("empathy", "solution", "both", "information", "casual", "stop", "question", "unclear"):
            with self.subTest(mode=mode):
                result = self.review(self.request(), "후보 답변이야.", Call(verdict(mode)))
                self.assertEqual(result.response_mode, mode)
                self.assertEqual(result.needs_direct_answer, mode in ("solution", "both", "information"))
                with self.assertRaises(FrozenInstanceError):
                    result.has_direct_answer = True

    def test_current_empathy_preference_is_available_without_generator_self_judgment(self):
        request = self.request("지금은 팁 말고 그냥 위로해줘", messages=[
            {"role": "user", "content": "부스를 운영할 방법을 알려줘"},
            {"role": "assistant", "content": "입구에 안내판을 둬봐."},
        ])
        call = Call(verdict("empathy", reflection=False))
        result = self.review(request, "지금은 애써 괜찮은 척하지 않아도 돼.", call)
        self.assertFalse(result.needs_direct_answer)
        self.assertFalse(result.is_reflection_only)
        self.assertEqual(json.loads(call.calls[0][0][0])["user_message"], request.user_message)

    def test_missing_unknown_and_malformed_fields_fail_closed(self):
        variants = [None, "", "not JSON", "null", "[]", {}, {**verdict(), "approved": True}]
        for field in verdict():
            payload = verdict()
            payload.pop(field)
            variants.append(payload)
        for field in ("has_direct_answer", "is_reflection_only", "asks_for_more"):
            variants.extend({**verdict(), field: value} for value in (None, 0, 1, "true", "false", []))
        variants.extend({**verdict(), "response_mode": value} for value in (None, True, 1, "support", "SOLUTION", []))
        variants.extend({**verdict(), "question_request_quote": value} for value in (None, False, 1, [], {}))
        for payload in variants:
            with self.subTest(payload=payload):
                call = Call(payload)
                self.assertIsNone(self.review(self.request(), "후보 답변이야.", call))
                self.assertEqual(len(call.calls), 1)

    def test_question_permission_is_a_string_preserved_for_the_callers_policy_check(self):
        call = Call(verdict("question", answers=False, reflection=False, asks=True, quote="질문 하나 해줘"))
        result = self.review(self.request("내가 말하기 쉽게 질문 하나 해줘"), "오늘 기억나는 일이 있어?", call)
        self.assertTrue(result.asks_for_more)
        self.assertEqual(result.question_request_quote, "질문 하나 해줘")
        self.assertFalse(result.needs_direct_answer)

    def test_history_is_trimmed_as_complete_oldest_pairs_without_changing_current_text(self):
        request = self.request(messages=[
            {"role": "user" if index % 2 == 0 else "assistant", "content": str(index) * size}
            for index, size in enumerate((800, 800, 800, 800, 400, 400))
        ])
        original = request.model_dump()
        call = Call(verdict())
        limit = 3000
        with patch.object(settings, "MAX_CONVERSATION_CONTEXT_CHARS", limit):
            result = self.review(request, "팁이 필요하구나.", call)
        self.assertIsInstance(result, ConversationReview)
        data = json.loads(call.calls[0][0][0])
        self.assertEqual(data["messages"], original["messages"][2:])
        self.assertEqual(data["user_message"], request.user_message)
        self.assertEqual(data["daily_question"], request.daily_question)
        self.assertEqual(data["candidate_reply"], "팁이 필요하구나.")
        self.assertLessEqual(len(call.calls[0][0][0]), limit)
        self.assertEqual(request.model_dump(), original)

    def test_json_escaping_counts_toward_the_budget_and_the_exact_boundary_is_allowed(self):
        request = self.request('\\"\n' * 499)
        candidate = "팁이 필요하구나."
        initial = Call(verdict())
        self.review(request, candidate, initial)
        exact_length = len(initial.calls[0][0][0])
        accepted = Call(verdict())
        with patch.object(settings, "MAX_CONVERSATION_CONTEXT_CHARS", exact_length):
            self.assertIsInstance(self.review(request, candidate, accepted), ConversationReview)
        self.assertEqual(json.loads(accepted.calls[0][0][0])["user_message"], request.user_message)
        rejected = Call(verdict())
        with patch.object(settings, "MAX_CONVERSATION_CONTEXT_CHARS", exact_length - 1):
            self.assertIsNone(self.review(request, candidate, rejected))
        self.assertEqual(rejected.calls, [])

    def test_cancellation_propagates(self):
        call = Call(asyncio.CancelledError())
        with self.assertRaises(asyncio.CancelledError):
            self.review(self.request(), "팁이 필요하구나.", call)
        self.assertEqual(len(call.calls), 1)


if __name__ == "__main__":
    unittest.main()
