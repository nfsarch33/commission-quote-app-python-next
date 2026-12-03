"""Tests for /healthz and local-only /readyz endpoints."""

from __future__ import annotations

import httpx
from fastapi import FastAPI

from app.health import HealthState, create_health_router


class TestHealthEndpoints:
    async def test_healthz_stays_200_during_shutdown(self) -> None:
        state = HealthState()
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

    async def test_readyz_is_local_only_and_returns_ready(self) -> None:
        state = HealthState()
        app = FastAPI()
        app.include_router(create_health_router(state))

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r1 = await client.get("/readyz")

        assert r1.status_code == 200
        assert r1.json() == {"status": "ready"}

    async def test_readyz_returns_503_with_retry_after_when_shutting_down(self) -> None:
        state = HealthState()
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
