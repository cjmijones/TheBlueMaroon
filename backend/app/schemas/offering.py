from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StrictInt, field_serializer, field_validator, model_validator


Amount = Annotated[Decimal, Field(gt=0, max_digits=36, decimal_places=18, allow_inf_nan=False)]
Share = Annotated[StrictInt, Field(ge=1, le=10000)]
Duration = Annotated[StrictInt, Field(ge=1, le=2147483647)]


class OfferingFields(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    title: Annotated[str, Field(min_length=1, max_length=200)]
    description: Annotated[str, Field(max_length=12000)] = ""
    content_reference: Annotated[HttpUrl, Field(max_length=2048)] | None = None
    revenue_share_bps: Share | None = None
    duration_months: Duration | None = None
    funding_target: Amount | None = None
    funding_maximum: Amount | None = None
    proposed_payment_asset: Annotated[str, Field(max_length=32)] | None = None
    funding_deadline: datetime | None = None
    expense_policy: Annotated[str, Field(max_length=12000)] = ""

    @field_validator("title")
    @classmethod
    def nonblank_title(cls, value):
        if not value.strip():
            raise ValueError("title must not be blank")
        return value

    @field_validator("funding_target", "funding_maximum", mode="before")
    @classmethod
    def reject_imprecise_amount(cls, value):
        if isinstance(value, (bool, float)):
            raise ValueError("amount must be a decimal string or integer")
        return value

    @field_validator("funding_deadline")
    @classmethod
    def deadline_has_timezone(cls, value):
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("funding deadline must include a timezone")
        return value

    @field_validator("funding_deadline", mode="before")
    @classmethod
    def deadline_is_datetime_or_string(cls, value):
        if value is not None and not isinstance(value, (str, datetime)):
            raise ValueError("funding deadline must be a timezone-aware datetime")
        return value

    @model_validator(mode="after")
    def target_within_maximum(self):
        if self.funding_target is not None and self.funding_maximum is not None and self.funding_target > self.funding_maximum:
            raise ValueError("funding target must not exceed maximum")
        return self


class OfferingCreate(OfferingFields):
    pass


class OfferingPatch(OfferingFields):
    title: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    description: Annotated[str, Field(max_length=12000)] | None = None
    expense_policy: Annotated[str, Field(max_length=12000)] | None = None
    expected_version: Annotated[StrictInt, Field(ge=1, le=2147483646)]

    @field_validator("title")
    @classmethod
    def nonblank_title(cls, value):
        if value is None or not value.strip():
            raise ValueError("title must not be blank")
        return value

    @field_validator("description", "expense_policy")
    @classmethod
    def nonnull_text(cls, value):
        if value is None:
            raise ValueError("field cannot be null")
        return value

    @model_validator(mode="after")
    def has_changes(self):
        if self.model_fields_set == {"expected_version"}:
            raise ValueError("at least one change is required")
        return self


class OfferingOut(OfferingFields):
    id: str
    creator_id: str
    status: str
    version: int
    created_at: datetime
    updated_at: datetime

    @field_serializer("funding_target", "funding_maximum")
    def serialize_amount(self, value):
        return format(value, "f") if value is not None else None


class OfferingList(BaseModel):
    items: list[OfferingOut]
    total: int
