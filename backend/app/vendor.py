"""Mock vendor service stubs."""

from __future__ import annotations

import asyncio
import logging
import random
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI
from fastapi.responses import JSONResponse


def is_valid_api_key(provided: str | None, expected: str) -> bool:
    _ = (provided, expected)
    return False


def create_vendor_app(
    *,
    api_key: str,
    failure_rate: float = 0.2,
    slow_rate: float = 0.05,
    slow_ms: int = 3000,
    latency_ms: tuple[int, int] = (100, 600),
    idempotency_max_entries: int = 10_000,
    rng: Callable[[], float] = random.random,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    uuid_gen: Callable[[], str] = lambda: str(uuid.uuid4()),
    logger: logging.Logger | None = None,
) -> FastAPI:
    _ = (
        api_key,
        failure_rate,
        slow_rate,
        slow_ms,
        latency_ms,
        idempotency_max_entries,
        rng,
        uuid_gen,
        logger,
    )
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    in_flight = False

    @app.get("/healthz")
    async def healthz() -> JSONResponse:
        return JSONResponse(status_code=501, content={"error": "NOT_IMPLEMENTED"})

    @app.post("/v1/commission-quotes")
    async def create_quote() -> JSONResponse:
        nonlocal in_flight
        if not in_flight:
            in_flight = True
            try:
                await sleep(0.0)
            finally:
                in_flight = False
        return JSONResponse(status_code=501, content={"error": "NOT_IMPLEMENTED"})

    return app
