import asyncio
import json
import unittest
from unittest.mock import patch

from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.request_limits import (
    RequestBodyLimitMiddleware,
    RequestConcurrencyLimitMiddleware,
)
from app.main import app
from app.services.question_service import QuestionService


class FakeOllamaClient:
    async def chat(self, **kwargs):
        return {"message": {"content": "오늘 퇴근한 뒤 가장 먼저 하고 싶은 일은 뭐야?"}}


class ApiProtectionTests(unittest.TestCase):
    def test_voice_ingress_limit_rejects_before_handler_runs(self) -> None:
        sent: list[dict] = []
        handler_called = False

        async def receive() -> dict:
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: dict) -> None:
            sent.append(message)

        async def handler(scope, receive, send) -> None:
            nonlocal handler_called
            handler_called = True

        async def exercise_limit() -> None:
            middleware = RequestConcurrencyLimitMiddleware(
                handler,
                path="/voice",
                max_concurrent_requests=1,
                queue_timeout_seconds=0.01,
            )
            await middleware._semaphore.acquire()
            try:
                await middleware(
                    {"type": "http", "path": "/voice", "headers": []},
                    receive,
                    send,
                )
            finally:
                middleware._semaphore.release()

        asyncio.run(exercise_limit())

        self.assertFalse(handler_called)
        self.assertEqual(sent[0]["status"], 503)

    def test_body_limit_also_handles_chunked_requests(self) -> None:
        sent: list[dict] = []
        chunks = iter(
            [
                {"type": "http.request", "body": b"abc", "more_body": True},
                {"type": "http.request", "body": b"def", "more_body": False},
            ]
        )

        async def receive() -> dict:
            return next(chunks)

        async def send(message: dict) -> None:
            sent.append(message)

        limited_app = FastAPI()
        limited_app.add_middleware(RequestBodyLimitMiddleware, limits={"/upload": 4})

        @limited_app.post("/upload")
        async def consume_body(request: Request) -> dict:
            await request.body()
            return {"ok": True}

        asyncio.run(
            limited_app(
                {
                    "type": "http",
                    "asgi": {"version": "3.0"},
                    "http_version": "1.1",
                    "method": "POST",
                    "scheme": "http",
                    "path": "/upload",
                    "raw_path": b"/upload",
                    "query_string": b"",
                    "headers": [],
                    "client": ("127.0.0.1", 1234),
                    "server": ("testserver", 80),
                },
                receive,
                send,
            )
        )

        self.assertEqual(sent[0]["status"], 413)

    def test_body_receive_deadline_rejects_slow_upload(self) -> None:
        sent: list[dict] = []

        async def receive() -> dict:
            await asyncio.sleep(0.02)
            return {"type": "http.request", "body": b"a", "more_body": False}

        async def send(message: dict) -> None:
            sent.append(message)

        limited_app = FastAPI()
        limited_app.add_middleware(
            RequestBodyLimitMiddleware,
            limits={"/upload": 4},
            receive_timeouts={"/upload": 0.01},
        )

        @limited_app.post("/upload")
        async def consume_body(request: Request) -> dict:
            await request.body()
            return {"ok": True}

        asyncio.run(
            limited_app(
                {
                    "type": "http",
                    "asgi": {"version": "3.0"},
                    "http_version": "1.1",
                    "method": "POST",
                    "scheme": "http",
                    "path": "/upload",
                    "raw_path": b"/upload",
                    "query_string": b"",
                    "headers": [],
                    "client": ("127.0.0.1", 1234),
                    "server": ("testserver", 80),
                },
                receive,
                send,
            )
        )

        self.assertEqual(sent[0]["status"], 408)

    def test_oversized_question_body_is_rejected_before_validation(self) -> None:
        payload = {
            "user_name": "서연",
            "category": "휴식",
            "time_zone": "밤",
            "past_context": "가" * (settings.MAX_QUESTION_REQUEST_BYTES + 1),
        }

        with TestClient(app) as client:
            response = client.post(
                "/api/v1/questions/daily",
                content=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )

        self.assertEqual(response.status_code, 413, response.text)
        self.assertEqual(response.json()["detail"], "요청 본문 크기가 허용 범위를 초과했습니다.")

    def test_internal_api_key_is_enforced_only_when_configured(self) -> None:
        payload = {
            "user_name": "서연",
            "category": "휴식",
            "time_zone": "밤",
        }
        with patch.object(settings, "INTERNAL_API_KEY", "test-internal-key"):
            with TestClient(app) as client:
                client.app.state.question_service = QuestionService(
                    client=FakeOllamaClient(),
                    llm_semaphore=asyncio.Semaphore(1),
                )
                denied = client.post("/api/v1/questions/daily", json=payload)
                accepted = client.post(
                    "/api/v1/questions/daily",
                    json=payload,
                    headers={"X-AI-Server-Key": "test-internal-key"},
                )

        self.assertEqual(denied.status_code, 401, denied.text)
        self.assertEqual(accepted.status_code, 200, accepted.text)

    def test_authentication_rejects_oversized_request_before_body_parsing(self) -> None:
        payload = {
            "user_name": "서연",
            "past_context": "가" * (settings.MAX_QUESTION_REQUEST_BYTES + 1),
        }
        with patch.object(settings, "INTERNAL_API_KEY", "test-internal-key"):
            with TestClient(app) as client:
                response = client.post(
                    "/api/v1/questions/daily",
                    content=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )

        self.assertEqual(response.status_code, 401, response.text)

    def test_root_path_keeps_authentication_and_body_limits_before_parsing(self) -> None:
        oversized_payload = {
            "user_name": "서연",
            "past_context": "가" * (settings.MAX_QUESTION_REQUEST_BYTES + 1),
        }
        with patch.object(settings, "INTERNAL_API_KEY", "test-internal-key1"):
            with TestClient(app, root_path="/prefix/") as client:
                denied = client.post(
                    "/prefix/api/v1/questions/daily",
                    content=b"{",
                    headers={"Content-Type": "application/json"},
                )
                too_large = client.post(
                    "/prefix/api/v1/questions/daily",
                    content=json.dumps(oversized_payload, ensure_ascii=False).encode("utf-8"),
                    headers={
                        "Content-Type": "application/json",
                        "X-AI-Server-Key": "test-internal-key1",
                    },
                )

        self.assertEqual(denied.status_code, 401, denied.text)
        self.assertEqual(too_large.status_code, 413, too_large.text)

    def test_root_mount_keeps_body_limit_enabled(self) -> None:
        oversized_payload = {
            "user_name": "서연",
            "past_context": "가" * (settings.MAX_QUESTION_REQUEST_BYTES + 1),
        }
        with TestClient(app, root_path="/") as client:
            response = client.post(
                "/api/v1/questions/daily",
                content=json.dumps(oversized_payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )

        self.assertEqual(response.status_code, 413, response.text)

    def test_redundant_root_path_slashes_do_not_change_root_routing(self) -> None:
        with TestClient(app, root_path="//") as client:
            response = client.get("/", follow_redirects=False)

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["status"], "ok")


if __name__ == "__main__":
    unittest.main()
