"""Circuit breaker stubs."""

from __future__ import annotations

import time
from collections.abc import Callable
from enum import StrEnum


class BreakerState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    def __init__(
        self,
        *,
        failure_threshold: int = 5,
        open_ms: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        _ = (failure_threshold, open_ms, clock)
        self._state = BreakerState.CLOSED

    @property
    def state(self) -> BreakerState:
        return self._state

    def allow_request(self) -> int | None:
        return None

    def record_success(self) -> None:
        return None

    def record_failure(self) -> None:
        return None

    def release_probe(self) -> None:
        return None
