"""Cross-language contract drift tests against canonical ../contracts/openapi.yaml."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from app.bff import create_bff_app
from app.contracts import LIMITS, RISK_BANDS, QuoteRequest, QuoteResponse
from app.errors import VendorError, VendorFailureKind, vendor_error_to_app_error
from app.vendor import create_vendor_app

CONTRACT_PATH = Path(__file__).resolve().parents[2] / "contracts" / "openapi.yaml"


class _StubVendor:
    async def get_quote(
        self,
        req: QuoteRequest,
        *,
        request_id: str,
        traceparent: str | None = None,
    ) -> Any:
        raise AssertionError("Not called during schema inspection")

    async def check_health(self) -> bool:
        return True


def _load_spec() -> dict[str, Any]:
    raw = CONTRACT_PATH.read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    assert isinstance(data, dict)
    return data


def test_openapi_spec_declares_3_1_and_expected_routes() -> None:
    spec = _load_spec()
    assert spec["openapi"] == "3.1.0"
    paths = spec["paths"]
    assert set(paths.keys()) >= {"/api/quotes", "/healthz", "/readyz", "/v1/commission-quotes"}

    bff_app = create_bff_app(vendor_client=_StubVendor())
    bff_paths = bff_app.openapi()["paths"]
    assert "post" in bff_paths["/api/quotes"]
    assert "get" in bff_paths["/healthz"]
    assert "get" in bff_paths["/readyz"]

    vendor_app = create_vendor_app(api_key="test-key-for-contract-check")
    vendor_paths = vendor_app.openapi()["paths"]
    assert "post" in vendor_paths["/v1/commission-quotes"]
    assert "get" in vendor_paths["/healthz"]


def test_pydantic_models_match_openapi_contract_schemas() -> None:
    spec = _load_spec()
    schemas = spec["components"]["schemas"]

    req_spec = schemas["QuoteRequest"]
    req_json = QuoteRequest.model_json_schema(by_alias=True)
    assert sorted(req_spec["required"]) == sorted(req_json["required"])
    assert req_spec["properties"]["loanAmount"]["minimum"] == LIMITS.min_amount
    assert req_spec["properties"]["loanAmount"]["maximum"] == LIMITS.max_amount
    assert req_spec["properties"]["loanTermInMonths"]["minimum"] == LIMITS.min_term
    assert req_spec["properties"]["loanTermInMonths"]["maximum"] == LIMITS.max_term
    assert req_json["properties"]["loanAmount"]["minimum"] == LIMITS.min_amount
    assert req_json["properties"]["loanAmount"]["maximum"] == LIMITS.max_amount
    assert req_json["properties"]["loanTermInMonths"]["minimum"] == LIMITS.min_term
    assert req_json["properties"]["loanTermInMonths"]["maximum"] == LIMITS.max_term
    assert schemas["RiskBand"]["enum"] == list(RISK_BANDS)
    assert req_json["properties"]["riskBand"]["enum"] == list(RISK_BANDS)

    res_spec = schemas["QuoteResponse"]
    res_json = QuoteResponse.model_json_schema(by_alias=True)
    assert sorted(res_spec["required"]) == sorted(res_json["required"])
    assert (
        res_json["properties"]["commissionRate"]["minimum"]
        == res_spec["properties"]["commissionRate"]["minimum"]
    )
    assert (
        res_json["properties"]["totalCommission"]["minimum"]
        == res_spec["properties"]["totalCommission"]["minimum"]
    )


def test_all_mapped_bff_error_codes_exist_in_openapi_enum() -> None:
    spec = _load_spec()
    allowed_codes = set(spec["components"]["schemas"]["ErrorCode"]["enum"])
    kinds: tuple[VendorFailureKind, ...] = (
        "timeout",
        "unavailable",
        "circuit_open",
        "rejected",
        "bad_response",
    )
    for kind in kinds:
        mapped = vendor_error_to_app_error(VendorError(kind, "synthetic"))
        assert mapped.code in allowed_codes
