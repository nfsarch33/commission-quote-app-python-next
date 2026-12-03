"""In-memory circuit breaker (closed / open / half-open) with injectable clock."""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from enum import StrEnum


class BreakerState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


class CircuitBreaker:
    """Opens after consecutive upstream failures and admits a single probe after open_ms."""

    def __init__(
        self,
        *,
        failure_threshold: int = 5,
        open_ms: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._failure_threshold = failure_threshold
        self._open_s = open_ms / 1000.0
        self._clock = clock
        self._state = BreakerState.CLOSED
        self._consecutive_failures = 0
        self._opened_at = 0.0
        self._probe_in_flight = False

    @property
    def state(self) -> BreakerState:
        return self._state

    def allow_request(self) -> int | None:
        """Return None if the call may proceed, or Retry-After seconds when blocked."""
        if self._state is BreakerState.CLOSED:
            return None

        if self._state is BreakerState.OPEN:
            elapsed = self._clock() - self._opened_at
            if elapsed < self._open_s:
                return max(1, math.ceil(self._open_s - elapsed))
            self._state = BreakerState.HALF_OPEN
            self._probe_in_flight = True
            return None

        # HALF_OPEN: admit only the single active probe.
        if self._probe_in_flight:
            return 1
        self._probe_in_flight = True  # pragma: no cover - defensive guard
        return None  # pragma: no cover

    def record_success(self) -> None:
        self._consecutive_failures = 0
        self._state = BreakerState.CLOSED
        self._probe_in_flight = False

    def record_failure(self) -> None:
        if self._state is BreakerState.HALF_OPEN:
            self._state = BreakerState.OPEN
            self._opened_at = self._clock()
            self._probe_in_flight = False
            return

        self._consecutive_failures += 1
        if self._consecutive_failures >= self._failure_threshold:
            self._state = BreakerState.OPEN
            self._opened_at = self._clock()

    def release_probe(self) -> None:
        """Release a half-open probe when the upstream answered with a non-breaker error."""
        if self._state is BreakerState.HALF_OPEN:
            self._state = BreakerState.CLOSED
            self._consecutive_failures = 0
            self._probe_in_flight = False
