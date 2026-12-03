"""Structured JSON logging via stdlib logging with contextvars correlation binding."""

from __future__ import annotations

import contextvars
import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any, TextIO

from app.correlation import TraceContext
from app.metrics import build_emf_fields

request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)
trace_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("trace_id", default=None)
span_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("span_id", default=None)

CorrelationTokens = tuple[
    contextvars.Token[str | None],
    contextvars.Token[str | None],
    contextvars.Token[str | None],
]

_LEVEL_MAP: dict[str, int] = {
    "debug": logging.DEBUG,
    "info": logging.INFO,
    "warning": logging.WARNING,
    "error": logging.ERROR,
}


def bind_correlation(ctx: TraceContext) -> CorrelationTokens:
    return (
        request_id_var.set(ctx.request_id),
        trace_id_var.set(ctx.trace_id),
        span_id_var.set(ctx.span_id),
    )


def reset_correlation(tokens: CorrelationTokens) -> None:
    req_tok, trace_tok, span_tok = tokens
    request_id_var.reset(req_tok)
    trace_id_var.reset(trace_tok)
    span_id_var.reset(span_tok)


class JsonFormatter(logging.Formatter):
    """Formats every log record as a single compact JSON line."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname.lower(),
            "msg": record.getMessage(),
        }
        req_id = request_id_var.get()
        if req_id is not None:
            payload["requestId"] = req_id
        trace_id = trace_id_var.get()
        if trace_id is not None:
            payload["traceId"] = trace_id
        span_id = span_id_var.get()
        if span_id is not None:
            payload["spanId"] = span_id

        extra_fields = getattr(record, "structured_fields", None)
        if isinstance(extra_fields, dict):
            payload.update(extra_fields)

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, separators=(",", ":"))


def configure_logger(
    name: str,
    *,
    level: str = "info",
    stream: TextIO | None = None,
) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(_LEVEL_MAP.get(level.lower(), logging.INFO))
    logger.handlers.clear()
    handler = logging.StreamHandler(stream if stream is not None else sys.stdout)
    handler.setFormatter(JsonFormatter())
    logger.addHandler(handler)
    logger.propagate = False
    return logger


def log_http_request(
    logger: logging.Logger,
    *,
    method: str,
    route: str,
    status: int,
    duration_ms: int,
    vendor_attempts: int = 0,
    vendor_duration_ms: int = 0,
    vendor_failures: int = 0,
    log_format: str = "json",
    service: str = "bff",
    timestamp_ms: int | None = None,
) -> None:
    fields: dict[str, Any] = {
        "method": method,
        "route": route,
        "status": status,
        "durationMs": duration_ms,
        "vendorAttempts": vendor_attempts,
        "vendorDurationMs": vendor_duration_ms,
    }
    if log_format == "emf":
        fields.update(
            build_emf_fields(
                service=service,
                route=route,
                duration_ms=duration_ms,
                vendor_attempts=vendor_attempts,
                vendor_failures=vendor_failures,
                timestamp_ms=timestamp_ms,
            )
        )
    logger.info("http_request", extra={"structured_fields": fields})
