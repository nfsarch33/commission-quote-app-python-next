"""CLI entry point for running the BFF or mock vendor service with graceful shutdown."""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from types import FrameType
from typing import TextIO

import uvicorn
from fastapi import FastAPI

from app.bff import create_bff_app
from app.circuit_breaker import CircuitBreaker
from app.config import ConfigError, load_bff_settings, load_vendor_settings
from app.health import HealthState
from app.logging import configure_logger
from app.secrets import resolve_vendor_api_key
from app.vendor import create_vendor_app
from app.vendor_client import VendorClient

# Containers bind on all interfaces so ECS/Docker health checks and load balancers can reach them.
DEFAULT_HOST = "0.0.0.0"  # noqa: S104


class GracefulServer(uvicorn.Server):
    """Uvicorn server subclass that flips readiness to 503 immediately on shutdown signal."""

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
        if self._health_state is not None:
            self._health_state.mark_shutting_down()
        self._logger.info("server_shutting_down", extra={"structured_fields": {"signal": sig}})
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
    settings = load_bff_settings(env)
    api_key = resolve_vendor_api_key(settings)
    logger = configure_logger("app.bff", level=settings.log_level, stream=log_stream)

    breaker = CircuitBreaker(
        failure_threshold=settings.breaker_failure_threshold,
        open_ms=settings.breaker_open_ms,
    )
    vendor_client = VendorClient(
        base_url=settings.vendor_base_url,
        api_key=api_key,
        timeout_ms=settings.vendor_timeout_ms,
        max_retries=settings.vendor_max_retries,
        total_budget_ms=settings.vendor_total_budget_ms,
        breaker=breaker,
    )
    health_state = HealthState(vendor_probe=vendor_client.check_health)
    app = create_bff_app(
        vendor_client=vendor_client,
        health_state=health_state,
        log_format=settings.log_format,
        logger=logger,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await vendor_client.aclose()

    app.router.lifespan_context = lifespan

    uv_config = uvicorn.Config(
        app=app,
        host=host,
        port=settings.bff_port,
        server_header=False,
        access_log=False,
        log_level="warning",
        timeout_graceful_shutdown=max(1, settings.shutdown_timeout_ms // 1000),
    )
    server = GracefulServer(uv_config, logger=logger, health_state=health_state)
    return ServiceRuntime(
        service="bff",
        app=app,
        config=uv_config,
        server=server,
        logger=logger,
        health_state=health_state,
    )


def build_vendor_runtime(
    *,
    env: Mapping[str, str] | None = None,
    host: str = DEFAULT_HOST,
    log_stream: TextIO | None = None,
) -> ServiceRuntime:
    settings = load_vendor_settings(env)
    logger = configure_logger("app.vendor", level=settings.log_level, stream=log_stream)
    app = create_vendor_app(
        api_key=settings.vendor_api_key,
        failure_rate=settings.failure_rate,
        slow_rate=settings.slow_rate,
        idempotency_max_entries=settings.idempotency_max_entries,
        logger=logger,
    )
    uv_config = uvicorn.Config(
        app=app,
        host=host,
        port=settings.vendor_port,
        server_header=False,
        access_log=False,
        log_level="warning",
        timeout_graceful_shutdown=max(1, settings.shutdown_timeout_ms // 1000),
    )
    server = GracefulServer(uv_config, logger=logger)
    return ServiceRuntime(
        service="vendor",
        app=app,
        config=uv_config,
        server=server,
        logger=logger,
        health_state=None,
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.main",
        description="Run the Commission Quote App BFF or mock vendor service.",
    )
    parser.add_argument("service", choices=("bff", "vendor"))
    args = parser.parse_args(argv)

    try:
        runtime = build_bff_runtime() if args.service == "bff" else build_vendor_runtime()
    except (ConfigError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    runtime.logger.info(
        "server_starting",
        extra={
            "structured_fields": {
                "service": runtime.service,
                "host": runtime.config.host,
                "port": runtime.config.port,
            }
        },
    )
    runtime.server.run()
    runtime.logger.info(
        "server_stopped",
        extra={"structured_fields": {"service": runtime.service}},
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
