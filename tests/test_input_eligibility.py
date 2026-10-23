from conversation_fixtures import with_agreeing_reviews
import asyncio
import json
import unittest

from pydantic import ValidationError

from app.schemas.report_schema import EmotionAnalysisEntry, EmotionAnalysisRequest, ReportGenerateRequest
from app.schemas.conversation_schema import ConversationReplyRequest
from app.services.report_service import ReportService
from app.services.conversation_service import ConversationService
from app.clients.gemini_client import _simplify_response_schema
from app.services.report_service import _EMOTION_ANALYSIS_OUTPUT_SCHEMA


FIELDS = ("fatigue", "stress", "anxiety", "low_mood", "positive_affect", "self_compassion", "confidence")


def assessment(id, status="insufficient_context"):
    return {"id": id, "analysis_status": status, "keywords": [],
            **{key: None if status == "insufficient_context" else 0.2 for key in FIELDS}}


class Client:
    def __init__(self, *outputs):
        self.outputs = iter(outputs)
        self.calls = []

    @with_agreeing_reviews
    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        return {"message": {"content": json.dumps(next(self.outputs), ensure_ascii=False)}}


class InputEligibilityTests(unittest.TestCase):
    def request(self, entries):
        return ReportGenerateRequest.model_validate({
            "period": {"start_date": "2026-09-01", "end_date": "2026-09-30"},
            "entries": [{"date": "2026-09-01", **entry} for entry in entries],
        })

    def test_nullable_strengths_and_status_enum_reach_provider_schema(self):
        schema = _simplify_response_schema(_EMOTION_ANALYSIS_OUTPUT_SCHEMA)
        props = schema["properties"]["entries"]["items"]["properties"]
        self.assertEqual(props["fatigue"]["type"], ["number", "null"])
        self.assertEqual(props["analysis_status"]["enum"], ["analyzable", "insufficient_context"])

    def test_insufficient_context_is_null_not_neutral_or_negative(self):
        client = Client({"entries": [assessment("1")]})
        service = ReportService(client, asyncio.Semaphore(1))
        result = asyncio.run(service.analyze_emotions(EmotionAnalysisRequest.model_validate({
            "entries": [{"id": "1", "text": "ㅁㄴㅇㄹㅁㄴㅇㄹ"}],
        })))
        self.assertEqual(result.analysis_version, "semantic-v2")
        self.assertEqual(result.entries[0].analysis_status, "insufficient_context")
        self.assertIsNone(result.entries[0].fatigue)
        self.assertIsNone(result.entries[0].confidence)

    def test_rejects_contradictory_or_missing_assessment(self):
        invalid = [
            {**assessment("1"), "fatigue": 0},
            {**assessment("1"), "keywords": ["슬픔"]},
            {**assessment("1", "analyzable"), "stress": None},
            {key: value for key, value in assessment("1").items() if key != "analysis_status"},
        ]
        for payload in invalid:
            with self.subTest(payload=payload), self.assertRaises(ValidationError):
                EmotionAnalysisEntry.model_validate(payload)

    def test_unassessed_records_are_preserved_without_an_eligibility_call(self):
        client = Client({"excerpts": []})
        request = self.request([{"id": "1", "text": "ㅁㄴㅇㄹ"}, {"id": "2", "text": "asdfasdf"}])
        result = asyncio.run(ReportService(client, asyncio.Semaphore(1)).generate(request))
        self.assertEqual(result.status, "complete")
        self.assertEqual(result.coverage.text_entry_count, 2)
        self.assertEqual(len(client.calls), 1)
        self.assertIn("ㅁㄴㅇㄹ", client.calls[0]["messages"][1]["content"])
        self.assertIn("asdfasdf", client.calls[0]["messages"][1]["content"])
        self.assertEqual(len(request.entries), 2)

    def test_single_unassessed_record_produces_a_short_report_without_emotion_calls(self):
        client = Client()
        result = asyncio.run(ReportService(client, asyncio.Semaphore(1)).generate(
            self.request([{"id": "1", "text": "ㅋㅋ"}]),
        ))
        self.assertEqual(result.status, "insufficient_data")
        self.assertEqual(result.coverage.entry_count, 1)
        self.assertEqual(result.coverage.text_entry_count, 1)
        self.assertIn("1개", result.report.opening)
        self.assertEqual(client.calls, [])

    def test_emotion_abstention_does_not_remove_text_from_narrative_or_coverage(self):
        client = Client({"excerpts": []})
        request = self.request([
            {"id": "1", "text": "ㅁㄴㅇㄹ", "analysis_status": "insufficient_context"},
            {"id": "2", "text": "피곤했다.", "analysis_status": "analyzable"},
            {"id": "3", "text": "기분 좋았다.", "analysis_status": "analyzable"},
        ])
        result = asyncio.run(ReportService(client, asyncio.Semaphore(1)).generate(request))
        self.assertEqual(result.coverage.entry_count, 3)
        self.assertIn("ㅁㄴㅇㄹ", client.calls[0]["messages"][1]["content"])
        self.assertEqual(result.coverage.text_entry_count, 3)
        self.assertEqual(result.report.observations[0].evidence_entry_ids, ["1", "2", "3"])

    def test_safety_precedes_even_caller_supplied_exclusion(self):
        client = Client()
        request = self.request([{"id": "1", "text": "자해하고 싶어", "analysis_status": "insufficient_context"}])
        result = asyncio.run(ReportService(client, asyncio.Semaphore(1)).generate(request))
        self.assertEqual(result.status, "safety_support")
        self.assertEqual(client.calls, [])

    def test_unclear_conversation_does_not_publish_invented_emotion_or_repair_it(self):
        client = Client({"input_status": "unclear", "needs_direct_answer": False, "has_direct_answer": False, "reply": "많이 슬프고 지쳤구나."})
        request = ConversationReplyRequest.model_validate({
            "conversation_id": "test", "user_name": "테스트", "daily_question": "오늘은 어땠어?",
            "messages": [], "user_message": "ㅁㄴㅇㄹ",
        })
        result = asyncio.run(ConversationService(client, asyncio.Semaphore(1)).generate_reply(request))
        self.assertIn("이해하지 못했어", result.reply)
        self.assertNotIn("슬프", result.reply)
        self.assertTrue(result.can_continue)
        self.assertEqual(len(client.calls), 1)

    def test_short_messages_are_not_blocked_by_length_or_profanity(self):
        for text in ("몰라", "귀찮아", "ㅋㅋ", "밥 먹었어", "씨발 짜증나"):
            with self.subTest(text=text):
                client = Client({"input_status": "understood", "asks_for_more": False, "is_reflection_only": False, "needs_direct_answer": False, "has_direct_answer": False, "question_request_quote": "", "reply": "여기서 마쳐도 괜찮아."})
                request = ConversationReplyRequest.model_validate({
                    "conversation_id": "test", "user_name": "테스트", "daily_question": "오늘은 어땠어?",
                    "messages": [], "user_message": text,
                })
                result = asyncio.run(ConversationService(client, asyncio.Semaphore(1)).generate_reply(request))
                self.assertEqual(result.generation_mode, "llm")
                self.assertEqual(len(client.calls), 1)
