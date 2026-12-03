"""Validated startup configuration for BFF and mock vendor services."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal
from urllib.parse import urlparse

from pydantic import Field, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

LogLevel = Literal["debug", "info", "warning", "error"]
LogFormat = Literal["json", "emf"]


class ConfigError(ValueError):
    """Raised at startup when required configuration is missing or invalid."""


def _format_config_error(service: str, exc: ValidationError) -> ConfigError:
    lines: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(part) for part in err.get("loc", ())) or "config"
        lines.append(f"  {loc}: {err.get('msg', 'invalid value')}")
    return ConfigError(f"Invalid {service} configuration:\n" + "\n".join(lines))


def _normalize_lower(value: object) -> object:
    return value.strip().lower() if isinstance(value, str) else value


class BffSettings(BaseSettings):
    model_config = SettingsConfigDict(
        populate_by_name=True,
        extra="ignore",
        case_sensitive=True,
    )

    node_env: str = Field(default="development", alias="NODE_ENV")
    bff_port: int = Field(default=3000, alias="BFF_PORT", ge=1, le=65535)
    vendor_base_url: str = Field(alias="VENDOR_BASE_URL")
    vendor_api_key: str | None = Field(default=None, alias="VENDOR_API_KEY")
    vendor_api_key_secret_arn: str | None = Field(default=None, alias="VENDOR_API_KEY_SECRET_ARN")
    allow_insecure_vendor_url: bool = Field(default=False, alias="ALLOW_INSECURE_VENDOR_URL")
    vendor_timeout_ms: int = Field(default=2000, alias="VENDOR_TIMEOUT_MS", gt=0)
    vendor_max_retries: int = Field(default=2, alias="VENDOR_MAX_RETRIES", ge=0, le=5)
    vendor_total_budget_ms: int = Field(default=8000, alias="VENDOR_TOTAL_BUDGET_MS", gt=0)
    breaker_failure_threshold: int = Field(default=5, alias="BREAKER_FAILURE_THRESHOLD", ge=1)
    breaker_open_ms: int = Field(default=10000, alias="BREAKER_OPEN_MS", gt=0)
    log_level: LogLevel = Field(default="info", alias="LOG_LEVEL")
    log_format: LogFormat = Field(default="json", alias="LOG_FORMAT")
    shutdown_timeout_ms: int = Field(default=10000, alias="SHUTDOWN_TIMEOUT_MS", gt=0)
    aws_region: str | None = Field(default=None, alias="AWS_REGION")

    @field_validator("log_level", "log_format", mode="before")
    @classmethod
    def _lower_enum(cls, value: object) -> object:
        return _normalize_lower(value)

    @field_validator("vendor_base_url")
    @classmethod
    def _validate_vendor_url(cls, value: str) -> str:
        parsed = urlparse(value.strip())
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("VENDOR_BASE_URL must be a valid http:// or https:// URL")
        return value.strip().rstrip("/")

    @field_validator("vendor_api_key")
    @classmethod
    def _validate_api_key(cls, value: str | None) -> str | None:
        if value is not None and len(value) < 16:
            raise ValueError("VENDOR_API_KEY must be at least 16 characters")
        return value

    @field_validator("vendor_api_key_secret_arn")
    @classmethod
    def _validate_secret_arn(cls, value: str | None) -> str | None:
        if value is not None and not value.strip().startswith("arn:"):
            raise ValueError("VENDOR_API_KEY_SECRET_ARN must be an AWS ARN")
        return value.strip() if value is not None else None

    @model_validator(mode="after")
    def _validate_cross_fields(self) -> BffSettings:
        if not self.vendor_api_key and not self.vendor_api_key_secret_arn:
            raise ValueError("Either VENDOR_API_KEY or VENDOR_API_KEY_SECRET_ARN must be set")
        if (
            self.node_env.lower() == "production"
            and self.vendor_base_url.startswith("http://")
            and not self.allow_insecure_vendor_url
        ):
            raise ValueError(
                "http:// VENDOR_BASE_URL is forbidden in production unless "
                "ALLOW_INSECURE_VENDOR_URL=true"
            )
        return self


class VendorSettings(BaseSettings):
    model_config = SettingsConfigDict(
        populate_by_name=True,
        extra="ignore",
        case_sensitive=True,
    )

    vendor_port: int = Field(default=4000, alias="VENDOR_PORT", ge=1, le=65535)
    vendor_api_key: str = Field(alias="VENDOR_API_KEY", min_length=8)
    failure_rate: float = Field(default=0.2, alias="FAILURE_RATE", ge=0.0, le=1.0)
    slow_rate: float = Field(default=0.05, alias="SLOW_RATE", ge=0.0, le=1.0)
    idempotency_max_entries: int = Field(default=10000, alias="IDEMPOTENCY_MAX_ENTRIES", ge=1)
    log_level: LogLevel = Field(default="info", alias="LOG_LEVEL")
    shutdown_timeout_ms: int = Field(default=10000, alias="SHUTDOWN_TIMEOUT_MS", gt=0)

    @field_validator("log_level", mode="before")
    @classmethod
    def _lower_log_level(cls, value: object) -> object:
        return _normalize_lower(value)


def load_bff_settings(env: Mapping[str, str] | None = None) -> BffSettings:
    try:
        if env is None:
            return BffSettings()
        return BffSettings.model_validate(dict(env))
    except ValidationError as exc:
        raise _format_config_error("BFF", exc) from None


def load_vendor_settings(env: Mapping[str, str] | None = None) -> VendorSettings:
    try:
        if env is None:
            return VendorSettings()
        return VendorSettings.model_validate(dict(env))
    except ValidationError as exc:
        raise _format_config_error("vendor", exc) from None
