from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.schemas.offering_publication import PolicyCreate, PolicyRules, PublishRequest
from app.services.offering_publications import public_terms, summary, terms_hash, validate_terms


def rules_data():
    return {"amount_basis": "proposed_asset_units", "min_share_bps": 100, "max_share_bps": 5000,
            "min_duration_months": 1, "max_duration_months": 60, "min_funding_target": "100.01",
            "max_funding_maximum": "10000.99", "min_deadline_hours": 1, "max_deadline_hours": 720,
            "allowed_payment_labels": ["Example stablecoin"]}


def draft_data(now):
    return {"id": "draft-id", "title": "Video", "description": "Description", "content_reference": None,
            "revenue_share_bps": 100, "duration_months": 1, "funding_target": Decimal("100.01"),
            "funding_maximum": Decimal("10000.99"), "proposed_payment_asset": "Example stablecoin",
            "funding_deadline": now + timedelta(hours=2), "expense_policy": "Agreed expenses"}


@pytest.mark.parametrize("field,value", [
    ("amount_basis", "usd"), ("min_share_bps", True), ("max_share_bps", 10001),
    ("min_duration_months", 0), ("max_deadline_hours", 2147483648),
    ("min_funding_target", 100), ("min_funding_target", 1.1), ("min_funding_target", "NaN"),
    ("min_funding_target", "1000000000000000000"), ("min_funding_target", "0.0000000000000000001"),
    ("allowed_payment_labels", []), ("allowed_payment_labels", [" "]),
    ("allowed_payment_labels", ["ABC", " abc "]), ("allowed_payment_labels", ["x" * 33]),
])
def test_policy_rejects_invalid_values(field, value):
    with pytest.raises(ValidationError):
        PolicyRules.model_validate({**rules_data(), field: value})


@pytest.mark.parametrize("field", list(rules_data()))
def test_policy_requires_every_field(field):
    values = rules_data()
    values.pop(field)
    with pytest.raises(ValidationError):
        PolicyRules.model_validate(values)


@pytest.mark.parametrize("changes", [
    {"min_share_bps": 6000}, {"min_duration_months": 61},
    {"min_funding_target": "10001"}, {"min_deadline_hours": 721},
])
def test_policy_requires_ordered_bounds(changes):
    with pytest.raises(ValidationError):
        PolicyRules.model_validate({**rules_data(), **changes})


def test_policy_has_required_compare_and_swap_and_forbids_extra():
    with pytest.raises(ValidationError):
        PolicyCreate(version="v1", rules=rules_data())
    with pytest.raises(ValidationError):
        PolicyCreate(expected_policy_id=None, version="v1", rules=rules_data(), creator_id="other")


def test_publication_request_normalizes_address_and_rejects_server_fields():
    request = PublishRequest(expected_version=1, wallet_address="0x" + "A" * 40, public_creator_name="Creator")
    assert request.wallet_address == "0x" + "a" * 40
    assert len(PublishRequest(expected_version=1, wallet_address="0x" + "a" * 40, public_creator_name="x" * 200).public_creator_name) == 200
    with pytest.raises(ValidationError):
        PublishRequest(expected_version=1, wallet_address="0x" + "a" * 40, public_creator_name="x" * 201)
    with pytest.raises(ValidationError):
        PublishRequest(expected_version=True, wallet_address="0x" + "a" * 40, public_creator_name="Creator")
    with pytest.raises(ValidationError):
        PublishRequest(expected_version=1, wallet_address="0x" + "a" * 40, public_creator_name="Creator", creator_id="other")


@pytest.mark.parametrize("changes", [
    {"revenue_share_bps": 99}, {"duration_months": 61}, {"funding_target": Decimal("100.00")},
    {"funding_maximum": Decimal("10001")}, {"proposed_payment_asset": "unlisted"},
    {"description": " "}, {"expense_policy": ""}, {"funding_target": None},
    {"funding_deadline": datetime(2027, 1, 1)},
])
def test_publication_requires_complete_terms_within_policy(changes):
    now = datetime(2026, 11, 13, tzinfo=timezone.utc)
    draft = SimpleNamespace(**{**draft_data(now), **changes})
    with pytest.raises(HTTPException) as exc:
        validate_terms(draft, PolicyRules.model_validate(rules_data()), now)
    assert exc.value.status_code == 422


def test_deadline_boundaries_exact_amounts_and_public_snapshot():
    now = datetime(2026, 11, 13, tzinfo=timezone.utc)
    data = draft_data(now)
    data["funding_deadline"] = now + timedelta(hours=1)
    draft = SimpleNamespace(**data)
    rules = PolicyRules.model_validate(rules_data())
    validate_terms(draft, rules, now)
    draft.funding_deadline = now + timedelta(hours=720)
    validate_terms(draft, rules, now)
    draft.funding_deadline = now + timedelta(hours=720, microseconds=1)
    with pytest.raises(HTTPException):
        validate_terms(draft, rules, now)
    draft.funding_deadline = now + timedelta(hours=2)
    terms = public_terms(draft, SimpleNamespace(applicant_type="individual"), SimpleNamespace(version="v1"), "Creator", now)
    assert terms["funding_target"] == "100.01" and terms["funding_status"] == "not_open"
    assert "creator_id" not in terms and "wallet_address" not in terms
    assert terms_hash(terms) == terms_hash(dict(reversed(list(terms.items()))))
    assert terms_hash(terms) != terms_hash({**terms, "title": "Changed"})
    assert summary({**terms, "description": "x" * 500})["summary"] == "x" * 240


def test_public_offering_returns_404_for_non_uuid_id():
    import asyncio
    from app.api.routes_offering_publications import public_offering

    with pytest.raises(HTTPException) as exc:
        asyncio.run(public_offering("not-a-uuid", db=None))
    assert exc.value.status_code == 404
    assert exc.value.detail == "Offering not found"
