import asyncio
import json

import httpx
import pytest

from app.services import didit
from test_kyc_state import WORKFLOW_ID, configure_didit, provider_decision


SESSION_ID = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"


@pytest.fixture(autouse=True)
def configuration(monkeypatch):
    configure_didit(monkeypatch)


@pytest.fixture
def provider_http(monkeypatch):
    requests = []
    reply = {"status_code": 200, "json": provider_decision(SESSION_ID)}
    client_type = httpx.AsyncClient

    def respond(request):
        requests.append(request)
        response = dict(reply)
        if request.method == "POST" and "post_json" in response:
            response["json"] = response["post_json"]
        response.pop("post_json", None)
        return httpx.Response(**response)

    def client(**kwargs):
        return client_type(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(didit.httpx, "AsyncClient", client)
    return requests, reply


def test_create_uses_api_key_v3_workflow_and_vendor_data(provider_http):
    requests, reply = provider_http
    reply["post_json"] = {
        **provider_decision(SESSION_ID, "Not Started"),
        "url": "https://verify.didit.me/session/unit-test",
    }
    reply["post_json"].pop("environment")
    reply["post_json"].pop("session_kind")
    result = asyncio.run(didit.create_verification_session("user-123", "unused@example.com"))
    assert result == {"session_id": SESSION_ID, "url": reply["post_json"]["url"]}
    assert len(requests) == 2
    assert requests[0].method == "POST"
    assert str(requests[0].url) == "https://verification.didit.me/v3/session/"
    assert requests[0].headers["x-api-key"] == "unit-api-key"
    assert "authorization" not in requests[0].headers
    assert json.loads(requests[0].content) == {"workflow_id": WORKFLOW_ID, "vendor_data": "user-123"}
    assert requests[1].method == "GET"


def test_decision_fetch_uses_validated_id_and_v3_api_key(provider_http):
    requests, reply = provider_http
    assert asyncio.run(didit.get_decision(SESSION_ID)) == reply["json"]
    assert str(requests[0].url) == f"https://verification.didit.me/v3/session/{SESSION_ID}/decision/"
    assert requests[0].headers["x-api-key"] == "unit-api-key"
    with pytest.raises(ValueError):
        asyncio.run(didit.get_decision("../other"))
    assert len(requests) == 1


@pytest.mark.parametrize("field,value", [
    ("didit_session_creation_enabled", False),
    ("didit_workflow_id", None), ("didit_workflow_id", "invalid"),
    ("didit_environment", None), ("didit_api_key", ""), ("didit_webhook_secret", ""),
    ("didit_verify_base_url", "http://verification.didit.me"),
    ("didit_verify_base_url", "https://untrusted.example"),
    ("didit_verify_base_url", "https://verification.didit.me/path"),
])
def test_missing_or_unsafe_configuration_fails_before_network(monkeypatch, provider_http, field, value):
    requests, _ = provider_http
    monkeypatch.setattr(didit.settings, field, value)
    with pytest.raises(ValueError):
        asyncio.run(didit.create_verification_session("user-123", None))
    assert requests == []


@pytest.mark.parametrize("field,value", [
    ("vendor_data", "other-user"), ("session_id", "bad"),
    ("workflow_id", "99999999-2222-4333-8444-555555555555"),
    ("environment", "sandbox"), ("session_kind", "business"),
    ("url", "https://untrusted.example/session"), ("status", "Approved"),
])
def test_create_rejects_mismatched_provider_response(provider_http, field, value):
    _, reply = provider_http
    reply["json"] = {**provider_decision(SESSION_ID, "Not Started"), "url": "https://verify.didit.me/session/test"}
    reply["json"][field] = value
    with pytest.raises(ValueError):
        asyncio.run(didit.create_verification_session("user-123", None))


def test_create_confirms_environment_before_returning_hosted_url(monkeypatch, provider_http):
    _, reply = provider_http
    monkeypatch.setattr(didit.settings, "didit_environment", "sandbox")
    reply["post_json"] = {
        "session_id": SESSION_ID, "workflow_id": WORKFLOW_ID, "vendor_data": "user-123",
        "status": "Not Started", "url": "https://verify.didit.me/session/test",
    }
    with pytest.raises(ValueError, match="environment mismatch"):
        asyncio.run(didit.create_verification_session("user-123", None))


@pytest.mark.parametrize("status_code", [401, 429, 500])
def test_provider_http_errors_propagate_without_fabricating_decision(provider_http, status_code):
    _, reply = provider_http
    reply["status_code"] = status_code
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(didit.get_decision(SESSION_ID))


@pytest.mark.parametrize("score,expected", [(0, 0), (12.1, 13), (59, 59), (59.01, 60), (60, 60), (100, 100)])
def test_v3_decimal_scores_round_up_conservatively(score, expected):
    result = didit.normalize_decision(provider_decision(SESSION_ID, score=score), "user-123", SESSION_ID)
    assert result == {"session_id": SESSION_ID, "decision": "approved", "aml": {"risk_score": expected}}


def test_highest_of_all_aml_nodes_controls_score():
    payload = provider_decision(SESSION_ID, score=10)
    payload["aml_screenings"].append({"node_id": "second", "status": "Approved", "score": 75.3})
    result = didit.normalize_decision(payload, "user-123", SESSION_ID)
    assert result["aml"]["risk_score"] == 76


@pytest.mark.parametrize("score", [None, True, -1, 101, "NaN", float("inf"), {}, "bad"])
def test_v3_approved_result_requires_a_valid_aml_score(score):
    with pytest.raises(ValueError):
        didit.normalize_decision(provider_decision(SESSION_ID, score=score), "user-123", SESSION_ID)


@pytest.mark.parametrize("key,value", [
    ("aml_screenings", None), ("aml_screenings", []), ("aml_screenings", {}),
    ("aml_screenings", [None]), ("id_verifications", []), ("id_verifications", None),
    ("id_verifications", [None]), ("id_verifications", ["bad"]),
    ("vendor_data", "other-user"), ("workflow_id", "bad"),
    ("session_id", "99999999-2222-4333-8444-555555555555"),
    ("session_kind", "business"), ("environment", "sandbox"),
    ("status", "unknown"),
])
def test_invalid_or_mismatched_decisions_never_clear(key, value):
    payload = provider_decision(SESSION_ID)
    payload[key] = value
    with pytest.raises(ValueError):
        didit.normalize_decision(payload, "user-123", SESSION_ID)


@pytest.mark.parametrize("key,status", [
    ("aml_screenings", "In Review"), ("aml_screenings", "Declined"),
    ("aml_screenings", "Not Started"), ("id_verifications", "In Review"),
])
def test_unapproved_feature_blocks_overall_approved_status(key, status):
    payload = provider_decision(SESSION_ID)
    payload[key][0]["status"] = status
    assert didit.normalize_decision(payload, "user-123", SESSION_ID)["decision"] != "approved"


@pytest.mark.parametrize("status", [
    "Declined", "In Review", "Not Started", "In Progress", "Resubmitted",
    "Awaiting User", "Expired", "Abandoned", "Kyc Expired",
])
def test_nonapproved_session_status_removes_clearance(status):
    payload = provider_decision(SESSION_ID, status)
    payload.pop("aml_screenings")
    assert didit.normalize_decision(payload, "user-123", SESSION_ID)["decision"] != "approved"


def test_sandbox_approval_cannot_grant_persistent_creator_clearance(monkeypatch):
    monkeypatch.setattr(didit.settings, "didit_environment", "sandbox")
    payload = provider_decision(SESSION_ID)
    payload["environment"] = "sandbox"
    assert didit.normalize_decision(payload, "user-123", SESSION_ID)["decision"] == "pending"
