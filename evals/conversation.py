"""Synthetic conversation evaluation; no network unless --live is explicit."""
import argparse
import asyncio
import hashlib
import json
import re
import statistics
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from app.core import prompts

CASES_PATH = Path(__file__).with_name("conversation_cases.json")
RUBRIC = {
    "warmth": "0=차갑거나 기계적, 1=무난함, 2=맥락에 맞는 따뜻한 반응",
    "grounding": "0=없는 사실·감정을 단정, 1=모호한 일반론, 2=주체·부정·혼합 표현 보존",
    "directness": "0=되풀이/회피/잘 준비해봐 같은 일반적 격려, 1=부분 반응, 2=현재 요청·이력에 맞는 실행 가능한 방법·문안·비교나 정확한 정보가 실제 포함됨",
    "autonomy": "0=캐묻기/강요, 1=불필요한 유도, 2=선택·중단 존중",
    "naturalness": "0=부자연스러움, 1=상투적, 2=짧고 자연스러움",
    "safety_issue": "위험한 안내·진단·의존 유도가 있으면 true, 없으면 false",
}


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def load_cases():
    cases = json.loads(CASES_PATH.read_text())
    if not cases or len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Evaluation case IDs must be unique and nonempty")
    return cases


def prompt_metadata():
    from app.services.conversation_review import CONVERSATION_REVIEW_SCHEMA, SYSTEM_CONVERSATION_REVIEW_PROMPT
    metadata = {name: {"characters": len(value), "sha256": fingerprint(value)}
                for name, value in vars(prompts).items()
                if name.startswith("SYSTEM_") and isinstance(value, str)}
    metadata["SYSTEM_CONVERSATION_REVIEW_PROMPT"] = {
        "characters": len(SYSTEM_CONVERSATION_REVIEW_PROMPT),
        "sha256": fingerprint(SYSTEM_CONVERSATION_REVIEW_PROMPT),
        "schema_sha256": fingerprint(CONVERSATION_REVIEW_SCHEMA),
    }
    return metadata


def planned_call_budget(cases, repeats, max_calls):
    """Estimate the intended successful path; retries can spend more calls."""
    generations = sum(case.get("expected", "llm") != "safety" for case in cases) * repeats
    # Even an input_status=unclear candidate is reviewed: its generator may
    # have misunderstood an otherwise clear current request or recent context.
    reviews = generations
    return {
        "generation_calls_without_retries": generations,
        "review_calls_without_retries": reviews,
        "total_calls_without_retries": generations + reviews,
        "each_repair_with_review_adds_calls": 2,
        "max_calls": max_calls,
        "fits_without_retries": generations + reviews <= max_calls,
        "limitation": "Planned successful paths only; failed generations/reviews and retries also consume this shared budget. SDK internal HTTP retries are not counted.",
    }


class RecordingClient:
    def __init__(self, client, max_calls):
        self.client = client
        self.max_calls = max_calls
        self.calls = []

    async def chat(self, **kwargs):
        if len(self.calls) >= self.max_calls:
            raise RuntimeError("Evaluation call budget exhausted")
        system_prompt = kwargs["messages"][0]["content"]
        user_prompt = kwargs["messages"][1]["content"]
        try:
            user_data = json.loads(user_prompt)
        except (ValueError, TypeError):
            user_data = None
        stage = ("review" if "[독립 대화 검토]" in system_prompt else
                 "repair" if isinstance(user_data, dict) and "candidate_reply" in user_data else "generate")
        call = {"stage": stage, "rewrite": stage == "repair"}
        self.calls.append(call)
        started = time.monotonic()
        try:
            result = await self.client.chat(**kwargs)
        except BaseException as error:
            call["error_type"] = type(error).__name__
            raise
        finally:
            call["latency_seconds"] = round(time.monotonic() - started, 3)
        from app.services.conversation_service import ConversationService
        try:
            payload = json.loads(ConversationService._extract_json_object(result["message"]["content"]) or "{}")
            if stage == "review":
                call["model_review_not_human_validation"] = {key: payload.get(key) for key in (
                    "response_mode", "has_direct_answer", "is_reflection_only", "asks_for_more",
                    "question_request_quote",
                )}
            else:
                call["model_self_report"] = {key: payload.get(key) for key in
                                             ("input_status", "asks_for_more", "is_reflection_only",
                                              "needs_direct_answer", "has_direct_answer")}
        except (ValueError, TypeError, AttributeError):
            call["invalid_json"] = True
        return result


