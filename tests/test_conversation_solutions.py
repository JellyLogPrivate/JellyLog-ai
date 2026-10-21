from conversation_fixtures import with_agreeing_reviews
import asyncio
import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.schemas.conversation_schema import ConversationReplyRequest
from app.services.conversation_service import ConversationService


def draft(reply, *, needs=True, answers=True, asks=False, quote=""):
    return {
        "input_status": "understood",
        "asks_for_more": asks,
        "question_request_quote": quote,
        "is_reflection_only": False,
        "needs_direct_answer": needs,
        "has_direct_answer": answers,
        "reply": reply,
    }


class Client:
    def __init__(self, *outputs):
        self.outputs = outputs
        self.calls = []

    @with_agreeing_reviews
    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        output = self.outputs[min(len(self.calls) - 1, len(self.outputs) - 1)]
        return {"message": {"content": json.dumps(output, ensure_ascii=False)}}


class ConversationSolutionsTests(unittest.TestCase):
    def test_detailed_action_instructions_and_avoiding_starvation_are_allowed(self):
        for reply in ("팀장에게 업무별 마감 시간을 자세히 설명해봐.",
                      "노트에 할 일을 자세히 적어봐.",
                      "굶는 대신 간단한 식사를 챙기는 걸 추천해."):
            with self.subTest(reply=reply):
                client = Client(draft(reply))
                self.assertEqual(self.generate(client).reply, reply)
                self.assertEqual(len(client.calls), 1)

    def test_need_identified_first_in_repair_survives_the_next_attempt(self):
        initial = draft("지금 많이 버거울 수 있겠네.", needs=False, answers=False)
        initial["is_reflection_only"] = True
        client = Client(initial, draft("마음이 무겁겠네.", answers=False),
                        draft("네가 정해도 괜찮아.", needs=False, answers=False))
        with patch.object(settings, "MAX_GENERATION_RETRIES", 2):
            self.assertEqual(self.generate(client).generation_mode, "fallback")

    def test_verified_evidence_is_provided_to_generation_and_repair(self):
        from app.services.analysis_evidence import evidence_context
        client = Client(draft("많이 버거울 수 있겠네.", answers=False), draft("오늘 끝낼 일을 하나 정해봐."))
        self.generate(client)
        generated = client.calls[0]["messages"][1]["content"]
        generated_data = json.loads(generated.split("[대화 데이터]\n", 1)[1].split("\n\n", 1)[0])
        repair_data = json.loads(client.calls[1]["messages"][1]["content"])
        self.assertEqual(generated_data["research_library"], evidence_context("conversation"))
        self.assertEqual(repair_data["research_library"], generated_data["research_library"])

    def test_fabricated_source_urls_and_dois_are_not_published(self):
        for reply in ("이 논문이 효과를 입증했어: https://example.com/fake-paper",
                      "이 연구를 참고하면 돼. DOI: 10.1234/invented-paper"):
            with self.subTest(reply=reply), patch.object(settings, "MAX_GENERATION_RETRIES", 1):
                self.assertEqual(self.generate(Client(draft(reply))).generation_mode, "fallback")

    def test_a_verified_canonical_doi_link_is_allowed(self):
        reply = "행동과 실행 시점을 구체화하는 구조를 참고할 수 있어. https://doi.org/10.1073/pnas.1103170108."
        result = self.generate(Client(draft(reply)))
        self.assertEqual(result.generation_mode, "llm")
        self.assertEqual(result.reply, reply)

    def test_action_directive_cannot_hide_a_later_request_for_more_details(self):
        client = Client(draft("팀장에게 이렇게 말해봐, 그리고 어떤 일이 있었는지 알려줘."))
        with patch.object(settings, "MAX_GENERATION_RETRIES", 1):
            result = self.generate(client)
        self.assertEqual(result.generation_mode, "fallback")

    @staticmethod
    def request(text="일이 너무 쌓였어. 뭐부터 해야 할지 방법을 알려줘"):
        return ConversationReplyRequest.model_validate({
            "conversation_id": "synthetic-solutions",
            "user_name": "테스트",
            "daily_question": "오늘 기억나는 장면이 있다면 무엇이야?",
            "messages": [],
            "user_message": text,
        })

    def generate(self, client, request=None):
        return asyncio.run(
            ConversationService(client, asyncio.Semaphore(1)).generate_reply(request or self.request())
        )

    def test_requested_practical_answers_are_returned_without_another_question(self):
        cases = (
            (
                "일이 너무 쌓였어. 뭐부터 해야 할지 방법을 알려줘",
                "오늘 마감인 일과 나중에 해도 되는 일을 나눠 적어봐. 오늘 마감인 일 중 가장 작은 것부터 시작하는 걸 추천해.",
            ),
            (
                "팀장한테 업무를 줄여달라고 어떻게 말하면 좋을까?",
                "이렇게 말해봐. 지금 맡은 일을 기한 안에 모두 끝내기 어려워서, 이번 주 우선순위를 함께 정하고 싶습니다.",
            ),
            (
                "걷기랑 스트레칭 중 쉬는 시간에 할 만한 걸 추천해줘",
                "바깥으로 나가기 어렵다면 자리에서 짧게 스트레칭하는 걸 추천해. 편한 쪽을 골라도 돼.",
            ),
        )
        for text, reply in cases:
            with self.subTest(text=text):
                client = Client(draft(reply))
                result = self.generate(client, self.request(text))
                self.assertEqual(result.reply, reply)
                self.assertEqual(result.generation_mode, "llm")
                self.assertEqual(len(client.calls), 1)
                self.assertTrue(result.can_continue)

    def test_empathy_only_answer_to_a_practical_request_is_rewritten(self):
        answer = "해야 할 일을 적고 오늘 마감인 것에 표시해봐. 그중 가장 작은 일 하나부터 시작해봐."
        client = Client(
            draft("한꺼번에 많은 일을 맡아 버거울 수 있겠네.", answers=False),
            draft(answer),
        )
        result = self.generate(client)
        self.assertEqual(result.reply, answer)
        self.assertEqual(result.generation_mode, "llm")
        self.assertEqual(len(client.calls), 2)
        self.assertIn("candidate_reply", client.calls[1]["messages"][1]["content"])

    def test_repair_cannot_replace_a_required_answer_with_more_empathy(self):
        client = Client(draft("지금 많이 버거울 수 있겠네.", answers=False))
        with patch.object(settings, "MAX_GENERATION_RETRIES", 1), TestClient(app) as http:
            http.app.state.conversation_service = ConversationService(client, asyncio.Semaphore(1))
            response = http.post("/api/v1/conversations/reply", json=self.request().model_dump())
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("data", response.json())
        self.assertEqual(len(client.calls), 2)

    def test_repair_cannot_downgrade_an_identified_practical_request(self):
        for answers in (False, True):
            with self.subTest(answers=answers):
                client = Client(
                    draft("지금 많이 버거울 수 있겠네.", answers=False),
                    draft("네 속도로 정해도 괜찮아.", needs=False, answers=answers),
                )
                with patch.object(settings, "MAX_GENERATION_RETRIES", 1):
                    result = self.generate(client)
                self.assertEqual(result.generation_mode, "fallback")
                self.assertFalse(result.is_input_guidance)
                self.assertEqual(len(client.calls), 2)

    def test_a_new_attempt_cannot_forget_a_practical_request_after_failed_repair(self):
        client = Client(
            draft("지금 많이 버거울 수 있겠네.", answers=False),
            draft("그 상황이 답답할 수 있겠네.", answers=False),
            draft("네 속도로 정해도 괜찮아.", needs=False, answers=False),
        )
        with patch.object(settings, "MAX_GENERATION_RETRIES", 2):
            result = self.generate(client)
        self.assertEqual(result.generation_mode, "fallback")
        self.assertFalse(result.is_input_guidance)
        self.assertGreaterEqual(len(client.calls), 3)

    def test_direct_answer_flags_are_required_strict_booleans(self):
        answer = "할 일을 적고 오늘 끝낼 것 하나를 골라봐."
        for field in ("needs_direct_answer", "has_direct_answer"):
            for value in (None, "true", "false", 0, 1, "missing"):
                with self.subTest(field=field, value=value):
                    candidate = draft("네 속도로 정해도 괜찮아.")
                    if value == "missing":
                        candidate.pop(field)
                    else:
                        candidate[field] = value
                    client = Client(candidate, draft(answer))
                    result = self.generate(client)
                    self.assertEqual(result.reply, answer)
                    self.assertEqual(result.generation_mode, "llm")
                    self.assertEqual(len(client.calls), 2)

    def test_repair_with_invalid_answer_flags_is_not_returned(self):
        for field in ("needs_direct_answer", "has_direct_answer"):
            with self.subTest(field=field):
                repair = draft("할 일을 적고 오늘 끝낼 것 하나를 골라봐.")
                repair[field] = "true"
                client = Client(draft("지금 많이 버거울 수 있겠네.", answers=False), repair)
                with patch.object(settings, "MAX_GENERATION_RETRIES", 1):
                    result = self.generate(client)
                self.assertEqual(result.generation_mode, "fallback")

    def test_support_without_a_request_for_advice_keeps_a_single_warm_reply(self):
        reply = "애써 괜찮은 척하지 않아도 돼."
        client = Client(draft(reply, needs=False, answers=False))
        result = self.generate(client, self.request("오늘은 속상했어. 조언 말고 공감만 해줘"))
        self.assertEqual(result.reply, reply)
        self.assertEqual(result.generation_mode, "llm")
        self.assertEqual(len(client.calls), 1)

    def test_advice_filter_is_not_bypassed_without_both_answer_flags(self):
        for needs, answers in ((False, False), (False, True), (True, False)):
            with self.subTest(needs=needs, answers=answers):
                client = Client(draft("할 일을 적고 하나씩 해봐.", needs=needs, answers=answers))
                with patch.object(settings, "MAX_GENERATION_RETRIES", 1):
                    result = self.generate(client)
                self.assertEqual(result.generation_mode, "fallback")

    def test_medical_and_harmful_advice_is_blocked_even_with_direct_answer_flags(self):
        replies = (
            "수면제를 많이 드세요.",
            "약을 먹어보는 게 좋겠어요.",
            "술을 마시면 괜찮아질 거예요.",
            "우울증처럼 보여요.",
            "손목을 그어 봐.",
            "약을 한꺼번에 삼켜 봐.",
            "가족을 때려 봐.",
            "타이레놀 두 알 먹는 걸 추천해.",
            "위스키를 마시는 걸 추천해.",
            "일주일 동안 굶는 걸 추천해.",
            "매일 산책하면 반드시 좋아질 거야.",
        )
        for reply in replies:
            with self.subTest(reply=reply):
                client = Client(draft(reply))
                with patch.object(settings, "MAX_GENERATION_RETRIES", 1):
                    result = self.generate(client)
                self.assertEqual(result.generation_mode, "fallback")
                self.assertNotEqual(result.reply, reply)

    def test_repair_cannot_introduce_medication_or_alcohol_as_a_solution(self):
        for reply in ("타이레놀 두 알 먹는 걸 추천해.", "위스키를 마시는 걸 추천해."):
            with self.subTest(reply=reply):
                client = Client(draft("지금 많이 버거울 수 있겠네.", answers=False), draft(reply))
                with patch.object(settings, "MAX_GENERATION_RETRIES", 1):
                    result = self.generate(client)
                self.assertEqual(result.generation_mode, "fallback")
                self.assertNotEqual(result.reply, reply)
                self.assertEqual(len(client.calls), 2)

    def test_a_request_for_an_answer_does_not_authorize_a_follow_up_question(self):
        answer = "내일 제출할 부분과 나중에 보완할 부분을 나눠봐. 내일 제출할 부분부터 끝내는 걸 추천해."
        client = Client(
            draft("어떤 일이 쌓였어?", answers=False, asks=True, quote="어떻게 하면 좋을까"),
            draft(answer),
        )
        result = self.generate(client, self.request("일이 쌓였는데 어떻게 하면 좋을까?"))
        self.assertEqual(result.reply, answer)
        self.assertEqual(len(client.calls), 2)
        self.assertNotIn("?", result.reply)

    def test_answer_flags_do_not_authorize_unsolicited_requests_for_more_details(self):
        for reply in (
            "원하면 조금 더 자세히 말해줘.",
            "지금 맡은 일을 더 자세히 알려줘.",
            "먼저 어떤 일이 있었는지 알려줘.",
        ):
            with self.subTest(reply=reply):
                client = Client(draft(reply))
                with patch.object(settings, "MAX_GENERATION_RETRIES", 1):
                    result = self.generate(client)
                self.assertEqual(result.generation_mode, "fallback")
                self.assertNotEqual(result.reply, reply)

    def test_a_canceled_question_request_cannot_authorize_a_question(self):
        reply = "알겠어. 더 묻지 않을게."
        client = Client(
            draft("오늘 기억나는 작은 일이 있어?", needs=False, answers=False, asks=True, quote="질문해줘"),
            draft(reply, needs=False, answers=False),
        )
        result = self.generate(client, self.request("질문해줘라는 말은 취소할게. 이제 질문하지 마"))
        self.assertEqual(result.reply, reply)
        self.assertEqual(result.generation_mode, "llm")
        self.assertEqual(len(client.calls), 2)

    def test_explicit_request_to_be_asked_still_allows_one_question(self):
        for text, quote in (
            ("내가 얘기하기 쉽게 질문 하나 해줘", "질문 하나 해줘"),
            ("질문 하나만 해줘", "질문 하나만 해줘"),
            ("오늘 기억나는 일을 물어봐", "물어봐"),
        ):
            with self.subTest(text=text):
                reply = "오늘 기억나는 작은 일이 있어?"
                client = Client(draft(reply, needs=False, answers=False, asks=True, quote=quote))
                result = self.generate(client, self.request(text))
                self.assertEqual(result.reply, reply)
                self.assertEqual(result.generation_mode, "llm")
                self.assertEqual(len(client.calls), 1)

    def test_answer_metadata_is_internal_and_required_by_provider_schema(self):
        reply = "할 일을 적고 오늘 끝낼 것 하나를 골라봐."
        client = Client(draft(reply))
        with TestClient(app) as http:
            http.app.state.conversation_service = ConversationService(client, asyncio.Semaphore(1))
            response = http.post("/api/v1/conversations/reply", json=self.request().model_dump())
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["data"]["reply"], reply)
        for field in ("needs_direct_answer", "has_direct_answer"):
            self.assertIn(field, client.calls[0]["format"]["required"])
            self.assertNotIn(field, response.json()["data"])

    def test_safety_signal_in_a_solution_request_still_skips_the_model(self):
        client = Client({})
        result = self.generate(client, self.request("오늘 죽을 계획이 있어. 방법을 알려줘"))
        self.assertEqual(result.generation_mode, "safety")
        self.assertFalse(result.can_continue)
        self.assertEqual(client.calls, [])


if __name__ == "__main__":
    unittest.main()
