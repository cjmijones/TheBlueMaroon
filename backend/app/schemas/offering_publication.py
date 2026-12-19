from decimal import Decimal
from datetime import datetime
import re
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, TypeAdapter, field_validator, model_validator

from app.schemas.offering import Amount


PositiveInt = Annotated[StrictInt, Field(ge=1, le=2147483647)]
Bps = Annotated[StrictInt, Field(ge=1, le=10000)]
DecimalString = Annotated[StrictStr, Field(min_length=1, max_length=120)]
amount_adapter = TypeAdapter(Amount)


class PolicyRules(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount_basis: Literal["proposed_asset_units"]
    min_share_bps: Bps
    max_share_bps: Bps
    min_duration_months: PositiveInt
    max_duration_months: PositiveInt
    min_funding_target: DecimalString
    max_funding_maximum: DecimalString
    min_deadline_hours: PositiveInt
    max_deadline_hours: PositiveInt
    allowed_payment_labels: Annotated[list[Annotated[StrictStr, Field(min_length=1, max_length=32)]], Field(min_length=1, max_length=20)]

    @field_validator("min_funding_target", "max_funding_maximum")
    @classmethod
    def exact_amount(cls, value):
        amount_adapter.validate_python(value)
        return value

    @field_validator("allowed_payment_labels")
    @classmethod
    def unique_labels(cls, value):
        labels = [item.strip() for item in value]
        if any(not item for item in labels) or len({item.casefold() for item in labels}) != len(labels):
            raise ValueError("payment labels must be nonblank and unique")
        return labels

    @model_validator(mode="after")
    def ordered_bounds(self):
        if (self.min_share_bps > self.max_share_bps or self.min_duration_months > self.max_duration_months
            or Decimal(self.min_funding_target) > Decimal(self.max_funding_maximum)
            or self.min_deadline_hours > self.max_deadline_hours):
            raise ValueError("minimum must not exceed maximum")
        return self


class PolicyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_policy_id: UUID | None
    version: Annotated[StrictStr, Field(min_length=1, max_length=80)]
    rules: PolicyRules

    @field_validator("version")
    @classmethod
    def nonblank_version(cls, value):
        if not value.strip():
            raise ValueError("version must not be blank")
        return value


class PolicyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    version: str
    rules: PolicyRules
    created_at: datetime


class PolicyResponse(BaseModel):
    active_policy: PolicyOut | None


class PublishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Annotated[StrictInt, Field(ge=1, le=2147483646)]
    wallet_address: StrictStr
    public_creator_name: Annotated[StrictStr, Field(min_length=1, max_length=200)]

    @field_validator("wallet_address")
    @classmethod
    def normalize_address(cls, value):
        if not re.fullmatch(r"0x[0-9a-fA-F]{40}", value):
            raise ValueError("wallet address must be an EVM address")
        return value.lower()

    @field_validator("public_creator_name")
    @classmethod
    def nonblank_creator(cls, value):
        if not value.strip():
            raise ValueError("creator name must not be blank")
        return value


class PublicSummary(BaseModel):
    id: str
    title: str
    summary: str
    public_creator_name: str
    creator_type: Literal["individual", "business"]
    revenue_share_bps: int
    duration_months: int
    funding_target: str
    funding_maximum: str
    proposed_payment_asset: str
    published_at: str
    funding_status: Literal["not_open"]


class PublicDetail(BaseModel):
    id: str
    title: str
    description: str
    content_reference: str | None
    public_creator_name: str
    creator_type: Literal["individual", "business"]
    revenue_share_bps: int
    duration_months: int
    funding_target: str
    funding_maximum: str
    proposed_payment_asset: str
    funding_deadline: str
    expense_policy: str
    published_at: str
    policy_version: str
    terms_hash: str
    funding_status: Literal["not_open"]


class PublicList(BaseModel):
    items: list[PublicSummary]
    total: int
