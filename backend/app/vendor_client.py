"""Resilient async HTTP client for the upstream commission quote vendor."""

from __future__ import annotations

import asyncio
import json
import random
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx
from pydantic import ValidationError

from app.circuit_breaker import CircuitBreaker
from app.contracts import QuoteRequest, QuoteResponse
from app.errors import VendorError, VendorFailureKind

RETRYABLE_STATUSES: frozenset[int] = frozenset({408, 409, 429, 500, 502, 503, 504})
RETRY_AFTER_STATUSES: frozenset[int] = frozenset({409, 429, 503})
MAX_RETRY_AFTER_S = 2.0


@dataclass(frozen=True, slots=True)
class VendorCallResult:
    quote: QuoteResponse
    attempts: int
    duration_ms: int
    failures: int


def _reject_json_constant(token: str) -> None:
    raise ValueError(f"Unsupported JSON constant: {token}")


def _parse_retry_after(header_value: str | None) -> int | None:
    if header_value is None:
        return None
    stripped = header_value.strip()
    if stripped.isdigit():
        return int(stripped)
    return None


def _parse_quote_bytes(raw: bytes) -> QuoteResponse:
    try:
        data = json.loads(raw.decode("utf-8"), parse_constant=_reject_json_constant)
        return QuoteResponse.model_validate(data)
    except (UnicodeDecodeError, ValueError, ValidationError) as exc:
        raise VendorError("bad_response", "Vendor response did not match the contract") from exc


class VendorClient:
    """Async vendor client with bounded retries, jitter, Retry-After, budget, and breaker."""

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
        clean_base = base_url.rstrip("/")
        self._quote_url = f"{clean_base}/v1/commission-quotes"
        self._health_url = f"{clean_base}/healthz"
        self._api_key = api_key
        self._timeout_s = timeout_ms / 1000.0
        self._max_retries = max_retries
        self._budget_s = total_budget_ms / 1000.0
        self._breaker = breaker
        self._clock = clock
        self._sleep = sleep
        self._rng = rng
        self._uuid_gen = uuid_gen
        self._client = httpx.AsyncClient(transport=transport)

    async def aclose(self) -> None:
        await self._client.aclose()

    def _next_delay_s(self, attempt: int, retry_after_s: int | None) -> float:
        if retry_after_s is not None:
            return min(float(retry_after_s), MAX_RETRY_AFTER_S)
        base_ms = 200.0 * float(1 << (attempt - 2))
        jitter_ms = self._rng() * 100.0
        return (base_ms + jitter_ms) / 1000.0

    async def get_quote(
        self,
        req: QuoteRequest,
        *,
        request_id: str,
        traceparent: str | None = None,
    ) -> VendorCallResult:
        if self._breaker is not None:
            retry_after = self._breaker.allow_request()
            if retry_after is not None:
                raise VendorError(
                    "circuit_open",
                    "Vendor circuit breaker is open",
                    retry_after=retry_after,
                    attempts=0,
                    duration_ms=0,
                )

        # One idempotency key per user request, sent on every retry attempt.
        idempotency_key = self._uuid_gen()
        headers = {
            "content-type": "application/json",
            "api-key": self._api_key,
            "idempotency-key": idempotency_key,
            "x-request-id": request_id,
        }
        if traceparent:
            headers["traceparent"] = traceparent
        body_bytes = json.dumps(req.model_dump(by_alias=True), separators=(",", ":")).encode(
            "utf-8"
        )

        start = self._clock()
        attempts = 0
        all_timeouts = True
        last_message = "Vendor unavailable"
        last_retry_after: int | None = None
        pending_retry_after: int | None = None
        breaker_settled = False

        try:
            for attempt in range(1, self._max_retries + 2):
                if attempt > 1:
                    delay_s = self._next_delay_s(attempt, pending_retry_after)
                    pending_retry_after = None
                    if (self._clock() - start) + delay_s >= self._budget_s:
                        break
                    await self._sleep(delay_s)

                remaining_s = self._budget_s - (self._clock() - start)
                if remaining_s <= 0:
                    break

                attempts = attempt
                attempt_timeout = min(self._timeout_s, remaining_s)
                try:
                    async with (
                        asyncio.timeout(attempt_timeout),
                        self._client.stream(
                            "POST",
                            self._quote_url,
                            headers=headers,
                            content=body_bytes,
                            timeout=attempt_timeout,
                        ) as res,
                    ):
                        status = res.status_code
                        if 200 <= status < 300:
                            raw = await res.aread()
                            try:
                                quote = _parse_quote_bytes(raw)
                            except VendorError as bad_err:
                                raise VendorError(
                                    "bad_response",
                                    str(bad_err),
                                    attempts=attempts,
                                    duration_ms=int((self._clock() - start) * 1000),
                                ) from None
                            if self._breaker is not None:
                                self._breaker.record_success()
                            breaker_settled = True
                            return VendorCallResult(
                                quote=quote,
                                attempts=attempts,
                                duration_ms=int((self._clock() - start) * 1000),
                                failures=attempts - 1,
                            )

                        if status in RETRYABLE_STATUSES:
                            all_timeouts = False
                            last_message = f"Vendor returned {status}"
                            if status in RETRY_AFTER_STATUSES:
                                parsed_ra = _parse_retry_after(res.headers.get("retry-after"))
                                pending_retry_after = parsed_ra
                                last_retry_after = (
                                    min(parsed_ra, int(MAX_RETRY_AFTER_S))
                                    if parsed_ra is not None
                                    else None
                                )
                            continue

                        # Non-retryable 4xx: never retry, and do not trip the circuit breaker.
                        raise VendorError(
                            "rejected",
                            f"Vendor returned {status}",
                            attempts=attempts,
                            duration_ms=int((self._clock() - start) * 1000),
                        )
                except (httpx.TimeoutException, TimeoutError):
                    last_message = f"No response within {int(self._timeout_s * 1000)}ms"
                    continue
                except httpx.HTTPError as exc:
                    all_timeouts = False
                    last_message = f"Network error: {exc}"
                    continue

            if self._breaker is not None:
                self._breaker.record_failure()
            breaker_settled = True

            final_kind: VendorFailureKind = (
                "timeout" if all_timeouts and attempts > 0 else "unavailable"
            )
            raise VendorError(
                final_kind,
                last_message,
                retry_after=last_retry_after if final_kind == "unavailable" else None,
                attempts=attempts,
                duration_ms=int((self._clock() - start) * 1000),
            )
        finally:
            if not breaker_settled and self._breaker is not None:
                self._breaker.release_probe()

    async def check_health(self) -> bool:
        """Probe vendor /healthz with our api-key without throwing."""
        try:
            async with self._client.stream(
                "GET",
                self._health_url,
                headers={"api-key": self._api_key},
                timeout=min(self._timeout_s, 2.0),
            ) as res:
                return res.status_code == 200
        except httpx.HTTPError:
            return False
