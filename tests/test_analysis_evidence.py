import unittest

from app.services.analysis_evidence import EVIDENCE_VERSION, evidence_context


class AnalysisEvidenceTests(unittest.TestCase):
    DOMAINS = ("conversation", "emotion", "voice", "report")

    def test_contexts_identify_the_same_version_and_have_unique_source_ids(self):
        for domain in self.DOMAINS:
            with self.subTest(domain=domain):
                context = evidence_context(domain)
                self.assertEqual(context["version"], EVIDENCE_VERSION)
                ids = [study["id"] for study in context["studies"]]
                self.assertTrue(ids)
                self.assertEqual(len(ids), len(set(ids)))

    def test_nested_caller_mutations_do_not_change_the_next_call(self):
        for domain in self.DOMAINS:
            with self.subTest(domain=domain):
                expected = evidence_context(domain)
                changed = evidence_context(domain)
                changed["principles"].append("caller-only principle")
                changed["studies"][0]["limits"] = "caller-only limit"
                changed["studies"].clear()
                changed["version"] = "caller-only version"
                self.assertEqual(evidence_context(domain), expected)

    def test_existing_contexts_from_different_domains_are_independent(self):
        contexts = {domain: evidence_context(domain) for domain in self.DOMAINS}
        expected = {domain: evidence_context(domain) for domain in self.DOMAINS}
        contexts["conversation"]["principles"].clear()
        contexts["conversation"]["studies"][0]["findings"] = "caller-only finding"
        for domain in ("emotion", "voice", "report"):
            with self.subTest(domain=domain):
                self.assertEqual(contexts[domain], expected[domain])
                self.assertEqual(evidence_context(domain), expected[domain])

    def test_studies_are_selected_for_their_supported_domains(self):
        selected = {
            domain: {study["id"] for study in evidence_context(domain)["studies"]}
            for domain in self.DOMAINS
        }
        for domain in self.DOMAINS:
            with self.subTest(domain=domain):
                self.assertIn("fisher2018-individual-generalization", selected[domain])
                self.assertEqual(
                    "milkman2011-action-planning" in selected[domain],
                    domain == "conversation",
                )
                self.assertEqual(
                    "menne2026-speech-transfer" in selected[domain], domain == "voice"
                )
                self.assertEqual(
                    "levygigi2022-affect-labeling" in selected[domain], domain != "voice"
                )

    def test_unknown_domain_is_rejected_instead_of_getting_unrelated_sources(self):
        for domain in ("", "unknown", "Conversation"):
            with self.subTest(domain=domain):
                with self.assertRaises(ValueError):
                    evidence_context(domain)


if __name__ == "__main__":
    unittest.main()
