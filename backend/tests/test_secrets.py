"""Tests for vendor API key resolution from environment or AWS Secrets Manager."""

from __future__ import annotations

import builtins
import json
import sys
import types
from typing import Any

import pytest

from app.config import ConfigError, load_bff_settings
from app.secrets import resolve_vendor_api_key


class _FakeSecretsClient:
    def __init__(self, response: dict[str, Any]) -> None:
        self.response = response
        self.calls: list[str] = []

    def get_secret_value(self, *, SecretId: str) -> dict[str, Any]:  # noqa: N803
        self.calls.append(SecretId)
        return self.response


class TestResolveVendorApiKey:
    def test_returns_env_key_without_touching_aws(self) -> None:
        settings = load_bff_settings(
            {
                "VENDOR_BASE_URL": "https://vendor.example.com",
                "VENDOR_API_KEY": "env-vendor-key-16chars",
            }
        )
        assert resolve_vendor_api_key(settings) == "env-vendor-key-16chars"

    def test_loads_plain_secret_string_from_secrets_manager(self) -> None:
        arn = "arn:aws:secretsmanager:ap-southeast-2:123456789012:secret:vendor-key"
        settings = load_bff_settings(
            {
                "VENDOR_BASE_URL": "https://vendor.example.com",
                "VENDOR_API_KEY_SECRET_ARN": arn,
            }
        )
        client = _FakeSecretsClient({"SecretString": "aws-fetched-key-16chars"})
        assert resolve_vendor_api_key(settings, client=client) == "aws-fetched-key-16chars"
        assert client.calls == [arn]

    @pytest.mark.parametrize("key_name", ["VENDOR_API_KEY", "apiKey"])
    def test_extracts_key_from_json_secret_string(self, key_name: str) -> None:
        arn = "arn:aws:secretsmanager:ap-southeast-2:123456789012:secret:vendor-key"
        settings = load_bff_settings(
            {
                "VENDOR_BASE_URL": "https://vendor.example.com",
                "VENDOR_API_KEY_SECRET_ARN": arn,
            }
        )
        client = _FakeSecretsClient(
            {"SecretString": json.dumps({key_name: "json-secret-value-16chars"})}
        )
        assert resolve_vendor_api_key(settings, client=client) == "json-secret-value-16chars"

    def test_rejects_short_or_missing_secret_string(self) -> None:
        arn = "arn:aws:secretsmanager:ap-southeast-2:123456789012:secret:vendor-key"
        settings = load_bff_settings(
            {
                "VENDOR_BASE_URL": "https://vendor.example.com",
                "VENDOR_API_KEY_SECRET_ARN": arn,
            }
        )
        with pytest.raises(ConfigError, match="SecretString"):
            resolve_vendor_api_key(settings, client=_FakeSecretsClient({}))

        short_val = "too-short-key"
        with pytest.raises(ConfigError) as exc_info:
            resolve_vendor_api_key(settings, client=_FakeSecretsClient({"SecretString": short_val}))
        assert short_val not in str(exc_info.value)

    def test_raises_clear_error_when_boto3_not_installed(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        arn = "arn:aws:secretsmanager:ap-southeast-2:123456789012:secret:vendor-key"
        settings = load_bff_settings(
            {
                "VENDOR_BASE_URL": "https://vendor.example.com",
                "VENDOR_API_KEY_SECRET_ARN": arn,
            }
        )
        real_import = builtins.__import__

        def block_boto3(name: str, *args: Any, **kwargs: Any) -> Any:
            if name == "boto3" or name.startswith("boto3.") or name.startswith("botocore"):
                raise ImportError("No module named 'boto3'")
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", block_boto3)
        with pytest.raises(RuntimeError, match="aws"):
            resolve_vendor_api_key(settings)

    def test_lazily_imports_boto3_and_passes_region_and_config(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        arn = "arn:aws:secretsmanager:ap-southeast-2:123456789012:secret:vendor-key"
        settings = load_bff_settings(
            {
                "VENDOR_BASE_URL": "https://vendor.example.com",
                "VENDOR_API_KEY_SECRET_ARN": arn,
                "AWS_REGION": "ap-southeast-2",
            }
        )
        captured: dict[str, Any] = {}
        fake_client = _FakeSecretsClient({"SecretString": "lazy-boto3-secret-16chars"})

        fake_boto3 = types.ModuleType("boto3")

        def make_client(service: str, **kwargs: Any) -> Any:
            captured["service"] = service
            captured["kwargs"] = kwargs
            return fake_client

        fake_boto3.client = make_client  # type: ignore[attr-defined]

        fake_botocore = types.ModuleType("botocore")
        fake_botocore_config = types.ModuleType("botocore.config")

        class _FakeConfig:
            def __init__(self, **kwargs: Any) -> None:
                self.kwargs = kwargs

        fake_botocore_config.Config = _FakeConfig  # type: ignore[attr-defined]

        monkeypatch.setitem(sys.modules, "boto3", fake_boto3)
        monkeypatch.setitem(sys.modules, "botocore", fake_botocore)
        monkeypatch.setitem(sys.modules, "botocore.config", fake_botocore_config)

        assert resolve_vendor_api_key(settings) == "lazy-boto3-secret-16chars"
        assert captured["service"] == "secretsmanager"
        assert captured["kwargs"]["region_name"] == "ap-southeast-2"
        assert captured["kwargs"]["config"].kwargs["connect_timeout"] == 5

    def test_handles_braced_non_json_secret_and_omitted_region(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        arn = "arn:aws:secretsmanager:ap-southeast-2:123456789012:secret:vendor-key"
        settings = load_bff_settings(
            {
                "VENDOR_BASE_URL": "https://vendor.example.com",
                "VENDOR_API_KEY_SECRET_ARN": arn,
            }
        )
        # Raw secret that starts with '{' but is not JSON or lacks known keys.
        non_json = "{not-json-secret-16chars"
        assert (
            resolve_vendor_api_key(settings, client=_FakeSecretsClient({"SecretString": non_json}))
            == non_json
        )
        other_json = '{"other": "value", "extra": "123456"}'
        assert (
            resolve_vendor_api_key(
                settings, client=_FakeSecretsClient({"SecretString": other_json})
            )
            == other_json
        )

        captured: dict[str, Any] = {}
        fake_client = _FakeSecretsClient({"SecretString": "default-region-key-16"})
        fake_boto3 = types.ModuleType("boto3")

        def make_client(service: str, **kwargs: Any) -> Any:
            captured["kwargs"] = kwargs
            return fake_client

        fake_boto3.client = make_client  # type: ignore[attr-defined]
        fake_botocore = types.ModuleType("botocore")
        fake_botocore_config = types.ModuleType("botocore.config")

        class _FakeConfig:
            def __init__(self, **kwargs: Any) -> None:
                self.kwargs = kwargs

        fake_botocore_config.Config = _FakeConfig  # type: ignore[attr-defined]
        monkeypatch.setitem(sys.modules, "boto3", fake_boto3)
        monkeypatch.setitem(sys.modules, "botocore", fake_botocore)
        monkeypatch.setitem(sys.modules, "botocore.config", fake_botocore_config)

        assert resolve_vendor_api_key(settings) == "default-region-key-16"
        assert "region_name" not in captured["kwargs"]
