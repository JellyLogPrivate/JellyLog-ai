import asyncio
import json
import unittest

from fastapi.testclient import TestClient

from app.main import app
from app.services.report_service import ReportService
from emotion_fixtures import agreeing_emotion_review


class FakeOllamaClient:
    async def chat(self, **kwargs):
        return {
            "message": {
                "content": json.dumps(
                    {"excerpts": []},
                    ensure_ascii=False,
                )
            }
        }


class EmotionFakeOllamaClient:
    def __init__(self):
        self.last_format = None

    async def chat(self, **kwargs):
        self.last_format = kwargs["format"]
        review = agreeing_emotion_review(kwargs)
        if review is not None:
            return {"message": {"content": json.dumps(review, ensure_ascii=False)}}
        return {
            "message": {
                "content": json.dumps(
                    {
                        "analysis_version": "semantic-v1",
                        "entries": [
                            {
                                "id": "entry-1",
                                "analysis_status": "analyzable",
                                "fatigue": 0.8,
                                "stress": 0.1,
                                "anxiety": 0.0,
                                "low_mood": 0.0,
                                "positive_affect": 0.1,
                                "self_compassion": 0.7,
                                "confidence": 0.9,
                                "keywords": ["피로", "자기격려"],
                            }
                        ],
                    },
                    ensure_ascii=False,
                )
            }
        }


class ReportEndpointTests(unittest.TestCase):
    def test_generates_a_report_when_all_records_lack_emotion_evidence(self) -> None:
        payload = {
            "period": {"start_date": "2026-08-01", "end_date": "2026-08-31"},
            "entries": [
                {"id": "1", "date": "2026-08-01", "text": "ㅋㅋ", "analysis_status": "insufficient_context"},
                {"id": "2", "date": "2026-08-02", "text": "밥 먹었어", "analysis_status": "insufficient_context"},
            ],
        }
        fake_client = FakeOllamaClient()
        with TestClient(app) as client:
            client.app.state.report_service = ReportService(fake_client, asyncio.Semaphore(1))
            response = client.post("/api/v1/reports/generate", json=payload)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["data"]["coverage"]["entry_count"], 2)
        self.assertEqual(response.json()["data"]["coverage"]["text_entry_count"], 2)

    def test_analyzes_emotion_strengths_from_answer_text(self) -> None:
        payload = {
            "entries": [
                {
                    "id": "entry-1",
                    "text": "오늘 많이 피곤한 날이었다. 최대한 졸지 않으려고 노력한 내 자신에게 칭찬해주고 싶다.",
                }
            ]
        }
        fake_client = EmotionFakeOllamaClient()
        with TestClient(app) as client:
            client.app.state.report_service = ReportService(
                client=fake_client,
                llm_semaphore=asyncio.Semaphore(1),
            )
            response = client.post("/api/v1/reports/emotion-analysis", json=payload)

        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()["data"]
        self.assertEqual(data["analysis_version"], "semantic-v2")
        self.assertEqual(data["entries"][0]["fatigue"], 0.8)
        self.assertEqual(data["entries"][0]["self_compassion"], 0.7)
        self.assertEqual(data["entries"][0]["keywords"], [])
        self.assertEqual(fake_client.last_format["required"], ["entries"])
        self.assertNotIn("$defs", fake_client.last_format)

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
            payload["entries"] = [{"analysis_status": "analyzable", **entry} for entry in payload["entries"]]
            response = client.post("/api/v1/reports/generate", json=payload)

        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertTrue(body["success"])
        self.assertEqual(body["data"]["generation_mode"], "llm")
        self.assertEqual(body["data"]["coverage"]["entry_count"], 3)
        methodology = body["data"]["methodology"]
        self.assertEqual(methodology["version"], "research-informed-reflection-v1")
        self.assertEqual(methodology["clinical_validation"], "not_validated")
        self.assertEqual(methodology["standardized_assessment"], "not_administered")
        self.assertEqual([item["id"] for item in methodology["references"]],
                         ["fisher2018-individual-generalization", "levygigi2022-affect-labeling",
                          "wendsche2017-detachment", "andersson2022-compassion", "watson1988-panas", "dejonckheere2019-dynamics", "who2024-who5"])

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

    def test_rejects_invalid_nested_voice_metric_instead_of_returning_server_error(self) -> None:
        payload = {
            "period": {"type": "monthly", "start_date": "2026-08-01", "end_date": "2026-08-31"},
            "entries": [
                {
                    "id": "entry-1",
                    "date": "2026-08-02",
                    "text": "회의가 길어서 피곤했어요.",
                    "voice_analysis": {
                        "format": "m4a",
                        "sample_rate_hz": 16000,
                        "quality": "good",
                        "quality_notes": [],
                        "transcript_source": "client",
                        "metrics": {
                            "duration_seconds": 15,
                            "speech_duration_seconds": 11,
                            "silence_ratio": 0.25,
                            "long_pause_count": 1,
                            "long_pause_duration_seconds": 0.8,
                            "average_loudness_dbfs": -28,
                            "noise_floor_dbfs": -50,
                            "signal_to_noise_db": 22,
                            "clipping_ratio": 0,
                            "speaking_rate_words_per_second": 2,
                            "pitch_median_hz": 999,
                            "pitch_range_hz": 42
                        }
                    }
                }
            ]
        }

        with TestClient(app) as client:
            response = client.post("/api/v1/reports/generate", json=payload)

        self.assertEqual(response.status_code, 422, response.text)

    def test_accepts_self_check_only_request_without_scores(self) -> None:
        payload = {
            "period": {"type": "monthly", "start_date": "2026-08-01", "end_date": "2026-08-31"},
            "entries": [],
            "self_check_context": {
                "result_level": "CARE",
                "requires_immediate_support": False,
            },
        }
        with TestClient(app) as client:
            response = client.post("/api/v1/reports/generate", json=payload)

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["data"]["generation_mode"], "fallback")
        self.assertEqual(response.json()["data"]["methodology"]["clinical_validation"], "not_validated")

    def test_rejects_self_check_context_raw_scores(self) -> None:
        payload = {
            "period": {"type": "monthly", "start_date": "2026-08-01", "end_date": "2026-08-31"},
            "entries": [],
            "self_check_context": {
                "result_level": "CARE",
                "requires_immediate_support": False,
                "total_score": 12,
            },
        }
        with TestClient(app) as client:
            response = client.post("/api/v1/reports/generate", json=payload)

        self.assertEqual(response.status_code, 422, response.text)


if __name__ == "__main__":
    unittest.main()
