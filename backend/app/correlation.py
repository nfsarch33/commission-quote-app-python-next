"""Request ID and W3C traceparent correlation stubs."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TraceContext:
    request_id: str
    trace_id: str
    span_id: str
    trace_flags: str = "01"

    @property
    def traceparent(self) -> str:
        return f"00-{self.trace_id}-{self.span_id}-{self.trace_flags}"


def resolve_request_id(incoming: str | None) -> str:
    _ = incoming
    return "stub-request-id"


def resolve_trace_context(
    incoming_request_id: str | None,
    incoming_traceparent: str | None,
) -> TraceContext:
    _ = (incoming_request_id, incoming_traceparent)
    return TraceContext(request_id="stub", trace_id="0" * 32, span_id="0" * 16)
