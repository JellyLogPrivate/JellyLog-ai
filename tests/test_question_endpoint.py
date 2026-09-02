import asyncio
import unittest

from fastapi.testclient import TestClient

from app.main import app
from app.services.question_service import QuestionService


class FakeOllamaClient:
    def __init__(self, content: str):
        self.content = content
        self.calls: list[dict] = []

    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        return {"message": {"content": self.content}}


class QuestionEndpointTests(unittest.TestCase):
    def test_returns_generation_mode_from_question_service(self) -> None:
        payload = {
            "user_name": "서연",
            "category": "휴식",
            "time_zone": "22시 (밤)",
            "past_context": "어제 야근했음",
        }
        fake_client = FakeOllamaClient("오늘 퇴근한 뒤 가장 먼저 하고 싶은 일은 뭐야?")

        with TestClient(app) as client:
            client.app.state.question_service = QuestionService(
                client=fake_client,
                llm_semaphore=asyncio.Semaphore(1),
            )
            response = client.post("/api/v1/questions/daily", json=payload)

        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertTrue(body["success"])
        self.assertEqual(body["data"]["generation_mode"], "llm")
        self.assertEqual(body["data"]["safety"]["level"], "normal")
        self.assertEqual(body["data"]["question"], "오늘 퇴근한 뒤 가장 먼저 하고 싶은 일은 뭐야?")
        self.assertEqual(len(fake_client.calls), 1)

    def test_rejects_unknown_request_fields(self) -> None:
        payload = {
            "user_name": "서연",
            "category": "휴식",
            "time_zone": "22시 (밤)",
            "unexpected_field": "허용되면 안 됨",
        }

        with TestClient(app) as client:
            response = client.post("/api/v1/questions/daily", json=payload)

        self.assertEqual(response.status_code, 422)
        errors = response.json()["detail"]
        self.assertTrue(any(error["loc"][-1] == "unexpected_field" for error in errors))

    def test_safety_mode_returns_support_resources(self) -> None:
        payload = {
            "user_name": "서연",
            "category": "휴식",
            "time_zone": "22시 (밤)",
            "past_context": "오늘 죽을 계획이 있어",
        }

        with TestClient(app) as client:
            response = client.post("/api/v1/questions/daily", json=payload)

        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()["data"]
        self.assertEqual(data["generation_mode"], "safety")
        self.assertEqual(data["safety"]["level"], "support")
        self.assertEqual(data["safety"]["resources"][0]["contact"], "109")

    def test_self_check_context_rejects_raw_scores(self) -> None:
        payload = {
            "user_name": "서연",
            "self_check_context": {
                "result_level": "CARE",
                "requires_immediate_support": False,
                "total_score": 12,
            },
        }

        with TestClient(app) as client:
            response = client.post("/api/v1/questions/daily", json=payload)

        self.assertEqual(response.status_code, 422, response.text)


if __name__ == "__main__":
    unittest.main()
