"""Vendor API key resolution from environment or AWS Secrets Manager."""

from __future__ import annotations

import json
from typing import Any, Protocol

from app.config import BffSettings, ConfigError


class SecretsManagerClient(Protocol):
    def get_secret_value(self, *, SecretId: str) -> dict[str, Any]: ...  # noqa: N803


def _build_secrets_client(region_name: str | None) -> SecretsManagerClient:
    try:
        import boto3
        from botocore.config import Config
    except ImportError as exc:
        raise RuntimeError(
            "boto3 is required when VENDOR_API_KEY_SECRET_ARN is set; "
            "install with the 'aws' optional extra."
        ) from exc

    client_config = Config(
        connect_timeout=5,
        read_timeout=10,
        retries={"total_max_attempts": 2, "mode": "standard"},
    )
    kwargs: dict[str, Any] = {"config": client_config}
    if region_name:
        kwargs["region_name"] = region_name
    client: SecretsManagerClient = boto3.client("secretsmanager", **kwargs)
    return client


def _extract_secret(secret_string: str) -> str:
    stripped = secret_string.strip()
    if stripped.startswith("{"):
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            for candidate in ("VENDOR_API_KEY", "apiKey"):
                val = parsed.get(candidate)
                if isinstance(val, str) and val:
                    return val
    return stripped


def resolve_vendor_api_key(
    settings: BffSettings,
    *,
    client: SecretsManagerClient | None = None,
) -> str:
    """Resolve the vendor API key from AWS Secrets Manager when an ARN is set, else from env."""
    if not settings.vendor_api_key_secret_arn:
        if settings.vendor_api_key is None:
            raise ConfigError("VENDOR_API_KEY is not configured.")
        return settings.vendor_api_key

    sm_client = client if client is not None else _build_secrets_client(settings.aws_region)
    response = sm_client.get_secret_value(SecretId=settings.vendor_api_key_secret_arn)
    raw_secret = response.get("SecretString")
    if not isinstance(raw_secret, str) or not raw_secret.strip():
        raise ConfigError("Secrets Manager response did not contain a non-empty SecretString.")

    resolved = _extract_secret(raw_secret)
    if len(resolved) < 16:
        raise ConfigError("Resolved vendor API key must be at least 16 characters.")
    return resolved
