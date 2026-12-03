"""Tests for the BFF FastAPI application, middleware, headers, logging, and error mapping."""

from __future__ import annotations

import io
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest

from app.bff import EXPECTED_CSP, create_bff_app
from app.circuit_breaker import CircuitBreaker
from app.contracts import QuoteRequest, QuoteResponse
from app.errors import VendorError, VendorFailureKind
from app.health import HealthState
from app.logging import configure_logger
from app.vendor_client import VendorCallResult, VendorClient

VALID_PAYLOAD = {"loanAmount": 100_000, "loanTermInMonths": 36, "riskBand": "MEDIUM"}
VALID_QUOTE = QuoteResponse(
    quote_id="22222222-2222-4222-8222-222222222222",
    commission_rate=0.0065,
    total_commission=650.0,
)


class _StubVendor:
    def __init__(
        self,
        *,
        result: VendorCallResult | None = None,
        error: Exception | None = None,
        healthy: bool = True,
    ) -> None:
        self.result = result or VendorCallResult(
            quote=VALID_QUOTE, attempts=1, duration_ms=15, failures=0
        )
        self.error = error
        self.healthy = healthy
        self.calls: list[dict[str, Any]] = []

    async def get_quote(
        self,
        req: QuoteRequest,
        *,
        request_id: str,
        traceparent: str | None = None,
    ) -> VendorCallResult:
        self.calls.append({"req": req, "request_id": request_id, "traceparent": traceparent})
        if self.error is not None:
            raise self.error
        return self.result

    async def check_health(self) -> bool:
        return self.healthy


def _assert_security_headers(res: httpx.Response) -> None:
    assert res.headers["cache-control"] == "no-store"
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["referrer-policy"] == "no-referrer"
    assert res.headers["x-frame-options"] == "DENY"
    assert res.headers["content-security-policy"] == EXPECTED_CSP
    assert "x-powered-by" not in res.headers
    assert res.headers["x-request-id"]
    assert res.headers["traceparent"].startswith("00-")


class TestBffQuotesAndCorrelation:
    async def test_returns_quote_propagates_correlation_and_logs_without_secrets_or_body(
        self,
    ) -> None:
        stream = io.StringIO()
        logger = configure_logger("test.bff.ok", level="info", stream=stream)
        vendor = _StubVendor()
        app = create_bff_app(vendor_client=vendor, logger=logger, log_format="json")

        incoming_trace = "4bf92f3577b34da6a3ce929d0e0e4736"
        incoming_tp = f"00-{incoming_trace}-00f067aa0ba902b7-01"

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://bff") as client:
            res = await client.post(
                "/api/quotes",
                json=VALID_PAYLOAD,
                headers={"x-request-id": "req-abc-123", "traceparent": incoming_tp},
            )

        assert res.status_code == 200
        assert res.json() == VALID_QUOTE.model_dump(by_alias=True)
        _assert_security_headers(res)
        assert res.headers["x-request-id"] == "req-abc-123"
        assert res.headers["traceparent"].startswith(f"00-{incoming_trace}-")
        assert res.headers["traceparent"] != incoming_tp

        assert len(vendor.calls) == 1
        assert vendor.calls[0]["request_id"] == "req-abc-123"
        assert vendor.calls[0]["traceparent"] == res.headers["traceparent"]

        log_line = stream.getvalue().strip()
        assert "loanAmount" not in log_line
        assert "MEDIUM" not in log_line
        entry = json.loads(log_line)
        assert entry["msg"] == "http_request"
        assert entry["requestId"] == "req-abc-123"
        assert entry["traceId"] == incoming_trace
        assert entry["method"] == "POST"
        assert entry["route"] == "/api/quotes"
        assert entry["status"] == 200
        assert entry["vendorAttempts"] == 1
        assert entry["vendorDurationMs"] == 15

    async def test_emits_emf_envelope_when_log_format_is_emf(self) -> None:
        stream = io.StringIO()
        logger = configure_logger("test.bff.emf", level="info", stream=stream)
        vendor = _StubVendor(
            result=VendorCallResult(quote=VALID_QUOTE, attempts=2, duration_ms=40, failures=1)
        )
        app = create_bff_app(vendor_client=vendor, logger=logger, log_format="emf")

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://bff") as client:
            res = await client.post("/api/quotes", json=VALID_PAYLOAD)

        assert res.status_code == 200
        entry = json.loads(stream.getvalue().strip())
        assert "_aws" in entry
        assert entry["RequestCount"] == 1
        assert entry["VendorAttempts"] == 2
        assert entry["VendorFailures"] == 1

    async def test_emf_bounds_route_dimension_for_unmatched_404_paths(self) -> None:
        stream = io.StringIO()
        logger = configure_logger("test.bff.emf404", level="info", stream=stream)
        app = create_bff_app(vendor_client=_StubVendor(), logger=logger, log_format="emf")

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://bff") as client:
            res = await client.get("/api/random-unmatched-path-12345")

        assert res.status_code == 404
        entry = json.loads(stream.getvalue().strip())
        assert entry["Route"] == "unmatched"


