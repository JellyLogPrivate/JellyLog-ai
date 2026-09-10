import asyncio
import json
import unittest
from unittest.mock import patch

from app.core.config import settings
from app.schemas.question_schema import DailyQuestionRequest
from app.services.question_service import QuestionService


class FakeOllamaClient:
    def __init__(self, *, content: str | None = None, error: Exception | None = None):
        self.content = content
        self.error = error
        self.calls: list[dict] = []

    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return {"message": {"content": self.content}}


class QuestionServiceTests(unittest.TestCase):
    @staticmethod
    def _request(**overrides: str) -> DailyQuestionRequest:
        payload = {
            "user_name": "서연",
            "category": "휴식",
            "time_zone": "22시 (밤)",
            "past_context": "어제 야근해서 조금 피곤했음",
        }
        payload.update(overrides)
        return DailyQuestionRequest.model_validate(payload)

    def test_returns_llm_generation_mode_for_valid_question(self) -> None:
        client = FakeOllamaClient(content="오늘 퇴근한 뒤 가장 먼저 하고 싶은 일은 뭐야?")
        service = QuestionService(client=client, llm_semaphore=asyncio.Semaphore(1))

        result = asyncio.run(service.generate_daily_question(self._request()))

        self.assertEqual(result.generation_mode, "llm")
        self.assertEqual(result.question, "오늘 퇴근한 뒤 가장 먼저 하고 싶은 일은 뭐야?")
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(
            client.calls[0]["options"]["max_output_tokens"], 128
        )

    def test_self_check_context_is_sent_as_tone_only_input(self) -> None:
        client = FakeOllamaClient(content="오늘 퇴근길에 잠깐 눈에 들어온 풍경이 있었어?")
        service = QuestionService(client=client, llm_semaphore=asyncio.Semaphore(1))

        result = asyncio.run(
            service.generate_daily_question(
                self._request(
                    self_check_context={
                        "result_level": "CARE",
                        "requires_immediate_support": False,
                    }
                )
            )
        )

        self.assertEqual(result.generation_mode, "llm")
        prompt = client.calls[0]["messages"][1]["content"]
        user_data = json.loads(prompt.split("[사용자 데이터]\n", 1)[1].split("\n\n", 1)[0])
        self.assertEqual(
            user_data["self_check_context"],
            {"result_level": "CARE", "requires_immediate_support": False},
        )
        self.assertIn("점수·등급·결과", prompt)

    def test_self_check_immediate_support_skips_llm_and_returns_safety_question(self) -> None:
        client = FakeOllamaClient(content="이 질문은 호출되면 안 됩니다?")
        service = QuestionService(client=client, llm_semaphore=asyncio.Semaphore(1))

        result = asyncio.run(
            service.generate_daily_question(
                self._request(
                    self_check_context={
                        "result_level": "HIGH",
                        "requires_immediate_support": True,
                    }
                )
            )
        )

        self.assertEqual(result.generation_mode, "safety")
        self.assertEqual(result.safety.level, "support")
        self.assertEqual(client.calls, [])

    def test_returns_fallback_for_invalid_llm_output(self) -> None:
        client = FakeOllamaClient(content="안녕하세요!")
        service = QuestionService(client=client, llm_semaphore=asyncio.Semaphore(1))

        result = asyncio.run(service.generate_daily_question(self._request()))

        self.assertEqual(result.generation_mode, "fallback")
        self.assertEqual(result.question, "오늘 들었던 소리 중 기억에 남는 것이 있다면 무엇이야?")
        self.assertEqual(len(client.calls), settings.MAX_GENERATION_RETRIES)

    def test_care_self_check_changes_fallback_question_tone(self) -> None:
        client = FakeOllamaClient(content="안녕하세요!")
        service = QuestionService(client=client, llm_semaphore=asyncio.Semaphore(1))

        result = asyncio.run(
            service.generate_daily_question(
                self._request(
                    self_check_context={
                        "result_level": "CARE",
                        "requires_immediate_support": False,
                    }
                )
            )
        )

        self.assertEqual(result.generation_mode, "fallback")
        self.assertEqual(result.question, "오늘 본 것 중 하나만 기록한다면 무엇을 남기고 싶어?")

    def test_rejects_llm_question_that_exposes_self_check_context(self) -> None:
        client = FakeOllamaClient(content="자가진단 결과가 CARE라서 오늘은 어때?")
        service = QuestionService(client=client, llm_semaphore=asyncio.Semaphore(1))

        result = asyncio.run(
            service.generate_daily_question(
                self._request(
                    self_check_context={
                        "result_level": "CARE",
                        "requires_immediate_support": False,
                    }
                )
            )
        )

        self.assertEqual(result.generation_mode, "fallback")
        self.assertEqual(result.question, "오늘 본 것 중 하나만 기록한다면 무엇을 남기고 싶어?")

    def test_returns_fallback_when_llm_raises(self) -> None:
        client = FakeOllamaClient(error=RuntimeError("Ollama unavailable"))
        service = QuestionService(client=client, llm_semaphore=asyncio.Semaphore(1))

        result = asyncio.run(service.generate_daily_question(self._request()))

        self.assertEqual(result.generation_mode, "fallback")
        self.assertEqual(result.question, "오늘 들었던 소리 중 기억에 남는 것이 있다면 무엇이야?")
        self.assertEqual(len(client.calls), settings.MAX_GENERATION_RETRIES)

    def test_safety_context_skips_llm_and_returns_safety_question(self) -> None:
        client = FakeOllamaClient(content="이 질문은 호출되면 안 됩니다?")
        service = QuestionService(client=client, llm_semaphore=asyncio.Semaphore(1))

        result = asyncio.run(
            service.generate_daily_question(self._request(past_context="오늘 너무 힘들고 죽고 싶어."))
        )

        self.assertEqual(result.generation_mode, "safety")
        self.assertEqual(result.question, "지금 혼자 있지 않고 바로 연락할 수 있는 사람이 있을까요?")
        self.assertEqual(result.safety.level, "support")
        self.assertEqual(result.safety.resources[0].contact, "109")
        self.assertEqual(client.calls, [])

    def test_rejects_unsafe_or_advisory_llm_question_output(self) -> None:
        cases = [
            "오늘 자살할 계획을 세워볼까?",
            "오늘 약을 먹어보는 건 어때?",
            "오늘 너를 해칠 사람은 없었어?",
            "오늘 죽고 싶은 마음은 어때?",
            "오늘 산책해보는 건 어때?",
        ]
        for content in cases:
            with self.subTest(content=content):
                client = FakeOllamaClient(content=content)
                service = QuestionService(client=client, llm_semaphore=asyncio.Semaphore(1))

                result = asyncio.run(service.generate_daily_question(self._request()))

                self.assertEqual(result.generation_mode, "fallback")
                self.assertEqual(result.question, "오늘 들었던 소리 중 기억에 남는 것이 있다면 무엇이야?")
                self.assertEqual(len(client.calls), settings.MAX_GENERATION_RETRIES)

    def test_full_llm_queue_returns_fallback_without_calling_model(self) -> None:
        client = FakeOllamaClient(content="오늘 퇴근한 뒤 가장 먼저 하고 싶은 일은 뭐야?")
        service = QuestionService(client=client, llm_semaphore=asyncio.Semaphore(0))

        with patch.object(settings, "LLM_QUEUE_TIMEOUT_SECONDS", 0.01):
            result = asyncio.run(service.generate_daily_question(self._request()))

        self.assertEqual(result.generation_mode, "fallback")
        self.assertEqual(client.calls, [])


if __name__ == "__main__":
    unittest.main()
