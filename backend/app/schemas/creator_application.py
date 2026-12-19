from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StrictBool, StrictInt, field_validator, model_validator


ApplicantType = Literal["individual", "business"]
ApplicationStatus = Literal["draft", "submitted", "changes_requested", "approved"]
Version = Annotated[StrictInt, Field(ge=1, le=2147483646)]


class ApplicationFields(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    applicant_type: ApplicantType
    display_name: Annotated[str, Field(min_length=1, max_length=120)]
    business_name: Annotated[str, Field(max_length=200)] | None = None
    representative_role: Annotated[str, Field(max_length=200)] | None = None
    creator_summary: Annotated[str, Field(max_length=8000)] = ""
    audience_summary: Annotated[str, Field(max_length=4000)] = ""
    sample_content_title: Annotated[str, Field(max_length=200)] = ""
    sample_content_summary: Annotated[str, Field(max_length=8000)] = ""
    rights_statement: Annotated[str, Field(max_length=8000)] = ""
    content_reference: Annotated[HttpUrl, Field(max_length=2048)] | None = None

    @field_validator("display_name")
    @classmethod
    def display_name_not_blank(cls, value):
        if not value.strip():
            raise ValueError("display name must not be blank")
        return value


class ApplicationCreate(ApplicationFields):
    pass


class ApplicationPatch(ApplicationFields):
    applicant_type: ApplicantType | None = None
    display_name: Annotated[str, Field(min_length=1, max_length=120)] | None = None
    creator_summary: Annotated[str, Field(max_length=8000)] | None = None
    audience_summary: Annotated[str, Field(max_length=4000)] | None = None
    sample_content_title: Annotated[str, Field(max_length=200)] | None = None
    sample_content_summary: Annotated[str, Field(max_length=8000)] | None = None
    rights_statement: Annotated[str, Field(max_length=8000)] | None = None
    expected_version: Version

    @field_validator("applicant_type", "display_name", "creator_summary", "audience_summary", "sample_content_title", "sample_content_summary", "rights_statement")
    @classmethod
    def field_not_null(cls, value):
        if value is None:
            raise ValueError("field cannot be null")
        return value

    @field_validator("display_name")
    @classmethod
    def display_name_not_blank(cls, value):
        if value is None or not value.strip():
            raise ValueError("display name must not be blank")
        return value

    @model_validator(mode="after")
    def has_changes(self):
        if self.model_fields_set == {"expected_version"}:
            raise ValueError("at least one change is required")
        return self


class ApplicationSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_version: Version


class ApplicationReview(ApplicationSubmit):
    decision: Literal["approved", "changes_requested"]
    feedback: Annotated[str, Field(max_length=4000)] = ""
    review_notes: Annotated[str, Field(max_length=8000)] = ""
    business_identity_notes: Annotated[str, Field(max_length=8000)] = ""
    representative_authority_notes: Annotated[str, Field(max_length=8000)] = ""
    content_rights_checked: StrictBool = False
    business_identity_checked: StrictBool = False
    representative_authority_checked: StrictBool = False


class ApplicantOut(ApplicationFields):
    id: str
    applicant_id: str
    status: ApplicationStatus
    version: int
    submitted_at: datetime | None
    reviewed_at: datetime | None
    feedback: str
    created_at: datetime
    updated_at: datetime


class ApplicationEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    actor_id: str
    event_type: str
    version: int
    snapshot: dict
    created_at: datetime


class AdminOut(ApplicantOut):
    kyc_clear: bool
    reviewer_id: str | None
    review_notes: str
    business_identity_notes: str
    representative_authority_notes: str
    content_rights_checked: bool
    business_identity_checked: bool
    representative_authority_checked: bool
    events: list[ApplicationEventOut]


class ApplicantResponse(BaseModel):
    application: ApplicantOut | None


class AdminList(BaseModel):
    items: list[AdminOut]
    total: int
