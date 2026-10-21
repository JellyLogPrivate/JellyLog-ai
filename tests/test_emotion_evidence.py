import asyncio
from copy import deepcopy
import json
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.prompts import SYSTEM_EMOTION_ANALYSIS_PROMPT, SYSTEM_EMOTION_EVIDENCE_REVIEW_PROMPT
from app.main import app
from app.schemas.report_schema import EmotionAnalysisData, EmotionAnalysisRequest
from app.services.analysis_evidence import evidence_context
from app.services.emotion_evidence import DIMENSIONS, apply_evidence_review
from app.services.report_service import EmotionAnalysisUnavailable, ReportService


def estimate(entry_id='1', *, status='analyzable', **strengths):
    return {
        'id': entry_id, 'analysis_status': status, 'keywords': [],
        **{dimension: None if status == 'insufficient_context' else 0 for dimension in DIMENSIONS},
        'confidence': None if status == 'insufficient_context' else 0.83,
        **strengths,
    }


def reviewed(entry_id='1', *, grounded=True, evidence=None):
    return {'id': entry_id, 'grounded': grounded, 'evidence': evidence or []}


def quote(dimension, text):
    return {'dimension': dimension, 'quote': text}


class SequenceClient:
    def __init__(self, *outputs):
        self.outputs = list(outputs)
        self.calls = []

    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        output = self.outputs[len(self.calls) - 1]
        if isinstance(output, Exception):
            raise output
        return {'message': {'content': output if isinstance(output, str) else json.dumps(output, ensure_ascii=False)}}


