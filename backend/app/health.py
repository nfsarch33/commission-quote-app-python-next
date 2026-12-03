"""Liveness (/healthz) and readiness (/readyz) endpoints."""

from __future__ import annotations

import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.errors import make_error_response


class HealthState:
    """Tracks graceful shutdown state and briefly caches vendor reachability."""

    def __init__(
        self,
        *,
        vendor_probe: Callable[[], Awaitable[bool]] | None = None,
        cache_ttl_s: float = 5.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._vendor_probe = vendor_probe
        self._cache_ttl_s = cache_ttl_s
        self._clock = clock
        self._shutting_down = False
        self._cached_reachable: bool | None = None
        self._cached_at = 0.0

    @property
    def is_shutting_down(self) -> bool:
        return self._shutting_down

    def mark_shutting_down(self) -> None:
        self._shutting_down = True

    async def vendor_status(self) -> str:
        if self._vendor_probe is None:
            return "unreachable"
        now = self._clock()
        if self._cached_reachable is None or (now - self._cached_at) >= self._cache_ttl_s:
            self._cached_reachable = await self._vendor_probe()
            self._cached_at = now
        return "reachable" if self._cached_reachable else "unreachable"


def create_health_router(state: HealthState) -> APIRouter:
    router = APIRouter()

    @router.get("/healthz")
    async def healthz() -> dict[str, str]:
        # Never calls the vendor: a vendor outage must never trigger restart cascades.
        return {"status": "ok"}

    @router.get("/readyz")
    async def readyz(request: Request) -> JSONResponse:
        if state.is_shutting_down:
            req_id = getattr(request.state, "request_id", None)
            if not isinstance(req_id, str) or not req_id:
                req_id = str(uuid.uuid4())
            return make_error_response(
                503,
                "SERVICE_UNAVAILABLE",
                "Service is shutting down.",
                req_id,
                headers={"Retry-After": "5"},
            )
        vendor = await state.vendor_status()
        return JSONResponse(status_code=200, content={"status": "ready", "vendor": vendor})

    return router
