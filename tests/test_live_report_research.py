import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

from app.core.config import settings
from app.schemas.report_schema import ReportGenerateRequest
from app.services.report_methodology import REVIEW_FIELDS, report_methodology
from app.services.report_research import research_context
from app.services.report_service import ReportService


TEXT = "피곤했지만 오늘 끝낸 일을 스스로 인정하고 싶다."


def candidate(study_id="europepmc-med-12345678"):
    return {
        "id": study_id, "title": "Synthetic diary research candidate",
        "url": "https://europepmc.org/article/MED/12345678", "doi": "10.1234/synthetic",
        "access": "abstract_only; unreviewed external source data; full text not reviewed",
        "population": "unknown; study population not verified",
        "design": "unknown; study methods not verified",
        "passages": [{"id": "abstract", "findings": "Synthetic abstract for an offline test.",
                      "limits": "Abstract only; no clinical or individual effect is verified."}],
    }


def search_result(status="available"):
    return {"version": "synthetic-search-v1", "status": status, "scope": "fixed generic topics only",
            "retrieval": "live", "studies": [candidate()] if status == "available" else []}


def draft(*, live=True):
    return {
        "excerpts": [],
        "analysis": {"interpretations": [{
            "id": "meaning-1",
            "study_id": "europepmc-med-12345678" if live else "andersson2022-compassion",
            "passage_ids": ["abstract"] if live else ["compassion-definition"],
            "evidence": [{"entry_id": "1", "quote": TEXT}],
            "hypothesis": "피곤함과 함께 스스로의 행동을 인정하려는 표현이 나타난다.",
            "evidence_connection": "기록에 나타난 자기 인정 표현을 제한된 참고 관점과 연결했다.",
            "alternative_explanation": "이 표현은 그날에 한정된 마음일 수 있다.",
            "uncertainty": "다른 날에도 같은 태도가 이어지는지는 알 수 없다.",
        }], "insufficient_evidence_reason": ""},
        "narrative": {
            "opening": {"text": "피곤함 속에서도 끝낸 일을 지나치지 않고 바라봤네요.",
                        "evidence_entry_ids": ["1"], "interpretation_ids": ["meaning-1"]},
            "reflections": [{"text": "그날의 피곤함과 스스로를 인정하고 싶은 마음을 함께 남겼어요.",
                             "evidence_entry_ids": ["1"], "interpretation_ids": ["meaning-1"]}],
        },
    }


class Provider:
    def __init__(self, result=None, error=None):
        self.result = result if result is not None else search_result()
        self.error = error
        self.calls = []

    async def context(self, domain, *, deadline):
        self.calls.append((domain, deadline))
        if self.error is not None:
            raise self.error
        return self.result


class Client:
    def __init__(self, output, *, on_generation=None, verdict=None):
        self.output = output
        self.on_generation = on_generation
        self.verdict = verdict if verdict is not None else {field: True for field in REVIEW_FIELDS}
        self.calls = []

    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        if len(self.calls) == 1:
            if self.on_generation is not None:
                self.on_generation()
            output = self.output
        else:
            output = self.verdict
        return {"message": {"content": json.dumps(output, ensure_ascii=False)}}


