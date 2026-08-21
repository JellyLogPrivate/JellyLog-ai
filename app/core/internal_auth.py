"""ASGI authentication guard for calls originating from the general server."""

from __future__ import annotations

import hmac
import json
from collections.abc import Awaitable, Callable
from typing import Any

from app.core.config import settings
from app.core.request_path import canonical_request_path

ASGIApp = Callable[[dict[str, Any], Callable[[], Awaitable[dict[str, Any]]], Callable[[dict[str, Any]], Awaitable[None]]], Awaitable[None]]


class InternalApiKeyMiddleware:
    """Reject unauthenticated API traffic before JSON or multipart parsing."""

    def __init__(self, app: ASGIApp, *, api_prefix: str = "/api/v1"):
        self.app = app
        self.api_prefix = api_prefix

    async def __call__(self, scope: dict[str, Any], receive, send) -> None:
        path = canonical_request_path(scope)
        if scope["type"] != "http" or not (
            path == self.api_prefix or path.startswith(f"{self.api_prefix}/")
        ):
            await self.app(scope, receive, send)
            return

        expected_key = settings.INTERNAL_API_KEY
        if expected_key is not None:
            headers = {key.lower(): value for key, value in scope.get("headers", [])}
            supplied_key = headers.get(b"x-ai-server-key", b"")
            if not hmac.compare_digest(supplied_key, expected_key.encode("ascii")):
                await self._send_unauthorized(send)
                return

        await self.app(scope, receive, send)

    @staticmethod
    async def _send_unauthorized(send) -> None:
        body = json.dumps(
            {"detail": "유효한 내부 서비스 인증 정보가 필요합니다."}, ensure_ascii=False
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
