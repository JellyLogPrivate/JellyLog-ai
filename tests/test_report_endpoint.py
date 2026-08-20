import asyncio
import json
import unittest

from fastapi.testclient import TestClient

from app.main import app
from app.services.report_service import ReportService


class FakeOllamaClient:
    async def chat(self, **kwargs):
        return {
            "message": {
                "content": json.dumps(
                    {
                        "title": "기록을 돌아본 8월",
                        "opening": "이번 기간에는 업무와 휴식에 관한 기록이 남아 있었어요.",
                        "observations": [
                            {
                                "category": "기록 흐름",
                                "text": "업무와 휴식에 관한 표현이 기록에 함께 있었어요.",
                                "evidence_entry_ids": ["entry-1", "entry-2"],
                                "confidence": "supported",
                            }
                        ],
                        "recurring_themes": ["업무", "휴식"],
                        "restorative_moments": [],
                        "reflection_question": "이번 기간에 기억하고 싶은 순간은 무엇이야?",
                    },
                    ensure_ascii=False,
                )
            }
        }


class ReportEndpointTests(unittest.TestCase):
    def test_generates_report_without_database_access(self) -> None:
        payload = {
            "period": {"type": "monthly", "start_date": "2026-08-01", "end_date": "2026-08-31"},
            "entries": [
                {"id": "entry-1", "date": "2026-08-02", "text": "회의가 길어서 피곤했어요."},
                {"id": "entry-2", "date": "2026-08-10", "text": "점심을 먹으며 잠깐 쉬었어요."},
                {"id": "entry-3", "date": "2026-08-20", "text": "집에서 조용히 쉬었어요."},
            ],
        }
        with TestClient(app) as client:
            client.app.state.report_service = ReportService(
                client=FakeOllamaClient(),
                llm_semaphore=asyncio.Semaphore(1),
            )
            response = client.post("/api/v1/reports/generate", json=payload)

        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertTrue(body["success"])
        self.assertEqual(body["data"]["generation_mode"], "llm")
        self.assertEqual(body["data"]["coverage"]["entry_count"], 3)

    def test_rejects_entries_outside_requested_period(self) -> None:
        payload = {
            "period": {"type": "monthly", "start_date": "2026-08-01", "end_date": "2026-08-31"},
            "entries": [
                {"id": "entry-1", "date": "2026-09-01", "text": "기간 밖 기록이에요."},
            ],
        }
        with TestClient(app) as client:
            response = client.post("/api/v1/reports/generate", json=payload)

        self.assertEqual(response.status_code, 422)


if __name__ == "__main__":
    unittest.main()
