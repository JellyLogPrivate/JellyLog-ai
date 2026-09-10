import asyncio
import json
import unittest
from unittest.mock import patch

from pydantic import ValidationError
from fastapi.testclient import TestClient

from app.main import app
from app.core.config import settings
from app.schemas.question_schema import DailyQuestionRequest
from app.services.question_service import QuestionGenerationUnavailable, QuestionService


class SequenceClient:
    def __init__(self, outputs):
        self.outputs = iter(outputs)
        self.calls = []

    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        return {"message": {"content": next(self.outputs)}}


class QuestionDiversityTests(unittest.TestCase):
    previous = "오늘 가장 편안했던 순간은 언제야?"

    def request(self, **overrides):
        return DailyQuestionRequest.model_validate({
            "user_name": "테스트", "previous_questions": [self.previous], **overrides,
        })

    def verdict(self, same, score, *, same_topic=False):
        return json.dumps({"same_intent": same, "same_topic": same_topic, "max_similarity": score, "closest_index": 0})

    def plan(self, history_count=1, attempts=3):
        return json.dumps({
            "analyses": [{"index": i, "topic": "휴식", "intent": "편안한 순간 회상"} for i in range(history_count)],
            "alternatives": [{"topic": topic, "focus": focus} for topic, focus in [
                ("주변 소리", "일상에서 들린 소리"),
                ("거리의 물건", "눈길이 간 물건"),
                ("음식", "기억나는 맛"),
            ][:attempts]],
        }, ensure_ascii=False)

    def test_semantic_paraphrase_is_replaced_by_a_different_question(self):
        paraphrase = "하루 중 마음이 놓였던 때가 있었어?"
        different = "오늘 기억에 남는 소리가 있었어?"
        client = SequenceClient([self.plan(), paraphrase, self.verdict(True, 0.94), different, self.verdict(False, 0.2)])
        service = QuestionService(client, asyncio.Semaphore(1))
        with patch.object(settings, "MAX_GENERATION_RETRIES", 3):
            result = asyncio.run(service.generate_daily_question(self.request()))
        self.assertEqual(result.question, different)
        self.assertTrue(result.diversity_checked)
        self.assertEqual(len(client.calls), 5)
        self.assertIn(self.previous, client.calls[0]["messages"][1]["content"])
        self.assertIn("analyses", client.calls[0]["format"]["properties"])
        self.assertIn("편안한 순간 회상", client.calls[1]["messages"][1]["content"])
        self.assertIn("일상에서 들린 소리", client.calls[1]["messages"][1]["content"])
        self.assertIn("눈길이 간 물건", client.calls[3]["messages"][1]["content"])
        self.assertIn(paraphrase, client.calls[3]["messages"][1]["content"])

    def test_exact_duplicate_skips_model_review(self):
        different = "오늘 기억에 남는 소리가 있었어?"
        client = SequenceClient([self.plan(), self.previous, different, self.verdict(False, 0.1)])
        with patch.object(settings, "MAX_GENERATION_RETRIES", 3):
            result = asyncio.run(QuestionService(client, asyncio.Semaphore(1)).generate_daily_question(self.request()))
        self.assertEqual(result.question, different)
        self.assertEqual(len(client.calls), 4)

    def test_invalid_review_is_never_accepted(self):
        for verdict in ["invalid", '[]', self.verdict(False, 0.9),
                        '{"same_intent":false,"same_topic":false,"max_similarity":0.1,"closest_index":99}',
                        '{"same_intent":"false","same_topic":false,"max_similarity":0.1,"closest_index":0}',
                        '{"same_intent":false,"max_similarity":0.1,"closest_index":0}',
                        '{"same_intent":false,"same_topic":"false","max_similarity":0.1,"closest_index":0}']:
            with self.subTest(verdict=verdict), patch.object(settings, "MAX_GENERATION_RETRIES", 1):
                client = SequenceClient([self.plan(attempts=1), "오늘 기억에 남는 소리가 있었어?", verdict])
                with self.assertRaises(QuestionGenerationUnavailable):
                    asyncio.run(QuestionService(client, asyncio.Semaphore(1)).generate_daily_question(self.request()))

    def test_different_intent_with_shared_subject_is_replaced(self):
        candidate = "오늘 함께 식사한 사람과 나눈 말 중 기억나는 말이 있어?"
        different = "오늘 길에서 본 물건 중 눈길이 간 게 있어?"
        client = SequenceClient([self.plan(), candidate, self.verdict(False, 0.5, same_topic=True),
                                 different, self.verdict(False, 0.1)])
        with patch.object(settings, "MAX_GENERATION_RETRIES", 3):
            result = asyncio.run(QuestionService(client, asyncio.Semaphore(1)).generate_daily_question(
                self.request(previous_questions=["오늘 식사에서 기억에 남는 맛이 있었어?"]),
            ))
        self.assertEqual(result.question, different)
        self.assertTrue(result.diversity_checked)
        self.assertIn(candidate, client.calls[3]["messages"][1]["content"])

    def test_topic_overlap_fails_even_with_low_numeric_similarity(self):
        candidate = "오늘 들었던 노래에서 기억나는 가사가 있어?"
        client = SequenceClient([self.plan(history_count=2, attempts=1), candidate, self.verdict(False, 0.2, same_topic=True)])
        with patch.object(settings, "MAX_GENERATION_RETRIES", 1):
            with self.assertRaises(QuestionGenerationUnavailable):
                asyncio.run(QuestionService(client, asyncio.Semaphore(1)).generate_daily_question(
                    self.request(previous_questions=["오늘 마음에 남는 소리가 있었어?", "오늘 식사한 맛은 기억나?"]),
                ))

    def test_review_and_regeneration_share_the_request_deadline(self):
        plan = self.plan()

        class SlowReviewClient:
            calls = 0

            async def chat(self, **kwargs):
                self.calls += 1
                if "analyses" in (kwargs.get("format") or {}).get("properties", {}):
                    return {"message": {"content": plan}}
                if kwargs.get("format") is not None:
                    await asyncio.sleep(1)
                return {"message": {"content": "오늘 기억에 남는 소리가 있었어?"}}

        client = SlowReviewClient()
        with patch.object(settings, "LLM_REQUEST_TIMEOUT_SECONDS", 0.02), patch.object(settings, "GEMINI_TIMEOUT_SECONDS", 1):
            with self.assertRaises(QuestionGenerationUnavailable):
                asyncio.run(QuestionService(client, asyncio.Semaphore(1)).generate_daily_question(self.request()))
        self.assertEqual(client.calls, 3)

    def test_failed_diversity_returns_503_without_a_fallback_question(self):
        client = SequenceClient([self.plan()] + [self.previous] * settings.MAX_GENERATION_RETRIES)
        with TestClient(app) as http:
            http.app.state.question_service = QuestionService(client, asyncio.Semaphore(1))
            response = http.post('/api/v1/questions/daily', json=self.request().model_dump())
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('data', response.json())

    def test_history_limits_and_legacy_requests(self):
        for questions in [["질문"] * 15, ["가" * 301], [""]]:
            with self.assertRaises(ValidationError):
                self.request(previous_questions=questions)
        self.assertEqual(DailyQuestionRequest(user_name="테스트").previous_questions, [])

    def test_invalid_or_incomplete_plan_stops_before_generation(self):
        valid = json.loads(self.plan())
        for raw in ["invalid", "[]", "{}",
                    json.dumps({**valid, "analyses": []}),
                    json.dumps({**valid, "analyses": valid["analyses"] * 2}),
                    json.dumps({**valid, "alternatives": valid["alternatives"][:1]}),
                    json.dumps({**valid, "alternatives": [valid["alternatives"][0]] * 3}),
                    json.dumps({**valid, "alternatives": [{"topic": "휴식", "focus": "순간"}] * 3})]:
            with self.subTest(raw=raw):
                client = SequenceClient([raw])
                with self.assertRaises(QuestionGenerationUnavailable):
                    asyncio.run(QuestionService(client, asyncio.Semaphore(1)).generate_daily_question(self.request()))
                self.assertEqual(len(client.calls), 1)

    def test_plan_must_cover_all_history_indexes(self):
        client = SequenceClient([self.plan()])
        with self.assertRaises(QuestionGenerationUnavailable):
            asyncio.run(QuestionService(client, asyncio.Semaphore(1)).generate_daily_question(
                self.request(previous_questions=[self.previous, "오늘 기억에 남는 맛이 있었어?"]),
            ))
        self.assertEqual(len(client.calls), 1)

    def test_planning_timeout_does_not_generate_an_unchecked_question(self):
        class SlowPlanningClient:
            calls = 0

            async def chat(self, **kwargs):
                self.calls += 1
                await asyncio.sleep(1)

        client = SlowPlanningClient()
        with patch.object(settings, "LLM_REQUEST_TIMEOUT_SECONDS", 0.02):
            with self.assertRaises(QuestionGenerationUnavailable):
                asyncio.run(QuestionService(client, asyncio.Semaphore(1)).generate_daily_question(self.request()))
        self.assertEqual(client.calls, 1)

    def test_first_question_does_not_need_history_analysis(self):
        client = SequenceClient(["오늘 기억에 남는 소리가 있었어?"])
        result = asyncio.run(QuestionService(client, asyncio.Semaphore(1)).generate_daily_question(
            self.request(previous_questions=[]),
        ))
        self.assertEqual(result.generation_mode, "llm")
        self.assertFalse(result.diversity_checked)
        self.assertEqual(len(client.calls), 1)
        self.assertIsNone(client.calls[0]["format"])

    def test_safety_bypasses_diversity_review(self):
        client = SequenceClient([])
        request = self.request(self_check_context={"result_level": "HIGH", "requires_immediate_support": True})
        result = asyncio.run(QuestionService(client, asyncio.Semaphore(1)).generate_daily_question(request))
        self.assertEqual(result.generation_mode, "safety")
        self.assertEqual(client.calls, [])