class EmotionEvidenceTests(unittest.TestCase):
    def request(self, text='오늘 피곤했어.'):
        return EmotionAnalysisRequest(entries=[{'id': '1', 'text': text}])

    def generate(self, client, request=None):
        return asyncio.run(ReportService(client, asyncio.Semaphore(1)).analyze_emotions(request or self.request()))

    def assert_abstention(self, entry):
        self.assertEqual(entry.analysis_status, 'insufficient_context')
        self.assertEqual(entry.keywords, [])
        for field in (*DIMENSIONS, 'confidence'):
            self.assertIsNone(getattr(entry, field), field)

    def test_independent_review_preserves_mixed_emotions_and_uncalibrated_estimates(self):
        text = '피곤했지만 합격해서 기뻤다.'
        candidate = estimate(fatigue=0.7, positive_affect=0.8, keywords=[text])
        client = SequenceClient(
            {'entries': [candidate]},
            {'entries': [reviewed(evidence=[quote('fatigue', text), quote('positive_affect', text)])]},
        )
        result = self.generate(client, self.request(text))
        self.assertEqual(result.entries[0].model_dump(), candidate)
        self.assertEqual(len(client.calls), 2)
        self.assertEqual(client.calls[0]['messages'][0]['content'], SYSTEM_EMOTION_ANALYSIS_PROMPT)
        self.assertEqual(client.calls[1]['messages'][0]['content'], SYSTEM_EMOTION_EVIDENCE_REVIEW_PROMPT)
        review_context = json.loads(client.calls[1]['messages'][1]['content'])
        self.assertEqual(review_context['research_library'], evidence_context('emotion'))
        self.assertEqual(review_context['candidate_analysis']['entries'], [candidate])
        self.assertEqual(review_context['entries'], [{'id': '1', 'text': text}])

    def test_two_character_emotions_keep_supported_estimates(self):
        for text, dimension in (('슬퍼', 'low_mood'), ('기뻐', 'positive_affect'), ('불안', 'anxiety')):
            with self.subTest(text=text, dimension=dimension):
                candidate = estimate(**{dimension: 0.7}, keywords=[text])
                client = SequenceClient(
                    {'entries': [candidate]},
                    {'entries': [reviewed(evidence=[quote(dimension, text)])]},
                )
                result = self.generate(client, self.request(text))
                self.assertEqual(result.entries[0].model_dump(), candidate)
                self.assertEqual(result.entries[0].analysis_status, 'analyzable')
                self.assertEqual(len(client.calls), 2)

    def test_short_quotes_still_require_the_whole_source_and_semantic_approval(self):
        for text, evidence, grounded in (
            ('불안하지 않아.', '불안', True),
            ('불안', '불안', False),
            ('불안', '', True),
        ):
            with self.subTest(text=text, evidence=evidence, grounded=grounded):
                client = SequenceClient(
                    {'entries': [estimate(anxiety=0.7)]},
                    {'entries': [reviewed(grounded=grounded, evidence=[quote('anxiety', evidence)])]},
                )
                result = self.generate(client, self.request(text))
                self.assert_abstention(result.entries[0])
                self.assertEqual(len(client.calls), 2)

    def test_negation_clipping_or_missing_evidence_abstains_instead_of_publishing_scores(self):
        text = '오늘 피곤하지 않았다.'
        for evidence in ([], [quote('fatigue', '오늘 피곤하지')], [quote('fatigue', '나는 피곤했다.')]):
            with self.subTest(evidence=evidence):
                client = SequenceClient(
                    {'entries': [estimate(fatigue=0.9, keywords=[text])]},
                    {'entries': [reviewed(evidence=evidence)]},
                )
                result = self.generate(client, self.request(text))
                self.assert_abstention(result.entries[0])
                self.assertEqual(len(client.calls), 2)

    def test_reviewer_can_reject_third_party_emotion_even_when_quote_is_exact(self):
        text = '친구가 슬프다고 말했다.'
        client = SequenceClient(
            {'entries': [estimate(low_mood=0.9, keywords=[text])]},
            {'entries': [reviewed(grounded=False, evidence=[quote('low_mood', text)])]},
        )
        result = self.generate(client, self.request(text))
        self.assert_abstention(result.entries[0])
        self.assertEqual(result.safety_level, 'normal')

    def test_every_nonzero_dimension_needs_evidence_and_a_zero_does_not(self):
        text = '피곤했지만 합격해서 기뻤다.'
        data = EmotionAnalysisData(entries=[estimate(fatigue=0.7, positive_affect=0.8)])
        raw = json.dumps({'entries': [reviewed(evidence=[quote('fatigue', text)])]})
        result = apply_evidence_review(data, {'1': text}, raw)
        self.assert_abstention(result.entries[0])
        self.assertEqual(data.entries[0].fatigue, 0.7)
        zero_data = EmotionAnalysisData(entries=[estimate()])
        result = apply_evidence_review(zero_data, {'1': text}, json.dumps({'entries': [reviewed()]}))
        self.assertEqual(result.entries[0].analysis_status, 'analyzable')
        self.assertEqual(result.entries[0].stress, 0)

    def test_partial_review_abstention_preserves_supported_records_and_input_order(self):
        request = EmotionAnalysisRequest(entries=[
            {'id': '1', 'text': '오늘 피곤했어.'},
            {'id': '2', 'text': '친구가 슬프다고 말했다.'},
            {'id': '3', 'text': 'ㅁㄴㅇㄹㅁㄴㅇㄹ'},
        ])
        client = SequenceClient(
            {'entries': [estimate(fatigue=0.6), estimate('2', low_mood=0.8), estimate('3', status='insufficient_context')]},
            {'entries': [reviewed('3', grounded=False), reviewed('2', grounded=False),
                         reviewed(evidence=[quote('fatigue', '오늘 피곤했어.')])]},
        )
        result = self.generate(client, request)
        self.assertEqual([entry.id for entry in result.entries], ['1', '2', '3'])
        self.assertEqual(result.entries[0].fatigue, 0.6)
        self.assert_abstention(result.entries[1])
        self.assert_abstention(result.entries[2])

    def test_preexisting_insufficient_rows_skip_the_additional_review(self):
        client = SequenceClient({'entries': [estimate(status='insufficient_context')]})
        result = self.generate(client, self.request('ㅁㄴㅇㄹㅁㄴㅇㄹ'))
        self.assert_abstention(result.entries[0])
        self.assertEqual(len(client.calls), 1)

    def test_malformed_review_is_unavailable_and_does_not_claim_insufficient_input(self):
        variants = [
            'not JSON', {}, {'entries': []}, {'entries': {}},
            {'entries': [reviewed('missing')]},
            {'entries': [{'id': '1', 'evidence': []}]},
            {'entries': [{'id': '1', 'grounded': True}]},
            {'entries': [reviewed(grounded='true')]},
            {'entries': [reviewed(grounded=1)]},
            {'entries': [reviewed(grounded=None)]},
            {'entries': [{'id': '1', 'grounded': True, 'evidence': {}}]},
            {'entries': [reviewed(evidence=[{'dimension': 'fatigue'}])]},
            {'entries': [reviewed(evidence=[quote('confidence', '오늘 피곤했어.')])]},
            {'entries': [reviewed(evidence=[quote('fatigue', 123)])]},
        ]
        for review in variants:
            with self.subTest(review=review), patch.object(settings, 'MAX_REPORT_GENERATION_RETRIES', 1):
                client = SequenceClient({'entries': [estimate(fatigue=0.6)]}, review)
                with self.assertRaises(EmotionAnalysisUnavailable):
                    self.generate(client)
                self.assertEqual(len(client.calls), 2)

    def test_duplicate_review_ids_cannot_hide_an_unreviewed_record(self):
        data = EmotionAnalysisData(entries=[estimate(fatigue=0.6), estimate('2', fatigue=0.6)])
        row = reviewed(evidence=[quote('fatigue', '오늘 피곤했어.')])
        result = apply_evidence_review(
            data, {'1': '오늘 피곤했어.', '2': '오늘 피곤했어.'},
            json.dumps({'entries': [row, deepcopy(row)]}),
        )
        self.assertIsNone(result)

    def test_invalid_review_retries_generation_and_review_before_returning_estimates(self):
        candidate = {'entries': [estimate(fatigue=0.6)]}
        client = SequenceClient(candidate, {'entries': []}, candidate,
                                {'entries': [reviewed(evidence=[quote('fatigue', '오늘 피곤했어.')])]})
        with patch.object(settings, 'MAX_REPORT_GENERATION_RETRIES', 2):
            result = self.generate(client)
        self.assertEqual(result.entries[0].fatigue, 0.6)
        self.assertEqual(len(client.calls), 4)
        self.assertEqual([call['messages'][0]['content'] for call in client.calls], [
            SYSTEM_EMOTION_ANALYSIS_PROMPT, SYSTEM_EMOTION_EVIDENCE_REVIEW_PROMPT,
            SYSTEM_EMOTION_ANALYSIS_PROMPT, SYSTEM_EMOTION_EVIDENCE_REVIEW_PROMPT,
        ])

    def test_analysis_and_review_share_the_callers_deadline(self):
        async def run():
            deadline = asyncio.get_running_loop().time() + 1
            candidate = json.dumps({'entries': [estimate(fatigue=0.6)]})
            review = json.dumps({'entries': [reviewed(evidence=[quote('fatigue', '오늘 피곤했어.')])]})
            with (
                patch('app.services.report_service.call_llm', AsyncMock(return_value=candidate)) as generation,
                patch('app.services.emotion_evidence.call_llm', AsyncMock(return_value=review)) as verification,
            ):
                await ReportService(object(), asyncio.Semaphore(1)).analyze_emotions(self.request(), deadline=deadline)
                self.assertEqual(generation.call_args.kwargs['deadline'], deadline)
                self.assertEqual(verification.call_args.kwargs['deadline'], deadline)
        asyncio.run(run())

    def test_review_timeout_exhausts_shared_budget_and_keeps_failure_distinct_from_abstention(self):
        class SlowReviewClient:
            def __init__(self):
                self.calls = []
                self.review_cancelled = False

            async def chat(inner, **kwargs):
                inner.calls.append(kwargs)
                if kwargs['messages'][0]['content'] == SYSTEM_EMOTION_EVIDENCE_REVIEW_PROMPT:
                    try:
                        await asyncio.sleep(1)
                    finally:
                        inner.review_cancelled = True
                return {'message': {'content': json.dumps({'entries': [estimate(fatigue=0.6)]})}}

        client = SlowReviewClient()
        with patch.object(settings, 'REPORT_REQUEST_TIMEOUT_SECONDS', 0.02), patch.object(settings, 'MAX_REPORT_GENERATION_RETRIES', 3):
            with self.assertRaises(EmotionAnalysisUnavailable):
                self.generate(client)
        self.assertEqual(len(client.calls), 2)
        self.assertTrue(client.review_cancelled)

    def test_each_batch_is_reviewed_before_its_rows_are_returned(self):
        entries = [{'id': str(index), 'text': '오늘 피곤했어.'} for index in range(1, 17)]
        client = SequenceClient(
            {'entries': [estimate(str(index), fatigue=0.6) for index in range(1, 16)]},
            {'entries': [reviewed(str(index), evidence=[quote('fatigue', '오늘 피곤했어.')]) for index in range(1, 16)]},
            {'entries': [estimate('16', fatigue=0.9)]},
            {'entries': [reviewed('16', grounded=False)]},
        )
        result = self.generate(client, EmotionAnalysisRequest(entries=entries))
        self.assertEqual(len(client.calls), 4)
        self.assertEqual([entry.id for entry in result.entries], [entry['id'] for entry in entries])
        self.assertTrue(all(entry.fatigue == 0.6 for entry in result.entries[:15]))
        self.assert_abstention(result.entries[-1])
        self.assertEqual(len(json.loads(client.calls[1]['messages'][1]['content'])['entries']), 15)
        self.assertEqual(len(json.loads(client.calls[3]['messages'][1]['content'])['entries']), 1)

    def test_review_failure_returns_existing_502_and_internal_evidence_is_not_exposed(self):
        payload = self.request().model_dump()
        for review, expected_status in (
            ({'entries': [reviewed(evidence=[quote('fatigue', '오늘 피곤했어.')])]}, 200),
            ({'entries': [reviewed(grounded=False)]}, 200),
            ({'entries': []}, 502),
        ):
            with self.subTest(expected_status=expected_status), patch.object(settings, 'MAX_REPORT_GENERATION_RETRIES', 1):
                client = SequenceClient({'entries': [estimate(fatigue=0.6)]}, review)
                with TestClient(app) as http:
                    http.app.state.report_service = ReportService(client, asyncio.Semaphore(1))
                    response = http.post('/api/v1/reports/emotion-analysis', json=payload)
                self.assertEqual(response.status_code, expected_status, response.text)
                if expected_status == 200:
                    row = response.json()['data']['entries'][0]
                    self.assertNotIn('grounded', row)
                    self.assertNotIn('evidence', row)
                    self.assertNotIn('candidate_analysis', response.json()['data'])
                    if not review['entries'][0]['grounded']:
                        self.assertEqual(row['analysis_status'], 'insufficient_context')
                        self.assertIsNone(row['confidence'])
                else:
                    self.assertNotIn('data', response.json())


if __name__ == '__main__':
    unittest.main()
