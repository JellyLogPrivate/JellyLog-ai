from conversation_fixtures import with_agreeing_reviews
import asyncio
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from app.core.config import settings
from app.schemas.conversation_schema import ConversationReplyRequest
from app.schemas.report_schema import EmotionAnalysisRequest
from app.services.analysis_evidence import evidence_context
from app.services.conversation_service import ConversationService
from app.services.report_service import ReportService


def live_result():
    return {"version": "test", "status": "available", "scope": "abstract_only_unreviewed", "studies": [{
        "id": "pmid-123456", "title": "Synthetic study", "doi": "10.1234/synthetic",
        "url": "https://europepmc.org/article/MED/123456", "findings": "Synthetic abstract.",
        "population": "unknown", "design": "unknown", "application": "Background only.",
        "limits": "Unreviewed abstract; not product validation.",
        "passages": [{"id": "abstract", "section": "abstract_only", "findings": "Synthetic abstract."}],
    }]}


class Provider:
    def __init__(self, result=None):
        self.result = result if result is not None else live_result()
        self.calls = []

    async def context(self, domain, **kwargs):
        self.calls.append((domain, kwargs))
        return self.result


class Client:
    def __init__(self, *outputs, mutate=None):
        self.outputs = outputs
        self.calls = []
        self.mutate = mutate

    @with_agreeing_reviews
    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        if self.mutate:
            self.mutate()
        return {"message": {"content": json.dumps(self.outputs[len(self.calls) - 1], ensure_ascii=False)}}


def reply(text, *, needs=True, answers=True):
    return {"input_status": "understood", "needs_direct_answer": needs, "has_direct_answer": answers,
            "reply": text, "asks_for_more": False, "question_request_quote": "", "is_reflection_only": False}


