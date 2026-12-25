"""Exponential backoff with full jitter that honours Retry-After."""

import random
import time
from collections.abc import Callable
from typing import TypeVar

from app.core.errors import IntegrationError

T = TypeVar("T")


def backoff_delay(attempt: int, base: float = 0.5, cap: float = 30.0) -> float:
    return random.uniform(0, min(cap, base * 2**attempt))  # noqa: S311


def with_retry(
    fn: Callable[[], T], *, attempts: int = 4, base: float = 0.5, cap: float = 30.0,
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    """Retry only errors flagged as retryable; everything else surfaces immediately."""
    for attempt in range(attempts):
        try:
            return fn()
        except IntegrationError as exc:
            if not exc.retryable or attempt == attempts - 1:
                raise
            delay = backoff_delay(attempt, base, cap)
            if exc.retry_after is not None:
                delay = min(cap, exc.retry_after + delay)
            sleep(delay)
    raise AssertionError("unreachable")
