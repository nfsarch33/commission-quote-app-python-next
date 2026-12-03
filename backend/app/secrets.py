"""Secrets Manager resolution stubs."""

from __future__ import annotations

from typing import Any, Protocol

from app.config import BffSettings


class SecretsManagerClient(Protocol):
    def get_secret_value(self, *, SecretId: str) -> dict[str, Any]: ...  # noqa: N803


def _build_secrets_client(region_name: str | None) -> SecretsManagerClient:
    _ = region_name
    raise RuntimeError("Secrets client stub not yet implemented")


def resolve_vendor_api_key(
    settings: BffSettings,
    *,
    client: SecretsManagerClient | None = None,
) -> str:
    _ = (settings, client)
    return "stub-secret"
