"""Synthetic reviewer agreement for legacy policy/transport tests.

These fixtures deliberately agree with explicit draft flags; they do not test
semantic judgment. Independent, contradictory reviews are supplied explicitly
in test_conversation_request_review.py. Legacy client.calls records draft and
rewrite calls, while client.review_calls records the extra review calls.
"""
import json
from functools import wraps


def with_agreeing_reviews(chat):
    @wraps(chat)
    async def wrapped(self, **kwargs):
        if "[독립 대화 검토]" in kwargs["messages"][0]["content"]:
            if not hasattr(self, "review_calls"):
                self.review_calls = []
            self.review_calls.append(kwargs)
            draft = getattr(self, "_last_draft", {})
            needs = draft.get("needs_direct_answer")
            mode = "information" if needs is True else "empathy"
            if draft.get("input_status") == "unclear":
                mode = "unclear"
            if draft.get("input_status") != "unclear" and type(needs) is not bool:
                mode = None
            payload = {
                "response_mode": mode,
                "has_direct_answer": False if mode == "unclear" else draft.get("has_direct_answer"),
                "is_reflection_only": draft.get("is_reflection_only") is not False,
                "asks_for_more": False if mode == "unclear" else draft.get("asks_for_more"),
                "question_request_quote": "" if mode == "unclear" else draft.get("question_request_quote"),
            }
            return {"message": {"content": json.dumps(payload, ensure_ascii=False)}}
        response = await chat(self, **kwargs)
        try:
            raw = response["message"]["content"].strip()
            if raw.startswith("```"):
                raw = raw.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
            self._last_draft = json.loads(raw)
        except (ValueError, TypeError, KeyError):
            self._last_draft = {}
        return response
    return wrapped
