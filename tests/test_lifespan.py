import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI

from app.main import lifespan


class LifespanTests(unittest.IsolatedAsyncioTestCase):
    async def test_closes_gemini_client_when_app_lifespan_exits_with_error(self):
        client = AsyncMock()
        with patch("app.main.validate_runtime_dependencies"), patch(
            "app.main.GeminiAsyncClient", return_value=client,
        ):
            with self.assertRaisesRegex(RuntimeError, "synthetic startup error"):
                async with lifespan(FastAPI()):
                    raise RuntimeError("synthetic startup error")
        client.aclose.assert_awaited_once()
