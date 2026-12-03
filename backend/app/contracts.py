"""Domain contracts, limits, error response models, and integer-cents pricing."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictFloat,
    StrictInt,
    StrictStr,
    ValidationError,
    field_validator,
)

RiskBand = Literal["LOW", "MEDIUM", "HIGH"]
RISK_BANDS: tuple[RiskBand, ...] = ("LOW", "MEDIUM", "HIGH")

# Basis points (1 bp = 0.01%) keep money arithmetic strictly in integers.
RATE_BPS: dict[RiskBand, int] = {"LOW": 50, "MEDIUM": 65, "HIGH": 80}


@dataclass(frozen=True, slots=True)
class Limits:
    min_amount: int = 1_000
    max_amount: int = 10_000_000
    min_term: int = 1
    max_term: int = 360
    max_body_bytes: int = 10 * 1024


LIMITS = Limits()


class QuoteRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, allow_inf_nan=False)

    loan_amount: StrictFloat = Field(
        alias="loanAmount",
        ge=LIMITS.min_amount,
        le=LIMITS.max_amount,
    )
    loan_term_in_months: StrictInt = Field(
        alias="loanTermInMonths",
        ge=LIMITS.min_term,
        le=LIMITS.max_term,
    )
    risk_band: RiskBand = Field(alias="riskBand")

    @field_validator("loan_amount")
    @classmethod
    def _validate_two_decimals(cls, value: float) -> float:
        scaled = Decimal(str(value)) * 100
        if scaled != scaled.to_integral_value():
            raise ValueError("Loan amount can have at most 2 decimal places")
        return value


class QuoteResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True, allow_inf_nan=False)

    quote_id: StrictStr = Field(alias="quoteId", min_length=1)
    commission_rate: StrictFloat = Field(alias="commissionRate", ge=0)
    total_commission: StrictFloat = Field(alias="totalCommission", ge=0)


class FieldError(BaseModel):
    field: str
    message: str


class ErrorDetail(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    code: str
    message: str
    request_id: str = Field(alias="requestId")
    details: list[FieldError] | None = None


class ApiErrorBody(BaseModel):
    error: ErrorDetail


class VendorErrorDetail(BaseModel):
    code: str
    message: str
    issues: list[dict[str, object]] | None = None


class VendorErrorBody(BaseModel):
    error: VendorErrorDetail


def to_field_errors(exc: ValidationError) -> list[FieldError]:
    errors: list[FieldError] = []
    for err in exc.errors():
        loc = ".".join(str(part) for part in err.get("loc", ()))
        errors.append(FieldError(field=loc or "body", message=str(err.get("msg", "Invalid"))))
    return errors


def price_quote(req: QuoteRequest) -> tuple[float, float]:
    """Compute (commissionRate, totalCommission) using integer cents and half-up rounding."""
    bps = RATE_BPS[req.risk_band]
    amount_cents = int((Decimal(str(req.loan_amount)) * 100).to_integral_exact())
    commission_cents = (amount_cents * bps + 5_000) // 10_000
    return (bps / 10_000, commission_cents / 100)
