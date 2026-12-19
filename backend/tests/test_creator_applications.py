from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api.routes_creator_applications import kyc_clear, require_complete
from app.schemas.creator_application import ApplicationCreate, ApplicationPatch, ApplicationReview, ApplicationSubmit


def test_draft_defaults_and_submit_requires_completed_fields():
    draft = ApplicationCreate(applicant_type="individual", display_name="Creator")
    assert draft.creator_summary == "" and draft.content_reference is None
    with pytest.raises(HTTPException) as exc:
        require_complete(SimpleNamespace(**draft.model_dump()))
    assert exc.value.status_code == 422
    assert set(exc.value.detail["fields"]) == {"creator_summary", "audience_summary", "sample_content_title", "sample_content_summary", "rights_statement"}


@pytest.mark.parametrize("data", [
    {"applicant_type": "individual", "display_name": " "},
    {"applicant_type": "company", "display_name": "Creator"},
    {"applicant_type": "individual", "display_name": "x" * 121},
    {"applicant_type": "individual", "display_name": "A", "audience_summary": "x" * 4001},
    {"applicant_type": "individual", "display_name": "A", "sample_content_title": "x" * 201},
    {"applicant_type": "individual", "display_name": "A", "content_reference": "file:///private"},
    {"applicant_type": "individual", "display_name": "A", "applicant_id": "other"},
    {"applicant_type": "individual", "display_name": "A", "status": "approved"},
])
def test_invalid_or_server_owned_application_fields(data):
    with pytest.raises(ValidationError):
        ApplicationCreate.model_validate(data)


@pytest.mark.parametrize("data", [
    {"expected_version": True, "display_name": "A"},
    {"expected_version": 1},
    {"expected_version": 1, "applicant_type": None},
    {"expected_version": 1, "display_name": " "},
    {"expected_version": 1, "creator_summary": None},
    {"expected_version": 1, "review_notes": "self approval"},
    {"expected_version": 1, "business_identity_notes": "self approval"},
])
def test_patch_requires_version_and_safe_fields(data):
    with pytest.raises(ValidationError):
        ApplicationPatch.model_validate(data)


def test_business_submission_needs_business_and_representative():
    data = dict(applicant_type="business", display_name="Studio", creator_summary="a", audience_summary="b", sample_content_title="c", sample_content_summary="d", rights_statement="e")
    with pytest.raises(HTTPException) as exc:
        require_complete(SimpleNamespace(**ApplicationCreate(**data).model_dump()))
    assert set(exc.value.detail["fields"]) == {"business_name", "representative_role"}


@pytest.mark.parametrize("body", [
    {"expected_version": True},
    {"expected_version": 1, "status": "approved"},
])
def test_submit_rejects_invalid_fields(body):
    with pytest.raises(ValidationError):
        ApplicationSubmit.model_validate(body)


@pytest.mark.parametrize("body", [
    {"expected_version": 1, "decision": "approved", "content_rights_checked": 1},
    {"expected_version": 1, "decision": "approved", "business_identity_checked": "true"},
    {"expected_version": 1, "decision": "approved", "review_notes": "x" * 8001},
    {"expected_version": 1, "decision": "approved", "business_identity_notes": "x" * 8001},
    {"expected_version": 1, "decision": "approved", "representative_authority_notes": "x" * 8001},
    {"expected_version": 1, "decision": "approved", "feedback": "x" * 4001},
])
def test_review_checks_are_strict_and_bounded(body):
    with pytest.raises(ValidationError):
        ApplicationReview.model_validate(body)


def test_kyc_clear_requires_both_current_signals():
    assert not kyc_clear(None)
    assert not kyc_clear(SimpleNamespace(aml_status="clear", id_verified_at=None))
    assert not kyc_clear(SimpleNamespace(aml_status="reject", id_verified_at="yes"))
    assert kyc_clear(SimpleNamespace(aml_status="clear", id_verified_at="yes"))