class LiveResearchIntegrationTests(unittest.TestCase):
    def request(self, text="할 일이 많아. 어디서부터 시작할까?"):
        return ConversationReplyRequest(user_name="테스트", daily_question="오늘은 어땠어?", messages=[], user_message=text)

    def test_conversation_uses_one_frozen_snapshot_for_generation_repair_and_sources(self):
        provider = Provider()
        expected = deepcopy(provider.result["studies"][0])
        text = "할 일을 한 줄 적어봐. https://doi.org/10.1234/synthetic."
        client = Client(reply("많이 버거울 수 있겠네.", answers=False), reply(text),
                        mutate=lambda: provider.result["studies"][0].update(title="changed"))
        result = asyncio.run(ConversationService(client, asyncio.Semaphore(1), provider).generate_reply(self.request()))
        self.assertEqual(result.reply, text)
        self.assertEqual(len(provider.calls), 1)
        self.assertEqual(provider.calls[0][0], "conversation")
        self.assertEqual(set(provider.calls[0][1]), {"deadline"})
        first = json.loads(client.calls[0]["messages"][1]["content"].split("[대화 데이터]\n")[1].split("\n\n")[0])
        second = json.loads(client.calls[1]["messages"][1]["content"])
        self.assertEqual(first["research_library"], second["research_library"])
        self.assertEqual(first["research_library"]["studies"][-1], expected)

    def test_optional_search_does_not_overflow_a_previously_valid_context(self):
        provider = Provider()
        provider.result["studies"][0]["findings"] = "x" * 20000
        client = Client(reply("오늘 마감인 일부터 골라봐."))
        req = self.request()
        limit = len(ConversationService._build_user_prompt(req)) + 10
        with patch.object(settings, "MAX_CONVERSATION_CONTEXT_CHARS", limit):
            result = asyncio.run(ConversationService(client, asyncio.Semaphore(1), provider).generate_reply(req))
        self.assertEqual(result.generation_mode, "llm")
        data = json.loads(client.calls[0]["messages"][1]["content"].split("[대화 데이터]\n")[1].split("\n\n")[0])
        self.assertEqual(data["research_library"], evidence_context("conversation"))

    def test_current_turn_can_choose_empathy_after_a_previous_solution_turn(self):
        provider = Provider({"status": "timeout", "studies": []})
        client = Client(reply("오늘 끝낼 일 하나를 골라봐."), reply("오늘은 애써 괜찮은 척하지 않아도 돼.", needs=False, answers=False))
        service = ConversationService(client, asyncio.Semaphore(1), provider)
        async def run():
            first = await service.generate_reply(self.request())
            req = ConversationReplyRequest.model_validate({
                **self.request("지금은 해결책 말고 그냥 위로해줘").model_dump(),
                "messages": [{"role": "user", "content": "어디서부터 시작할까?"},
                             {"role": "assistant", "content": first.reply}],
            })
            return await service.generate_reply(req)
        result = asyncio.run(run())
        self.assertEqual(result.generation_mode, "llm")
        self.assertEqual(len(client.calls), 2)

    def test_safety_paths_skip_research_search(self):
        provider = Provider()
        client = Client()
        result = asyncio.run(ConversationService(client, asyncio.Semaphore(1), provider).generate_reply(self.request("오늘 죽을 계획이 있어")))
        self.assertEqual(result.generation_mode, "safety")
        result = asyncio.run(ReportService(client, asyncio.Semaphore(1), provider).analyze_emotions(
            EmotionAnalysisRequest(entries=[{"id": "1", "text": "오늘 죽을 계획이 있어"}]),
        ))
        self.assertEqual(result.safety_level, "support")
        self.assertEqual(provider.calls, [])

    def test_emotion_generation_and_review_receive_the_same_research_snapshot(self):
        from test_emotion_evidence import estimate, reviewed, quote
        provider = Provider()
        candidate = {"entries": [estimate(fatigue=0.6)]}
        review = {"entries": [reviewed(evidence=[quote("fatigue", "오늘 피곤했어.")])]}
        client = Client(candidate, review)
        result = asyncio.run(ReportService(client, asyncio.Semaphore(1), provider).analyze_emotions(
            EmotionAnalysisRequest(entries=[{"id": "1", "text": "오늘 피곤했어."}]),
        ))
        self.assertEqual(result.entries[0].fatigue, 0.6)
        initial = json.loads(client.calls[0]["messages"][1]["content"].split("[입력 데이터]\n")[1])
        verification = json.loads(client.calls[1]["messages"][1]["content"])
        self.assertEqual(initial["research_library"], verification["research_library"])
        self.assertEqual(len(provider.calls), 1)
        self.assertEqual(provider.calls[0][0], "emotion")

    def test_emotion_reserves_review_space_before_adding_optional_papers(self):
        from test_emotion_evidence import estimate, reviewed, quote
        from app.services.analysis_evidence import add_live_evidence
        provider = Provider()
        source = provider.result["studies"][0]
        source["findings"] = "x" * 1500
        source["passages"][0]["findings"] = "x" * 1500
        second = deepcopy(source)
        second["id"] = "pmid-654321"
        provider.result["studies"].append(second)
        request = EmotionAnalysisRequest(entries=[{"id": str(i), "text": "오늘 피곤했어. " + "가" * 780} for i in range(15)])
        enriched = add_live_evidence(evidence_context("emotion"), provider.result)
        generation_size = len(ReportService._build_emotion_analysis_context(request.entries, research_library=enriched))
        client = Client({"entries": [estimate(str(i), fatigue=0.6) for i in range(15)]},
                        {"entries": [reviewed(str(i), evidence=[quote("fatigue", "오늘 피곤했어.")]) for i in range(15)]})
        with patch.object(settings, "MAX_REPORT_LLM_CONTEXT_CHARS", generation_size + 1):
            result = asyncio.run(ReportService(client, asyncio.Semaphore(1), provider).analyze_emotions(request))
        self.assertEqual(len(result.entries), 15)
        self.assertEqual(len(client.calls), 2)
        first = json.loads(client.calls[0]["messages"][1]["content"].split("[입력 데이터]\n")[1])
        second_context = json.loads(client.calls[1]["messages"][1]["content"])
        self.assertEqual(first["research_library"], evidence_context("emotion"))
        self.assertEqual(first["research_library"], second_context["research_library"])


if __name__ == "__main__":
    unittest.main()
