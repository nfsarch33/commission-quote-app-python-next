"""Request ID and W3C Trace Context (traceparent) parsing and propagation."""

from __future__ import annotations

import re
import secrets
import uuid
from dataclasses import dataclass

REQUEST_ID_RE = re.compile(r"^[\w-]{1,64}$", re.ASCII)
TRACEPARENT_RE = re.compile(
    r"^00-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})$",
    re.ASCII,
)
_ZERO_TRACE_ID = "0" * 32
_ZERO_SPAN_ID = "0" * 16


@dataclass(frozen=True, slots=True)
class TraceContext:
    request_id: str
    trace_id: str
    span_id: str
    trace_flags: str = "01"

    @property
    def traceparent(self) -> str:
        return f"00-{self.trace_id}-{self.span_id}-{self.trace_flags}"


def _random_nonzero_hex(num_bytes: int) -> str:
    zero = "0" * (num_bytes * 2)
    value = secrets.token_hex(num_bytes)
    while value == zero:  # pragma: no cover - 2^-64 probability
        value = secrets.token_hex(num_bytes)
    return value


def resolve_request_id(incoming: str | None) -> str:
    if incoming is not None and REQUEST_ID_RE.match(incoming):
        return incoming
    return str(uuid.uuid4())


def resolve_trace_context(
    incoming_request_id: str | None,
    incoming_traceparent: str | None,
) -> TraceContext:
    request_id = resolve_request_id(incoming_request_id)
    span_id = _random_nonzero_hex(8)
    if incoming_traceparent is not None:
        match = TRACEPARENT_RE.match(incoming_traceparent.strip())
        if match:
            trace_id, parent_id, flags = match.groups()
            if trace_id != _ZERO_TRACE_ID and parent_id != _ZERO_SPAN_ID:
                return TraceContext(
                    request_id=request_id,
                    trace_id=trace_id,
                    span_id=span_id,
                    trace_flags=flags,
                )
    return TraceContext(
        request_id=request_id,
        trace_id=_random_nonzero_hex(16),
        span_id=span_id,
        trace_flags="01",
    )
