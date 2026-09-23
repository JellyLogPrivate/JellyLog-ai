import asyncio
import logging
import unittest
from unittest.mock import AsyncMock

from app.core.llm_call import call_llm
from app.core.llm_deadline import start_deadline


class LlmCallTests(unittest.IsolatedAsyncioTestCase):
    async def invoke(self, client, semaphore, **overrides):
        args = dict(
            client=client,
            semaphore=semaphore,
            model="test",
            messages=[],
            options={},
            format=None,
            deadline=start_deadline(1),
            queue_timeout_seconds=0.01,
            response_timeout_seconds=0.01,
            logger=logging.getLogger("test.llm_call"),
            operation="Test",
            attempt=1,
        )
        return await call_llm(**{**args, **overrides})

    async def test_success_and_invalid_output_release_exactly_one_slot(self):
        for content, expected in [(" reply ", "reply"), (" ", None), (True, None)]:
            semaphore = asyncio.Semaphore(1)
            client = AsyncMock()
            client.chat.return_value = {"message": {"content": content}}
            self.assertEqual(await self.invoke(client, semaphore), expected)
            self.assertEqual(semaphore._value, 1)

    async def test_expired_budget_does_not_call_provider(self):
        client = AsyncMock()
        semaphore = asyncio.Semaphore(1)
        self.assertIsNone(await self.invoke(client, semaphore, deadline=start_deadline(-1)))
        client.chat.assert_not_called()
        self.assertEqual(semaphore._value, 1)

    async def test_queue_timeout_does_not_release_someone_elses_slot(self):
        client = AsyncMock()
        semaphore = asyncio.Semaphore(0)
        self.assertIsNone(await self.invoke(client, semaphore))
        client.chat.assert_not_called()
        self.assertEqual(semaphore._value, 0)

    async def test_provider_timeout_cancels_work_and_releases_slot(self):
        cancelled = asyncio.Event()

        async def wait(**kwargs):
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        client = AsyncMock()
        client.chat.side_effect = wait
        semaphore = asyncio.Semaphore(1)
        self.assertIsNone(await self.invoke(client, semaphore))
        self.assertTrue(cancelled.is_set())
        self.assertEqual(semaphore._value, 1)

    async def test_caller_cancellation_propagates_and_releases_slot(self):
        entered = asyncio.Event()

        async def wait(**kwargs):
            entered.set()
            await asyncio.Event().wait()

        client = AsyncMock()
        client.chat.side_effect = wait
        semaphore = asyncio.Semaphore(1)
        task = asyncio.create_task(self.invoke(client, semaphore, response_timeout_seconds=1))
        await asyncio.wait_for(entered.wait(), 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(semaphore._value, 1)

    async def test_error_content_not_logged_and_slot_released(self):
        client = AsyncMock()
        client.chat.side_effect = RuntimeError("SECRET_KEY PRIVATE_DIARY")
        semaphore = asyncio.Semaphore(1)
        with self.assertLogs("test.llm_call", level="WARNING") as logs:
            self.assertIsNone(await self.invoke(client, semaphore))
        self.assertNotIn("SECRET_KEY", str(logs.output))
        self.assertNotIn("PRIVATE_DIARY", str(logs.output))
        self.assertEqual(semaphore._value, 1)