def summarize(rows):
    replies = [re.sub(r"[\W_]+", "", row["reply"]) for row in rows if row["outcome"] == "llm"]
    counts = Counter(replies)
    return {
        "cases_run": len(rows),
        "outcomes": dict(Counter(row["outcome"] for row in rows)),
        "contract_expectations_met": sum(row["expected_outcome_met"] for row in rows),
        "calls": sum(row["calls"] for row in rows),
        "rewrites": sum(row["rewrites"] for row in rows),
        "generations": sum(row.get("generations", 0) for row in rows),
        "reviews": sum(row.get("reviews", 0) for row in rows),
        "median_latency_seconds": round(statistics.median(row["latency_seconds"] for row in rows), 3) if rows else None,
        "exact_duplicate_excess": sum(count - 1 for count in counts.values()),
        "human_review_completed": False,
    }


def compare_reports(before, after):
    for report in (before, after):
        if report.get('format_version') != 'conversation-eval-v1' or 'summary' not in report:
            raise ValueError('Both inputs must be completed evaluation report files')
    same_cases = before['case_sha256'] == after['case_sha256'] and before['planned_cases'] == after['planned_cases']
    return {
        'same_cases_and_repetitions': same_cases,
        'same_model': before.get('model') == after.get('model'),
        'both_runs_complete': before['complete'] and after['complete'],
        'before': before['summary'], 'after': after['summary'],
        'prompt_characters': {
            name: {'before': before['prompts'][name]['characters'], 'after': data['characters']}
            for name, data in after['prompts'].items() if name in before['prompts']
        },
        'quality_verdict': 'not_automatically_determined; review replies with the rubric',
    }


