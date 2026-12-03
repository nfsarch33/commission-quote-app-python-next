"""Mock third-party commission quote vendor service."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import random
import secrets
import uuid
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.contracts import (
    LIMITS,
    QuoteRequest,
    QuoteResponse,
    VendorErrorBody,
    VendorErrorDetail,
    price_quote,
)

_VENDOR_SECURITY_HEADERS: tuple[tuple[bytes, bytes], ...] = (
    (b"cache-control", b"no-store"),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"no-referrer"),
    (b"x-frame-options", b"DENY"),
)


_AUTH_HMAC_KEY = secrets.token_bytes(32)


def _hmac_digest(value: str) -> bytes:
    return hmac.new(_AUTH_HMAC_KEY, value.encode("utf-8"), hashlib.sha256).digest()


def is_valid_api_key(provided: str | None, expected: str) -> bool:
    """Compare keyed HMAC-SHA256 digests in constant time so length and prefix never leak."""
    if not provided:
        return False
    return hmac.compare_digest(_hmac_digest(provided), _hmac_digest(expected))


def _vendor_error(
    status: int,
    code: str,
    message: str,
    *,
    issues: list[dict[str, object]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = VendorErrorBody(error=VendorErrorDetail(code=code, message=message, issues=issues))
    return JSONResponse(
        status_code=status,
        content=body.model_dump(exclude_none=True),
        headers=headers,
    )


def _reject_json_constant(token: str) -> None:
    raise ValueError(f"Unsupported JSON constant: {token}")


def _check_content_type(content_type: str | None) -> bool:
    """Allow application/json (or omitted header) with UTF-8 charset only."""
    if not content_type:
        return True
    parts = [p.strip() for p in content_type.split(";")]
    media_type = parts[0].lower()
    if media_type != "application/json":
        return False
    for param in parts[1:]:
        if "=" in param:
            key, val = param.split("=", 1)
            if key.strip().lower() == "charset":
                charset = val.strip().strip('"').lower()
                if charset not in {"utf-8", "utf8"}:
                    return False
    return True


async def _read_body_bounded(request: Request, max_bytes: int) -> bytes | None:
    content_length = request.headers.get("content-length")
    if content_length is not None and content_length.strip().isdigit():
        if int(content_length.strip()) > max_bytes:
            return None
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > max_bytes:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def _payload_hash(req: QuoteRequest) -> str:
    canonical = json.dumps(req.model_dump(by_alias=True), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class _StoredReplay:
    payload_hash: str
    quote: QuoteResponse


class _VendorSecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":  # pragma: no cover
            await self._app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                existing = {k.lower() for k, _ in headers}
                for key, val in _VENDOR_SECURITY_HEADERS:
                    if key not in existing:
                        headers.append((key, val))
                message = {**message, "headers": headers}
            await send(message)

        await self._app(scope, receive, send_with_headers)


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
    log = logger or logging.getLogger("app.vendor")
    replays: OrderedDict[str, _StoredReplay] = OrderedDict()
    in_progress: dict[str, str] = {}

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(_VendorSecurityHeadersMiddleware)

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exc(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        headers = dict(exc.headers) if exc.headers else None
        if exc.status_code == 404:
            return _vendor_error(404, "NOT_FOUND", "Route not found", headers=headers)
        if exc.status_code == 405:
            return _vendor_error(
                405,
                "METHOD_NOT_ALLOWED",
                "Method not allowed",
                headers=headers,
            )
        return _vendor_error(
            exc.status_code,
            "HTTP_ERROR",
            str(exc.detail) if exc.detail else "Request failed",
            headers=headers,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(_request: Request, exc: Exception) -> JSONResponse:
        log.error("vendor_unhandled_exception", exc_info=exc)
        return _vendor_error(500, "INTERNAL_ERROR", "Internal vendor error")

    @app.get("/healthz")
    async def healthz(request: Request) -> JSONResponse:
        if not is_valid_api_key(request.headers.get("api-key"), api_key):
            return _vendor_error(
                401,
                "UNAUTHORIZED",
                "Missing or invalid api-key",
                headers={"WWW-Authenticate": "ApiKey"},
            )
        return JSONResponse(status_code=200, content={"status": "ok"})

    @app.post("/v1/commission-quotes")
    async def create_quote(request: Request) -> JSONResponse:
        # 1. Auth runs before any body is read.
        if not is_valid_api_key(request.headers.get("api-key"), api_key):
            return _vendor_error(
                401,
                "UNAUTHORIZED",
                "Missing or invalid api-key",
                headers={"WWW-Authenticate": "ApiKey"},
            )

        # 2. Parse: content-type/charset, bounded body size, strict JSON.
        if not _check_content_type(request.headers.get("content-type")):
            return _vendor_error(
                415,
                "UNSUPPORTED_MEDIA_TYPE",
                "Content-Type must be application/json with UTF-8 charset",
            )

        raw_body = await _read_body_bounded(request, LIMITS.max_body_bytes)
        if raw_body is None:
            return _vendor_error(413, "PAYLOAD_TOO_LARGE", "Request body exceeds 10 KB limit")

        try:
            decoded: Any = json.loads(
                raw_body.decode("utf-8"), parse_constant=_reject_json_constant
            )
        except (UnicodeDecodeError, ValueError):
            return _vendor_error(400, "MALFORMED_JSON", "Request body is not valid JSON")

        # 3. Validate.
        try:
            quote_req = QuoteRequest.model_validate(decoded)
        except ValidationError as exc:
            issues: list[dict[str, object]] = [
                {"path": list(err.get("loc", ())), "message": str(err.get("msg", "Invalid"))}
                for err in exc.errors()
            ]
            return _vendor_error(400, "INVALID_REQUEST", "Invalid request", issues=issues)

        # 4. Idempotency (IETF draft-09).
        idem_key = request.headers.get("idempotency-key")
        req_hash = _payload_hash(quote_req) if idem_key else ""
        if idem_key:
            active_hash = in_progress.get(idem_key)
            if active_hash is not None:
                if active_hash != req_hash:
                    return _vendor_error(
                        422,
                        "IDEMPOTENCY_KEY_REUSED",
                        "Idempotency-Key was already used with a different payload",
                    )
                return _vendor_error(
                    409,
                    "IDEMPOTENCY_KEY_IN_PROGRESS",
                    "A request with this Idempotency-Key is already in progress",
                )
            stored = replays.get(idem_key)
            if stored is not None:
                if stored.payload_hash != req_hash:
                    return _vendor_error(
                        422,
                        "IDEMPOTENCY_KEY_REUSED",
                        "Idempotency-Key was already used with a different payload",
                    )
                return JSONResponse(status_code=200, content=stored.quote.model_dump(by_alias=True))
            in_progress[idem_key] = req_hash

        try:
            # 5. Simulated latency and random failures.
            min_lat, max_lat = latency_ms
            if rng() < slow_rate:
                delay_ms = float(slow_ms)
            else:
                delay_ms = min_lat + rng() * (max_lat - min_lat)
            await sleep(delay_ms / 1000.0)

            if rng() < failure_rate:
                if rng() < 0.5:
                    return _vendor_error(500, "INTERNAL_ERROR", "Simulated vendor failure")
                return _vendor_error(
                    503,
                    "SERVICE_UNAVAILABLE",
                    "Simulated vendor failure",
                    headers={"Retry-After": "1"},
                )

            # 6. Price and store (only successes are stored).
            commission_rate, total_commission = price_quote(quote_req)
            quote = QuoteResponse(
                quote_id=uuid_gen(),
                commission_rate=commission_rate,
                total_commission=total_commission,
            )
            if idem_key:
                while len(replays) >= idempotency_max_entries:
                    replays.popitem(last=False)
                replays[idem_key] = _StoredReplay(payload_hash=req_hash, quote=quote)
            return JSONResponse(status_code=200, content=quote.model_dump(by_alias=True))
        finally:
            if idem_key:
                in_progress.pop(idem_key, None)

    return app
