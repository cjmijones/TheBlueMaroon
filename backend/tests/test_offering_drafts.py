from datetime import datetime, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.offering import OfferingCreate, OfferingOut, OfferingPatch


def test_incomplete_draft_and_string_amount_serialization():
    draft = OfferingCreate(title="Video", funding_target="123.000000000000000001")
    assert draft.funding_target == Decimal("123.000000000000000001")
    output = OfferingOut.model_validate({
        **draft.model_dump(), "id": "draft-id", "creator_id": "user-id", "status": "draft", "version": 1,
        "created_at": datetime.now(timezone.utc), "updated_at": datetime.now(timezone.utc),
    })
    assert output.model_dump(mode="json")["funding_target"] == "123.000000000000000001"


@pytest.mark.parametrize("field,value", [
    ("title", "   "), ("title", "x" * 201), ("description", "x" * 12001),
    ("expense_policy", "x" * 12001), ("content_reference", "file:///etc/passwd"),
    ("revenue_share_bps", True), ("revenue_share_bps", 10001),
    ("duration_months", True), ("duration_months", 2147483648),
    ("funding_target", True), ("funding_target", 1.25), ("funding_target", "NaN"), ("funding_target", "Infinity"),
    ("funding_target", "0"), ("funding_target", "1.0000000000000000001"),
    ("funding_target", "1000000000000000000"), ("proposed_payment_asset", "x" * 33),
    ("funding_deadline", "2026-11-01T00:00:00"), ("funding_deadline", 1700000000),
    ("creator_id", "other"), ("status", "published"), ("version", 7),
])
def test_invalid_or_server_owned_fields_are_rejected(field, value):
    payload = {"title": "Video", field: value}
    with pytest.raises(ValidationError):
        OfferingCreate.model_validate(payload)


def test_target_cannot_exceed_maximum():
    with pytest.raises(ValidationError):
        OfferingCreate(title="Video", funding_target="2", funding_maximum="1")


@pytest.mark.parametrize("patch", [
    {"expected_version": True, "title": "a"}, {"expected_version": 1},
    {"expected_version": 1, "title": None}, {"expected_version": 1, "description": None},
    {"expected_version": 1, "expense_policy": None}, {"expected_version": 1, "creator_id": "other"},
])
def test_patch_requires_version_and_rejects_invalid_fields(patch):
    with pytest.raises(ValidationError):
        OfferingPatch.model_validate(patch)


def test_nullable_patch_fields_can_be_cleared():
    patch = OfferingPatch(expected_version=2, funding_target=None)
    assert patch.model_dump(exclude_unset=True) == {"expected_version": 2, "funding_target": None}
