"""FastAPI BFF service stubs."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Protocol

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.contracts import QuoteRequest
from app.health import HealthState, create_health_router
from app.vendor_client import VendorCallResult

EXPECTED_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"


class QuoteVendor(Protocol):
    async def get_quote(
        self,
        req: QuoteRequest,
        *,
        request_id: str,
        traceparent: str | None = None,
    ) -> VendorCallResult: ...

    async def check_health(self) -> bool: ...


def create_bff_app(
    *,
    vendor_client: QuoteVendor,
    health_state: HealthState | None = None,
    log_format: str = "json",
    logger: logging.Logger | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> FastAPI:
    _ = (vendor_client, log_format, logger)
    state = health_state or HealthState(clock=clock)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.include_router(create_health_router(state))

    @app.post("/api/quotes")
    async def create_quote() -> JSONResponse:
        return JSONResponse(status_code=501, content={"error": "NOT_IMPLEMENTED"})

    return app
