"""Tests for error classes, status mapping, and FastAPI exception handlers."""

from __future__ import annotations

import logging

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel

from app.contracts import FieldError
from app.errors import (
    AppError,
    VendorError,
    register_bff_error_handlers,
    vendor_error_to_app_error,
)


class TestVendorErrorMapping:
    def test_timeout_maps_to_504(self) -> None:
        mapped = vendor_error_to_app_error(VendorError("timeout", "timed out"))
        assert mapped.status == 504
        assert mapped.code == "UPSTREAM_TIMEOUT"
        assert mapped.headers is None

    def test_unavailable_maps_to_503_with_retry_after(self) -> None:
        default_mapped = vendor_error_to_app_error(VendorError("unavailable", "down"))
        assert default_mapped.status == 503
        assert default_mapped.code == "UPSTREAM_UNAVAILABLE"
        assert default_mapped.headers == {"Retry-After": "1"}

        explicit_mapped = vendor_error_to_app_error(
            VendorError("unavailable", "down", retry_after=2)
        )
        assert explicit_mapped.headers == {"Retry-After": "2"}

    def test_circuit_open_maps_to_503_with_retry_after(self) -> None:
        mapped = vendor_error_to_app_error(VendorError("circuit_open", "open", retry_after=7))
        assert mapped.status == 503
        assert mapped.code == "UPSTREAM_CIRCUIT_OPEN"
        assert mapped.headers == {"Retry-After": "7"}

    def test_rejected_maps_to_502_upstream_error(self) -> None:
        mapped = vendor_error_to_app_error(VendorError("rejected", "401"))
        assert mapped.status == 502
        assert mapped.code == "UPSTREAM_ERROR"

    def test_bad_response_maps_to_502_upstream_bad_response(self) -> None:
        mapped = vendor_error_to_app_error(VendorError("bad_response", "bad shape"))
        assert mapped.status == 502
        assert mapped.code == "UPSTREAM_BAD_RESPONSE"


class _SamplePayload(BaseModel):
    count: int


def _make_test_app(logger: logging.Logger | None = None) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    register_bff_error_handlers(app, logger=logger)

    @app.post("/validate")
    async def validate_route(body: _SamplePayload) -> dict[str, int]:
        return {"count": body.count}

    @app.get("/app-error")
    async def app_error_route() -> None:
        raise AppError(
            400,
            "VALIDATION_ERROR",
            "Bad input.",
            details=[FieldError(field="loanAmount", message="Too small")],
        )

    @app.get("/vendor-error")
    async def vendor_error_route() -> None:
        raise VendorError("circuit_open", "Circuit open", retry_after=5)

    @app.get("/boom")
    async def boom_route() -> None:
        raise RuntimeError("secret-internal-database-password")

    return app


class TestExceptionHandlers:
    async def test_overrides_fastapi_422_into_400_validation_error(self) -> None:
        app = _make_test_app()
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.post("/validate", json={"count": "not-an-int"})
        assert res.status_code == 400
        body = res.json()["error"]
        assert body["code"] == "VALIDATION_ERROR"
        assert "requestId" in body
        assert body["details"][0]["field"] == "count"

    async def test_invalid_json_in_fastapi_validation_becomes_bad_json(self) -> None:
        app = _make_test_app()
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            res = await client.post(
                "/validate",
                content=b"{broken",
                headers={"content-type": "application/json"},
            )
        assert res.status_code == 400
        assert res.json()["error"]["code"] == "BAD_JSON"

    async def test_app_error_and_vendor_error_return_contract_shape(self) -> None:
        app = _make_test_app()
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r1 = await client.get("/app-error")
            r2 = await client.get("/vendor-error")

        assert r1.status_code == 400
        assert r1.json()["error"]["details"] == [{"field": "loanAmount", "message": "Too small"}]

        assert r2.status_code == 503
        assert r2.headers["retry-after"] == "5"
        assert r2.json()["error"]["code"] == "UPSTREAM_CIRCUIT_OPEN"

    async def test_404_and_405_produce_json_with_allow_header(self) -> None:
        app = _make_test_app()
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r404 = await client.get("/does-not-exist")
            r405 = await client.delete("/validate")

        assert r404.status_code == 404
        assert r404.json()["error"]["code"] == "NOT_FOUND"

        assert r405.status_code == 405
        assert r405.json()["error"]["code"] == "METHOD_NOT_ALLOWED"
        assert "POST" in r405.headers["allow"]

    async def test_unexpected_error_returns_500_without_leaking_internals(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        test_logger = logging.getLogger("test.errors.boom")
        app = _make_test_app(logger=test_logger)
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        with caplog.at_level(logging.ERROR, logger="test.errors.boom"):
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                res = await client.get("/boom")

        assert res.status_code == 500
        body = res.json()["error"]
        assert body["code"] == "INTERNAL_ERROR"
        assert "secret-internal-database-password" not in res.text
        assert "Traceback" not in res.text
        assert any(
            rec.exc_info is not None and "secret-internal-database-password" in str(rec.exc_info[1])
            for rec in caplog.records
        )
