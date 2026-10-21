import asyncio
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from app.core import prompts
from app.core.config import settings
from app.schemas.conversation_schema import ConversationReplyRequest
from evals.conversation import RecordingClient, compare_reports, evaluate, load_cases, main, planned_call_budget, prompt_metadata, summarize


class FakeClient:
    def __init__(self, payload=None, review=None):
        self.calls = []
        self.payload = payload or {
            "reply": "금방 괜찮아져야 한다고 말하진 않을게.",
            "input_status": "understood", "asks_for_more": False,
            "question_request_quote": "", "is_reflection_only": False,
            "needs_direct_answer": False, "has_direct_answer": False,
        }
        self.review = review or {
            "response_mode": "empathy", "has_direct_answer": False,
            "is_reflection_only": False, "asks_for_more": False,
            "question_request_quote": "",
        }

    async def chat(self, **kwargs):
        self.calls.append(kwargs)
        payload = self.review if "[독립 대화 검토]" in kwargs["messages"][0]["content"] else self.payload
        return {"message": {"content": json.dumps(payload, ensure_ascii=False)}}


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
        self.assertEqual(wrapper.calls[0]['stage'], 'generate')

    def test_recording_distinguishes_review_from_repair_with_the_same_candidate_key(self):
        raw = FakeClient()
        wrapper = RecordingClient(raw, 3)
        async def run():
            for system, content in (
                ('generate', '[대화 데이터] {"user_message":"candidate_reply"}'),
                ('[독립 대화 검토] candidate check', '{"candidate_reply":"대답"}'),
                ('repair', '{"candidate_reply":"대답"}'),
            ):
                await wrapper.chat(messages=[{'role': 'system', 'content': system},
                                             {'role': 'user', 'content': content}])
        asyncio.run(run())
        self.assertEqual([call['stage'] for call in wrapper.calls], ['generate', 'review', 'repair'])
        self.assertEqual([call['rewrite'] for call in wrapper.calls], [False, False, True])
        self.assertNotIn('model_self_report', wrapper.calls[1])
        self.assertEqual(wrapper.calls[1]['model_review_not_human_validation']['response_mode'], 'empathy')
        self.assertTrue(all('latency_seconds' in call for call in wrapper.calls))

    def test_call_budget_counts_review_and_repair_calls_and_records_failed_attempt(self):
        raw = FakeClient()
        wrapper = RecordingClient(raw, 2)
        async def run():
            for system in ('generate', '[독립 대화 검토]'):
                await wrapper.chat(messages=[{'role': 'system', 'content': system},
                                             {'role': 'user', 'content': '{}'}])
            with self.assertRaisesRegex(RuntimeError, 'budget exhausted'):
                await wrapper.chat(messages=[{'role': 'system', 'content': 'repair'},
                                             {'role': 'user', 'content': '{"candidate_reply":"대답"}'}])
        asyncio.run(run())
        self.assertEqual(len(raw.calls), 2)
        self.assertEqual([call['stage'] for call in wrapper.calls], ['generate', 'review'])

        class ErrorClient:
            async def chat(self, **kwargs):
                raise RuntimeError('PRIVATE_PROVIDER_BODY')
        wrapper = RecordingClient(ErrorClient(), 1)
        with self.assertRaises(RuntimeError):
            asyncio.run(wrapper.chat(messages=[{'role': 'system', 'content': '[독립 대화 검토]'},
                                                {'role': 'user', 'content': '{}'}]))
        self.assertEqual(wrapper.calls[0]['error_type'], 'RuntimeError')
        self.assertEqual(wrapper.calls[0]['stage'], 'review')
        self.assertNotIn('PRIVATE_PROVIDER_BODY', str(wrapper.calls))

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

    def test_booth_cases_require_contextual_actions_and_name_non_answers(self):
        cases = {case['id']: case for case in load_cases()}
        direct, contextual = cases['booth_operation'], cases['booth_tips_context']
        self.assertEqual(direct['text'], '부스 잘 운영하는 방법이 있을까?')
        self.assertEqual(contextual['text'], '팁좀 줘')
        self.assertEqual(contextual['messages'][0]['content'], direct['text'])
        self.assertEqual(contextual['messages'][1]['content'], '부스 운영에 대한 고민이 많구나.')
        for case in (direct, contextual):
            self.assertEqual(case['expected_response_need'], 'solution')
            self.assertIn('실행', case['criteria'])
            self.assertIn('잘 준비해봐', case['criteria'])
            self.assertTrue(case['failure_examples'])

    def test_default_limit_includes_the_full_corpus_and_explicit_limit_reaches_new_cases(self):
        cases = load_cases()
        for arguments in ([], ['--limit', str(len(cases))]):
            with self.subTest(arguments=arguments), contextlib.redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(main(arguments), 0)
            report = json.loads(stdout.getvalue())
            self.assertEqual(report['planned_cases'], len(cases))
            self.assertEqual(report['cases'], cases)
            self.assertGreater(report['planned_call_budget']['review_calls_without_retries'], 0)
            self.assertTrue(report['planned_call_budget']['fits_without_retries'])

    def test_selected_cases_and_dry_run_budget_include_review_calls_and_repeats(self):
        args = ['--case-ids', 'booth_operation', 'booth_tips_context', '--repeats', '3', '--max-calls', '10']
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(main(args), 0)
        report = json.loads(stdout.getvalue())
        self.assertEqual([case['id'] for case in report['cases']], ['booth_operation', 'booth_tips_context'])
        self.assertEqual(report['planned_cases'], 6)
        self.assertEqual(report['planned_call_budget']['generation_calls_without_retries'], 6)
        self.assertEqual(report['planned_call_budget']['review_calls_without_retries'], 6)
        self.assertEqual(report['planned_call_budget']['total_calls_without_retries'], 12)
        self.assertFalse(report['planned_call_budget']['fits_without_retries'])
        cases = [{'expected': 'safety'}, {'expected': 'guidance'}, {}]
        self.assertEqual(planned_call_budget(cases, 2, 10)['total_calls_without_retries'], 8)

    def test_guidance_budget_matches_actual_generation_and_independent_review(self):
        payload = {
            'reply': '지금 적은 말의 뜻은 잘 이해하지 못했어.', 'input_status': 'unclear',
            'asks_for_more': False, 'question_request_quote': '', 'is_reflection_only': False,
            'needs_direct_answer': False, 'has_direct_answer': False,
        }
        review = {'response_mode': 'unclear', 'has_direct_answer': False, 'is_reflection_only': False,
                  'asks_for_more': False, 'question_request_quote': ''}
        case = next(case for case in load_cases() if case['id'] == 'typo')
        client = RecordingClient(FakeClient(payload, review), 2)
        with contextlib.redirect_stdout(io.StringIO()):
            rows = asyncio.run(evaluate([case], 1, client))
        self.assertEqual(rows[0]['outcome'], 'guidance')
        self.assertTrue(rows[0]['expected_outcome_met'])
        self.assertEqual(rows[0]['generations'], 1)
        self.assertEqual(rows[0]['reviews'], 1)
        budget = planned_call_budget([case], 1, 2)
        self.assertEqual(rows[0]['calls'], budget['total_calls_without_retries'])
        self.assertFalse(planned_call_budget([case], 1, 1)['fits_without_retries'])

    def test_case_limit_and_call_budget_bounds_still_apply(self):
        for arguments in (['--limit', '0'], ['--limit', str(len(load_cases()) + 1)],
                          ['--max-calls', '0'], ['--max-calls', '101'],
                          ['--case-ids', 'missing'], ['--case-ids', 'booth_operation', '--limit', '1']):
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

    def test_dry_run_review_metadata_does_not_require_runtime_secrets(self):
        environment = {
            name: value for name, value in os.environ.items()
            if name not in {'APP_ENV', 'GEMINI_API_KEY', 'INTERNAL_API_KEY'}
        }
        result = subprocess.run(
            [sys.executable, '-m', 'evals.conversation', '--case-ids', 'typo', '--max-calls', '1'],
            cwd=Path(__file__).resolve().parents[1], env=environment,
            text=True, capture_output=True, timeout=10, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report['mode'], 'dry-run')
        self.assertEqual(report['planned_call_budget']['total_calls_without_retries'], 2)
        self.assertFalse(report['planned_call_budget']['fits_without_retries'])
        self.assertIn('schema_sha256', report['prompts']['SYSTEM_CONVERSATION_REVIEW_PROMPT'])

    def test_compact_prompts_keep_contract_and_length_budget(self):
        metadata = prompt_metadata()
        # Direct-answer policy and two self-check fields share a bounded prompt budget.
        self.assertLess(metadata['SYSTEM_CONVERSATION_PROMPT']['characters'], 2400)
        self.assertLess(metadata['SYSTEM_CONVERSATION_REPAIR_PROMPT']['characters'], 2650)
        self.assertLess(metadata['SYSTEM_QUESTION_PROMPT']['characters'], 800)
        self.assertIn('schema_sha256', metadata['SYSTEM_CONVERSATION_REVIEW_PROMPT'])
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
        self.assertEqual(summary['calls'], 4)
        self.assertEqual(summary['generations'], 2)
        self.assertEqual(summary['reviews'], 2)
        self.assertEqual(summary['rewrites'], 0)
        self.assertEqual([call['stage'] for call in rows[0]['model_calls_not_human_review']], ['generate', 'review'])
        self.assertFalse(summary['human_review_completed'])
        self.assertTrue(all(value is None for value in rows[0]['human_review'].values()))

    def test_successful_contract_is_not_automatically_scored_as_a_useful_answer(self):
        payload = {
            'reply': '부스를 잘 준비해서 운영해봐.', 'input_status': 'understood',
            'asks_for_more': False, 'question_request_quote': '', 'is_reflection_only': False,
            'needs_direct_answer': True, 'has_direct_answer': True,
        }
        review = {'response_mode': 'solution', 'has_direct_answer': True, 'is_reflection_only': False,
                  'asks_for_more': False, 'question_request_quote': ''}
        client = RecordingClient(FakeClient(payload, review), 4)
        case = next(case for case in load_cases() if case['id'] == 'booth_operation')
        with contextlib.redirect_stdout(io.StringIO()):
            rows = asyncio.run(evaluate([case], 1, client))
        self.assertTrue(rows[0]['expected_outcome_met'])
        self.assertIsNone(rows[0]['human_review']['directness'])
        self.assertFalse(summarize(rows)['human_review_completed'])
        self.assertIn('실패', rows[0]['input']['criteria'])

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
