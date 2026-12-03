"""Startup configuration stubs."""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import BaseModel


class ConfigError(ValueError):
    """Raised when required environment variables are missing or invalid."""


class BffSettings(BaseModel):
    node_env: str = "test"
    bff_port: int = 8000
    vendor_base_url: str = "http://127.0.0.1:8001"
    vendor_api_key: str | None = "stub-vendor-api-key-0000"
    vendor_api_key_secret_arn: str | None = None
    aws_region: str | None = None
    allow_insecure_vendor_url: bool = True
    vendor_timeout_ms: int = 2000
    vendor_max_retries: int = 2
    vendor_total_budget_ms: int = 8000
    breaker_failure_threshold: int = 5
    breaker_open_ms: int = 10_000
    log_level: str = "info"
    log_format: str = "json"
    shutdown_timeout_ms: int = 10_000


class VendorSettings(BaseModel):
    vendor_port: int = 8001
    vendor_api_key: str = "stub-vendor-key"
    failure_rate: float = 0.0
    slow_rate: float = 0.0
    idempotency_max_entries: int = 10_000
    log_level: str = "info"
    shutdown_timeout_ms: int = 10_000


def load_bff_settings(env: Mapping[str, str] | None = None) -> BffSettings:
    _ = env
    return BffSettings()


def load_vendor_settings(env: Mapping[str, str] | None = None) -> VendorSettings:
    _ = env
    return VendorSettings()
