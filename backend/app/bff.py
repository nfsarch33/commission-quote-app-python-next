"""Backend-for-Frontend (BFF) FastAPI application."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from typing import Any, Protocol

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.contracts import LIMITS, QuoteRequest, to_field_errors
from app.correlation import resolve_trace_context
from app.errors import AppError, VendorError, make_error_response, register_bff_error_handlers
from app.health import HealthState, create_health_router
from app.logging import bind_correlation, log_http_request, reset_correlation
from app.vendor_client import VendorCallResult

EXPECTED_CSP = (
    "default-src 'self'; "
    "script-src 'self'; "
    "style-src 'self'; "
    "img-src 'self' data:; "
    "connect-src 'self'; "
    "frame-ancestors 'none'; "
    "base-uri 'self'; "
    "form-action 'self'"
)

_SECURITY_HEADERS: tuple[tuple[bytes, bytes], ...] = (
    (b"cache-control", b"no-store"),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"x-frame-options", b"DENY"),
    (b"content-security-policy", EXPECTED_CSP.encode("ascii")),
)


class QuoteVendor(Protocol):
    async def get_quote(
        self,
        req: QuoteRequest,
        *,
        request_id: str,
        traceparent: str | None = None,
    ) -> VendorCallResult: ...

    async def check_health(self) -> bool: ...


def _reject_json_constant(token: str) -> None:
    raise ValueError(f"Unsupported JSON constant: {token}")


async def _read_body_bounded(request: Request, max_bytes: int) -> bytes:
    content_length = request.headers.get("content-length")
    if content_length is not None and content_length.strip().isdigit():
        if int(content_length.strip()) > max_bytes:
            raise AppError(413, "PAYLOAD_TOO_LARGE", "Request body is too large.")
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > max_bytes:
            raise AppError(413, "PAYLOAD_TOO_LARGE", "Request body is too large.")
        chunks.append(chunk)
    return b"".join(chunks)


def _header_value(scope: Scope, target: bytes) -> str | None:
    raw_headers: list[tuple[bytes, bytes]] = scope.get("headers", [])
    for key, val in raw_headers:
        if key.lower() == target:
            return val.decode("latin-1")
    return None


class _BffRequestMiddleware:
    """Binds correlation IDs, sets security headers, catches unhandled errors, and logs requests."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        logger: logging.Logger,
        log_format: str,
        clock: Callable[[], float],
    ) -> None:
        self._app = app
        self._logger = logger
        self._log_format = log_format
        self._clock = clock

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":  # pragma: no cover
            await self._app(scope, receive, send)
            return

        ctx = resolve_trace_context(
            _header_value(scope, b"x-request-id"),
            _header_value(scope, b"traceparent"),
        )
        state = scope.setdefault("state", {})
        state["request_id"] = ctx.request_id
        state["traceparent"] = ctx.traceparent
        state["vendor_attempts"] = 0
        state["vendor_duration_ms"] = 0
        state["vendor_failures"] = 0

        tokens = bind_correlation(ctx)
        start = self._clock()
        status_code = 500
        response_started = False

        async def send_with_headers(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = int(message["status"])
                headers = [
                    (k, v) for k, v in message.get("headers", []) if k.lower() != b"x-powered-by"
                ]
                existing = {k.lower() for k, _ in headers}
                for key, val in _SECURITY_HEADERS:
                    if key not in existing:
                        headers.append((key, val))
                headers.append((b"x-request-id", ctx.request_id.encode("ascii")))
                headers.append((b"traceparent", ctx.traceparent.encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            try:
                await self._app(scope, receive, send_with_headers)
            except Exception as exc:
                self._logger.error("unhandled_exception", exc_info=exc)
                if not response_started:
                    resp = make_error_response(
                        500, "INTERNAL_ERROR", "Something went wrong.", ctx.request_id
                    )
                    await resp(scope, receive, send_with_headers)
        finally:
            duration_ms = int((self._clock() - start) * 1000)
            route_obj = scope.get("route")
            # Bound route label to matched templates so 404 scans cannot explode EMF cardinality.
            route_path = getattr(route_obj, "path", None) or "unmatched"
            log_http_request(
                self._logger,
                method=str(scope.get("method", "GET")),
                route=str(route_path),
                status=status_code,
                duration_ms=duration_ms,
                vendor_attempts=int(state.get("vendor_attempts", 0)),
                vendor_duration_ms=int(state.get("vendor_duration_ms", 0)),
                vendor_failures=int(state.get("vendor_failures", 0)),
                log_format=self._log_format,
                service="bff",
            )
            reset_correlation(tokens)


def create_bff_app(
    *,
    vendor_client: QuoteVendor,
    health_state: HealthState | None = None,
    log_format: str = "json",
    logger: logging.Logger | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> FastAPI:
    log = logger or logging.getLogger("app.bff")
    state = health_state or HealthState(vendor_probe=vendor_client.check_health, clock=clock)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(
        _BffRequestMiddleware,
        logger=log,
        log_format=log_format,
        clock=clock,
    )
    register_bff_error_handlers(app, logger=log)
    app.include_router(create_health_router(state))

    @app.post("/api/quotes")
    async def create_quote(request: Request) -> JSONResponse:
        raw_body = await _read_body_bounded(request, LIMITS.max_body_bytes)
        try:
            decoded: Any = json.loads(
                raw_body.decode("utf-8"), parse_constant=_reject_json_constant
            )
        except (UnicodeDecodeError, ValueError):
            raise AppError(400, "BAD_JSON", "Request body is not valid JSON.") from None

        try:
            quote_req = QuoteRequest.model_validate(decoded)
        except ValidationError as exc:
            raise AppError(
                400,
                "VALIDATION_ERROR",
                "Some loan details are invalid.",
                details=to_field_errors(exc),
            ) from None

        try:
            result = await vendor_client.get_quote(
                quote_req,
                request_id=request.state.request_id,
                traceparent=request.state.traceparent,
            )
        except VendorError as err:
            request.state.vendor_attempts = err.attempts
            request.state.vendor_duration_ms = err.duration_ms
            request.state.vendor_failures = err.attempts if err.attempts > 0 else 1
            raise

        request.state.vendor_attempts = result.attempts
        request.state.vendor_duration_ms = result.duration_ms
        request.state.vendor_failures = result.failures
        return JSONResponse(status_code=200, content=result.quote.model_dump(by_alias=True))

    return app
