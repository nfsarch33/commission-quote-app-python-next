"""Tests for pydantic-settings BFF and mock vendor configuration."""

from __future__ import annotations

import pytest

from app.config import ConfigError, load_bff_settings, load_vendor_settings

VALID_BFF_ENV = {
    "VENDOR_BASE_URL": "http://localhost:4000",
    "VENDOR_API_KEY": "test-vendor-key-16-chars",
}


class TestBffSettings:
    def test_loads_contract_defaults(self) -> None:
        cfg = load_bff_settings(VALID_BFF_ENV)
        assert cfg.node_env == "development"
        assert cfg.bff_port == 3000
        assert cfg.vendor_base_url == "http://localhost:4000"
        assert cfg.vendor_api_key == "test-vendor-key-16-chars"
        assert cfg.allow_insecure_vendor_url is False
        assert cfg.vendor_timeout_ms == 2000
        assert cfg.vendor_max_retries == 2
        assert cfg.vendor_total_budget_ms == 8000
        assert cfg.breaker_failure_threshold == 5
        assert cfg.breaker_open_ms == 10000
        assert cfg.log_level == "info"
        assert cfg.log_format == "json"
        assert cfg.shutdown_timeout_ms == 10000

    def test_strips_trailing_slash_from_vendor_url(self) -> None:
        cfg = load_bff_settings({**VALID_BFF_ENV, "VENDOR_BASE_URL": "https://api.example.com/v1/"})
        assert cfg.vendor_base_url == "https://api.example.com/v1"

    def test_accepts_secret_arn_instead_of_plaintext_key(self) -> None:
        arn = "arn:aws:secretsmanager:ap-southeast-2:123456789012:secret:vendor-key"
        cfg = load_bff_settings(
            {
                "VENDOR_BASE_URL": "https://vendor.example.com",
                "VENDOR_API_KEY_SECRET_ARN": arn,
            }
        )
        assert cfg.vendor_api_key is None
        assert cfg.vendor_api_key_secret_arn is not None

    def test_fails_when_neither_key_nor_secret_arn_provided(self) -> None:
        with pytest.raises(ConfigError, match="VENDOR_API_KEY"):
            load_bff_settings({"VENDOR_BASE_URL": "https://vendor.example.com"})

    def test_fails_when_api_key_too_short_and_does_not_leak_value(self) -> None:
        short_secret = "short-secret-12"
        with pytest.raises(ConfigError) as exc_info:
            load_bff_settings({**VALID_BFF_ENV, "VENDOR_API_KEY": short_secret})
        assert "VENDOR_API_KEY" in str(exc_info.value)
        assert short_secret not in str(exc_info.value)

    def test_production_rejects_http_vendor_url_unless_override_enabled(self) -> None:
        prod_http = {
            "NODE_ENV": "production",
            "VENDOR_BASE_URL": "http://vendor.internal:4000",
            "VENDOR_API_KEY": "test-vendor-key-16-chars",
        }
        with pytest.raises(ConfigError, match="ALLOW_INSECURE_VENDOR_URL"):
            load_bff_settings(prod_http)

        allowed = load_bff_settings({**prod_http, "ALLOW_INSECURE_VENDOR_URL": "true"})
        assert allowed.allow_insecure_vendor_url is True

        https_ok = load_bff_settings({**prod_http, "VENDOR_BASE_URL": "https://vendor.example.com"})
        assert https_ok.vendor_base_url == "https://vendor.example.com"

    @pytest.mark.parametrize(
        "override",
        [
            {"VENDOR_BASE_URL": "ftp://invalid.example.com"},
            {"VENDOR_MAX_RETRIES": "-1"},
            {"VENDOR_MAX_RETRIES": "6"},
            {"LOG_FORMAT": "xml"},
            {"LOG_LEVEL": "verbose"},
            {"BFF_PORT": "0"},
        ],
    )
    def test_rejects_invalid_values(self, override: dict[str, str]) -> None:
        with pytest.raises(ConfigError):
            load_bff_settings({**VALID_BFF_ENV, **override})

    def test_accepts_emf_and_case_insensitive_log_level(self) -> None:
        cfg = load_bff_settings({**VALID_BFF_ENV, "LOG_FORMAT": "EMF", "LOG_LEVEL": "WARNING"})
        assert cfg.log_format == "emf"
        assert cfg.log_level == "warning"

    def test_rejects_non_arn_secret_arn(self) -> None:
        with pytest.raises(ConfigError, match="ARN"):
            load_bff_settings(
                {
                    "VENDOR_BASE_URL": "https://vendor.example.com",
                    "VENDOR_API_KEY_SECRET_ARN": "not-an-arn",
                }
            )

    def test_reads_from_process_environment_when_env_omitted(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("VENDOR_BASE_URL", "https://vendor.example.com")
        monkeypatch.setenv("VENDOR_API_KEY", "test-vendor-key-16-chars")
        cfg = load_bff_settings()
        assert cfg.vendor_base_url == "https://vendor.example.com"


class TestVendorSettings:
    def test_loads_contract_defaults(self) -> None:
        cfg = load_vendor_settings({"VENDOR_API_KEY": "12345678"})
        assert cfg.vendor_port == 4000
        assert cfg.vendor_api_key == "12345678"
        assert cfg.failure_rate == 0.2
        assert cfg.slow_rate == 0.05
        assert cfg.idempotency_max_entries == 10000
        assert cfg.log_level == "info"

    def test_reads_vendor_settings_from_environment(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("VENDOR_API_KEY", "vendor-env-key-123")
        cfg = load_vendor_settings()
        assert cfg.vendor_api_key == "vendor-env-key-123"

    @pytest.mark.parametrize(
        "env",
        [
            {},
            {"VENDOR_API_KEY": "short"},
            {"VENDOR_API_KEY": "12345678", "FAILURE_RATE": "1.5"},
            {"VENDOR_API_KEY": "12345678", "SLOW_RATE": "-0.1"},
            {"VENDOR_API_KEY": "12345678", "IDEMPOTENCY_MAX_ENTRIES": "0"},
        ],
    )
    def test_rejects_invalid_vendor_config(self, env: dict[str, str]) -> None:
        with pytest.raises(ConfigError):
            load_vendor_settings(env)
