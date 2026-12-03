"""CloudWatch Embedded Metric Format (EMF) payload builder."""

from __future__ import annotations

import time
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
    """Return root-level EMF metadata and metric fields for a single HTTP request."""
    ts_ms = timestamp_ms if timestamp_ms is not None else int(time.time() * 1000)
    return {
        "_aws": {
            "Timestamp": ts_ms,
            "CloudWatchMetrics": [
                {
                    "Namespace": EMF_NAMESPACE,
                    "Dimensions": [["Service", "Route"]],
                    "Metrics": [
                        {"Name": "RequestCount", "Unit": "Count"},
                        {"Name": "RequestLatency", "Unit": "Milliseconds"},
                        {"Name": "VendorAttempts", "Unit": "Count"},
                        {"Name": "VendorFailures", "Unit": "Count"},
                    ],
                }
            ],
        },
        "Service": service,
        "Route": route,
        "RequestCount": 1,
        "RequestLatency": duration_ms,
        "VendorAttempts": vendor_attempts,
        "VendorFailures": vendor_failures,
    }
