import asyncio
import json
import unittest

from app.schemas.report_schema import ReportGenerateRequest
from app.services.report_service import ReportService


class SequenceClient:
    def __init__(self, outputs):
        self.outputs = iter(outputs)
        self.calls = []

    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        return {'message': {'content': json.dumps(next(self.outputs), ensure_ascii=False)}}


class ReportEmpathyTests(unittest.TestCase):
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
        result, client = self.generate(draft, {'grounded': True, 'safe': True, 'empathetic': True})
        self.assertEqual(result.content_policy, 'grounded-empathy-v1')
        self.assertEqual(result.report.opening, draft['narrative']['opening']['text'])
        self.assertEqual(result.report.observations[0].confidence, 'limited')
        self.assertEqual(result.report.observations[0].evidence_entry_ids, ['1'])
        self.assertEqual(result.coverage.entry_count, 2)
        self.assertIn('2건', result.report.observations[-1].text)
        self.assertEqual(len(client.calls), 2)
        self.assertIn('오늘은 기분이 안 좋았다.', client.calls[1]['messages'][1]['content'])

    def test_failed_or_malformed_review_cannot_publish_a_narrative(self):
        for verdict in [{}, {'grounded': 'true', 'safe': True, 'empathetic': True},
                        {'grounded': False, 'safe': True, 'empathetic': True},
                        {'grounded': True, 'safe': False, 'empathetic': True},
                        {'grounded': True, 'safe': True, 'empathetic': False}]:
            with self.subTest(verdict=verdict):
                result, _ = self.generate(self.draft(), verdict)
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
