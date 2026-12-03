"""CloudWatch EMF metric helper stubs."""

from __future__ import annotations

from typing import Any

EMF_NAMESPACE = "CommissionQuoteApp"


def build_emf_fields(
    *,
    service: str,
    route: str,
    duration_ms: int,
    vendor_attempts: int,
    vendor_failures: int,
    timestamp_ms: int | None = None,
) -> dict[str, Any]:
    _ = (service, route, duration_ms, vendor_attempts, vendor_failures, timestamp_ms)
    return {}
