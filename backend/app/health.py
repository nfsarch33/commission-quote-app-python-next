"""Liveness (/healthz) and local-only readiness (/readyz) endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.errors import make_error_response


class HealthState:
    """Tracks graceful shutdown state for local readiness checks."""

    def __init__(self) -> None:
        self._shutting_down = False

    @property
    def is_shutting_down(self) -> bool:
        return self._shutting_down

    def mark_shutting_down(self) -> None:
        self._shutting_down = True


def create_health_router(state: HealthState) -> APIRouter:
    router = APIRouter()

    @router.get("/healthz")
    async def healthz() -> dict[str, str]:
        # Never calls the vendor: a vendor outage must never trigger restart cascades.
        return {"status": "ok"}

    @router.get("/readyz")
    async def readyz(request: Request) -> JSONResponse:
        # Local readiness only: never probe the vendor from an unauthenticated endpoint.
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
        return JSONResponse(status_code=200, content={"status": "ready"})

    return router
