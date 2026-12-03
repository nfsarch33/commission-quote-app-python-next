"""Tests for the resilient httpx vendor client."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest

from app.circuit_breaker import CircuitBreaker
from app.contracts import QuoteRequest
from app.errors import VendorError
from app.vendor_client import VendorClient

VALID_REQ = QuoteRequest.model_validate(
    {"loanAmount": 100_000, "loanTermInMonths": 36, "riskBand": "MEDIUM"}
)
VALID_QUOTE_JSON = {
    "quoteId": "11111111-1111-4111-8111-111111111111",
    "commissionRate": 0.0065,
    "totalCommission": 650.0,
}


class _FakeClock:
    def __init__(self, initial: float = 0.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class _TrackingStream(httpx.AsyncByteStream):
    def __init__(self, chunks: list[bytes], *, fail_mid_stream: bool = False) -> None:
        self._chunks = chunks
        self._fail_mid_stream = fail_mid_stream
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self._chunks:
            yield chunk
        if self._fail_mid_stream:
            raise httpx.ReadError("connection reset mid-stream")

    async def aclose(self) -> None:
        self.closed = True


class TestVendorClient:
    async def test_preserves_path_prefix_and_forwards_correlation_headers(self) -> None:
        captured: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["headers"] = dict(request.headers)
            captured["body"] = request.content.decode()
            return httpx.Response(200, json=VALID_QUOTE_JSON)

        client = VendorClient(
            base_url="https://vendor.example.com/sandbox/",
            api_key="vendor-secret-key-16",
            timeout_ms=2000,
            max_retries=2,
            total_budget_ms=8000,
            transport=httpx.MockTransport(handler),
        )
        try:
            res = await client.get_quote(
                VALID_REQ,
                request_id="req-77",
                traceparent="00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
            )
        finally:
            await client.aclose()

        assert captured["url"] == "https://vendor.example.com/sandbox/v1/commission-quotes"
        assert captured["headers"]["api-key"] == "vendor-secret-key-16"
        assert captured["headers"]["x-request-id"] == "req-77"
        assert (
            captured["headers"]["traceparent"]
            == "00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01"
        )
        assert captured["headers"]["idempotency-key"]
        assert res.quote.quote_id == VALID_QUOTE_JSON["quoteId"]
        assert res.attempts == 1
        assert res.failures == 0

    async def test_reuses_one_idempotency_key_across_retries_and_uses_exponential_backoff(
        self,
    ) -> None:
        keys: list[str] = []
        sleeps: list[float] = []
        clock = _FakeClock()

        async def fake_sleep(seconds: float) -> None:
            sleeps.append(seconds)
            clock.advance(seconds)

        attempt_num = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal attempt_num
            attempt_num += 1
            keys.append(request.headers["idempotency-key"])
            if attempt_num < 3:
                return httpx.Response(500, json={"error": {"code": "ERR", "message": "fail"}})
            return httpx.Response(200, json=VALID_QUOTE_JSON)

        counter = iter(["key-1", "key-2"])
        client = VendorClient(
            base_url="http://vendor.test",
            api_key="vendor-secret-key-16",
            timeout_ms=2000,
            max_retries=2,
            total_budget_ms=8000,
            transport=httpx.MockTransport(handler),
            clock=clock,
            sleep=fake_sleep,
            rng=lambda: 0.5,  # 50ms jitter
            uuid_gen=lambda: next(counter),
        )
        try:
            res = await client.get_quote(VALID_REQ, request_id="req-1")
            res2 = await client.get_quote(VALID_REQ, request_id="req-2")
        finally:
            await client.aclose()

        assert keys == ["key-1", "key-1", "key-1", "key-2"]
        assert sleeps == [pytest.approx(0.25), pytest.approx(0.45)]
        assert res.attempts == 3
        assert res.failures == 2
        assert res2.attempts == 1

    @pytest.mark.parametrize("status_code", [408, 409, 429, 500, 502, 503, 504])
    async def test_retries_all_contract_retryable_statuses(self, status_code: int) -> None:
        calls = 0

        async def no_sleep(_seconds: float) -> None:
            return None

        def handler(_request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            if calls == 1:
                return httpx.Response(status_code, json={"error": {"code": "X", "message": "tmp"}})
            return httpx.Response(200, json=VALID_QUOTE_JSON)

        client = VendorClient(
            base_url="http://vendor.test",
            api_key="vendor-secret-key-16",
            timeout_ms=2000,
            max_retries=1,
            total_budget_ms=8000,
            transport=httpx.MockTransport(handler),
            sleep=no_sleep,
            rng=lambda: 0.0,
        )
        try:
            res = await client.get_quote(VALID_REQ, request_id="req-retry")
        finally:
            await client.aclose()

        assert calls == 2
        assert res.attempts == 2

    @pytest.mark.parametrize(
        ("status", "header_value", "expected_sleep"),
        [
            (429, "1", 1.0),
            (503, "5", 2.0),  # capped at 2 seconds
            (409, "2", 2.0),
            (503, "not-a-number", 0.2),  # falls back to backoff
        ],
    )
    async def test_honours_retry_after_capped_at_2s(
        self, status: int, header_value: str, expected_sleep: float
    ) -> None:
        sleeps: list[float] = []
        calls = 0

        async def fake_sleep(seconds: float) -> None:
            sleeps.append(seconds)

        def handler(_request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            if calls == 1:
                return httpx.Response(status, headers={"Retry-After": header_value})
            return httpx.Response(200, json=VALID_QUOTE_JSON)

        client = VendorClient(
            base_url="http://vendor.test",
            api_key="vendor-secret-key-16",
            timeout_ms=2000,
            max_retries=1,
            total_budget_ms=8000,
            transport=httpx.MockTransport(handler),
            sleep=fake_sleep,
            rng=lambda: 0.0,
        )
        try:
            await client.get_quote(VALID_REQ, request_id="req-ra")
        finally:
            await client.aclose()

        assert sleeps == [pytest.approx(expected_sleep)]

    async def test_caps_propagated_retry_after_on_final_unavailable_error(self) -> None:
        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(503, headers={"Retry-After": "86400"})

        client = VendorClient(
            base_url="http://vendor.test",
            api_key="vendor-secret-key-16",
            timeout_ms=2000,
            max_retries=0,
            total_budget_ms=8000,
            transport=httpx.MockTransport(handler),
        )
        try:
            with pytest.raises(VendorError) as exc_info:
                await client.get_quote(VALID_REQ, request_id="req-cap-ra")
        finally:
            await client.aclose()

        assert exc_info.value.kind == "unavailable"
        assert exc_info.value.retry_after == 2

    @pytest.mark.parametrize("status_code", [400, 401, 403, 404, 422])
    async def test_never_retries_non_retryable_4xx(self, status_code: int) -> None:
        calls = 0
        streams: list[_TrackingStream] = []

        def handler(_request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            stream = _TrackingStream([b'{"error":"bad"}'])
            streams.append(stream)
            return httpx.Response(status_code, stream=stream)

        client = VendorClient(
            base_url="http://vendor.test",
            api_key="vendor-secret-key-16",
            timeout_ms=2000,
            max_retries=2,
            total_budget_ms=8000,
            transport=httpx.MockTransport(handler),
        )
        try:
            with pytest.raises(VendorError) as exc_info:
                await client.get_quote(VALID_REQ, request_id="req-4xx")
        finally:
            await client.aclose()

        assert exc_info.value.kind == "rejected"
        assert calls == 1
        assert streams[0].closed is True

    async def test_never_retries_2xx_that_breaks_contract(self) -> None:
        calls = 0

        def handler(_request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(200, json={"quoteId": "", "commissionRate": -1})

        client = VendorClient(
            base_url="http://vendor.test",
            api_key="vendor-secret-key-16",
            timeout_ms=2000,
            max_retries=2,
            total_budget_ms=8000,
            transport=httpx.MockTransport(handler),
        )
        try:
            with pytest.raises(VendorError) as exc_info:
                await client.get_quote(VALID_REQ, request_id="req-bad200")
        finally:
            await client.aclose()

        assert exc_info.value.kind == "bad_response"
        assert calls == 1

    async def test_retries_mid_stream_body_read_failure_and_closes_streams(self) -> None:
        calls = 0
        streams: list[_TrackingStream] = []

        async def no_sleep(_seconds: float) -> None:
            return None

        def handler(_request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            if calls == 1:
                stream = _TrackingStream([b'{"quoteId":'], fail_mid_stream=True)
                streams.append(stream)
                return httpx.Response(200, stream=stream)
            return httpx.Response(200, json=VALID_QUOTE_JSON)

        client = VendorClient(
            base_url="http://vendor.test",
            api_key="vendor-secret-key-16",
            timeout_ms=2000,
            max_retries=1,
            total_budget_ms=8000,
            transport=httpx.MockTransport(handler),
            sleep=no_sleep,
            rng=lambda: 0.0,
        )
        try:
            res = await client.get_quote(VALID_REQ, request_id="req-stream")
        finally:
            await client.aclose()

        assert calls == 2
        assert streams[0].closed is True
        assert res.quote.total_commission == 650.0

    async def test_all_timeouts_yield_timeout_while_mixed_failures_yield_unavailable(self) -> None:
        async def no_sleep(_seconds: float) -> None:
            return None

        def always_timeout(_request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timed out")

        client1 = VendorClient(
            base_url="http://vendor.test",
            api_key="vendor-secret-key-16",
            timeout_ms=2000,
            max_retries=2,
            total_budget_ms=8000,
            transport=httpx.MockTransport(always_timeout),
            sleep=no_sleep,
            rng=lambda: 0.0,
        )
        try:
            with pytest.raises(VendorError) as exc1:
                await client1.get_quote(VALID_REQ, request_id="req-to")
        finally:
            await client1.aclose()
        assert exc1.value.kind == "timeout"
        assert exc1.value.attempts == 3

        seq = iter([httpx.ReadTimeout("t"), httpx.Response(503), httpx.ReadTimeout("t")])

        def mixed(_request: httpx.Request) -> httpx.Response:
            item = next(seq)
            if isinstance(item, Exception):
                raise item
            return item

        client2 = VendorClient(
            base_url="http://vendor.test",
            api_key="vendor-secret-key-16",
            timeout_ms=2000,
            max_retries=2,
            total_budget_ms=8000,
            transport=httpx.MockTransport(mixed),
            sleep=no_sleep,
            rng=lambda: 0.0,
        )
        try:
            with pytest.raises(VendorError) as exc2:
                await client2.get_quote(VALID_REQ, request_id="req-mix")
        finally:
            await client2.aclose()
        assert exc2.value.kind == "unavailable"
        assert exc2.value.attempts == 3

    async def test_stops_retrying_when_whole_call_budget_exhausted(self) -> None:
        clock = _FakeClock()
        calls = 0
        sleeps: list[float] = []

        async def fake_sleep(seconds: float) -> None:
            sleeps.append(seconds)
            clock.advance(seconds)

        def slow_503(_request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            clock.advance(1.9)
            return httpx.Response(503, headers={"Retry-After": "1"})

        client = VendorClient(
            base_url="http://vendor.test",
            api_key="vendor-secret-key-16",
            timeout_ms=2000,
            max_retries=2,
            total_budget_ms=2500,
            transport=httpx.MockTransport(slow_503),
            clock=clock,
            sleep=fake_sleep,
            rng=lambda: 0.0,
        )
        try:
            with pytest.raises(VendorError) as exc_info:
                await client.get_quote(VALID_REQ, request_id="req-budget")
        finally:
            await client.aclose()

        # 1.9s elapsed + 1.0s Retry-After = 2.9s > 2.5s budget -> no sleep, no 2nd attempt.
        assert calls == 1
        assert sleeps == []
        assert exc_info.value.kind == "unavailable"

    async def test_circuit_breaker_opens_and_fails_fast_without_calling_vendor(self) -> None:
        clock = _FakeClock()
        breaker = CircuitBreaker(failure_threshold=2, open_ms=10_000, clock=clock)
        calls = 0

        def fail_network(_request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            raise httpx.ConnectError("refused")

        client = VendorClient(
            base_url="http://vendor.test",
            api_key="vendor-secret-key-16",
            timeout_ms=1000,
            max_retries=0,
            total_budget_ms=5000,
            transport=httpx.MockTransport(fail_network),
            clock=clock,
            breaker=breaker,
        )
        try:
            with pytest.raises(VendorError):
                await client.get_quote(VALID_REQ, request_id="r1")
            with pytest.raises(VendorError):
                await client.get_quote(VALID_REQ, request_id="r2")
            with pytest.raises(VendorError) as fast_fail:
                await client.get_quote(VALID_REQ, request_id="r3")
        finally:
            await client.aclose()

        assert calls == 2
        assert fast_fail.value.kind == "circuit_open"
        assert fast_fail.value.attempts == 0
        assert fast_fail.value.retry_after == 10

    async def test_check_health_probes_vendor_healthz_with_api_key(self) -> None:
        seen_headers: list[dict[str, str]] = []
        responses = iter([httpx.Response(200, json={"status": "ok"}), httpx.Response(503)])

        def handler(request: httpx.Request) -> httpx.Response:
            assert str(request.url) == "http://vendor.test/healthz"
            seen_headers.append(dict(request.headers))
            return next(responses)

        client = VendorClient(
            base_url="http://vendor.test",
            api_key="vendor-secret-key-16",
            timeout_ms=1000,
            max_retries=0,
            total_budget_ms=5000,
            transport=httpx.MockTransport(handler),
        )
        try:
            assert await client.check_health() is True
            assert await client.check_health() is False
        finally:
            await client.aclose()

        assert seen_headers[0]["api-key"] == "vendor-secret-key-16"

    async def test_check_health_returns_false_on_network_error_and_breaker_probe_releases_on_4xx(
        self,
    ) -> None:
        clock = _FakeClock()
        breaker = CircuitBreaker(failure_threshold=1, open_ms=5_000, clock=clock)
        breaker.record_failure()
        clock.advance(5.0)

        def fail_401(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(401)

        client_401 = VendorClient(
            base_url="http://vendor.test",
            api_key="vendor-secret-key-16",
            timeout_ms=1000,
            max_retries=0,
            total_budget_ms=5000,
            breaker=breaker,
            transport=httpx.MockTransport(fail_401),
            clock=clock,
        )
        try:
            with pytest.raises(VendorError) as exc_401:
                await client_401.get_quote(VALID_REQ, request_id="r-probe-401")
        finally:
            await client_401.aclose()
        assert exc_401.value.kind == "rejected"
        assert breaker.allow_request() is None

        # Also test bad_response releasing half-open probe, NaN JSON, and health network error.
        breaker.record_failure()
        clock.advance(5.0)

        def return_nan_or_err(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/healthz":
                raise httpx.ConnectError("down")
            return httpx.Response(
                200,
                content=b'{"quoteId":"q1","commissionRate":NaN,"totalCommission":1}',
                headers={"content-type": "application/json"},
            )

        client_nan = VendorClient(
            base_url="http://vendor.test",
            api_key="vendor-secret-key-16",
            timeout_ms=1000,
            max_retries=0,
            total_budget_ms=5000,
            breaker=breaker,
            transport=httpx.MockTransport(return_nan_or_err),
            clock=clock,
        )
        try:
            with pytest.raises(VendorError) as exc_nan:
                await client_nan.get_quote(VALID_REQ, request_id="r-probe-nan")
            assert await client_nan.check_health() is False
        finally:
            await client_nan.aclose()
        assert exc_nan.value.kind == "bad_response"
        assert breaker.allow_request() is None

    async def test_slow_drip_body_enforces_total_attempt_timeout_and_records_failure(self) -> None:
        import asyncio

        class _SlowDripStream(httpx.AsyncByteStream):
            async def __aiter__(self) -> AsyncIterator[bytes]:
                for chunk in (
                    b'{"quoteId":"q-drip",',
                    b'"commissionRate":0.0065,',
                    b'"totalCommission":',
                    b"3250.0}",
                ):
                    await asyncio.sleep(0.04)
                    yield chunk

        class _SlowDripTransport(httpx.AsyncBaseTransport):
            async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
                _ = request
                return httpx.Response(
                    200,
                    headers={"content-type": "application/json"},
                    stream=_SlowDripStream(),
                )

        breaker = CircuitBreaker(failure_threshold=1, open_ms=10_000)
        client = VendorClient(
            base_url="http://vendor.test",
            api_key="vendor-secret-key-16",
            timeout_ms=70,
            max_retries=0,
            total_budget_ms=500,
            breaker=breaker,
            transport=_SlowDripTransport(),
        )
        try:
            with pytest.raises(VendorError) as exc_info:
                await client.get_quote(VALID_REQ, request_id="r-slow-drip")
        finally:
            await client.aclose()

        assert exc_info.value.kind == "timeout"
        assert breaker.allow_request() is not None

    async def test_half_open_probe_released_on_cancellation_and_unexpected_exception(self) -> None:
        import asyncio

        clock = _FakeClock()
        breaker = CircuitBreaker(failure_threshold=1, open_ms=5_000, clock=clock)
        breaker.record_failure()
        clock.advance(5.0)

        call_num = 0

        def handler(_request: httpx.Request) -> httpx.Response:
            nonlocal call_num
            call_num += 1
            if call_num == 1:
                raise asyncio.CancelledError("caller disconnected during probe")
            if call_num == 2:
                raise RuntimeError("unexpected transport crash")
            return httpx.Response(
                200,
                json={
                    "quoteId": "q-after-cancel",
                    "commissionRate": 0.0065,
                    "totalCommission": 650,
                },
            )

        client = VendorClient(
            base_url="http://vendor.test",
            api_key="vendor-secret-key-16",
            timeout_ms=1000,
            max_retries=0,
            total_budget_ms=5000,
            breaker=breaker,
            transport=httpx.MockTransport(handler),
            clock=clock,
        )
        try:
            with pytest.raises(asyncio.CancelledError):
                await client.get_quote(VALID_REQ, request_id="r-probe-cancel")

            with pytest.raises(RuntimeError, match="unexpected transport crash"):
                await client.get_quote(VALID_REQ, request_id="r-probe-crash")

            # Next caller must be admitted as probe and recover instead of getting stuck 503.
            result = await client.get_quote(VALID_REQ, request_id="r-probe-recover")
            assert result.quote.quote_id == "q-after-cancel"
        finally:
            await client.aclose()
