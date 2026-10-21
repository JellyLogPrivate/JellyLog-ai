import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI

from app.main import lifespan
from app.core.config import settings


class LifespanTests(unittest.IsolatedAsyncioTestCase):
    async def test_background_research_warming_is_cancelled_before_clients_close(self):
        client, research = AsyncMock(), AsyncMock()
        started = asyncio.Event()
        cancelled = asyncio.Event()
        async def warm():
            started.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()
        research.warm_cache.side_effect = warm
        with patch("app.main.validate_runtime_dependencies"), patch("app.main.GeminiAsyncClient", return_value=client), patch("app.main.LiveResearchProvider", return_value=research), patch.object(settings, "LIVE_RESEARCH_ENABLED", True):
            async with lifespan(FastAPI()):
                await asyncio.wait_for(started.wait(), 1)
            self.assertTrue(cancelled.is_set())
        research.aclose.assert_awaited_once()

    async def test_closes_gemini_client_when_app_lifespan_exits_with_error(self):
        client = AsyncMock()
        research = AsyncMock()
        with patch("app.main.validate_runtime_dependencies"), patch(
            "app.main.GeminiAsyncClient", return_value=client,
        ), patch(
            "app.main.LiveResearchProvider", return_value=research,
        ):
            with self.assertRaisesRegex(RuntimeError, "synthetic startup error"):
                async with lifespan(FastAPI()):
                    raise RuntimeError("synthetic startup error")
        client.aclose.assert_awaited_once()
        research.aclose.assert_awaited_once()

    async def test_research_client_is_closed_even_if_gemini_cleanup_fails(self):
        client = AsyncMock()
        client.aclose.side_effect = RuntimeError("cleanup failed")
        research = AsyncMock()
        with patch("app.main.validate_runtime_dependencies"), patch("app.main.GeminiAsyncClient", return_value=client), patch("app.main.LiveResearchProvider", return_value=research):
            with self.assertRaisesRegex(RuntimeError, "cleanup failed"):
                async with lifespan(FastAPI()):
                    pass
        research.aclose.assert_awaited_once()
