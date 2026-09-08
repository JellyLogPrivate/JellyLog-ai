import re
import unittest
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.request_id import RequestIdMiddleware
from app.main import app


class RequestIdMiddlewareTests(unittest.TestCase):
    def test_preserves_one_valid_caller_request_id(self) -> None:
        test_app = FastAPI()
        test_app.add_middleware(RequestIdMiddleware)

        @test_app.get("/")
        async def root() -> dict[str, bool]:
            return {"ok": True}

        with TestClient(test_app) as client:
            response = client.get("/", headers={"X-Request-ID": "nest-20260908-01"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["x-request-id"], "nest-20260908-01")

    def test_replaces_invalid_caller_request_id(self) -> None:
        test_app = FastAPI()
        test_app.add_middleware(RequestIdMiddleware)

        @test_app.get("/")
        async def root() -> dict[str, bool]:
            return {"ok": True}

        with TestClient(test_app) as client:
            response = client.get("/", headers={"X-Request-ID": "not valid"})

        request_id = response.headers["x-request-id"]
        self.assertNotEqual(request_id, "not valid")
        self.assertTrue(re.fullmatch(r"[0-9a-f]{32}", request_id))

    def test_adds_request_id_to_internal_auth_rejection(self) -> None:
        with patch.object(settings, "INTERNAL_API_KEY", "a" * 16):
            with TestClient(app) as client:
                response = client.post(
                    "/api/v1/questions/daily",
                    json={"user_name": "서연"},
                    headers={"X-Request-ID": "nest-auth-01"},
                )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.headers["x-request-id"], "nest-auth-01")

    def test_adds_request_id_to_an_unhandled_server_error(self) -> None:
        test_app = FastAPI()
        test_app.add_middleware(RequestIdMiddleware)

        @test_app.get("/")
        async def root() -> None:
            raise RuntimeError("unexpected failure")

        with TestClient(test_app, raise_server_exceptions=False) as client:
            response = client.get("/", headers={"X-Request-ID": "nest-error-01"})

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.headers["x-request-id"], "nest-error-01")
        self.assertEqual(response.json(), {"detail": "서버 내부 오류가 발생했습니다."})
