"""Tests for domain contracts, validation rules, error shapes, and integer pricing."""

from __future__ import annotations

import math

import pytest
from pydantic import ValidationError

from app.contracts import (
    LIMITS,
    ApiErrorBody,
    ErrorDetail,
    FieldError,
    QuoteRequest,
    QuoteResponse,
    price_quote,
    to_field_errors,
)


class TestQuoteRequest:
    def test_accepts_valid_boundaries(self) -> None:
        low = QuoteRequest.model_validate(
            {
                "loanAmount": LIMITS.min_amount,
                "loanTermInMonths": LIMITS.min_term,
                "riskBand": "LOW",
            }
        )
        high = QuoteRequest.model_validate(
            {
                "loanAmount": LIMITS.max_amount,
                "loanTermInMonths": LIMITS.max_term,
                "riskBand": "HIGH",
            }
        )
        mid = QuoteRequest.model_validate(
            {"loanAmount": 250_000.75, "loanTermInMonths": 120, "riskBand": "MEDIUM"}
        )

        assert low.loan_amount == 1_000
        assert low.loan_term_in_months == 1
        assert low.risk_band == "LOW"
        assert high.loan_amount == 10_000_000
        assert high.loan_term_in_months == 360
        assert mid.loan_amount == 250_000.75

    @pytest.mark.parametrize(
        "bad_amount",
        [999.99, 0, -500, 10_000_000.01, 1000.001, math.nan, math.inf, -math.inf, "5000", True],
    )
    def test_rejects_invalid_loan_amount(self, bad_amount: object) -> None:
        with pytest.raises(ValidationError) as exc_info:
            QuoteRequest.model_validate(
                {"loanAmount": bad_amount, "loanTermInMonths": 24, "riskBand": "LOW"}
            )
        fields = [e.field for e in to_field_errors(exc_info.value)]
        assert "loanAmount" in fields

    @pytest.mark.parametrize("bad_term", [0, -1, 361, 12.5, "12", True, False])
    def test_rejects_invalid_loan_term(self, bad_term: object) -> None:
        with pytest.raises(ValidationError) as exc_info:
            QuoteRequest.model_validate(
                {"loanAmount": 10_000, "loanTermInMonths": bad_term, "riskBand": "MEDIUM"}
            )
        fields = [e.field for e in to_field_errors(exc_info.value)]
        assert "loanTermInMonths" in fields

    @pytest.mark.parametrize("bad_band", ["low", "EXTREME", "", 1, None])
    def test_rejects_invalid_risk_band(self, bad_band: object) -> None:
        with pytest.raises(ValidationError) as exc_info:
            QuoteRequest.model_validate(
                {"loanAmount": 10_000, "loanTermInMonths": 12, "riskBand": bad_band}
            )
        fields = [e.field for e in to_field_errors(exc_info.value)]
        assert "riskBand" in fields

    def test_non_object_body_produces_body_field_error(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            QuoteRequest.model_validate(["not", "an", "object"])
        errors = to_field_errors(exc_info.value)
        assert errors[0].field == "body"


class TestPriceQuote:
    @pytest.mark.parametrize(
        ("amount", "band", "expected_rate", "expected_total"),
        [
            (100_000, "LOW", 0.005, 500.0),
            (100_000, "MEDIUM", 0.0065, 650.0),
            (100_000, "HIGH", 0.008, 800.0),
            # Half-up tie case: 1001.00 * 0.0050 = 5.005 -> half-up 5.01, float round() 5.00.
            (1_001, "LOW", 0.005, 5.01),
            # Exact cent edge cases: 1000.77 * 0.0065 = 6.505005 -> 6.51; 1000.01 -> 6.50.
            (1_000.77, "MEDIUM", 0.0065, 6.51),
            (1_000.01, "MEDIUM", 0.0065, 6.5),
            # Half-up tie on MEDIUM: 10010.00 * 0.0065 = 65.065 -> 65.07.
            (10_010, "MEDIUM", 0.0065, 65.07),
            # Max amount check without precision loss.
            (10_000_000, "HIGH", 0.008, 80_000.0),
        ],
    )
    def test_integer_cents_half_up_pricing(
        self,
        amount: float,
        band: str,
        expected_rate: float,
        expected_total: float,
    ) -> None:
        req = QuoteRequest.model_validate(
            {"loanAmount": amount, "loanTermInMonths": 36, "riskBand": band}
        )
        rate, total = price_quote(req)
        assert rate == expected_rate
        assert total == expected_total

    def test_term_does_not_change_rate_or_total(self) -> None:
        short = QuoteRequest.model_validate(
            {"loanAmount": 50_000, "loanTermInMonths": 1, "riskBand": "MEDIUM"}
        )
        long = QuoteRequest.model_validate(
            {"loanAmount": 50_000, "loanTermInMonths": 360, "riskBand": "MEDIUM"}
        )
        assert price_quote(short) == price_quote(long)


class TestQuoteResponseAndErrors:
    def test_valid_quote_response_serializes_camel_case(self) -> None:
        resp = QuoteResponse.model_validate(
            {"quoteId": "q-123", "commissionRate": 0.0065, "totalCommission": 650.0}
        )
        assert resp.model_dump(by_alias=True) == {
            "quoteId": "q-123",
            "commissionRate": 0.0065,
            "totalCommission": 650.0,
        }

    @pytest.mark.parametrize(
        "payload",
        [
            {"quoteId": "", "commissionRate": 0.005, "totalCommission": 5.0},
            {"quoteId": "q-1", "commissionRate": -0.01, "totalCommission": 5.0},
            {"quoteId": "q-1", "commissionRate": 0.005, "totalCommission": -1.0},
            {"quoteId": "q-1", "commissionRate": math.nan, "totalCommission": 5.0},
            {"quoteId": "q-1", "commissionRate": True, "totalCommission": 5.0},
            {"quoteId": "q-1", "commissionRate": "0.005", "totalCommission": 5.0},
        ],
    )
    def test_rejects_invalid_quote_response(self, payload: dict[str, object]) -> None:
        with pytest.raises(ValidationError):
            QuoteResponse.model_validate(payload)

    def test_api_error_body_omits_none_details(self) -> None:
        body = ApiErrorBody(
            error=ErrorDetail(code="NOT_FOUND", message="Route not found.", requestId="req-1")
        )
        dumped = body.model_dump(by_alias=True, exclude_none=True)
        assert dumped == {
            "error": {
                "code": "NOT_FOUND",
                "message": "Route not found.",
                "requestId": "req-1",
            }
        }

        with_details = ApiErrorBody(
            error=ErrorDetail(
                code="VALIDATION_ERROR",
                message="Invalid.",
                requestId="req-2",
                details=[FieldError(field="loanAmount", message="Too small")],
            )
        )
        assert with_details.model_dump(by_alias=True, exclude_none=True)["error"]["details"] == [
            {"field": "loanAmount", "message": "Too small"}
        ]
