"""Health and readiness probe stubs."""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable

from fastapi import APIRouter
from fastapi.responses import JSONResponse


class HealthState:
    def __init__(
        self,
        *,
        vendor_probe: Callable[[], Awaitable[bool]] | None = None,
        cache_ttl_s: float = 5.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        _ = (vendor_probe, cache_ttl_s, clock)
        self._shutting_down = False

    def is_shutting_down(self) -> bool:
        return self._shutting_down

    def mark_shutting_down(self) -> None:
        self._shutting_down = True

    async def vendor_status(self) -> str:
        return "unreachable"


def create_health_router(state: HealthState) -> APIRouter:
    _ = state
    router = APIRouter()

    @router.get("/healthz")
    async def healthz() -> JSONResponse:
        return JSONResponse(status_code=501, content={"status": "stub"})

    @router.get("/readyz")
    async def readyz() -> JSONResponse:
        return JSONResponse(status_code=501, content={"status": "stub"})

    return router
