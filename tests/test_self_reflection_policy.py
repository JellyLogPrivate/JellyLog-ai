import asyncio
import json
import unittest

from app.core.prompts import SYSTEM_CONVERSATION_PROMPT, SYSTEM_CONVERSATION_REPAIR_PROMPT, SYSTEM_QUESTION_PROMPT
from app.schemas.report_schema import ReportGenerateRequest, EmotionAnalysisRequest
from app.services.report_service import ReportService
from emotion_fixtures import agreeing_emotion_review


class Client:
    def __init__(self, payload):
        self.payload = payload

    async def chat(self, **kwargs):
        review = agreeing_emotion_review(kwargs)
        if review is not None:
            return {"message": {"content": json.dumps(review, ensure_ascii=False)}}
        return {"message": {"content": json.dumps(self.payload, ensure_ascii=False)}}


class SelfReflectionPolicyTests(unittest.TestCase):
    def generate(self, excerpts, texts):
        request = ReportGenerateRequest.model_validate({
            "period": {"start_date": "2026-08-01", "end_date": "2026-08-31"},
            "entries": [{"id": str(i), "date": "2026-08-01", "text": text, "analysis_status": "analyzable"}
                        for i, text in enumerate(texts)],
        })
        service = ReportService(Client({"excerpts": excerpts}), asyncio.Semaphore(1))
        return asyncio.run(service.generate(request))

    def test_counts_distinct_records_not_repetitions_or_model_counts(self):
        result = self.generate(
            [{"text": "피곤하지 않았다.", "evidence_entry_ids": ["0"]}],
            ["피곤하지 않았다. 피곤하지 않았다.", "피곤하지 않았다.", "피곤했다."],
        )
        self.assertEqual(result.generation_mode, "llm")
        self.assertEqual(result.content_policy, "source-excerpts-v1")
        self.assertIn("2개의 기록", result.report.observations[-1].text)
        self.assertEqual(result.report.observations[-1].evidence_entry_ids, ["0", "1"])
        self.assertEqual(result.report.restorative_moments, [])

    def test_rejects_inferred_emotion_wrong_evidence_and_negation_clipping(self):
        for text, ids in [("긴장이 오래 이어졌어요.", ["0"]),
                          ("피곤", ["0"]), ("피곤하지 않았다.", ["1"]),
                          ("피곤하지 않았다.", ["0", "0"]),
                          ("피곤하지 않았다.", ["missing"])]:
            with self.subTest(text=text, ids=ids):
                result = self.generate([{"text": text, "evidence_entry_ids": ids}],
                                       ["피곤하지 않았다.", "밥 먹었다."])
                self.assertEqual(result.generation_mode, "fallback")
                self.assertEqual(result.report.recurring_themes, [])
                self.assertNotIn("긴장", result.report.model_dump_json())

    def test_emotion_keywords_are_complete_source_sentences_only(self):
        service = ReportService(Client({"entries": [{
            "analysis_status": "analyzable",
            "id": "1", "fatigue": 0, "stress": 0, "anxiety": 0, "low_mood": 0,
            "positive_affect": 0, "self_compassion": 0, "confidence": 0,
            "keywords": ["피곤", "안정", "피곤하지 않았다."],
        }]}), asyncio.Semaphore(1))
        request = EmotionAnalysisRequest.model_validate({"entries": [
            {"id": "1", "text": "피곤하지 않았다."},
        ]})
        result = asyncio.run(service.analyze_emotions(request))
        self.assertEqual(result.entries[0].keywords, ["피곤하지 않았다."])

    def test_autonomy_rules_apply_to_generation_and_repair(self):
        for prompt in [SYSTEM_CONVERSATION_PROMPT, SYSTEM_CONVERSATION_REPAIR_PROMPT, SYSTEM_QUESTION_PROMPT]:
            self.assertIn("감정의 이름과 의미를 정하는 주체는 사용자", prompt)
            self.assertIn("답하지 않고 멈춰도", prompt)
            self.assertIn("독점적 관계", prompt)
