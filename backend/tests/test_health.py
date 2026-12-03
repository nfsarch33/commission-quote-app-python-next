"""Tests for /healthz and /readyz endpoints and cached vendor reachability."""

from __future__ import annotations

import httpx
from fastapi import FastAPI

from app.health import HealthState, create_health_router


class _FakeClock:
    def __init__(self, initial: float = 0.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class TestHealthEndpoints:
    async def test_healthz_never_checks_vendor_and_stays_200_during_shutdown(self) -> None:
        probe_calls = 0

        async def probe() -> bool:
            nonlocal probe_calls
            probe_calls += 1
            return False

        state = HealthState(vendor_probe=probe)
        app = FastAPI()
        app.include_router(create_health_router(state))

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r1 = await client.get("/healthz")
            state.mark_shutting_down()
            r2 = await client.get("/healthz")

        assert r1.status_code == 200
        assert r1.json() == {"status": "ok"}
        assert r2.status_code == 200
        assert r2.json() == {"status": "ok"}
        assert probe_calls == 0

    async def test_readyz_reports_vendor_reachability_cached_without_failing(self) -> None:
        clock = _FakeClock(initial=10.0)
        results = iter([True, False])
        probe_calls = 0

        async def probe() -> bool:
            nonlocal probe_calls
            probe_calls += 1
            return next(results)

        state = HealthState(vendor_probe=probe, cache_ttl_s=5.0, clock=clock)
        app = FastAPI()
        app.include_router(create_health_router(state))

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r1 = await client.get("/readyz")
            clock.advance(2.0)
            r2 = await client.get("/readyz")
            clock.advance(4.0)
            r3 = await client.get("/readyz")

        assert r1.status_code == 200
        assert r1.json() == {"status": "ready", "vendor": "reachable"}
        assert r2.status_code == 200
        assert r2.json() == {"status": "ready", "vendor": "reachable"}
        assert r3.status_code == 200
        assert r3.json() == {"status": "ready", "vendor": "unreachable"}
        assert probe_calls == 2

    async def test_readyz_returns_503_with_retry_after_when_shutting_down(self) -> None:
        async def probe() -> bool:
            return True

        state = HealthState(vendor_probe=probe)
        state.mark_shutting_down()
        app = FastAPI()
        app.include_router(create_health_router(state))

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.get("/readyz")

        assert res.status_code == 503
        assert res.headers["retry-after"] == "5"
        err = res.json()["error"]
        assert err["code"] == "SERVICE_UNAVAILABLE"
        assert err["requestId"]

    async def test_readyz_reports_unreachable_when_no_probe_configured(self) -> None:
        state = HealthState()
        assert await state.vendor_status() == "unreachable"
