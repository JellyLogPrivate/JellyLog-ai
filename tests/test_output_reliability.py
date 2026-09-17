import unittest
import logging
from types import SimpleNamespace

from pydantic import ValidationError

from app.clients.gemini_client import _simplify_response_schema
from app.core.llm_errors import log_llm_failure
from app.schemas.report_schema import EmotionAnalysisEntry, EmpatheticReportDraft


class OutputReliabilityTests(unittest.TestCase):
    def test_schema_keeps_field_semantics(self):
        self.assertEqual(_simplify_response_schema({
            'type': 'number', 'description': 'uncalibrated model confidence',
        }), {'type': 'number', 'description': 'uncalibrated model confidence'})

    def test_failure_logs_exclude_provider_body_and_traceback(self):
        for attribute in ('code', 'status_code', 'response'):
            error = RuntimeError('PRIVATE_USER_TEXT API_KEY_SECRET')
            setattr(error, attribute, SimpleNamespace(status_code=429)
                    if attribute == 'response' else 429)
            logger = logging.getLogger('test.safe_llm_error')
            with self.assertLogs(logger, level='WARNING') as captured:
                log_llm_failure(logger, 'Conversation LLM', 2, error)
            output = '\n'.join(captured.output)
            self.assertIn('http_status=429', output)
            self.assertIn('error_type=RuntimeError', output)
            self.assertNotIn('PRIVATE_USER_TEXT', output)
            self.assertNotIn('API_KEY_SECRET', output)
            self.assertIsNone(captured.records[0].exc_info)

    def test_optional_research_narrative_stays_nullable_on_wire(self):
        original = EmpatheticReportDraft.model_json_schema()
        result = _simplify_response_schema(original)
        for field in ('analysis', 'narrative'):
            self.assertIn({'type': 'null'}, result['properties'][field]['anyOf'])

    def test_booleans_and_strings_are_not_emotion_scores(self):
        valid = dict(id='1', analysis_status='analyzable', fatigue=0.2, stress=0,
                     anxiety=0, low_mood=0, positive_affect=0, self_compassion=0,
                     confidence=0.5, keywords=[])
        for value in (True, False, '0.8', '0', float('nan'), float('inf')):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                EmotionAnalysisEntry.model_validate({**valid, 'fatigue': value})

    def test_integer_scores_remain_valid(self):
        result = EmotionAnalysisEntry.model_validate(dict(
            id='1', analysis_status='analyzable', fatigue=1, stress=0, anxiety=0,
            low_mood=0, positive_affect=0, self_compassion=0, confidence=1, keywords=[],
        ))
        self.assertEqual(result.fatigue, 1)
