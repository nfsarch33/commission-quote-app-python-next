"""Structured JSON logging stubs."""

from __future__ import annotations

import contextvars
import logging
from typing import TextIO

from app.correlation import TraceContext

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


def bind_correlation(ctx: TraceContext) -> CorrelationTokens:
    _ = ctx
    return (request_id_var.set(None), trace_id_var.set(None), span_id_var.set(None))


def reset_correlation(tokens: CorrelationTokens) -> None:
    req_tok, trace_tok, span_tok = tokens
    request_id_var.reset(req_tok)
    trace_id_var.reset(trace_tok)
    span_id_var.reset(span_tok)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return record.getMessage()


def configure_logger(
    name: str,
    *,
    level: str = "info",
    stream: TextIO | None = None,
) -> logging.Logger:
    _ = (level, stream)
    return logging.getLogger(name)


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
    _ = (
        logger,
        method,
        route,
        status,
        duration_ms,
        vendor_attempts,
        vendor_duration_ms,
        vendor_failures,
        log_format,
        service,
        timestamp_ms,
    )
