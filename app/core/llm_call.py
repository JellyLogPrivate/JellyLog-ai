import asyncio
import logging
from typing import Any

from app.clients.gemini_client import LlmClient
from app.core.llm_deadline import remaining_timeout
from app.core.llm_errors import log_llm_failure


async def call_llm(
    *,
    client: LlmClient,
    semaphore: asyncio.Semaphore,
    model: str,
    messages: list[dict[str, str]],
    options: dict[str, Any],
    format: dict[str, Any] | None,
    deadline: float,
    queue_timeout_seconds: float,
    response_timeout_seconds: float,
    logger: logging.Logger,
    operation: str,
    attempt: int,
) -> str | None:
    acquired = False
    try:
        queue_timeout = remaining_timeout(deadline, queue_timeout_seconds)
        if queue_timeout is None:
            logger.warning("%s attempt %d skipped: request budget expired.", operation, attempt)
            return None
        await asyncio.wait_for(semaphore.acquire(), timeout=queue_timeout)
        acquired = True
        response_timeout = remaining_timeout(deadline, response_timeout_seconds)
        if response_timeout is None:
            logger.warning("%s attempt %d skipped: request budget expired.", operation, attempt)
            return None
        response = await asyncio.wait_for(
            client.chat(model=model, messages=messages, options=options, format=format),
            timeout=response_timeout,
        )
        content = response["message"]["content"]
        if not isinstance(content, str) or not content.strip():
            logger.warning("%s attempt %d returned empty or invalid content.", operation, attempt)
            return None
        return content.strip()
    except asyncio.TimeoutError:
        logger.warning("%s attempt %d exceeded the queue or response timeout.", operation, attempt)
    except Exception as error:
        log_llm_failure(logger, operation, attempt, error)
    finally:
        if acquired:
            semaphore.release()
    return None
