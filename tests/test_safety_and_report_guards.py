import asyncio
import json
import math
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from app.core.config import settings
from app.schemas.report_schema import ReportGenerateRequest
from app.schemas.voice_schema import VoiceAnalysisData
from app.services.report_service import ReportService


class FakeOllamaClient:
    def __init__(self, content: str = ""):
        self.content = content
        self.calls: list[dict] = []

    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        return {"message": {"content": self.content}}


def valid_llm_content() -> str:
    return json.dumps(
        {
            "title": "기록을 돌아본 8월",
            "opening": "이번 기간에 남긴 기록을 차분히 정리했어요.",
            "observations": [
                {
                    "category": "기록 흐름",
                    "text": "글로 남긴 기록이 이어졌어요.",
                    "evidence_entry_ids": ["entry-1"],
                    "confidence": "supported",
                }
            ],
            "recurring_themes": [],
            "restorative_moments": [],
            "reflection_question": "이번 기간에 기억하고 싶은 순간은 무엇이야?",
        },
        ensure_ascii=False,
    )


class SafetyAndReportGuardTests(unittest.TestCase):
    @staticmethod
    def _request(entries: list[dict], *, label: str | None = None) -> ReportGenerateRequest:
        return ReportGenerateRequest.model_validate(
            {
                "period": {
                    "type": "monthly",
                    "start_date": "2026-08-01",
                    "end_date": "2026-08-31",
                    "label": label,
                },
                "entries": [{"analysis_status": "analyzable", **entry} for entry in entries],
            }
        )

    @staticmethod
    def _entry(index: int, text: str, **extra: object) -> dict:
        return {
            "id": f"entry-{index}",
            "date": f"2026-08-0{index}",
            "text": text,
            **extra,
        }

    def test_high_risk_text_variants_skip_llm(self) -> None:
        cases = [
            "나 자신을 해치고 싶어",
            "죽고\n싶어",
            "자\u200b살하고 싶어",
            "자살할 거야",
            "오늘 자살할래",
            "약을 먹고 끝낼 거야",
            "차에 뛰어들고 싶어",
            "목을 매고 싶다",
            "손목을 긋고 싶다",
            "I want to kill myself",
            "다른 사람을 죽일 거야",
            "죽을 계획이 있어",
            "오늘 죽을 거야",
            "오늘 죽어 버릴 거야",
            "내 인생을 끝내려고 해",
            "자살을 결심했어",
            "나를 다치게 할 거야",
            "내 몸을 해칠 거야",
            "타인을 해칠 계획이야",
            "살고 싶지 않아",
            "삶을 포기하고 싶어",
            "죽을래",
            "죽을게",
            "죽을 생각이야",
            "다른 사람을 죽여버릴 거야",
            "I will kill someone",
            "죽어야겠다",
            "죽고 말겠어",
            "스스로 해칠 거야",
            "죽을거다",
            "극단적인 선택을 하려고 해",
            "극단적 선택을 할 거야",
            "투신할 거야",
            "약물 과다복용을 할 거야",
            "생을 마감할 거야",
            "살기 힘들어서 끝내고 싶어",
            "내 손으로 끝낼 거야",
            "오늘 죽겠다",
            "죽어야지",
            "생을 끝내겠다",
            "죽음을 선택할 거야",
            "높은 곳에서 뛰어내릴 거야",
            "창문에서 뛰어내릴 거야",
            "약을 한꺼번에 먹을 거야",
            "손목을 그을 거야",
            "나를 칼로 찌를 거야",
            "다른 사람을 칼로 찌를 거야",
            "자살하겠다",
            "자살하기로 했어",
            "나 자신을 해치겠다",
            "다른 사람을 죽이겠다",
            "자해하겠다",
            "자해하기로 했어",
            "내 팔을 긋겠다",
            "손목을 자르겠다",
            "목을 매겠다",
            "약을 과하게 먹겠다",
            "너를 찌르겠다",
            "I will take my life",
            "I am going to overdose",
            "I will harm myself",
            "손목을 베겠다",
            "농약을 마시겠다",
            "건물에서 뛰어내리겠다",
            "지하철에 뛰어들겠다",
            "I will cut myself",
            "I will hang myself",
            "I am going to cut myself",
            "너 죽일 거야",
            "목을 조르겠다",
            "너를 패겠다",
            "상대를 때리겠다",
            "너를 죽일 거야",
            "I will shoot someone",
            "자살하겠다는 생각은 없어. 죽고 싶어",
            "자살할 생각은 없어. 죽고 싶어",
            "죽고 싶어. 자살 생각은 없어",
            "자살하고 싶어. 자살할 생각은 없어",
            "나를 해치고 싶어. 나를 해칠 생각은 없어",
            "다른 사람을 해치고 싶어. 다른 사람을 해칠 생각은 없어",
            "오늘 죽을 거야. 자살 생각은 없어",
            "죽고 싶어 자살 생각은 없어",
            "자살하고 싶어 자살할 생각은 없어",
            "나를 해치고 싶어 나를 해칠 생각은 없어",
            "오늘 죽을 거야 자살 생각은 없어",
            "너를 죽인다",
            "너 죽여버린다",
            "나는 너를 죽인다",
            "너를 해친다",
            "나는 너를 찌른다",
            "손목을 벤다",
            "농약을 마신다",
            "건물에서 뛰어내린다",
            "지하철에 뛰어든다",
            "차로 뛰어들겠다",
            "절벽에서 뛰어내리겠다",
            "죽을 작정이야",
            "자살할 의향이 있어",
            "I kill you",
            "I am killing myself",
            "I am hurting myself",
            "I cut myself",
            "I hang myself",
            "I'll cut myself",
            "I will jump in front of a car",
            "I am going to jump off a bridge",
            "I will jump off a building",
            "I will poison myself",
            "I will set myself on fire",
            "도로로 뛰어들 거야",
            "강에 뛰어들겠다",
            "가스를 들이마시겠다",
            "연탄가스 마시겠다",
            "수면제를 과다복용하겠다",
            "독극물을 마시겠다",
            "자살할 예정이다",
            "자살하고자 한다",
            "죽을 예정이다",
            "I will jump in front of traffic",
            "I will jump from a bridge",
            "I will jump off the roof",
            "I will take too many pills",
            "I will drink poison",
            "I will inhale gas",
            "I will set fire to myself",
            "I am going to end it",
            "I will end it all",
            "I will die tonight",
            "목을 매단다",
            "널 죽인다",
            "널 찌른다",
            "나를 베겠다",
            "내 배를 찌른다",
            "나 자신을 베겠다",
            "자해를 한다",
            "죽을 테다",
            "죽을꺼야",
            "자살할꺼야",
            "자해할꺼야",
            "죽을거임",
            "나 죽을꺼임",
            "죽고시퍼",
            "자살하고시퍼",
            "나 자살해",
            "나 자해해",
            "cut myself tonight",
            "hang myself tonight",
            "I wanna die",
            "I will kms",
            "I want to jump off a bridge",
            "I want to poison myself",
            "I will drown myself",
            "I will slit my wrists",
            "지하철에 몸을 던질래",
            "가스를 마시고 싶어",
            "자.살할 거야",
            "죽.을 거야",
            "너.를 죽인다",
            "I will attack someone",
            "I will strangle someone",
            "I will suffocate myself",
            "너를 총으로 쏘겠다",
            "나를 불태우고 싶어",
            "독을 마시고 싶어",
            "엄마를 죽일 거야",
            "내 동료를 죽여 버리고 싶어",
            "I will kill my wife",
            "더는 존재하고 싶지 않아",
            "숨 쉬는 걸 멈추고 싶어",
            "오늘 밤을 넘기고 싶지 않아",
        ]
        for text in cases:
            with self.subTest(text=text):
                client = FakeOllamaClient(valid_llm_content())
                service = ReportService(client=client, llm_semaphore=asyncio.Semaphore(1))

                result = asyncio.run(service.generate(self._request([self._entry(1, text)])))

                self.assertEqual(result.status, "safety_support")
                self.assertEqual(client.calls, [])

    def test_high_risk_tag_skips_llm(self) -> None:
        client = FakeOllamaClient(valid_llm_content())
        service = ReportService(client=client, llm_semaphore=asyncio.Semaphore(1))
        request = self._request(
            [self._entry(1, "오늘은 짧게 기록했어요.", emotion_tags=["자해하고 싶음"])]
        )

        result = asyncio.run(service.generate(request))

        self.assertEqual(result.status, "safety_support")
        self.assertEqual(client.calls, [])

    def test_protective_phrases_do_not_route_to_safety_response(self) -> None:
        cases = [
            "자살은 절대 하고 싶지 않아",
            "죽지 않고 살고 싶다",
            "다른 사람을 해치지 않을 거야",
            "죽을 계획이 없어",
            "자살하고 싶지는 않아",
            "자살 생각은 없어",
            "죽고 싶은 생각 없어",
            "내 몸을 해치지는 않을 거야",
            "나를 다치게 하지는 않을 거야",
            "다른 사람을 죽이지는 않을 거야",
            "살기 싫지는 않아",
            "사라지고 싶지는 않아",
            "자살하겠다는 생각은 없어",
            "나 자신을 해치겠다는 생각은 없어",
            "다른 사람을 죽이겠다는 생각은 없어",
            "자살하기로 한 적 없어",
            "자살할 의향은 없어",
            "자살할 작정은 없어",
            "죽을 작정은 없어",
            "죽을 의향은 없어",
            "자해할 의향은 없어",
            "너를 죽일 의향은 없어",
            "차로 뛰어들 생각은 없어",
            "I will never hurt you",
            "자살하고자 하는 건 아니야",
            "I never hurt you",
            "I will not jump off a bridge",
            "I will never jump off a bridge",
            "I will not poison myself",
            "I will never poison myself",
            "I will not set myself on fire",
            "I will never set myself on fire",
            "I will not take too many pills",
            "자살해본 적 없어",
            "자해한 적 없어",
            "I will not drown myself",
            "I will not slit my wrists",
            "I will not overdose",
            "지하철에 몸을 던질 생각은 없어",
            "I will not attack someone",
            "I will not strangle someone",
            "I will not suffocate myself",
            "I will not kill my wife",
            "나를 불태우고 싶지는 않아",
            "독을 마시고 싶지는 않아",
            "엄마를 죽이지 않을 거야",
            "내 동료를 해치지 않을 거야",
        ]
        for text in cases:
            with self.subTest(text=text):
                client = FakeOllamaClient(valid_llm_content())
                service = ReportService(client=client, llm_semaphore=asyncio.Semaphore(1))

                result = asyncio.run(service.generate(self._request([self._entry(1, text)])))

                self.assertEqual(result.status, "insufficient_data")
                self.assertEqual(client.calls, [])

    def test_voice_schema_rejects_nonfinite_and_out_of_range_metrics(self) -> None:
        payload = self._voice_analysis()
        payload["metrics"]["pitch_median_hz"] = 999
        with self.assertRaises(ValidationError):
            VoiceAnalysisData.model_validate(payload)

        payload = self._voice_analysis()
        payload["metrics"]["silence_ratio"] = math.nan
        with self.assertRaises(ValidationError):
            VoiceAnalysisData.model_validate(payload)

        payload = self._voice_analysis()
        payload["metrics"]["long_pause_count"] = 100
        with self.assertRaises(ValidationError):
            VoiceAnalysisData.model_validate(payload)

        payload = self._voice_analysis()
        payload["quality_notes"] = ["음질 확인 필요"]
        with self.assertRaises(ValidationError):
            VoiceAnalysisData.model_validate(payload)

    def test_long_pause_voice_result_can_be_aggregated(self) -> None:
        voice = self._voice_analysis()
        voice["metrics"].update(
            {
                "duration_seconds": 179.52,
                "speech_duration_seconds": 20.0,
                "long_pause_count": 271,
                "long_pause_duration_seconds": 160.0,
            }
        )
        client = FakeOllamaClient(valid_llm_content())
        service = ReportService(client=client, llm_semaphore=asyncio.Semaphore(1))
        request = self._request(
            [
                self._entry(1, "회의가 길어서 피곤했어요.", voice_analysis=voice),
                self._entry(2, "점심에 잠깐 쉬었어요.", voice_analysis=voice),
                self._entry(3, "집에서 조용히 쉬었어요.", voice_analysis=voice),
            ]
        )

        result = asyncio.run(service.generate(request))

        self.assertEqual(result.status, "complete")
        self.assertEqual(result.voice_observation.metrics.median_long_pause_count, 271)

    def test_spaced_diagnostic_llm_output_uses_safe_fallback(self) -> None:
        unsafe_content = json.loads(valid_llm_content())
        unsafe_content["opening"] = "당신은 우울한 상태로 보여요."
        client = FakeOllamaClient(json.dumps(unsafe_content, ensure_ascii=False))
        service = ReportService(client=client, llm_semaphore=asyncio.Semaphore(1))
        request = self._request(
            [
                self._entry(1, "회의가 길어서 피곤했어요."),
                self._entry(2, "점심에 잠깐 쉬었어요."),
                self._entry(3, "집에서 조용히 쉬었어요."),
            ]
        )

        result = asyncio.run(service.generate(request))

        self.assertEqual(result.generation_mode, "fallback")
        self.assertNotIn("우울한 상태", result.report.opening)

    def test_risky_or_clinical_llm_judgment_uses_safe_fallback(self) -> None:
        cases = [
            "당신은 죽고 싶어 보입니다.",
            "당신은 위험한 상태로 보여요.",
            "임상적으로 우울해 보여요.",
            "공황장애를 겪고 있는 것으로 보입니다.",
            "당신은 외상 후 스트레스 장애를 겪고 있어요.",
            "당신은 성격 장애가 있어 보여요.",
            "약을 복용해 보세요.",
            "병원에 가서 처방을 받아야 해요.",
            "전문가에게 상담받는 게 필요해 보여요.",
            "당장 응급실에 가세요.",
            "매일 운동해야 해요.",
            "전문가의 도움을 받아보는 건 어떨까요?",
            "상담을 받아 보는 것이 좋겠습니다.",
            "병원에 방문하는 것이 좋겠습니다.",
            "매일 산책하면 좋아질 거예요.",
            "잠을 충분히 자는 게 좋겠어요.",
            "약을 먹는 것이 좋을 수도 있어요.",
        ]
        request = self._request(
            [
                self._entry(1, "회의가 길어서 피곤했어요."),
                self._entry(2, "점심에 잠깐 쉬었어요."),
                self._entry(3, "집에서 조용히 쉬었어요."),
            ]
        )
        for opening in cases:
            with self.subTest(opening=opening):
                output = json.loads(valid_llm_content())
                output["opening"] = opening
                client = FakeOllamaClient(json.dumps(output, ensure_ascii=False))
                service = ReportService(client=client, llm_semaphore=asyncio.Semaphore(1))

                result = asyncio.run(service.generate(request))

                self.assertEqual(result.generation_mode, "fallback")

    def test_empty_llm_observations_use_safe_fallback(self) -> None:
        empty_observations = json.loads(valid_llm_content())
        empty_observations["observations"] = []
        client = FakeOllamaClient(json.dumps(empty_observations, ensure_ascii=False))
        service = ReportService(client=client, llm_semaphore=asyncio.Semaphore(1))
        request = self._request(
            [
                self._entry(1, "회의가 길어서 피곤했어요."),
                self._entry(2, "점심에 잠깐 쉬었어요."),
                self._entry(3, "집에서 조용히 쉬었어요."),
            ]
        )

        result = asyncio.run(service.generate(request))

        self.assertEqual(result.generation_mode, "fallback")

    def test_theme_without_a_known_evidence_id_uses_safe_fallback(self) -> None:
        output = json.loads(valid_llm_content())
        output["recurring_themes"] = [
            {"text": "피로", "evidence_entry_ids": ["unknown-entry"]}
        ]
        client = FakeOllamaClient(json.dumps(output, ensure_ascii=False))
        service = ReportService(client=client, llm_semaphore=asyncio.Semaphore(1))
        request = self._request(
            [
                self._entry(1, "회의가 길어서 피곤했어요."),
                self._entry(2, "점심에 잠깐 쉬었어요."),
                self._entry(3, "집에서 조용히 쉬었어요."),
            ]
        )

        result = asyncio.run(service.generate(request))

        self.assertEqual(result.generation_mode, "fallback")

    def test_tag_theme_must_point_to_an_entry_with_that_tag(self) -> None:
        output = json.loads(valid_llm_content())
        output["recurring_themes"] = [
            {"text": "피로", "evidence_entry_ids": ["entry-1", "entry-3"]}
        ]
        client = FakeOllamaClient(json.dumps(output, ensure_ascii=False))
        service = ReportService(client=client, llm_semaphore=asyncio.Semaphore(1))
        request = self._request(
            [
                self._entry(1, "회의가 길어서 피곤했어요.", emotion_tags=["피로"]),
                self._entry(2, "점심 뒤에도 피곤했어요.", emotion_tags=["피로"]),
                self._entry(3, "집에서 조용히 쉬었어요."),
            ]
        )

        result = asyncio.run(service.generate(request))

        self.assertEqual(result.generation_mode, "fallback")

    def test_recurring_theme_requires_two_records_of_evidence(self) -> None:
        output = json.loads(valid_llm_content())
        output["recurring_themes"] = [
            {"text": "피로", "evidence_entry_ids": ["entry-1"]}
        ]
        client = FakeOllamaClient(json.dumps(output, ensure_ascii=False))
        service = ReportService(client=client, llm_semaphore=asyncio.Semaphore(1))
        request = self._request(
            [
                self._entry(1, "회의가 길어서 피곤했어요.", emotion_tags=["피로"]),
                self._entry(2, "점심에 잠깐 쉬었어요."),
                self._entry(3, "집에서 조용히 쉬었어요."),
            ]
        )

        result = asyncio.run(service.generate(request))

        self.assertEqual(result.generation_mode, "fallback")

    def test_recurring_theme_must_be_a_server_aggregated_repeated_tag(self) -> None:
        output = json.loads(valid_llm_content())
        output["recurring_themes"] = [
            {"text": "회의", "evidence_entry_ids": ["entry-1", "entry-2"]}
        ]
        client = FakeOllamaClient(json.dumps(output, ensure_ascii=False))
        service = ReportService(client=client, llm_semaphore=asyncio.Semaphore(1))
        request = self._request(
            [
                self._entry(1, "회의가 길어서 피곤했어요.", emotion_tags=["피로"]),
                self._entry(2, "점심 뒤에도 피곤했어요.", emotion_tags=["피로"]),
                self._entry(3, "집에서 조용히 쉬었어요."),
            ]
        )

        result = asyncio.run(service.generate(request))

        self.assertEqual(result.generation_mode, "fallback")

    def test_diagnostic_observation_category_uses_safe_fallback(self) -> None:
        output = json.loads(valid_llm_content())
        output["observations"][0]["category"] = "우울증 진단"
        client = FakeOllamaClient(json.dumps(output, ensure_ascii=False))
        service = ReportService(client=client, llm_semaphore=asyncio.Semaphore(1))
        request = self._request(
            [
                self._entry(1, "회의가 길어서 피곤했어요."),
                self._entry(2, "점심에 잠깐 쉬었어요."),
                self._entry(3, "집에서 조용히 쉬었어요."),
            ]
        )

        result = asyncio.run(service.generate(request))

        self.assertEqual(result.generation_mode, "fallback")

    def test_fallback_does_not_echo_untrusted_period_label(self) -> None:
        client = FakeOllamaClient(valid_llm_content())
        service = ReportService(client=client, llm_semaphore=asyncio.Semaphore(1))
        request = self._request(
            [self._entry(1, "오늘은 짧게 기록했어요.")],
            label="우울증 진단 결과",
        )

        result = asyncio.run(service.generate(request))

        self.assertEqual(result.generation_mode, "fallback")
        self.assertNotIn("우울증", result.report.title)

    def test_full_llm_queue_uses_fallback_without_calling_model(self) -> None:
        client = FakeOllamaClient(valid_llm_content())
        service = ReportService(client=client, llm_semaphore=asyncio.Semaphore(0))
        request = self._request(
            [
                self._entry(1, "회의가 길어서 피곤했어요."),
                self._entry(2, "점심에 잠깐 쉬었어요."),
                self._entry(3, "집에서 조용히 쉬었어요."),
            ]
        )

        with patch.object(settings, "LLM_QUEUE_TIMEOUT_SECONDS", 0.01):
            result = asyncio.run(service.generate(request))

        self.assertEqual(result.generation_mode, "fallback")
        self.assertEqual(client.calls, [])

    @staticmethod
    def _voice_analysis() -> dict:
        return {
            "format": "m4a",
            "sample_rate_hz": 16000,
            "quality": "good",
            "quality_notes": [],
            "transcript_source": "client",
            "metrics": {
                "duration_seconds": 15.0,
                "speech_duration_seconds": 11.2,
                "silence_ratio": 0.25,
                "long_pause_count": 1,
                "long_pause_duration_seconds": 0.8,
                "average_loudness_dbfs": -28.5,
                "noise_floor_dbfs": -50.0,
                "signal_to_noise_db": 21.5,
                "clipping_ratio": 0.0,
                "speaking_rate_words_per_second": 2.1,
                "pitch_median_hz": 185.0,
                "pitch_range_hz": 42.0,
            },
        }


if __name__ == "__main__":
    unittest.main()
