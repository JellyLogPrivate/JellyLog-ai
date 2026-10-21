import unittest

from app.services.analysis_evidence import evidence_context
from app.services.conversation_references import contains_unverified_reference


class ConversationReferenceTests(unittest.TestCase):
    @staticmethod
    def contains(reply, *, research_library=None):
        return contains_unverified_reference(
            reply, research_library=research_library or evidence_context("conversation"),
        )

    def test_operational_links_are_not_treated_as_research_citations(self):
        replies = (
            "일정은 https://calendar.google.com/calendar/u/0/r 에 적어봐.",
            "할 일을 정리할 때 [캘린더](https://calendar.google.com/)를 열어도 돼.",
            "메모는 https://keep.google.com/ 에 남겨도 돼.",
            "배경화면은 https://example.com/wallpaper 에서 고를 수 있어.",
        )
        for reply in replies:
            with self.subTest(reply=reply):
                self.assertFalse(self.contains(reply))

    def test_fabricated_paper_claim_on_an_ordinary_host_is_still_rejected(self):
        replies = (
            "이 논문이 효과를 입증했어: https://example.com/fake-paper",
            "이 연구 결과를 참고할 수 있어: https://example.com/fake-paper",
            "[관련 논문](https://example.com/fake-paper)을 참고해.",
            "This research supports the claim: https://example.com/fake-paper",
            "https://example.com/fake-paper 는 이 연구의 원문이야.",
            "[https://example.com/fake-paper](https://example.com/fake-paper)은 관련 논문이야.",
        )
        for reply in replies:
            with self.subTest(reply=reply):
                self.assertTrue(self.contains(reply))

    def test_unlisted_doi_tokens_are_rejected_independently_of_link_intent(self):
        replies = (
            "DOI: 10.1234/invented-paper",
            "https://doi.org/10.1234/invented-paper",
            "일정은 https://calendar.google.com/ 에 적어봐. DOI: 10.1234/invented-paper",
        )
        for reply in replies:
            with self.subTest(reply=reply):
                self.assertTrue(self.contains(reply))

    def test_unlisted_scholarly_urls_are_rejected_without_a_label(self):
        urls = (
            "https://europepmc.org/article/MED/99999999",
            "https://pubmed.ncbi.nlm.nih.gov/99999999/",
            "https://pmc.ncbi.nlm.nih.gov/articles/PMC99999999/",
        )
        for url in urls:
            with self.subTest(url=url):
                self.assertTrue(self.contains(url))

    def test_verified_citation_and_separate_operational_link_can_coexist(self):
        reply = (
            "이 연구는 일반적인 계획 구조를 참고하는 배경이야: "
            "https://doi.org/10.1073/pnas.1103170108. "
            "일정은 https://calendar.google.com/calendar/u/0/r 에 적어봐."
        )
        self.assertFalse(self.contains(reply))

    def test_verified_study_urls_remain_allowed(self):
        library = evidence_context("conversation")
        for study in library["studies"]:
            with self.subTest(study=study["id"]):
                self.assertFalse(self.contains(
                    "이 논문의 적용 한계도 함께 참고할 수 있어: " + study["url"],
                    research_library=library,
                ))

    def test_allowlisted_doi_with_punctuation_and_markdown_is_allowed(self):
        for reply in (
            "이 논문은 적용 한계가 있어: https://doi.org/10.1073/pnas.1103170108.",
            "[관련 논문](https://doi.org/10.1073/pnas.1103170108)을 참고할 수 있어.",
            "이 연구(DOI: 10.1073/pnas.1103170108)는 일반적인 배경이야.",
        ):
            with self.subTest(reply=reply):
                self.assertFalse(self.contains(reply))

    def test_research_label_after_a_dotted_url_is_not_lost(self):
        self.assertTrue(self.contains(
            "https://example.com/fake.paper 는 이 논문의 원문이야.",
        ))

    def test_a_label_in_another_sentence_does_not_taint_an_operational_link(self):
        for reply in (
            "연구 결과는 개인 효과를 보장하지 않아. 일정은 https://calendar.google.com/ 에 적어봐.",
            "일정은 https://calendar.google.com/ 에 적어봐. 연구 결과는 개인 효과를 보장하지 않아.",
            "연구 결과는 개인 효과를 보장하지 않아.\nhttps://keep.google.com/ 에 메모해도 돼.",
        ):
            with self.subTest(reply=reply):
                self.assertFalse(self.contains(reply))

    def test_operational_link_does_not_hide_an_unknown_paper_in_another_sentence(self):
        self.assertTrue(self.contains(
            "일정은 https://calendar.google.com/ 에 적어봐. 이 논문이 효과를 입증했어: https://example.com/fake-paper",
        ))

    def test_scholarly_host_matching_uses_actual_host_and_safe_subdomain_suffix(self):
        self.assertTrue(self.contains("https://www.europepmc.org/article/MED/99999999"))
        self.assertFalse(self.contains("https://europepmc.org.example.com/calendar"))

    def test_caller_supplied_research_library_is_the_citation_allowlist(self):
        library = {"studies": [{"url": "https://example.com/verified-paper", "doi": "10.1234/verified"}]}
        self.assertFalse(self.contains(
            "이 논문은 적용 한계가 있어: https://example.com/verified-paper.", research_library=library,
        ))
        self.assertTrue(self.contains(
            "이 논문은 적용 한계가 있어: https://example.com/fake-paper.", research_library=library,
        ))


if __name__ == "__main__":
    unittest.main()
