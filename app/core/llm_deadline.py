from __future__ import annotations

import asyncio


def start_deadline(timeout_seconds: float) -> float:
    return asyncio.get_running_loop().time() + timeout_seconds


def remaining_timeout(deadline: float, maximum_seconds: float) -> float | None:
    remaining = deadline - asyncio.get_running_loop().time()
    if remaining <= 0:
        return None
    return min(remaining, maximum_seconds)
