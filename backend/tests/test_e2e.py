"""End-to-end tests wiring the BFF app directly to the mock vendor app."""

from __future__ import annotations

import io
import json

import httpx

from app.bff import create_bff_app
from app.circuit_breaker import CircuitBreaker
from app.health import HealthState
from app.logging import configure_logger
from app.vendor import create_vendor_app
from app.vendor_client import VendorClient

SHARED_KEY = "shared-e2e-vendor-key-24"


class _FakeClock:
    def __init__(self, initial: float = 0.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


async def _no_sleep(_seconds: float) -> None:
    return None


class TestBffAndVendorEndToEnd:
    async def test_happy_path_pricing_and_readyz_probe(self) -> None:
        vendor_app = create_vendor_app(
            api_key=SHARED_KEY,
            failure_rate=0.0,
            slow_rate=0.0,
            sleep=_no_sleep,
        )
        vendor_client = VendorClient(
            base_url="http://vendor.internal",
            api_key=SHARED_KEY,
            timeout_ms=2000,
            max_retries=2,
            total_budget_ms=8000,
            breaker=CircuitBreaker(failure_threshold=5, open_ms=10_000),
            transport=httpx.ASGITransport(app=vendor_app),
            sleep=_no_sleep,
        )
        health_state = HealthState(vendor_probe=vendor_client.check_health)
        stream = io.StringIO()
        bff_app = create_bff_app(
            vendor_client=vendor_client,
            health_state=health_state,
            logger=configure_logger("test.e2e.ok", stream=stream),
            log_format="emf",
        )

        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=bff_app), base_url="http://bff.internal"
            ) as client:
                r_ready = await client.get("/readyz")
                r_quote = await client.post(
                    "/api/quotes",
                    json={"loanAmount": 1_001, "loanTermInMonths": 24, "riskBand": "LOW"},
                    headers={"x-request-id": "e2e-req-1"},
                )
        finally:
            await vendor_client.aclose()

        assert r_ready.status_code == 200
        assert r_ready.json() == {"status": "ready", "vendor": "reachable"}

        assert r_quote.status_code == 200
        data = r_quote.json()
        assert data["quoteId"]
        assert data["commissionRate"] == 0.005
        # Half-up integer cents: 1001.00 * 0.005 = 5.005 -> 5.01
        assert data["totalCommission"] == 5.01
        assert r_quote.headers["x-request-id"] == "e2e-req-1"

        logs = [json.loads(line) for line in stream.getvalue().strip().splitlines()]
        quote_log = next(e for e in logs if e["route"] == "/api/quotes")
        assert quote_log["vendorAttempts"] == 1
        assert "_aws" in quote_log

    async def test_transient_vendor_503_retries_and_succeeds(self) -> None:
        # Attempt 1: not slow (0.9), latency (0.0), fail (0.1), 503 (0.8)
        # Attempt 2: not slow (0.9), latency (0.0), succeed (0.9)
        rng_seq = iter([0.9, 0.0, 0.1, 0.8, 0.9, 0.0, 0.9])
        vendor_app = create_vendor_app(
            api_key=SHARED_KEY,
            failure_rate=0.5,
            slow_rate=0.05,
            rng=lambda: next(rng_seq),
            sleep=_no_sleep,
        )
        vendor_client = VendorClient(
            base_url="http://vendor.internal",
            api_key=SHARED_KEY,
            timeout_ms=2000,
            max_retries=2,
            total_budget_ms=8000,
            transport=httpx.ASGITransport(app=vendor_app),
            sleep=_no_sleep,
            rng=lambda: 0.0,
        )
        stream = io.StringIO()
        bff_app = create_bff_app(
            vendor_client=vendor_client,
            logger=configure_logger("test.e2e.retry", stream=stream),
        )

        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=bff_app), base_url="http://bff.internal"
            ) as client:
                res = await client.post(
                    "/api/quotes",
                    json={"loanAmount": 100_000, "loanTermInMonths": 60, "riskBand": "HIGH"},
                )
        finally:
            await vendor_client.aclose()

        assert res.status_code == 200
        assert res.json()["commissionRate"] == 0.008
        assert res.json()["totalCommission"] == 800.0
        entry = json.loads(stream.getvalue().strip())
        assert entry["vendorAttempts"] == 2

    async def test_wrong_api_key_maps_to_502_upstream_error_without_retry(self) -> None:
        vendor_app = create_vendor_app(
            api_key=SHARED_KEY, failure_rate=0.0, slow_rate=0.0, sleep=_no_sleep
        )
        vendor_client = VendorClient(
            base_url="http://vendor.internal",
            api_key="wrong-key-16-chars!!",
            timeout_ms=2000,
            max_retries=2,
            total_budget_ms=8000,
            transport=httpx.ASGITransport(app=vendor_app),
            sleep=_no_sleep,
        )
        stream = io.StringIO()
        bff_app = create_bff_app(
            vendor_client=vendor_client,
            logger=configure_logger("test.e2e.auth", stream=stream),
        )

        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=bff_app), base_url="http://bff.internal"
            ) as client:
                res = await client.post(
                    "/api/quotes",
                    json={"loanAmount": 50_000, "loanTermInMonths": 24, "riskBand": "MEDIUM"},
                )
        finally:
            await vendor_client.aclose()

        assert res.status_code == 502
        assert res.json()["error"]["code"] == "UPSTREAM_ERROR"
        entry = json.loads(stream.getvalue().strip())
        assert entry["vendorAttempts"] == 1

    async def test_circuit_breaker_opens_on_vendor_outage_then_recovers_via_probe(self) -> None:
        clock = _FakeClock()
        should_fail = True

        def toggle_rng() -> float:
            # First two calls fail with 503; once recovered, succeed.
            return 0.0 if should_fail else 0.9

        vendor_app = create_vendor_app(
            api_key=SHARED_KEY,
            failure_rate=0.5,
            slow_rate=0.0,
            rng=toggle_rng,
            sleep=_no_sleep,
        )
        breaker = CircuitBreaker(failure_threshold=2, open_ms=10_000, clock=clock)
        vendor_client = VendorClient(
            base_url="http://vendor.internal",
            api_key=SHARED_KEY,
            timeout_ms=2000,
            max_retries=0,
            total_budget_ms=8000,
            breaker=breaker,
            transport=httpx.ASGITransport(app=vendor_app),
            clock=clock,
            sleep=_no_sleep,
        )
        bff_app = create_bff_app(vendor_client=vendor_client, clock=clock)
        payload = {"loanAmount": 25_000, "loanTermInMonths": 12, "riskBand": "LOW"}

        try:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=bff_app), base_url="http://bff.internal"
            ) as client:
                r1 = await client.post("/api/quotes", json=payload)
                r2 = await client.post("/api/quotes", json=payload)
                r3_open = await client.post("/api/quotes", json=payload)

                should_fail = False
                clock.advance(10.0)
                r4_recovered = await client.post("/api/quotes", json=payload)
        finally:
            await vendor_client.aclose()

        assert r1.status_code == 503
        assert r1.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
        assert r2.status_code == 503
        assert r3_open.status_code == 503
        assert r3_open.json()["error"]["code"] == "UPSTREAM_CIRCUIT_OPEN"
        assert r3_open.headers["retry-after"] == "10"
        assert r4_recovered.status_code == 200
        assert r4_recovered.json()["totalCommission"] == 125.0
