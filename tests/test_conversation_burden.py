from conversation_fixtures import with_agreeing_reviews
import asyncio
import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app.schemas.conversation_schema import ConversationReplyRequest
from app.services.conversation_service import ConversationService
from app.core.prompts import SYSTEM_CONVERSATION_PROMPT, SYSTEM_CONVERSATION_REPAIR_PROMPT
from app.core.config import settings


def draft(reply, *, asks=False, quote="", status="understood", reflection_only=False):
    return {"input_status": status, "asks_for_more": asks,
            "question_request_quote": quote, "reply": reply, "is_reflection_only": reflection_only,
            "needs_direct_answer": False, "has_direct_answer": False}


class Client:
    def __init__(self, *outputs):
        self.outputs = list(outputs)
        self.calls = []

    @with_agreeing_reviews
    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        result = self.outputs[min(len(self.calls) - 1, len(self.outputs) - 1)]
        return {"message": {"content": json.dumps(result, ensure_ascii=False)}}


class ConversationBurdenTests(unittest.TestCase):
    def request(self, text="팀장 때문에 너무 짜증나", messages=None):
        return ConversationReplyRequest.model_validate({
            "conversation_id": "test", "user_name": "테스트", "daily_question": "오늘은 어땠어?",
            "messages": messages or [], "user_message": text,
        })

    def generate(self, client, request=None):
        return asyncio.run(ConversationService(client, asyncio.Semaphore(1)).generate_reply(request or self.request()))

    def test_normal_acknowledgment_uses_one_call_and_keeps_conversation_open(self):
        client = Client(draft("억지로 좋게 말하지 않아도 돼."))
        result = self.generate(client)
        self.assertEqual(result.generation_mode, "llm")
        self.assertEqual(len(client.calls), 1)
        self.assertTrue(result.can_continue)

    def test_model_identified_paraphrase_is_rewritten_with_warmth(self):
        for echo in ("슬펐군요.", "슬펐구나.", "슬픔을 경험했네."):
            with self.subTest(echo=echo):
                warm = "그 말을 가볍게 넘기고 싶진 않아. 지금 당장 괜찮아지지 않아도 돼."
                client = Client(draft(echo, reflection_only=True), draft(warm))
                result = self.generate(client, self.request("슬펐어"))
                self.assertEqual(result.reply, warm)
                self.assertEqual(result.generation_mode, "llm")
                self.assertEqual(len(client.calls), 2)
                self.assertIn("다정한 반응", client.calls[1]["messages"][1]["content"])
                rewrite_data = json.loads(client.calls[1]["messages"][1]["content"])
                self.assertEqual(rewrite_data['rewrite_reasons'], ["단순 복창이거나 복창 여부 판단 필드 오류"])

    def test_empathy_self_check_is_required_and_strict(self):
        for value in (None, "false", 0):
            with self.subTest(value=value):
                candidate = draft("슬펐구나.", reflection_only=value)
                client = Client(candidate, draft("애써 밝게 말하지 않아도 돼."))
                result = self.generate(client, self.request("슬펐어"))
                self.assertEqual(result.reply, "애써 밝게 말하지 않아도 돼.")
                self.assertEqual(len(client.calls), 2)
        candidate.pop("is_reflection_only")
        self.assertTrue(ConversationService._needs_empathic_rewrite(json.dumps(candidate)))

    def test_warm_acknowledgment_is_not_rejected_for_its_sentence_ending(self):
        warm = "기다리던 소식이 왔구나. 합격 축하해!"
        client = Client(draft(warm))
        result = self.generate(client, self.request("기다리던 합격 소식이 왔어"))
        self.assertEqual(result.reply, warm)
        self.assertEqual(len(client.calls), 1)
        self.assertIn("is_reflection_only", client.calls[0]["format"]["required"])

    def test_repeatedly_reflective_output_fails_instead_of_returning_canned_empathy(self):
        client = Client(draft("슬펐군요.", reflection_only=True))
        with patch.object(settings, "MAX_GENERATION_RETRIES", 1), TestClient(app) as http:
            http.app.state.conversation_service = ConversationService(client, asyncio.Semaphore(1))
            response = http.post("/api/v1/conversations/reply", json=self.request("슬펐어").model_dump())
        self.assertEqual(response.status_code, 503)
        self.assertEqual(len(client.calls), 2)

    def test_short_stop_acknowledgment_and_public_contract_remain_valid(self):
        client = Client(draft("알겠어. 더 묻지 않을게."))
        with TestClient(app) as http:
            http.app.state.conversation_service = ConversationService(client, asyncio.Semaphore(1))
            response = http.post("/api/v1/conversations/reply", json=self.request("그만 물어봐").model_dump())
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("is_reflection_only", response.json()["data"])
        self.assertEqual(len(client.calls), 1)

    def test_empathy_prompt_does_not_require_mirroring_or_invented_context(self):
        for prompt in (SYSTEM_CONVERSATION_PROMPT, SYSTEM_CONVERSATION_REPAIR_PROMPT):
            self.assertIn("is_reflection_only", prompt)
            self.assertIn("그 말을 그대로 되풀이하라는 뜻은 아닙니다", prompt)
            self.assertIn("말하지 않은 사건·원인", prompt)
            self.assertIn("고정 문구로 반복하지 않기", prompt)
            self.assertNotIn("그 사람의 표현으로만 되짚으세요", prompt)

    def test_unsolicited_questions_and_invitations_are_rewritten_not_published(self):
        cases = [
            draft("왜 그렇게 느꼈어?", asks=True),
            draft("어떤 일이 있었어?", asks=False),
            draft("원하면 조금 더 자세히 말해줘.", asks=False),
            draft("좀 더 얘기해도 괜찮아.", asks=False),
            draft("그때의 장면이 궁금하네.", asks=True),
        ]
        for candidate in cases:
            with self.subTest(candidate=candidate):
                client = Client(candidate, draft("억지로 좋게 말하지 않아도 돼."))
                result = self.generate(client)
                self.assertEqual(result.reply, "억지로 좋게 말하지 않아도 돼.")
                self.assertEqual(len(client.calls), 2)
                self.assertIn("질문, 더 자세한 설명 요청", client.calls[1]["messages"][1]["content"])
                self.assertIsNotNone(client.calls[1]["format"])

    def test_explicit_request_allows_one_question_with_exact_user_quote(self):
        client = Client(draft("오늘 기억나는 작은 일이 있어?", asks=True, quote="질문 하나 해줘"))
        result = self.generate(client, self.request("내가 얘기하기 쉽게 질문 하나 해줘"))
        self.assertEqual(result.generation_mode, "llm")
        self.assertIn("?", result.reply)
        self.assertEqual(len(client.calls), 1)

    def test_old_or_fabricated_permission_cannot_authorize_a_question(self):
        client = Client(draft("자세히 말해줄래?", asks=True, quote="질문해줘"), draft("알겠어. 더 묻지 않을게."))
        result = self.generate(client, self.request("이제 그만 물어봐", [
            {"role": "user", "content": "질문해줘"}, {"role": "assistant", "content": "오늘은 어땠어?"},
        ]))
        self.assertEqual(result.reply, "알겠어. 더 묻지 않을게.")

    def test_permission_does_not_allow_a_series_of_questions(self):
        client = Client(draft("무슨 일이 있었어? 왜 그랬어?", asks=True, quote="질문해줘"), draft("네가 남긴 말을 읽었어."))
        result = self.generate(client, self.request("질문해줘"))
        self.assertNotIn("?", result.reply)
        self.assertEqual(len(client.calls), 2)

    def test_repair_cannot_reintroduce_a_question_even_with_permission(self):
        client = Client(draft("밥부터"), draft("뭐 먹었어?", asks=True, quote="질문해줘"))
        with patch.object(settings, "MAX_GENERATION_RETRIES", 1):
            result = self.generate(client, self.request("질문해줘"))
        self.assertEqual(result.generation_mode, "fallback")
        self.assertNotIn("?", result.reply)

    def test_repair_cannot_turn_an_understood_message_into_successful_unclear_guidance(self):
        client = Client(draft("밥부터"), draft("알 수 없어.", status="unclear"))
        with patch.object(settings, "MAX_GENERATION_RETRIES", 1):
            result = self.generate(client, self.request("밥 먹었어"))
        self.assertEqual(result.generation_mode, "fallback")
        self.assertFalse(result.is_input_guidance)

    def test_missing_or_string_policy_flags_fail_closed(self):
        for flag in (None, "false", 0):
            with self.subTest(flag=flag):
                candidate = {**draft("더 듣고 싶네."), "asks_for_more": flag}
                client = Client(candidate, draft("네가 남긴 말을 읽었어."))
                result = self.generate(client)
                self.assertEqual(result.reply, "네가 남긴 말을 읽었어.")
                self.assertEqual(len(client.calls), 2)

    def test_thanking_does_not_trigger_the_invitation_guard(self):
        client = Client(draft("말해줘서 고마워."))
        result = self.generate(client)
        self.assertEqual(result.generation_mode, "llm")
        self.assertEqual(len(client.calls), 1)

    def test_unclear_guidance_is_not_an_outage_and_does_not_ask_for_more(self):
        client = Client(draft("자세히 말해줘.", asks=True, status="unclear"))
        with TestClient(app) as http:
            http.app.state.conversation_service = ConversationService(client, asyncio.Semaphore(1))
            response = http.post("/api/v1/conversations/reply", json=self.request("ㅁㄴㅇㄹ").model_dump())
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("이해하지 못했어", response.json()["data"]["reply"])
        self.assertNotIn("말해줘", response.json()["data"]["reply"])
        self.assertNotIn("is_input_guidance", response.json()["data"])

    def test_model_failure_still_returns_503_not_a_canned_conversation(self):
        client = Client({})
        with TestClient(app) as http:
            http.app.state.conversation_service = ConversationService(client, asyncio.Semaphore(1))
            response = http.post("/api/v1/conversations/reply", json=self.request().model_dump())
        self.assertEqual(response.status_code, 503)

    def test_safety_still_precedes_conversation_style(self):
        client = Client({})
        result = self.generate(client, self.request("죽을 계획이 있어. 질문하지 마"))
        self.assertEqual(result.generation_mode, "safety")
        self.assertEqual(client.calls, [])

    def test_generation_and_repair_share_burden_policy(self):
        for prompt in (SYSTEM_CONVERSATION_PROMPT, SYSTEM_CONVERSATION_REPAIR_PROMPT):
            self.assertIn("기본은 질문 없는 응답", prompt)
            self.assertIn("question_request_quote", prompt)
            self.assertIn("물음표가 없어도", prompt)
