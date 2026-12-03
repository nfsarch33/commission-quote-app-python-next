"""Tests for structured JSON logging, contextvars correlation, and EMF output."""

from __future__ import annotations

import io
import json
import logging

from app.correlation import TraceContext
from app.logging import (
    bind_correlation,
    configure_logger,
    log_http_request,
    reset_correlation,
)


class TestJsonLogging:
    def test_emits_single_json_line_with_bound_correlation_ids(self) -> None:
        stream = io.StringIO()
        logger = configure_logger("test.json.basic", level="info", stream=stream)
        ctx = TraceContext(
            request_id="req-99",
            trace_id="4bf92f3577b34da6a3ce929d0e0e4736",
            span_id="00f067aa0ba902b7",
        )
        tokens = bind_correlation(ctx)
        try:
            logger.info("server_started")
        finally:
            reset_correlation(tokens)

        lines = stream.getvalue().strip().splitlines()
        assert len(lines) == 1
        payload = json.loads(lines[0])
        assert payload["level"] == "info"
        assert payload["msg"] == "server_started"
        assert payload["requestId"] == "req-99"
        assert payload["traceId"] == ctx.trace_id
        assert payload["spanId"] == ctx.span_id
        assert "timestamp" in payload

    def test_log_http_request_json_and_emf_formats(self) -> None:
        json_stream = io.StringIO()
        json_logger = configure_logger("test.http.json", level="info", stream=json_stream)
        emf_stream = io.StringIO()
        emf_logger = configure_logger("test.http.emf", level="info", stream=emf_stream)

        ctx = TraceContext(
            request_id="req-100",
            trace_id="aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
            span_id="bbbbbbbbbbbbbbbb",
        )
        tokens = bind_correlation(ctx)
        try:
            log_http_request(
                json_logger,
                method="POST",
                route="/api/quotes",
                status=200,
                duration_ms=35,
                vendor_attempts=1,
                vendor_duration_ms=28,
                vendor_failures=0,
                log_format="json",
            )
            log_http_request(
                emf_logger,
                method="POST",
                route="/api/quotes",
                status=503,
                duration_ms=512,
                vendor_attempts=3,
                vendor_duration_ms=500,
                vendor_failures=3,
                log_format="emf",
                timestamp_ms=1_700_000_000_000,
            )
        finally:
            reset_correlation(tokens)

        json_entry = json.loads(json_stream.getvalue().strip())
        assert json_entry["msg"] == "http_request"
        assert json_entry["requestId"] == "req-100"
        assert json_entry["traceId"] == ctx.trace_id
        assert json_entry["method"] == "POST"
        assert json_entry["route"] == "/api/quotes"
        assert json_entry["status"] == 200
        assert json_entry["durationMs"] == 35
        assert json_entry["vendorAttempts"] == 1
        assert json_entry["vendorDurationMs"] == 28
        assert "_aws" not in json_entry

        emf_entry = json.loads(emf_stream.getvalue().strip())
        assert emf_entry["msg"] == "http_request"
        assert emf_entry["status"] == 503
        assert emf_entry["_aws"]["Timestamp"] == 1_700_000_000_000
        assert emf_entry["RequestCount"] == 1
        assert emf_entry["RequestLatency"] == 512
        assert emf_entry["VendorAttempts"] == 3
        assert emf_entry["VendorFailures"] == 3

    def test_exception_traceback_is_captured_in_log_line(self) -> None:
        stream = io.StringIO()
        logger = configure_logger("test.json.exc", level="error", stream=stream)
        try:
            raise ValueError("boom-details")
        except ValueError:
            logger.error("unhandled_exception", exc_info=True)

        entry = json.loads(stream.getvalue().strip())
        assert entry["level"] == "error"
        assert "ValueError: boom-details" in entry["exception"]

    def test_respects_configured_log_level(self) -> None:
        stream = io.StringIO()
        logger = configure_logger("test.json.level", level="warning", stream=stream)
        assert logger.level == logging.WARNING
        logger.info("ignored")
        logger.warning("kept")
        lines = stream.getvalue().strip().splitlines()
        assert len(lines) == 1
        assert json.loads(lines[0])["msg"] == "kept"
