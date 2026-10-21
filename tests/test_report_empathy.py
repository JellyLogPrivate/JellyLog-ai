import asyncio
import json
import unittest
from unittest.mock import patch

from app.schemas.report_schema import ReportData, ReportGenerateRequest
from app.services.report_service import ReportService
from app.services.report_research import CORPUS_VERSION, research_context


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
            research_grounded=True,
            study_applicability_respected=True, causal_limits_respected=True,
        )

    def draft(self):
        return {
            'excerpts': [],
            'analysis': {
                'interpretations': [{
                    'id': 'meaning-1',
                    'study_id': 'andersson2022-compassion',
                    'passage_ids': ['compassion-definition'],
                    'evidence': [{'entry_id': '1', 'quote': '피곤했지만 졸지 않으려 노력한 나를 칭찬하고 싶다.'}],
                    'hypothesis': '피로 속에서도 자신의 노력을 인정하려는 태도가 나타날 수 있다.',
                    'evidence_connection': '자기 친절 개념과 자신을 비난하기보다 노력을 인정하는 기록을 연결했다.',
                    'alternative_explanation': '지속적 태도라기보다 그날의 일시적인 다짐일 수 있다.',
                    'uncertainty': '다른 상황에서도 같은 태도가 이어지는지는 알 수 없다.',
                }],
                'insufficient_evidence_reason': '',
            },
            'narrative': {
                'opening': {'text': '피곤한 날에도 졸지 않으려 애썼다는 말이 남아 있어요. 힘들었던 부분만이 아니라 애쓴 자신까지 바라본 시선이 소중하게 느껴져요.', 'evidence_entry_ids': ['1'], 'interpretation_ids': ['meaning-1']},
                'reflections': [{'text': '스스로를 칭찬하고 싶다는 말에는 자신의 노력을 지나치지 않으려는 마음이 담긴 것 같아요.', 'evidence_entry_ids': ['1'], 'interpretation_ids': ['meaning-1']}],
            },
        }

    def generate(self, draft, verdict, *, text='피곤했지만 졸지 않으려 노력한 나를 칭찬하고 싶다.'):
        client = SequenceClient([draft, verdict])
        request = ReportGenerateRequest.model_validate({
            'period': {'start_date': '2026-08-01', 'end_date': '2026-08-31'},
            'entries': [
                {'id': '1', 'date': '2026-08-01', 'text': text, 'analysis_status': 'analyzable'},
                {'id': '2', 'date': '2026-08-02', 'text': '오늘은 기분이 안 좋았다.', 'analysis_status': 'analyzable'},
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
            'research_grounded',
            'study_applicability_respected', 'causal_limits_respected',
        ])
        self.assertIn('오늘은 기분이 안 좋았다.', client.calls[1]['messages'][1]['content'])
        scope = json.loads(client.calls[1]['messages'][1]['content'])['record_scope']
        self.assertEqual(scope['text_days_with_entries'], 2)
        self.assertEqual(scope['period_days'], 31)

    def test_research_review_failures_keep_only_verified_observations(self):
        for field in ['mixed_affect_preserved', 'scope_respected', 'measurement_limits_respected',
                      'research_grounded', 'study_applicability_respected', 'causal_limits_respected']:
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
            'entries': [{'id': str(i), 'date': '2026-08-01', 'text': '합성 기록입니다.', 'analysis_status': 'analyzable'} for i in range(3)],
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

    def test_actual_research_content_and_analysis_reach_both_calls(self):
        draft = self.draft()
        result, client = self.generate(draft, self.approved_review())
        generated_input = json.loads(client.calls[0]['messages'][1]['content'].split('[입력 데이터]\n')[1])
        review_input = json.loads(client.calls[1]['messages'][1]['content'])
        self.assertEqual(generated_input['research_library'], research_context())
        self.assertEqual(review_input['research_library'], generated_input['research_library'])
        self.assertEqual(review_input['analysis'], draft['analysis'])
        self.assertEqual(review_input['research_library']['version'], CORPUS_VERSION)
        for study in generated_input['research_library']['studies']:
            self.assertTrue(study['design'])
            self.assertTrue(study['doi'])
            self.assertTrue(study['population'])
            self.assertTrue(study['generalization_limits'])
            self.assertTrue(study['causal_limits'])
            self.assertTrue(any(p.get('original_excerpt') for p in study['passages']))
            self.assertTrue(any(p.get('findings') for p in study['passages']))
            self.assertTrue(any(p.get('limits') for p in study['passages']))
        response = result.model_dump()
        self.assertNotIn('analysis', response)
        self.assertNotIn('interpretation_ids', response['report'])
        self.assertNotIn('interpretation_ids', response['report']['observations'][0])

    def test_fabricated_research_or_record_references_are_rejected(self):
        for field, value in [
            ('study_id', 'invented-paper'),
            ('passage_ids', ['invented-passage']),
            ('passage_ids', ['detachment-definition']),
            ('passage_ids', ['compassion-definition', 'compassion-definition']),
            ('evidence', [{'entry_id': 'missing', 'quote': '피곤했지만 졸지 않으려 노력한 나를 칭찬하고 싶다.'}]),
            ('evidence', [{'entry_id': '1', 'quote': '나는 회복되었다'}]),
        ]:
            with self.subTest(field=field, value=value):
                draft = self.draft()
                draft['analysis']['interpretations'][0][field] = value
                result, client = self.generate(draft, self.approved_review())
                self.assertEqual(result.content_policy, 'source-excerpts-v1')
                self.assertEqual(len(client.calls), 1)

    def test_research_evidence_cannot_clip_negation_condition_or_another_person(self):
        cases = (
            ('오늘은 노력한 나를 칭찬하고 싶지 않다.', '노력한 나를 칭찬하고 싶'),
            ('여유가 생기면 노력한 나를 칭찬하고 싶다.', '노력한 나를 칭찬하고 싶다.'),
            ('친구가 노력한 나를 칭찬하고 싶다고 말했다.', '노력한 나를 칭찬하고 싶'),
        )
        for text, clipped_quote in cases:
            with self.subTest(text=text):
                draft = self.draft()
                draft['analysis']['interpretations'][0]['evidence'][0]['quote'] = clipped_quote
                result, client = self.generate(draft, self.approved_review(), text=text)
                self.assertEqual(result.content_policy, 'source-excerpts-v1')
                self.assertEqual(result.report.opening_evidence_entry_ids, [])
                self.assertEqual(len(client.calls), 1)

    def test_research_evidence_can_quote_a_complete_sentence_within_a_longer_entry(self):
        text = '피곤했지만 졸지 않으려 노력한 나를 칭찬하고 싶다. 오늘은 여기까지만 적는다.'
        result, client = self.generate(self.draft(), self.approved_review(), text=text)
        self.assertEqual(result.content_policy, 'grounded-empathy-v1')
        self.assertEqual(len(client.calls), 2)

    def test_population_and_causal_review_failures_reject_unsupported_interpretations(self):
        cases = (
            ('study_applicability_respected', '학교 숙제를 마친 뒤에도 숙제 생각이 이어졌다.',
             'wendsche2017-detachment', 'detachment-outcomes',
             '직장인 집단에서 관찰된 거리두기의 관련성이 학생인 이 사용자에게도 똑같이 적용된다.'),
            ('causal_limits_respected', '피곤했지만 졸지 않으려 노력한 나를 칭찬하고 싶다.',
             'andersson2022-compassion', 'compassion-trial',
             '이 기록에서 스스로를 칭찬한 행동이 피로 감소의 원인임을 알 수 있다.'),
        )
        for field, text, study_id, passage_id, hypothesis in cases:
            for missing in (False, True):
                with self.subTest(field=field, missing=missing):
                    draft = self.draft()
                    interpretation = draft['analysis']['interpretations'][0]
                    interpretation.update(study_id=study_id, passage_ids=[passage_id], hypothesis=hypothesis)
                    interpretation['evidence'][0]['quote'] = text
                    verdict = self.approved_review()
                    if missing:
                        del verdict[field]
                    else:
                        verdict[field] = False
                    result, client = self.generate(draft, verdict, text=text)
                    self.assertEqual(len(client.calls), 2)
                    review_input = json.loads(client.calls[1]['messages'][1]['content'])
                    self.assertEqual(review_input['analysis']['interpretations'][0]['hypothesis'], hypothesis)
                    self.assertEqual(result.content_policy, 'source-excerpts-v1')
                    self.assertEqual(result.report.opening_evidence_entry_ids, [])

    def test_research_population_metadata_preserves_the_verified_study_scope(self):
        studies = {study['id']: study for study in research_context()['studies']}
        detachment = studies['wendsche2017-detachment']
        self.assertEqual(detachment['population'], {
            'group': 'employees', 'sample_size': 38124, 'independent_samples': 91,
        })
        compassion = studies['andersson2022-compassion']
        self.assertEqual(compassion['population'], {
            'group': 'employees', 'country': 'Sweden', 'organizations': 2,
            'sample_size': 49, 'women_percent': 96,
        })

    def test_narrative_must_link_to_matching_analysis_evidence(self):
        for change in ['missing_analysis', 'duplicate_analysis', 'missing_link', 'unknown_link', 'wrong_record']:
            with self.subTest(change=change):
                draft = self.draft()
                if change == 'missing_analysis':
                    draft.pop('analysis')
                elif change == 'duplicate_analysis':
                    draft['analysis']['interpretations'] *= 2
                elif change == 'missing_link':
                    draft['narrative']['opening'].pop('interpretation_ids')
                elif change == 'unknown_link':
                    draft['narrative']['opening']['interpretation_ids'] = ['invented']
                else:
                    draft['narrative']['opening']['evidence_entry_ids'] = ['2']
                result, client = self.generate(draft, self.approved_review())
                self.assertEqual(result.content_policy, 'source-excerpts-v1')
                self.assertEqual(len(client.calls), 1)

    def test_no_applicable_study_does_not_force_an_interpretation(self):
        draft = self.draft()
        draft['analysis'] = {'interpretations': [], 'insufficient_evidence_reason': '자료와 기록이 관련되지 않습니다.'}
        draft['narrative'] = None
        result, client = self.generate(draft, self.approved_review())
        self.assertEqual(result.content_policy, 'source-excerpts-v1')
        self.assertEqual(len(client.calls), 1)

    def test_missing_research_review_flag_is_rejected(self):
        verdict = self.approved_review()
        del verdict['research_grounded']
        result, _ = self.generate(self.draft(), verdict)
        self.assertEqual(result.content_policy, 'source-excerpts-v1')

    def test_context_budget_includes_research_and_review_analysis(self):
        from app.core.config import settings
        _, client = self.generate(self.draft(), self.approved_review())
        generated_size = len(client.calls[0]['messages'][1]['content'])
        review_size = len(client.calls[1]['messages'][1]['content'])
        self.assertGreater(review_size, generated_size)
        with patch.object(settings, 'MAX_REPORT_LLM_CONTEXT_CHARS', generated_size - 1):
            result, limited = self.generate(self.draft(), self.approved_review())
            self.assertEqual(result.generation_mode, 'fallback')
            self.assertEqual(limited.calls, [])
        with patch.object(settings, 'MAX_REPORT_LLM_CONTEXT_CHARS', generated_size):
            result, limited = self.generate(self.draft(), self.approved_review())
            self.assertEqual(result.content_policy, 'source-excerpts-v1')
            self.assertEqual(len(limited.calls), 1)

    def test_research_context_cannot_mutate_the_shared_library(self):
        library = research_context()
        library['studies'][0]['passages'].clear()
        self.assertTrue(research_context()['studies'][0]['passages'])
