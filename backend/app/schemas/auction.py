from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


ADDRESS = r"^0x[a-fA-F0-9]{40}$"
TERMS_HASH = r"^[0-9a-f]{64}$"


def validate_positive_decimal_string(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Amount must be a decimal string")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Amount is required")
    try:
        parsed = Decimal(cleaned)
    except InvalidOperation:
        raise ValueError("Invalid decimal amount") from None
    if not parsed.is_finite() or parsed <= 0:
        raise ValueError("Amount must be positive")
    return cleaned


class OpenAuctionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fraction_supply: int = Field(ge=1, le=1_000_000_000, strict=True)
    payment_decimals: int = Field(default=6, ge=0, le=18, strict=True)
    funding_fee_bps: int = Field(default=250, ge=0, le=10000, strict=True)


class PlaceBidRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity: int = Field(ge=1, le=1_000_000_000, strict=True)
    unit_price: str = Field(min_length=1, max_length=64)
    wallet_address: str = Field(pattern=ADDRESS)
    accepted_terms_hash: str = Field(pattern=TERMS_HASH)
    funding_reference: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("unit_price")
    @classmethod
    def valid_unit_price(cls, value):
        return validate_positive_decimal_string(value)

    @field_validator("wallet_address")
    @classmethod
    def normalize_wallet(cls, value):
        return value.lower()


class PublicAuctionOut(BaseModel):
    offering_id: str
    status: Literal["not_open", "open", "closed_funded", "closed_failed"]
    fraction_supply: int | None = None
    payment_asset_label: str | None = None
    payment_decimals: int | None = None
    min_target: str | None = None
    max_raise: str | None = None
    funding_fee_bps: int | None = None
    funding_deadline: datetime | None = None
    terms_hash: str | None = None
    active_bid_count: int = 0
    total_active_quantity: int = 0
    total_active_secured: str | None = None
    opened_at: datetime | None = None
    target_reached_at: datetime | None = None
    closed_at: datetime | None = None
    gross_accepted: str | None = None
    platform_fee: str | None = None
    creator_net_proceeds: str | None = None
    remaining_fractions: int | None = None


class AuctionBidOut(BaseModel):
    id: str
    offering_id: str
    offering_title: str | None = None
    wallet_address: str
    accepted_terms_hash: str
    quantity: int
    unit_price: str
    secured_funds: str
    payment_asset_label: str
    priority: int
    funding_mode: str
    funding_reference: str
    status: Literal["active", "cancelled", "allocated", "refund_due"]
    allocated_quantity: int | None = None
    accepted_principal: str | None = None
    refund_due: str | None = None
    tokens_locked: bool
    auction_status: Literal["open", "closed_funded", "closed_failed"]
    created_at: datetime
    updated_at: datetime


class ReplaceBidRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity: int = Field(ge=1, le=1_000_000_000, strict=True)
    unit_price: str = Field(min_length=1, max_length=64)
    wallet_address: str | None = Field(default=None, pattern=ADDRESS)
    funding_reference: str | None = Field(default=None, min_length=1, max_length=128)

    @field_validator("unit_price")
    @classmethod
    def valid_unit_price(cls, value):
        return validate_positive_decimal_string(value)

    @field_validator("wallet_address")
    @classmethod
    def normalize_wallet(cls, value):
        return value.lower() if value is not None else None


class MyBidsResponse(BaseModel):
    items: list[AuctionBidOut]


class BuyerAssetSummaryOut(BaseModel):
    payment_asset_label: str
    active_held: str
    allocated_principal: str
    refund_due: str
    claimable_payouts: str
    held_ineligible_payouts: str
    claimed_payouts: str
    allocated_fractions: int


class MyFundingSummaryResponse(BaseModel):
    by_asset: list[BuyerAssetSummaryOut]
