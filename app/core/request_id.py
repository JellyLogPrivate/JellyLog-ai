from __future__ import annotations

import json
import logging
import re
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

ASGIApp = Callable[
    [
        dict[str, Any],
        Callable[[], Awaitable[dict[str, Any]]],
        Callable[[dict[str, Any]], Awaitable[None]],
    ],
    Awaitable[None],
]

_REQUEST_ID_HEADER = b"x-request-id"
_REQUEST_ID_PATTERN = re.compile(rb"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
logger = logging.getLogger(__name__)


class RequestIdMiddleware:
    """Adds a safe correlation identifier to every HTTP response."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = self._request_id(scope)
        existing_state = scope.get("state")
        scope = {
            **scope,
            "state": {
                **(existing_state if isinstance(existing_state, dict) else {}),
                "request_id": request_id,
            },
        }
        response_started = False

        async def send_with_request_id(message: dict[str, Any]) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
                headers = [
                    (key, value)
                    for key, value in message.get("headers", [])
                    if key.lower() != _REQUEST_ID_HEADER
                ]
                headers.append((_REQUEST_ID_HEADER, request_id.encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            if response_started:
                raise
            logger.exception("Unhandled AI server error (request_id=%s).", request_id)
            body = json.dumps(
                {"detail": "서버 내부 오류가 발생했습니다."}, ensure_ascii=False
            ).encode("utf-8")
            await send_with_request_id(
                {
                    "type": "http.response.start",
                    "status": 500,
                    "headers": [
                        (b"content-type", b"application/json; charset=utf-8"),
                        (b"content-length", str(len(body)).encode("ascii")),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": body})

    @staticmethod
    def _request_id(scope: dict[str, Any]) -> str:
        supplied_ids = [
            value
            for key, value in scope.get("headers", [])
            if key.lower() == _REQUEST_ID_HEADER
        ]
        if len(supplied_ids) == 1 and _REQUEST_ID_PATTERN.fullmatch(supplied_ids[0]):
            return supplied_ids[0].decode("ascii")
        return uuid.uuid4().hex