class LiveReportResearchTests(unittest.TestCase):
    @staticmethod
    def request():
        return ReportGenerateRequest.model_validate({
            "period": {"start_date": "2026-08-01", "end_date": "2026-08-31"},
            "entries": [
                {"id": "1", "date": "2026-08-01", "text": TEXT, "analysis_status": "analyzable"},
                {"id": "2", "date": "2026-08-02", "text": "오늘은 조금 쉬었다.", "analysis_status": "analyzable"},
            ],
        })

    def generate(self, client, provider=None, request=None):
        service = ReportService(client, asyncio.Semaphore(1), research_provider=provider)
        return asyncio.run(service.generate(request or self.request()))

    @staticmethod
    def generation_library(client):
        return json.loads(client.calls[0]["messages"][1]["content"].split("[입력 데이터]\n", 1)[1])["research_library"]

    def test_one_snapshot_is_used_for_generation_source_validation_and_review(self):
        provider = Provider()

        def change_cache():
            provider.result["studies"][:] = [candidate("europepmc-med-87654321")]
            provider.result["scope"] = "changed cache after generation started"

        client = Client(draft(), on_generation=change_cache)
        result = self.generate(client, provider)
        self.assertEqual(result.content_policy, "grounded-empathy-v1")
        self.assertEqual(len(provider.calls), 1)
        self.assertEqual(provider.calls[0][0], "report")
        generated = self.generation_library(client)
        reviewed = json.loads(client.calls[1]["messages"][1]["content"])["research_library"]
        self.assertEqual(generated, reviewed)
        self.assertEqual(generated["live_search"]["scope"], "fixed generic topics only")
        self.assertEqual(generated["studies"][-1]["id"], "europepmc-med-12345678")
        reference = next(ref for ref in result.methodology.references if ref.id == "europepmc-med-12345678")
        self.assertIn("검색 초록 후보", reference.application)
        self.assertIn("원문 전체를 검토하지 않았", reference.application)
        self.assertIn("실제 채택한 근거 목록을 뜻하지 않음", reference.application)
        self.assertFalse(any(ref.id == "europepmc-med-87654321" for ref in result.methodology.references))

    def test_retrieved_study_and_passage_ids_must_exist_in_the_supplied_snapshot(self):
        for field, value in (("study_id", "europepmc-med-87654321"), ("passage_ids", ["fabricated-passage"])):
            with self.subTest(field=field):
                output = draft()
                output["analysis"]["interpretations"][0][field] = value
                client = Client(output)
                result = self.generate(client, Provider())
                self.assertEqual(result.content_policy, "source-excerpts-v1")
                self.assertEqual(len(client.calls), 1)
        client = Client(draft())
        self.assertEqual(self.generate(client).content_policy, "source-excerpts-v1")
        self.assertEqual(len(client.calls), 1)

    def test_available_abstract_does_not_override_applicability_or_causal_review(self):
        for field in ("study_applicability_respected", "causal_limits_respected"):
            with self.subTest(field=field):
                verdict = {key: True for key in REVIEW_FIELDS}
                verdict[field] = False
                result = self.generate(Client(draft(), verdict=verdict), Provider())
                self.assertEqual(result.content_policy, "source-excerpts-v1")
                self.assertEqual(result.report.opening_evidence_entry_ids, [])

    def test_search_failure_statuses_keep_the_curated_path_available(self):
        for status in ("unavailable", "timeout", "disabled", "not_cached"):
            with self.subTest(status=status):
                client = Client(draft(live=False))
                provider = Provider(search_result(status))
                result = self.generate(client, provider)
                self.assertEqual(result.content_policy, "grounded-empathy-v1")
                self.assertEqual(result.methodology, report_methodology())
                self.assertEqual(self.generation_library(client)["studies"], research_context()["studies"])
                self.assertEqual(self.generation_library(client)["live_search"]["status"], status)
                self.assertEqual(len(provider.calls), 1)

    def test_search_exceptions_do_not_replace_a_valid_curated_report_or_log_payloads(self):
        client = Client(draft(live=False))
        with self.assertLogs("app.services.report_service", level="WARNING") as logs:
            result = self.generate(client, Provider(error=RuntimeError("PRIVATE_PROVIDER_PAYLOAD")))
        self.assertEqual(result.content_policy, "grounded-empathy-v1")
        self.assertNotIn("PRIVATE_PROVIDER_PAYLOAD", " ".join(logs.output))

    def test_search_cancellation_propagates_without_calling_the_model(self):
        client = Client(draft())
        with self.assertRaises(asyncio.CancelledError):
            self.generate(client, Provider(error=asyncio.CancelledError()))
        self.assertEqual(client.calls, [])

    def test_enriched_context_overflow_rebuilds_with_curated_sources(self):
        baseline_client = Client(draft(live=False))
        self.generate(baseline_client)
        static_budget = max(len(call["messages"][1]["content"]) for call in baseline_client.calls)
        result_data = search_result()
        result_data["studies"][0]["passages"][0]["findings"] = "x" * (static_budget * 2)
        client = Client(draft(live=False))
        with patch.object(settings, "MAX_REPORT_LLM_CONTEXT_CHARS", static_budget):
            result = self.generate(client, Provider(result_data))
        self.assertEqual(result.content_policy, "grounded-empathy-v1")
        self.assertEqual(self.generation_library(client), research_context())
        self.assertEqual(result.methodology, report_methodology())

    def test_report_search_and_model_calls_share_the_existing_deadline(self):
        provider = Provider()
        service = ReportService(Client(draft()), asyncio.Semaphore(1), research_provider=provider)
        outputs = [json.dumps(draft(), ensure_ascii=False), json.dumps({field: True for field in REVIEW_FIELDS})]
        with patch("app.services.report_service.start_deadline", return_value=12345.0), patch.object(
            service, "_call_llm", new=AsyncMock(side_effect=outputs),
        ) as model:
            result = asyncio.run(service.generate(self.request()))
        self.assertEqual(result.content_policy, "grounded-empathy-v1")
        self.assertEqual(provider.calls, [("report", 12345.0)])
        self.assertEqual([call.args[2] for call in model.call_args_list], [12345.0, 12345.0])

    def test_safety_and_insufficient_coverage_skip_report_search(self):
        for request in (
            self.request().model_copy(update={"entries": self.request().entries[:1]}),
            ReportGenerateRequest.model_validate({
                "period": {"start_date": "2026-08-01", "end_date": "2026-08-31"},
                "entries": [], "self_check_context": {"result_level": "HIGH", "requires_immediate_support": True},
            }),
        ):
            with self.subTest(status=request.self_check_context):
                client = Client(draft())
                provider = Provider()
                result = self.generate(client, provider, request)
                self.assertIn(result.status, ("safety_support", "insufficient_data"))
                self.assertEqual(provider.calls, [])
                self.assertEqual(client.calls, [])


if __name__ == "__main__":
    unittest.main()
