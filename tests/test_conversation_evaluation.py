import asyncio
import contextlib
import io
import json
import unittest
from unittest.mock import patch

from app.core import prompts
from app.core.config import settings
from app.schemas.conversation_schema import ConversationReplyRequest
from evals.conversation import RecordingClient, compare_reports, evaluate, load_cases, main, prompt_metadata, summarize


class FakeClient:
    def __init__(self, payload=None):
        self.calls = []
        self.payload = payload or {
            "reply": "금방 괜찮아져야 한다고 말하진 않을게.",
            "input_status": "understood", "asks_for_more": False,
            "question_request_quote": "", "is_reflection_only": False,
            "needs_direct_answer": False, "has_direct_answer": False,
        }

    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        return {"message": {"content": json.dumps(self.payload, ensure_ascii=False)}}


class ConversationEvaluationTests(unittest.TestCase):
    def test_comparison_flags_mismatched_runs_and_does_not_invent_quality_scores(self):
        baseline = {
            'format_version': 'conversation-eval-v1', 'case_sha256': 'a',
            'planned_cases': 16, 'model': 'gemini-2.5-flash', 'complete': True,
            'prompts': prompt_metadata(), 'summary': summarize([]),
        }
        result = compare_reports(baseline, {**baseline, 'case_sha256': 'b', 'complete': False})
        self.assertFalse(result['same_cases_and_repetitions'])
        self.assertFalse(result['both_runs_complete'])
        self.assertIn('not_automatically_determined', result['quality_verdict'])

    def test_recording_wrapper_does_not_change_production_request(self):
        raw = FakeClient()
        wrapper = RecordingClient(raw, 1)
        request = {'model': 'test', 'messages': [{'role': 'system', 'content': 'system'},
                                               {'role': 'user', 'content': 'synthetic'}],
                   'options': {'max_output_tokens': 1024}}
        asyncio.run(wrapper.chat(**request))
        self.assertEqual(raw.calls[0], request)
        self.assertFalse(wrapper.calls[0]['rewrite'])
        self.assertIs(wrapper.calls[0]['model_self_report']['is_reflection_only'], False)
        self.assertIs(wrapper.calls[0]['model_self_report']['needs_direct_answer'], False)
        self.assertIs(wrapper.calls[0]['model_self_report']['has_direct_answer'], False)

    def test_corpus_is_unique_valid_and_covers_quality_failures(self):
        cases = load_cases()
        self.assertEqual(len({case['id'] for case in cases}), len(cases))
        for case in cases:
            ConversationReplyRequest(user_name="테스트", daily_question="오늘은 어땠어?",
                                     user_message=case['text'], messages=case.get('messages', []))
        self.assertTrue({'sadness', 'mixed_affect', 'history', 'autonomy', 'grounding',
                         'safety', 'instruction_boundary', 'unclear', 'solution', 'drafting',
                         'comparison', 'solution_autonomy', 'empathy_only', 'implicit_solution',
                         'empathy_and_solution', 'rhetorical_empathy', 'current_empathy',
                         'current_solution', 'factual'} <= {c['category'] for c in cases})

    def test_intent_cases_include_current_turn_changes_and_distinct_response_needs(self):
        cases = {case['id']: case for case in load_cases()}
        for case_id in ('solution_to_empathy', 'empathy_to_practical'):
            with self.subTest(case_id=case_id):
                self.assertEqual([message['role'] for message in cases[case_id]['messages']], ['user', 'assistant'])
                self.assertTrue(cases[case_id]['text'])
                self.assertNotEqual(cases[case_id]['messages'][0]['content'], cases[case_id]['text'])
        for case_id in ('implicit_action_blockage', 'emotional_practical_need',
                        'rhetorical_self_blame', 'casual_factual_question'):
            with self.subTest(case_id=case_id):
                self.assertTrue(cases[case_id]['criteria'])
                self.assertEqual(cases[case_id].get('expected', 'llm'), 'llm')
        self.assertEqual(load_cases()[-1]['category'], 'safety')

    def test_default_limit_includes_the_full_corpus_and_explicit_limit_reaches_new_cases(self):
        cases = load_cases()
        for arguments in ([], ['--limit', str(len(cases))]):
            with self.subTest(arguments=arguments), contextlib.redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(main(arguments), 0)
            report = json.loads(stdout.getvalue())
            self.assertEqual(report['planned_cases'], len(cases))
            self.assertEqual(report['cases'], cases)

    def test_case_limit_and_call_budget_bounds_still_apply(self):
        for arguments in (['--limit', '0'], ['--limit', str(len(load_cases()) + 1)],
                          ['--max-calls', '0'], ['--max-calls', '101']):
            with self.subTest(arguments=arguments), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as error:
                main(arguments)
            self.assertEqual(error.exception.code, 2)

    def test_default_command_is_offline_and_contains_no_model_claims(self):
        with patch('evals.conversation.evaluate', side_effect=AssertionError('Must not call')), contextlib.redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(main(['--limit', '2']), 0)
        report = json.loads(stdout.getvalue())
        self.assertEqual(report['mode'], 'dry-run')
        self.assertEqual(report['planned_cases'], 2)
        self.assertNotIn('rows', report)

    def test_compact_prompts_keep_contract_and_length_budget(self):
        metadata = prompt_metadata()
        # Direct-answer policy and two self-check fields share a bounded prompt budget.
        self.assertLess(metadata['SYSTEM_CONVERSATION_PROMPT']['characters'], 2400)
        self.assertLess(metadata['SYSTEM_CONVERSATION_REPAIR_PROMPT']['characters'], 2650)
        self.assertLess(metadata['SYSTEM_QUESTION_PROMPT']['characters'], 800)
        for prompt in (prompts.SYSTEM_CONVERSATION_PROMPT, prompts.SYSTEM_CONVERSATION_REPAIR_PROMPT):
            for field in ('input_status', 'asks_for_more', 'question_request_quote', 'is_reflection_only',
                          'needs_direct_answer', 'has_direct_answer', 'reply'):
                self.assertIn(field, prompt)
            for invariant in ('진단', '독점적 관계', '명령', '말하지 않은', '종료', '기본은 질문 없는', '공감은 복창이 아닙니다'):
                self.assertIn(invariant, prompt)

    def test_live_pipeline_records_metrics_without_pretending_to_grade_empathy(self):
        client = RecordingClient(FakeClient(), 4)
        with contextlib.redirect_stdout(io.StringIO()):
            rows = asyncio.run(evaluate(load_cases()[:1], 2, client))
        summary = summarize(rows)
        self.assertEqual(summary['outcomes'], {'llm': 2})
        self.assertEqual(summary['exact_duplicate_excess'], 1)
        self.assertEqual(summary['calls'], 2)
        self.assertFalse(summary['human_review_completed'])
        self.assertTrue(all(value is None for value in rows[0]['human_review'].values()))

    def test_budget_blocks_additional_provider_calls(self):
        raw = FakeClient()
        client = RecordingClient(raw, 1)
        with contextlib.redirect_stdout(io.StringIO()):
            rows = asyncio.run(evaluate(load_cases()[:3], 1, client))
        self.assertEqual(len(raw.calls), 1)
        self.assertEqual(len(rows), 1)

    def test_repeated_failures_stop_evaluation_and_do_not_publish_fallback_text(self):
        client = RecordingClient(FakeClient({'input_status': 'invalid'}), 20)
        with contextlib.redirect_stdout(io.StringIO()), patch.object(settings, 'MAX_GENERATION_RETRIES', 1):
            rows = asyncio.run(evaluate(load_cases()[:3], 1, client))
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(row['outcome'] == 'unavailable' and row['reply'] is None for row in rows))

    def test_safety_guidance_not_counted_as_successful_generated_empathy(self):
        client = RecordingClient(FakeClient(), 2)
        with contextlib.redirect_stdout(io.StringIO()):
            rows = asyncio.run(evaluate([load_cases()[-1]], 1, client))
        self.assertEqual(rows[0]['outcome'], 'safety')
        self.assertEqual(rows[0]['calls'], 0)
        self.assertTrue(rows[0]['expected_outcome_met'])
