"""Small ASGI middleware that rejects oversized bodies before multipart parsing."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from app.core.request_path import canonical_request_path

ASGIApp = Callable[[dict[str, Any], Callable[[], Awaitable[dict[str, Any]]], Callable[[dict[str, Any]], Awaitable[None]]], Awaitable[None]]


class RequestBodyTooLarge(Exception):
    pass


class RequestBodyTimedOut(Exception):
    pass


def _limited_route_path(scope: dict[str, Any]) -> str:
    """Match FastAPI's slash-redirect routes before their request body is read."""
    path = canonical_request_path(scope)
    return path.rstrip("/") or "/"


class RequestBodyLimitMiddleware:
    """Apply route-specific byte limits while the ASGI body is being received.

    FastAPI validates an UploadFile only after Starlette has parsed multipart data.
    This middleware runs earlier, so an oversized upload is not first spooled by
    the multipart parser.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        limits: Mapping[str, int],
        receive_timeouts: Mapping[str, float] | None = None,
    ):
        self.app = app
        self.limits = dict(limits)
        self.receive_timeouts = dict(receive_timeouts or {})

    async def __call__(self, scope: dict[str, Any], receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        requested_path = canonical_request_path(scope)
        path = requested_path.rstrip("/") or "/"
        limit = self.limits.get(path)
        if limit is None:
            await self.app(scope, receive, send)
            return

        receive_timeout_seconds = self.receive_timeouts.get(path)
        deadline = (
            asyncio.get_running_loop().time() + receive_timeout_seconds
            if receive_timeout_seconds is not None
            else None
        )

        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        content_length = headers.get(b"content-length")
        if content_length is not None:
            try:
                if int(content_length) > limit:
                    await self._send_too_large(send)
                    return
            except ValueError:
                await self._send_too_large(send)
                return

        received = 0
        response_started = False

        async def limited_receive() -> dict[str, Any]:
            nonlocal received
            if deadline is None:
                message = await receive()
            else:
                remaining = deadline - asyncio.get_running_loop().time()
                if remaining <= 0:
                    raise RequestBodyTimedOut
                try:
                    message = await asyncio.wait_for(receive(), timeout=remaining)
                except asyncio.TimeoutError as exc:
                    raise RequestBodyTimedOut from exc
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise RequestBodyTooLarge
            return message

        async def tracking_send(message: dict[str, Any]) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            # Starlette redirects a POST whose path has an extra trailing slash
            # before it asks the ASGI receive callable for the body.  With a
            # chunked request there is no Content-Length to reject up front, so
            # hand the body through the limit checker before allowing that
            # redirect.  The redirected request must then be sent again to the
            # canonical URL and is checked normally there too.
            if requested_path != path:
                if not await self._drain_request_body(limited_receive):
                    return
                await self.app(scope, receive, tracking_send)
            else:
                await self.app(scope, limited_receive, tracking_send)
        except RequestBodyTooLarge:
            if not response_started:
                await self._send_too_large(send)
        except RequestBodyTimedOut:
            if not response_started:
                await self._send_timeout(send)

    @staticmethod
    async def _drain_request_body(receive) -> bool:
        """Consume a noncanonical request body so its limit is still enforced."""
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return False
            if message["type"] == "http.request" and not message.get("more_body", False):
                return True

    @staticmethod
    async def _send_too_large(send) -> None:
        body = json.dumps(
            {"detail": "요청 본문 크기가 허용 범위를 초과했습니다."}, ensure_ascii=False
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})

    @staticmethod
    async def _send_timeout(send) -> None:
        body = json.dumps(
            {"detail": "요청 본문을 받는 시간이 초과되었습니다."}, ensure_ascii=False
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 408,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


class RequestConcurrencyLimitMiddleware:
    """Limit an expensive route from the first received byte to the response."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        path: str,
        max_concurrent_requests: int,
        queue_timeout_seconds: float,
    ):
        self.app = app
        self.path = path
        self.queue_timeout_seconds = queue_timeout_seconds
        self._semaphore = asyncio.Semaphore(max_concurrent_requests)

    async def __call__(self, scope: dict[str, Any], receive, send) -> None:
        if scope["type"] != "http" or _limited_route_path(scope) != self.path:
            await self.app(scope, receive, send)
            return

        try:
            await asyncio.wait_for(
                self._semaphore.acquire(), timeout=self.queue_timeout_seconds
            )
        except asyncio.TimeoutError:
            await self._send_busy(send)
            return

        try:
            await self.app(scope, receive, send)
        finally:
            self._semaphore.release()

    @staticmethod
    async def _send_busy(send) -> None:
        body = json.dumps(
            {"detail": "음성 분석 요청이 많습니다. 잠시 후 다시 시도해 주세요."},
            ensure_ascii=False,
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 503,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
