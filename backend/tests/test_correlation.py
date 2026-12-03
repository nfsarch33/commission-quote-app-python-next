"""Tests for x-request-id and W3C traceparent correlation."""

from __future__ import annotations

import uuid

import pytest

from app.correlation import resolve_request_id, resolve_trace_context


class TestRequestId:
    @pytest.mark.parametrize("valid", ["req-123", "abc_DEF-09", "a" * 64, "1"])
    def test_keeps_valid_incoming_request_id(self, valid: str) -> None:
        assert resolve_request_id(valid) == valid

    @pytest.mark.parametrize(
        "invalid",
        [None, "", "a" * 65, "has space", "line\nbreak", "bad/slash", "req;drop"],
    )
    def test_generates_uuid_v4_for_missing_or_invalid_request_id(self, invalid: str | None) -> None:
        resolved = resolve_request_id(invalid)
        parsed = uuid.UUID(resolved)
        assert parsed.version == 4


class TestTraceContext:
    def test_continues_valid_incoming_traceparent_with_new_span_id(self) -> None:
        incoming_trace_id = "4bf92f3577b34da6a3ce929d0e0e4736"
        incoming_parent = "00f067aa0ba902b7"
        incoming = f"00-{incoming_trace_id}-{incoming_parent}-00"

        ctx = resolve_trace_context("req-42", incoming)
        assert ctx.request_id == "req-42"
        assert ctx.trace_id == incoming_trace_id
        assert ctx.trace_flags == "00"
        assert len(ctx.span_id) == 16
        assert ctx.span_id != incoming_parent
        assert ctx.span_id != "0" * 16
        assert ctx.traceparent == f"00-{incoming_trace_id}-{ctx.span_id}-00"

    @pytest.mark.parametrize(
        "bad_traceparent",
        [
            None,
            "",
            "not-a-traceparent",
            "ff-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
            "01-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01",
            f"00-{'0' * 32}-00f067aa0ba902b7-01",
            f"00-4bf92f3577b34da6a3ce929d0e0e4736-{'0' * 16}-01",
            "00-4BF92F3577B34DA6A3CE929D0E0E4736-00f067aa0ba902b7-01",
        ],
    )
    def test_creates_new_trace_when_traceparent_missing_or_invalid(
        self, bad_traceparent: str | None
    ) -> None:
        ctx = resolve_trace_context(None, bad_traceparent)
        assert len(ctx.trace_id) == 32
        assert ctx.trace_id != "0" * 32
        assert len(ctx.span_id) == 16
        assert ctx.span_id != "0" * 16
        assert ctx.trace_flags == "01"
        assert ctx.traceparent == f"00-{ctx.trace_id}-{ctx.span_id}-01"
