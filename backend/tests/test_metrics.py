"""Tests for CloudWatch Embedded Metric Format (EMF) envelope construction."""

from __future__ import annotations

from app.metrics import EMF_NAMESPACE, build_emf_fields


class TestBuildEmfFields:
    def test_builds_valid_cloudwatch_emf_envelope(self) -> None:
        fields = build_emf_fields(
            service="bff",
            route="/api/quotes",
            duration_ms=42,
            vendor_attempts=2,
            vendor_failures=1,
            timestamp_ms=1_700_000_000_123,
        )

        aws = fields["_aws"]
        assert isinstance(aws, dict)
        assert aws["Timestamp"] == 1_700_000_000_123

        directives = aws["CloudWatchMetrics"]
        assert isinstance(directives, list) and len(directives) == 1
        directive = directives[0]
        assert directive["Namespace"] == EMF_NAMESPACE
        assert not EMF_NAMESPACE.startswith("AWS/")
        assert directive["Dimensions"] == [["Service", "Route"]]
        assert directive["Metrics"] == [
            {"Name": "RequestCount", "Unit": "Count"},
            {"Name": "RequestLatency", "Unit": "Milliseconds"},
            {"Name": "VendorAttempts", "Unit": "Count"},
            {"Name": "VendorFailures", "Unit": "Count"},
        ]

        assert fields["Service"] == "bff"
        assert fields["Route"] == "/api/quotes"
        assert fields["RequestCount"] == 1
        assert fields["RequestLatency"] == 42
        assert fields["VendorAttempts"] == 2
        assert fields["VendorFailures"] == 1
