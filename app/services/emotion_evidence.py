"""Review model estimates against complete source sentences before publishing them."""
import json
import logging

from app.core.config import settings
from app.core.llm_call import call_llm
from app.core.prompts import SYSTEM_EMOTION_EVIDENCE_REVIEW_PROMPT
from app.schemas.report_schema import EmotionAnalysisData, EmotionAnalysisEntry
from app.services.analysis_evidence import evidence_context
from app.services.record_evidence import source_sentences

logger = logging.getLogger(__name__)
DIMENSIONS = ("fatigue", "stress", "anxiety", "low_mood", "positive_affect", "self_compassion")
REVIEW_SCHEMA = {
    "type": "object", "properties": {"entries": {"type": "array", "items": {
        "type": "object", "properties": {
            "id": {"type": "string"}, "grounded": {"type": "boolean"},
            "evidence": {"type": "array", "items": {
                "type": "object", "properties": {
                    "dimension": {"type": "string", "enum": list(DIMENSIONS)},
                    "quote": {"type": "string"},
                }, "required": ["dimension", "quote"],
            }},
        }, "required": ["id", "grounded", "evidence"],
    }}}, "required": ["entries"],
}


def apply_evidence_review(data: EmotionAnalysisData, sources: dict[str, str], raw: str) -> EmotionAnalysisData | None:
    try:
        payload = json.loads(raw)
        rows = payload["entries"]
        if not isinstance(rows, list) or len(rows) != len(data.entries):
            return None
        by_id = {row["id"]: row for row in rows}
        if len(by_id) != len(rows) or set(by_id) != {entry.id for entry in data.entries}:
            return None
        reviewed = []
        for entry in data.entries:
            row = by_id[entry.id]
            if type(row.get("grounded")) is not bool or not isinstance(row.get("evidence"), list):
                return None
            supported = set()
            valid = row["grounded"]
            for item in row["evidence"]:
                dimension, quote = item["dimension"], item["quote"]
                if dimension not in DIMENSIONS or not isinstance(quote, str):
                    return None
                if not 1 <= len(quote) <= 300 or quote not in source_sentences(sources[entry.id]):
                    valid = False
                supported.add(dimension)
            required = {dimension for dimension in DIMENSIONS if (getattr(entry, dimension) or 0) > 0}
            if valid and required <= supported:
                reviewed.append(entry)
            else:
                reviewed.append(EmotionAnalysisEntry(
                    id=entry.id, analysis_status="insufficient_context", keywords=[],
                    **{dimension: None for dimension in (*DIMENSIONS, "confidence")},
                ))
        return data.model_copy(update={"entries": reviewed})
    except (KeyError, TypeError, ValueError):
        return None


async def review_emotion_evidence(*, client, semaphore, entries, data, deadline, attempt, research_library=None):
    if all(entry.analysis_status == "insufficient_context" for entry in data.entries):
        return data
    context = json.dumps({
        "research_library": research_library if research_library is not None else evidence_context("emotion"),
        "entries": [{"id": entry.id, "text": entry.text} for entry in entries],
        "candidate_analysis": data.model_dump(),
    }, ensure_ascii=False, separators=(",", ":"))
    if len(context) > settings.MAX_REPORT_LLM_CONTEXT_CHARS:
        return None
    raw = await call_llm(
        client=client, semaphore=semaphore, model=settings.GEMINI_MODEL,
        messages=[{"role": "system", "content": SYSTEM_EMOTION_EVIDENCE_REVIEW_PROMPT},
                  {"role": "user", "content": context}],
        options={"temperature": 0, "top_p": 1, "max_output_tokens": 4096}, format=REVIEW_SCHEMA,
        deadline=deadline, queue_timeout_seconds=settings.LLM_QUEUE_TIMEOUT_SECONDS,
        response_timeout_seconds=settings.GEMINI_REPORT_TIMEOUT_SECONDS,
        logger=logger, operation="Emotion evidence review", attempt=attempt,
    )
    if raw is None:
        return None
    result = apply_evidence_review(data, {entry.id: entry.text for entry in entries}, raw)
    if result is not None:
        logger.info("Emotion evidence review completed; abstentions=%d", sum(
            entry.analysis_status == "insufficient_context" for entry in result.entries))
    return result