class TestBffErrorResponses:
    async def test_validation_bad_json_and_payload_too_large(self) -> None:
        vendor = _StubVendor()
        app = create_bff_app(vendor_client=vendor)
        transport = httpx.ASGITransport(app=app)

        async def huge_chunks() -> AsyncIterator[bytes]:
            yield b'{"loanAmount":'
            yield b"1" * 11_000
            yield b"}"

        async with httpx.AsyncClient(transport=transport, base_url="http://bff") as client:
            r_val = await client.post(
                "/api/quotes",
                json={"loanAmount": 100, "loanTermInMonths": 0, "riskBand": "NOPE"},
            )
            r_bad = await client.post(
                "/api/quotes",
                content=b"{not-valid-json",
                headers={"content-type": "application/json"},
            )
            r_nan = await client.post(
                "/api/quotes",
                content=b'{"loanAmount": NaN, "loanTermInMonths": 12, "riskBand": "LOW"}',
                headers={"content-type": "application/json"},
            )
            r_large_cl = await client.post(
                "/api/quotes",
                content=b"{" + b" " * 10_300 + b"}",
                headers={"content-type": "application/json"},
            )
            r_large_stream = await client.post(
                "/api/quotes",
                content=huge_chunks(),
                headers={"content-type": "application/json"},
            )

        assert vendor.calls == []

        assert r_val.status_code == 400
        assert r_val.json()["error"]["code"] == "VALIDATION_ERROR"
        assert len(r_val.json()["error"]["details"]) == 3
        _assert_security_headers(r_val)

        assert r_bad.status_code == 400
        assert r_bad.json()["error"]["code"] == "BAD_JSON"
        _assert_security_headers(r_bad)

        assert r_nan.status_code == 400
        assert r_nan.json()["error"]["code"] == "BAD_JSON"

        assert r_large_cl.status_code == 413
        assert r_large_cl.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
        _assert_security_headers(r_large_cl)

        assert r_large_stream.status_code == 413
        assert r_large_stream.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"

    async def test_404_and_405_return_json_with_security_headers(self) -> None:
        app = create_bff_app(vendor_client=_StubVendor())
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://bff") as client:
            r404 = await client.get("/api/nope")
            r405 = await client.get("/api/quotes")

        assert r404.status_code == 404
        assert r404.json()["error"]["code"] == "NOT_FOUND"
        _assert_security_headers(r404)

        assert r405.status_code == 405
        assert r405.json()["error"]["code"] == "METHOD_NOT_ALLOWED"
        assert "POST" in r405.headers["allow"]
        _assert_security_headers(r405)

    @pytest.mark.parametrize(
        ("kind", "expected_status", "expected_code", "needs_retry_after"),
        [
            ("timeout", 504, "UPSTREAM_TIMEOUT", False),
            ("unavailable", 503, "UPSTREAM_UNAVAILABLE", True),
            ("circuit_open", 503, "UPSTREAM_CIRCUIT_OPEN", True),
            ("rejected", 502, "UPSTREAM_ERROR", False),
            ("bad_response", 502, "UPSTREAM_BAD_RESPONSE", False),
        ],
    )
    async def test_maps_all_vendor_failures_to_contract_status_table(
        self,
        kind: VendorFailureKind,
        expected_status: int,
        expected_code: str,
        needs_retry_after: bool,
    ) -> None:
        stream = io.StringIO()
        logger = configure_logger(f"test.bff.err.{kind}", level="info", stream=stream)
        vendor = _StubVendor(
            error=VendorError(kind, "failed", retry_after=3, attempts=2, duration_ms=55)
        )
        app = create_bff_app(vendor_client=vendor, logger=logger)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://bff") as client:
            res = await client.post("/api/quotes", json=VALID_PAYLOAD)

        assert res.status_code == expected_status
        assert res.json()["error"]["code"] == expected_code
        assert res.json()["error"]["requestId"] == res.headers["x-request-id"]
        _assert_security_headers(res)
        if needs_retry_after:
            assert res.headers["retry-after"] == "3"

        entry = json.loads(stream.getvalue().strip())
        assert entry["vendorAttempts"] == 2
        assert entry["vendorDurationMs"] == 55

    async def test_unexpected_exception_returns_500_with_headers_and_logged_traceback(self) -> None:
        stream = io.StringIO()
        logger = configure_logger("test.bff.500", level="info", stream=stream)
        vendor = _StubVendor(error=RuntimeError("super-secret-internal-failure"))
        app = create_bff_app(vendor_client=vendor, logger=logger)

        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://bff") as client:
            res = await client.post("/api/quotes", json=VALID_PAYLOAD)

        assert res.status_code == 500
        assert res.json()["error"]["code"] == "INTERNAL_ERROR"
        assert "super-secret-internal-failure" not in res.text
        assert "Traceback" not in res.text
        _assert_security_headers(res)

        lines = [json.loads(line) for line in stream.getvalue().strip().splitlines()]
        assert any("super-secret-internal-failure" in line.get("exception", "") for line in lines)
        assert any(line["msg"] == "http_request" and line["status"] == 500 for line in lines)

    async def test_healthz_and_readyz_served_with_security_headers(self) -> None:
        vendor_client = VendorClient(
            base_url="http://vendor.test",
            api_key="vendor-key-16-chars",
            breaker=CircuitBreaker(),
            transport=httpx.MockTransport(lambda _r: httpx.Response(200, json={"status": "ok"})),
        )
        health_state = HealthState(vendor_probe=vendor_client.check_health)
        app = create_bff_app(vendor_client=vendor_client, health_state=health_state)

        transport = httpx.ASGITransport(app=app)
        try:
            async with httpx.AsyncClient(transport=transport, base_url="http://bff") as client:
                r_health = await client.get("/healthz")
                r_ready = await client.get("/readyz")
                health_state.mark_shutting_down()
                r_draining = await client.get("/readyz")
        finally:
            await vendor_client.aclose()

        assert r_health.status_code == 200
        assert r_health.json() == {"status": "ok"}
        _assert_security_headers(r_health)

        assert r_ready.status_code == 200
        assert r_ready.json() == {"status": "ready", "vendor": "reachable"}
        _assert_security_headers(r_ready)

        assert r_draining.status_code == 503
        assert r_draining.headers["retry-after"] == "5"
        _assert_security_headers(r_draining)
