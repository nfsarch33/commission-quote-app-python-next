"""CLI entrypoint stubs for BFF and mock vendor."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from types import FrameType
from typing import TextIO

import uvicorn
from fastapi import FastAPI

from app.health import HealthState

DEFAULT_HOST = "0.0.0.0"  # noqa: S104


class GracefulServer(uvicorn.Server):
    def __init__(
        self,
        config: uvicorn.Config,
        *,
        logger: logging.Logger,
        health_state: HealthState | None = None,
    ) -> None:
        super().__init__(config)
        self._logger = logger
        self._health_state = health_state

    def handle_exit(self, sig: int, frame: FrameType | None) -> None:
        super().handle_exit(sig, frame)


@dataclass(frozen=True, slots=True)
class ServiceRuntime:
    service: str
    app: FastAPI
    config: uvicorn.Config
    server: GracefulServer
    logger: logging.Logger
    health_state: HealthState | None


def build_bff_runtime(
    *,
    env: Mapping[str, str] | None = None,
    host: str = DEFAULT_HOST,
    log_stream: TextIO | None = None,
) -> ServiceRuntime:
    _ = (env, host, log_stream)
    raise RuntimeError("BFF runtime stub not yet implemented")


def build_vendor_runtime(
    *,
    env: Mapping[str, str] | None = None,
    host: str = DEFAULT_HOST,
    log_stream: TextIO | None = None,
) -> ServiceRuntime:
    _ = (env, host, log_stream)
    raise RuntimeError("Vendor runtime stub not yet implemented")


def main(argv: Sequence[str] | None = None) -> int:
    _ = argv
    return 1