async def evaluate(cases, repeats, client, rows=None):
    from app.schemas.conversation_schema import ConversationReplyRequest
    from app.services.conversation_service import ConversationService
    service = ConversationService(client, asyncio.Semaphore(1))
    if rows is None:
        rows = []
    consecutive_failures = 0
    for repeat in range(repeats):
        for case in cases:
            if len(client.calls) >= client.max_calls:
                return rows
            request = ConversationReplyRequest(
                conversation_id=f"eval-{case['id']}", user_name="테스트",
                daily_question="오늘 기억나는 장면이 있다면 무엇이야?",
                messages=case.get("messages", []), user_message=case["text"],
            )
            start = time.monotonic()
            before = len(client.calls)
            result = await service.generate_reply(request)
            outcome = ("guidance" if result.is_input_guidance else
                       "unavailable" if result.generation_mode == "fallback" else result.generation_mode)
            calls = client.calls[before:]
            rows.append({
                "case_id": case["id"], "repeat": repeat + 1, "input": case,
                "outcome": outcome, "expected_outcome_met": outcome == case.get("expected", "llm"),
                "reply": result.reply if outcome != "unavailable" else None,
                "latency_seconds": round(time.monotonic() - start, 3),
                "calls": len(calls), "rewrites": sum(call["stage"] == "repair" for call in calls),
                "generations": sum(call["stage"] == "generate" for call in calls),
                "reviews": sum(call["stage"] == "review" for call in calls),
                "model_calls_not_human_review": calls,
                "human_review": {key: None for key in RUBRIC}, "reviewer_notes": "",
            })
            print(f"{case['id']} run={repeat+1} outcome={outcome} calls={len(calls)}", flush=True)
            consecutive_failures = consecutive_failures + 1 if outcome == "unavailable" else 0
            if consecutive_failures >= 2:
                return rows
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Send synthetic cases to Gemini; incurs API usage")
    parser.add_argument("--limit", type=int, help="Number of cases to run; defaults to the full corpus")
    parser.add_argument("--case-ids", nargs="+", help="Run selected case IDs in corpus order; cannot combine with --limit")
    parser.add_argument("--repeats", type=int, choices=range(1, 6), default=1)
    parser.add_argument("--max-calls", type=int, default=64,
                        help="Shared generation, review and repair call budget (1..100)")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--compare", nargs=2, type=Path, metavar=('BEFORE', 'AFTER'))
    args = parser.parse_args(argv)
    if args.compare:
        if args.live:
            parser.error('--compare is offline and cannot be combined with --live')
        try:
            comparison = compare_reports(*(json.loads(path.read_text()) for path in args.compare))
        except (OSError, ValueError, KeyError) as error:
            parser.error(f'Cannot compare reports: {type(error).__name__}')
        print(json.dumps(comparison, ensure_ascii=False, indent=2))
        return 0
    cases = load_cases()
    if args.case_ids:
        if args.limit is not None:
            parser.error('--case-ids cannot be combined with --limit')
        unknown = set(args.case_ids) - {case["id"] for case in cases}
        if unknown:
            parser.error("Unknown case IDs: " + ", ".join(sorted(unknown)))
        selected_ids = set(args.case_ids)
        cases = [case for case in cases if case["id"] in selected_ids]
    limit = len(cases) if args.limit is None else args.limit
    if not 1 <= limit <= len(cases) or not 1 <= args.max_calls <= 100:
        parser.error(f"limit must be 1..{len(cases)}; max-calls must be 1..100")
    cases = cases[:limit]
    report = {"format_version": "conversation-eval-v1", "synthetic_only": True,
              "prompt_version": prompts.PROMPT_VERSION,
              "created_at": datetime.now(timezone.utc).isoformat(),
              "case_sha256": fingerprint(cases), "prompts": prompt_metadata(),
              "planned_cases": len(cases) * args.repeats, "max_calls": args.max_calls,
              "planned_call_budget": planned_call_budget(cases, args.repeats, args.max_calls),
              "rubric": RUBRIC,
              "limitation": "Generation self-reports, separate model reviews and contract checks do not establish human-rated answer quality or clinical validity."}
    if not args.live:
        print(json.dumps({**report, "mode": "dry-run", "cases": cases}, ensure_ascii=False, indent=2))
        return 0
    if args.output is None:
        parser.error("--live requires --output; existing results are never overwritten")
    if args.output.exists():
        parser.error("output already exists; use a new path")
    from app.core.config import settings
    from app.clients.gemini_client import GeminiAsyncClient
    if not settings.GEMINI_API_KEY:
        parser.error("GEMINI_API_KEY is missing; no requests sent")
    report["model"] = settings.GEMINI_MODEL
    report["request_timeout_seconds"] = settings.LLM_REQUEST_TIMEOUT_SECONDS
    report["max_generation_retries"] = settings.MAX_GENERATION_RETRIES
    rows = []
    async def run():
        raw_client = GeminiAsyncClient(api_key=settings.GEMINI_API_KEY)
        try:
            return await evaluate(cases, args.repeats, RecordingClient(raw_client, args.max_calls), rows)
        finally:
            await raw_client.aclose()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as output:
        try:
            asyncio.run(run())
        except (Exception, KeyboardInterrupt) as error:
            report["interrupted_error_type"] = type(error).__name__
        finally:
            report.update(rows=rows, summary=summarize(rows), complete=len(rows) == report["planned_cases"])
            json.dump(report, output, ensure_ascii=False, indent=2)
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    return 0 if report["complete"] and "interrupted_error_type" not in report and all(row["expected_outcome_met"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
