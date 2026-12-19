from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator


PERIOD_PATTERN = r"^[0-9]{4}-(0[1-9]|1[0-2])$"


def validate_nonnegative_decimal_string(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Amount must be a decimal string")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Amount is required")
    try:
        parsed = Decimal(cleaned)
    except InvalidOperation:
        raise ValueError("Invalid decimal amount") from None
    if not parsed.is_finite() or parsed < 0:
        raise ValueError("Amount must be non-negative")
    return cleaned


class MonthlyReportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    period_month: str = Field(pattern=PERIOD_PATTERN)
    gross_revenue: str = Field(min_length=1, max_length=64)
    agreed_expenses: str = Field(min_length=1, max_length=64)
    distribution_fee_bps: int = Field(default=200, ge=0, le=10000, strict=True)
    evidence_summary: str = Field(min_length=1, max_length=4000)
    evidence_url: str | None = Field(default=None, max_length=500)

    @field_validator("gross_revenue", "agreed_expenses")
    @classmethod
    def valid_amount(cls, value):
        return validate_nonnegative_decimal_string(value)

    @field_validator("evidence_summary")
    @classmethod
    def nonblank_summary(cls, value):
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Evidence summary is required")
        return cleaned

    @field_validator("evidence_url")
    @classmethod
    def safe_url(cls, value):
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        parsed = urlsplit(cleaned)
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Evidence URL must be an http or https URL")
        return cleaned


class MonthlyReportOut(BaseModel):
    id: str
    offering_id: str
    offering_title: str | None = None
    period_month: str
    payment_asset_label: str
    gross_revenue: str
    agreed_expenses: str
    net_profit: str
    offered_share_bps: int
    distribution_fee_bps: int
    holder_pool_gross: str
    evidence_summary: str
    evidence_url: str | None = None
    status: Literal["reported", "funded", "distributed", "zero_profit"]
    entitlement_count: int = 0
    created_at: datetime
    funded_at: datetime | None = None
    distributed_at: datetime | None = None


class EntitlementOut(BaseModel):
    id: str
    report_id: str
    offering_id: str
    offering_title: str | None = None
    period_month: str
    payment_asset_label: str
    snapshot_fractions: int
    gross_entitlement: str
    distribution_fee: str
    net_payout: str
    status: Literal["pending_funding", "payable", "held_ineligible", "paid"]
    created_at: datetime
    updated_at: datetime


class MonthlyReportsResponse(BaseModel):
    items: list[MonthlyReportOut]


class MyEntitlementsResponse(BaseModel):
    items: list[EntitlementOut]
