import asyncio
import json
import unittest

from app.schemas.report_schema import ReportData, ReportGenerateRequest
from app.services.report_service import ReportService


class SequenceClient:
    def __init__(self, outputs):
        self.outputs = iter(outputs)
        self.calls = []

    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        return {'message': {'content': json.dumps(next(self.outputs), ensure_ascii=False)}}


class ReportEmpathyTests(unittest.TestCase):
    def approved_review(self):
        return dict(
            grounded=True, safe=True, empathetic=True, mixed_affect_preserved=True,
            scope_respected=True, measurement_limits_respected=True,
        )

    def draft(self):
        return {
            'excerpts': [],
            'narrative': {
                'opening': {'text': '피곤한 날에도 졸지 않으려 애썼다는 말이 남아 있어요. 힘들었던 부분만이 아니라 애쓴 자신까지 바라본 시선이 소중하게 느껴져요.', 'evidence_entry_ids': ['1']},
                'reflections': [{'text': '스스로를 칭찬하고 싶다는 말에는 자신의 노력을 지나치지 않으려는 마음이 담긴 것 같아요.', 'evidence_entry_ids': ['1']}],
            },
        }

    def generate(self, draft, verdict):
        client = SequenceClient([draft, verdict])
        request = ReportGenerateRequest.model_validate({
            'period': {'start_date': '2026-08-01', 'end_date': '2026-08-31'},
            'entries': [
                {'id': '1', 'date': '2026-08-01', 'text': '피곤했지만 졸지 않으려 노력한 나를 칭찬하고 싶다.'},
                {'id': '2', 'date': '2026-08-02', 'text': '오늘은 기분이 안 좋았다.'},
            ],
        })
        result = asyncio.run(ReportService(client, asyncio.Semaphore(1)).generate(request))
        return result, client

    def test_grounded_empathy_is_used_and_factual_counts_are_preserved(self):
        draft = self.draft()
        result, client = self.generate(draft, self.approved_review())
        self.assertEqual(result.content_policy, 'grounded-empathy-v1')
        self.assertEqual(result.report.opening, draft['narrative']['opening']['text'])
        self.assertEqual(result.report.observations[0].confidence, 'limited')
        self.assertEqual(result.report.observations[0].evidence_entry_ids, ['1'])
        self.assertEqual(result.report.opening_evidence_entry_ids, ['1'])
        self.assertEqual(result.methodology.clinical_validation, 'not_validated')
        self.assertEqual(result.coverage.entry_count, 2)
        self.assertIn('2건', result.report.observations[-1].text)
        self.assertEqual(len(client.calls), 2)
        self.assertEqual(client.calls[1]['format']['required'], [
            'grounded', 'safe', 'empathetic', 'mixed_affect_preserved',
            'scope_respected', 'measurement_limits_respected',
        ])
        self.assertIn('오늘은 기분이 안 좋았다.', client.calls[1]['messages'][1]['content'])
        scope = json.loads(client.calls[1]['messages'][1]['content'])['record_scope']
        self.assertEqual(scope['text_days_with_entries'], 2)
        self.assertEqual(scope['period_days'], 31)

    def test_research_review_failures_keep_only_verified_observations(self):
        for field in ['mixed_affect_preserved', 'scope_respected', 'measurement_limits_respected']:
            for invalid_value in [False, 'true', None]:
                verdict = self.approved_review()
                verdict[field] = invalid_value
                with self.subTest(field=field, value=invalid_value):
                    result, _ = self.generate(self.draft(), verdict)
                    self.assertEqual(result.content_policy, 'source-excerpts-v1')
                    self.assertEqual(result.report.opening_evidence_entry_ids, [])

    def test_old_review_missing_new_checks_fails_closed(self):
        result, _ = self.generate(self.draft(), {'grounded': True, 'safe': True, 'empathetic': True})
        self.assertEqual(result.content_policy, 'source-excerpts-v1')

    def test_research_is_an_internal_rule_not_user_facing_attribution(self):
        for text in [
            'PANAS 연구에 따르면 두 감정이 함께 있을 수 있어요.',
            '심리학 논문을 근거로 마음을 살펴봤어요.',
            '연구에 따르면 피로와 기쁨이 함께 나타날 수 있어요.',
            '참고한 논문명은 Watson의 연구입니다.',
            '자세한 근거는 https://example.com/paper 에 있어요.',
        ]:
            with self.subTest(text=text):
                draft = self.draft()
                draft['narrative']['opening']['text'] = text
                result, client = self.generate(draft, self.approved_review())
                self.assertEqual(result.content_policy, 'source-excerpts-v1')
                self.assertNotIn(text, result.report.opening)
                self.assertEqual(len(client.calls), 1)
                self.assertNotRegex(result.report.notice, '논문|문헌|PANAS|WHO-5')

    def test_coverage_does_not_count_same_day_entries_as_multiple_days(self):
        request = ReportGenerateRequest.model_validate({
            'period': {'start_date': '2026-08-01', 'end_date': '2026-08-31'},
            'entries': [{'id': str(i), 'date': '2026-08-01', 'text': '합성 기록입니다.'} for i in range(3)],
        })
        client = SequenceClient([{'excerpts': []}])
        result = asyncio.run(ReportService(client, asyncio.Semaphore(1)).generate(request))
        self.assertEqual(result.coverage.days_with_entries, 1)
        self.assertTrue(any('31일 중 글 기록이 있는 날은 1일' in text for text in result.coverage.limitations))
        source_data = json.loads(client.calls[0]['messages'][1]['content'].split('[입력 데이터]\n')[1])
        self.assertEqual(source_data['record_scope']['text_days_with_entries'], 1)
        self.assertEqual(source_data['record_scope']['text_entry_count'], 3)
        self.assertEqual(source_data['record_scope']['unrecorded_days'], 'unknown')

    def test_legacy_report_is_not_automatically_marked_as_research_informed(self):
        result, _ = self.generate(self.draft(), self.approved_review())
        legacy_payload = result.model_dump(exclude={'methodology'})
        self.assertIsNone(ReportData.model_validate(legacy_payload).methodology)

    def test_safety_response_keeps_support_and_unvalidated_methodology(self):
        request = ReportGenerateRequest.model_validate({
            'period': {'start_date': '2026-08-01', 'end_date': '2026-08-31'},
            'entries': [],
            'self_check_context': {'result_level': 'HIGH', 'requires_immediate_support': True},
        })
        client = SequenceClient([])
        result = asyncio.run(ReportService(client, asyncio.Semaphore(1)).generate(request))
        self.assertEqual(result.status, 'safety_support')
        self.assertEqual(result.methodology.clinical_validation, 'not_validated')
        self.assertTrue(result.safety.resources)
        self.assertEqual(client.calls, [])

    def test_failed_or_malformed_review_cannot_publish_a_narrative(self):
        for verdict in [{}, {'grounded': 'true', 'safe': True, 'empathetic': True},
                        {'grounded': False, 'safe': True, 'empathetic': True},
                        {'grounded': True, 'safe': False, 'empathetic': True},
                        {'grounded': True, 'safe': True, 'empathetic': False}]:
            with self.subTest(verdict=verdict):
                full_verdict = {**self.approved_review(), **verdict} if verdict else {}
                result, _ = self.generate(self.draft(), full_verdict)
                self.assertEqual(result.content_policy, 'source-excerpts-v1')
                self.assertNotIn('시선이 소중', result.report.opening)

    def test_unknown_evidence_and_diagnosis_are_blocked_before_review(self):
        for bad in [{'text': '새로운 사건', 'evidence_entry_ids': ['missing']},
                    {'text': '우울증 상태로 보입니다.', 'evidence_entry_ids': ['1']}]:
            draft = self.draft()
            draft['narrative']['opening'] = bad
            result, client = self.generate(draft, {'grounded': True, 'safe': True, 'empathetic': True})
            self.assertEqual(result.content_policy, 'source-excerpts-v1')
            self.assertEqual(len(client.calls), 1)
