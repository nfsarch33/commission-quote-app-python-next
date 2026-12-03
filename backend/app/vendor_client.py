"""Async vendor client stubs."""

from __future__ import annotations

import asyncio
import random
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx

from app.circuit_breaker import CircuitBreaker
from app.contracts import QuoteRequest, QuoteResponse
from app.errors import VendorError


@dataclass(frozen=True, slots=True)
class VendorCallResult:
    quote: QuoteResponse
    attempts: int
    duration_ms: int
    failures: int


class VendorClient:
    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        timeout_ms: int = 2000,
        max_retries: int = 2,
        total_budget_ms: int = 8000,
        breaker: CircuitBreaker | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        rng: Callable[[], float] = random.random,
        uuid_gen: Callable[[], str] = lambda: str(uuid.uuid4()),
    ) -> None:
        _ = (
            base_url,
            api_key,
            timeout_ms,
            max_retries,
            total_budget_ms,
            breaker,
            clock,
            sleep,
            rng,
            uuid_gen,
        )
        self._client = httpx.AsyncClient(transport=transport)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def get_quote(
        self,
        req: QuoteRequest,
        *,
        request_id: str,
        traceparent: str | None = None,
    ) -> VendorCallResult:
        _ = (req, request_id, traceparent)
        raise VendorError("unavailable", "VendorClient stub not yet implemented")

    async def check_health(self) -> bool:
        return False
