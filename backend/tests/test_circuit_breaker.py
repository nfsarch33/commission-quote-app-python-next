"""Tests for the in-memory closed/open/half-open circuit breaker."""

from __future__ import annotations

from app.circuit_breaker import BreakerState, CircuitBreaker


class _FakeClock:
    def __init__(self, initial: float = 100.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class TestCircuitBreaker:
    def test_starts_closed_and_resets_failures_on_success(self) -> None:
        clock = _FakeClock()
        breaker = CircuitBreaker(failure_threshold=3, open_ms=10_000, clock=clock)

        assert breaker.state is BreakerState.CLOSED
        assert breaker.allow_request() is None

        breaker.record_failure()
        breaker.record_failure()
        assert breaker.state is BreakerState.CLOSED

        breaker.record_success()
        breaker.record_failure()
        breaker.record_failure()
        assert breaker.state is BreakerState.CLOSED
        assert breaker.allow_request() is None

    def test_opens_after_threshold_and_reports_remaining_retry_after(self) -> None:
        clock = _FakeClock(initial=10.0)
        breaker = CircuitBreaker(failure_threshold=2, open_ms=10_000, clock=clock)

        breaker.record_failure()
        breaker.record_failure()
        assert breaker.state is BreakerState.OPEN
        assert breaker.allow_request() == 10

        clock.advance(4.2)
        assert breaker.allow_request() == 6

        clock.advance(5.5)
        assert breaker.allow_request() == 1

    def test_transitions_to_half_open_and_closes_on_probe_success(self) -> None:
        clock = _FakeClock(initial=0.0)
        breaker = CircuitBreaker(failure_threshold=2, open_ms=5_000, clock=clock)

        breaker.record_failure()
        breaker.record_failure()
        assert breaker.state is BreakerState.OPEN

        clock.advance(5.0)
        # First caller is admitted as the single probe.
        assert breaker.allow_request() is None
        assert breaker.state is BreakerState.HALF_OPEN

        # Concurrent caller while probe is in flight is rejected fast.
        assert breaker.allow_request() == 1

        breaker.record_success()
        assert breaker.state is BreakerState.CLOSED
        assert breaker.allow_request() is None

    def test_reopens_when_half_open_probe_fails(self) -> None:
        clock = _FakeClock(initial=0.0)
        breaker = CircuitBreaker(failure_threshold=1, open_ms=10_000, clock=clock)

        breaker.record_failure()
        assert breaker.state is BreakerState.OPEN

        clock.advance(10.0)
        assert breaker.allow_request() is None
        assert breaker.state is BreakerState.HALF_OPEN

        breaker.record_failure()
        assert breaker.state is BreakerState.OPEN
        assert breaker.allow_request() == 10

    def test_release_probe_unblocks_half_open_on_non_breaker_outcome(self) -> None:
        clock = _FakeClock(initial=0.0)
        breaker = CircuitBreaker(failure_threshold=1, open_ms=5_000, clock=clock)

        breaker.record_failure()
        clock.advance(5.0)
        assert breaker.allow_request() is None
        assert breaker.state is BreakerState.HALF_OPEN

        breaker.release_probe()
        assert breaker.state is BreakerState.HALF_OPEN
        assert breaker.allow_request() is None
