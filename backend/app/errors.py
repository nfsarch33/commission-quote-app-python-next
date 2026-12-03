"""Application error types and FastAPI exception handlers enforcing the contract error shape."""

from __future__ import annotations

import logging
import uuid
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.contracts import ApiErrorBody, ErrorDetail, FieldError

VendorFailureKind = Literal["timeout", "unavailable", "circuit_open", "rejected", "bad_response"]


class AppError(Exception):
    """Domain or HTTP error serialized directly into the contract error shape."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        details: list[FieldError] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers


class VendorError(Exception):
    """Failure returned or raised while communicating with the upstream vendor."""

    def __init__(
        self,
        kind: VendorFailureKind,
        message: str,
        *,
        retry_after: int | None = None,
        attempts: int = 0,
        duration_ms: int = 0,
    ) -> None:
        super().__init__(message)
        self.kind = kind
        self.retry_after = retry_after
        self.attempts = attempts
        self.duration_ms = duration_ms


def vendor_error_to_app_error(err: VendorError) -> AppError:
    if err.kind == "timeout":
        return AppError(
            504,
            "UPSTREAM_TIMEOUT",
            "The quote service took too long to respond. Please try again.",
        )
    if err.kind == "unavailable":
        retry_after = max(1, err.retry_after) if err.retry_after is not None else 1
        return AppError(
            503,
            "UPSTREAM_UNAVAILABLE",
            "The quote service is temporarily unavailable. Please try again.",
            headers={"Retry-After": str(retry_after)},
        )
    if err.kind == "circuit_open":
        retry_after = max(1, err.retry_after) if err.retry_after is not None else 1
        return AppError(
            503,
            "UPSTREAM_CIRCUIT_OPEN",
            "The quote service is temporarily unavailable. Please try again shortly.",
            headers={"Retry-After": str(retry_after)},
        )
    if err.kind == "rejected":
        return AppError(502, "UPSTREAM_ERROR", "We could not get a quote right now.")
    return AppError(502, "UPSTREAM_BAD_RESPONSE", "We could not get a quote right now.")


def _request_id_for(request: Request) -> str:
    existing = getattr(request.state, "request_id", None)
    if isinstance(existing, str) and existing:
        return existing
    generated = str(uuid.uuid4())
    request.state.request_id = generated
    return generated


def make_error_response(
    status: int,
    code: str,
    message: str,
    request_id: str,
    *,
    details: list[FieldError] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    body = ApiErrorBody(
        error=ErrorDetail(code=code, message=message, request_id=request_id, details=details)
    )
    return JSONResponse(
        status_code=status,
        content=body.model_dump(by_alias=True, exclude_none=True),
        headers=headers,
    )


def register_bff_error_handlers(app: FastAPI, *, logger: logging.Logger | None = None) -> None:
    log = logger or logging.getLogger("app.bff")

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return make_error_response(
            exc.status,
            exc.code,
            exc.message,
            _request_id_for(request),
            details=exc.details,
            headers=exc.headers,
        )

    @app.exception_handler(VendorError)
    async def handle_vendor_error(request: Request, exc: VendorError) -> JSONResponse:
        mapped = vendor_error_to_app_error(exc)
        return make_error_response(
            mapped.status,
            mapped.code,
            mapped.message,
            _request_id_for(request),
            headers=mapped.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        req_id = _request_id_for(request)
        raw_errors = exc.errors()
        if any(err.get("type") == "json_invalid" for err in raw_errors):
            return make_error_response(400, "BAD_JSON", "Request body is not valid JSON.", req_id)
        details: list[FieldError] = []
        for err in raw_errors:
            loc = [str(p) for p in err.get("loc", ()) if p != "body"]
            field = ".".join(loc) or "body"
            details.append(FieldError(field=field, message=str(err.get("msg", "Invalid"))))
        return make_error_response(
            400,
            "VALIDATION_ERROR",
            "Some loan details are invalid.",
            req_id,
            details=details,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        req_id = _request_id_for(request)
        headers = dict(exc.headers) if exc.headers else None
        if exc.status_code == 404:
            return make_error_response(
                404, "NOT_FOUND", "Route not found.", req_id, headers=headers
            )
        if exc.status_code == 405:
            return make_error_response(
                405,
                "METHOD_NOT_ALLOWED",
                "Method not allowed for this route.",
                req_id,
                headers=headers,
            )
        return make_error_response(
            exc.status_code,
            "HTTP_ERROR",
            str(exc.detail) if exc.detail else "Request failed.",
            req_id,
            headers=headers,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        req_id = _request_id_for(request)
        log.error("unhandled_exception", exc_info=exc)
        return make_error_response(500, "INTERNAL_ERROR", "Something went wrong.", req_id)
