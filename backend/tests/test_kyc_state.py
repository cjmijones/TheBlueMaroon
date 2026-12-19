import asyncio
import hmac
import hashlib
import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
import httpx
from fastapi import HTTPException
from starlette.requests import Request

from app.api import routes_kyc
from app.api.routes_kyc import apply_didit_session_update
from app.core.config import Settings
from app.models.user import User
from app.services import didit


WORKFLOW_ID = "11111111-2222-4333-8444-555555555555"


def provider_decision(session_id, status="Approved", score=12):
    return {
        "session_id": session_id,
        "session_kind": "user",
        "workflow_id": WORKFLOW_ID,
        "vendor_data": "user-123",
        "environment": "live",
        "status": status,
        "id_verifications": [{"node_id": "identity", "status": "Approved"}],
        "aml_screenings": [{"node_id": "aml", "status": "Approved", "score": score}],
    }


def make_verification_row():
    return SimpleNamespace(
        user_id="user-123",
        didit_session_id=None,
        aml_status="pending",
        aml_score=None,
        id_verified_at=None,
        aml_checked_at=None,
    )


class FakeKycDb:
    def __init__(self, row=None):
        self.row = row
        self.added = []
        self.commits = 0
        self.locks = []

    async def get(self, model, user_id, **kwargs):
        self.locks.append((model, user_id, kwargs))
        if model is User:
            return SimpleNamespace(id=user_id)
        return self.row

    def add(self, row):
        self.added.append(row)
        self.row = row

    async def commit(self):
        self.commits += 1


def test_apply_didit_session_update_keeps_user_id_and_stores_didit_session():
    row = make_verification_row()
    now = datetime(2026, 5, 31, 12, 0, 0)
    session = {
        "session_id": "didit-session-456",
        "decision": "approved",
        "aml": {"risk_score": 12},
    }

    apply_didit_session_update(row, session, now=now)

    assert row.user_id == "user-123"
    assert row.didit_session_id == "didit-session-456"
    assert row.aml_status == "clear"
    assert row.aml_score == 12
    assert row.id_verified_at == now
    assert row.aml_checked_at == now


def test_apply_didit_session_update_rejects_high_aml_score():
    row = make_verification_row()
    now = datetime(2026, 5, 31, 12, 0, 0)
    session = {
        "session_id": "didit-session-789",
        "decision": "approved",
        "aml": {"risk_score": 70},
    }

    apply_didit_session_update(row, session, now=now)

    assert row.didit_session_id == "didit-session-789"
    assert row.aml_status == "reject"
    assert row.aml_score == 70
    assert row.id_verified_at is None
    assert row.aml_checked_at == now


@pytest.mark.parametrize("score", ["12", "12.0"])
def test_apply_didit_session_update_normalizes_string_integer_scores(score):
    row = make_verification_row()
    now = datetime(2026, 5, 31, 12, 0, 0)
    session = {
        "session_id": "didit-session-string-score",
        "decision": "approved",
        "aml": {"risk_score": score},
    }

    apply_didit_session_update(row, session, now=now)

    assert row.aml_status == "clear"
    assert row.aml_score == 12
    assert row.id_verified_at == now


@pytest.mark.parametrize(
    ("score", "expected_status"),
    [
        (59, "clear"),
        (60, "reject"),
    ],
)
def test_apply_didit_session_update_uses_60_as_rejection_boundary(
    score,
    expected_status,
):
    row = make_verification_row()
    now = datetime(2026, 5, 31, 12, 0, 0)
    session = {
        "session_id": "didit-session-boundary",
        "decision": "approved",
        "aml": {"risk_score": score},
    }

    apply_didit_session_update(row, session, now=now)

    assert row.aml_status == expected_status
    assert row.aml_score == score
    assert row.id_verified_at == (now if expected_status == "clear" else None)


@pytest.mark.parametrize("score", [None, "not-a-number", 12.5, "12.5", True])
def test_apply_didit_session_update_rejects_invalid_aml_scores(score):
    row = make_verification_row()
    session = {
        "session_id": "didit-session-invalid-score",
        "decision": "approved",
        "aml": {"risk_score": score},
    }

    with pytest.raises(ValueError, match="Invalid AML risk score"):
        apply_didit_session_update(row, session)

    assert row.aml_score is None


def test_sync_kyc_role_state_grants_member_when_clear(monkeypatch):
    calls = []

    async def fake_assign_role_slug(db, user_id, slug):
        calls.append(("assign", db, user_id, slug))

    async def fake_revoke_role_slug(db, user_id, slug):
        calls.append(("revoke", db, user_id, slug))

    monkeypatch.setattr(routes_kyc, "assign_role_slug", fake_assign_role_slug)
    monkeypatch.setattr(routes_kyc, "revoke_role_slug", fake_revoke_role_slug)
    db = object()

    asyncio.run(routes_kyc.sync_kyc_role_state(db, "user-123", "clear"))

    assert calls == [("assign", db, "user-123", "member")]


def test_sync_kyc_role_state_revokes_member_when_rejected(monkeypatch):
    calls = []

    async def fake_assign_role_slug(db, user_id, slug):
        calls.append(("assign", db, user_id, slug))

    async def fake_revoke_role_slug(db, user_id, slug):
        calls.append(("revoke", db, user_id, slug))

    monkeypatch.setattr(routes_kyc, "assign_role_slug", fake_assign_role_slug)
    monkeypatch.setattr(routes_kyc, "revoke_role_slug", fake_revoke_role_slug)
    db = object()

    asyncio.run(routes_kyc.sync_kyc_role_state(db, "user-123", "reject"))

    assert calls == [("revoke", db, "user-123", "member")]


def test_start_kyc_creates_missing_verification_row(monkeypatch):
    async def fake_create_verification_session(user_id, email):
        return {"session_id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee", "url": "https://verify.example/session"}

    monkeypatch.setattr(routes_kyc, "create_verification_session", fake_create_verification_session)
    db = FakeKycDb()
    user = SimpleNamespace(id="user-123", email="creator@example.com")

    result = asyncio.run(routes_kyc.start_kyc(db=db, user=user))

    assert result == {"url": "https://verify.example/session"}
    assert len(db.added) == 1
    assert db.added[0].user_id == "user-123"
    assert db.added[0].aml_status == "pending"
    assert db.added[0].didit_session_id == "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
    assert db.commits == 1


def test_start_kyc_reuses_existing_verification_row(monkeypatch, kyc_role_calls):
    async def fake_create_verification_session(user_id, email):
        return {"session_id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee", "url": "https://verify.example/session"}

    monkeypatch.setattr(routes_kyc, "create_verification_session", fake_create_verification_session)
    existing_row = make_verification_row()
    existing_row.didit_session_id = "old-session"
    existing_row.aml_status = "clear"
    existing_row.aml_score = 12
    existing_row.id_verified_at = datetime(2026, 5, 31)
    existing_row.aml_checked_at = datetime(2026, 5, 31)
    db = FakeKycDb(row=existing_row)
    user = SimpleNamespace(id="user-123", email="creator@example.com")

    result = asyncio.run(routes_kyc.start_kyc(db=db, user=user))

    assert result == {"url": "https://verify.example/session"}
    assert db.added == []
    assert db.commits == 1
    assert existing_row.didit_session_id == "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
    assert existing_row.aml_status == "pending"
    assert existing_row.id_verified_at is None
    assert existing_row.aml_score is None
    assert existing_row.aml_checked_at is None
    assert kyc_role_calls == [("revoke", "user-123", "member")]
    assert db.locks[0] == (
        User, "user-123", {"with_for_update": True, "populate_existing": True}
    )


def test_verify_didit_signature_accepts_valid_v2_signature(monkeypatch):
    secret = "unit-webhook-secret"
    payload = {
        "timestamp": 1_800_000_000,
        "session": {
            "session_id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
            "metadata": {"user_id": "user-123"},
            "decision": "approved",
            "aml": {"risk_score": 12.0},
        }
    }
    timestamp = 1_800_000_000
    signature = hmac.new(
        secret.encode(),
        routes_kyc.canonical_didit_payload(payload).encode(),
        hashlib.sha256,
    ).hexdigest()

    assert routes_kyc.verify_didit_signature(
        payload=payload,
        raw_body=b"{}",
        headers={"X-Signature-V2": signature, "X-Timestamp": str(timestamp)},
        secret=secret,
        now=timestamp,
    )


def test_verify_didit_signature_rejects_bad_v2_signature():
    payload = {"timestamp": 1_800_000_000, "session": {"session_id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"}}

    assert not routes_kyc.verify_didit_signature(
        payload=payload,
        raw_body=b"{}",
        headers={"X-Signature-V2": "bad", "X-Timestamp": "1800000000"},
        secret="unit-webhook-secret",
        now=1_800_000_000,
    )


def test_verify_didit_signature_rejects_stale_v2_timestamp():
    secret = "unit-webhook-secret"
    payload = {"timestamp": 1_800_000_000, "session": {"session_id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"}}
    timestamp = 1_800_000_000
    signature = hmac.new(
        secret.encode(),
        routes_kyc.canonical_didit_payload(payload).encode(),
        hashlib.sha256,
    ).hexdigest()

    assert not routes_kyc.verify_didit_signature(
        payload=payload,
        raw_body=b"{}",
        headers={"X-Signature-V2": signature, "X-Timestamp": str(timestamp)},
        secret=secret,
        now=timestamp + 301,
    )


def test_verify_didit_signature_accepts_legacy_raw_body_signature():
    secret = "unit-webhook-secret"
    payload = {"timestamp": 1_800_000_000, "session": {"session_id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"}}
    raw_body = json.dumps(payload).encode()
    signature = hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()

    assert routes_kyc.verify_didit_signature(
        payload=payload,
        raw_body=raw_body,
        headers={"X-Didit-Signature": signature},
        secret=secret,
        now=1_800_000_000,
    )


@pytest.fixture(autouse=True)
def kyc_role_calls(monkeypatch):
    calls = []
    configure_didit(monkeypatch)

    async def assign(db, user_id, slug):
        calls.append(("assign", user_id, slug))

    async def revoke(db, user_id, slug):
        calls.append(("revoke", user_id, slug))

    monkeypatch.setattr(routes_kyc, "assign_role_slug", assign)
    monkeypatch.setattr(routes_kyc, "revoke_role_slug", revoke)
    return calls


def configure_didit(monkeypatch):
    monkeypatch.setattr(didit.settings, "didit_session_creation_enabled", True)
    monkeypatch.setattr(didit.settings, "didit_workflow_id", WORKFLOW_ID)
    monkeypatch.setattr(didit.settings, "didit_environment", "live")
    monkeypatch.setattr(didit.settings, "didit_api_key", "unit-api-key")
    monkeypatch.setattr(didit.settings, "didit_webhook_secret", "unit-webhook-secret")
    monkeypatch.setattr(didit.settings, "didit_verify_base_url", "https://verification.didit.me")


def webhook_request(monkeypatch, payload=None, raw=None, signature_kind="v2"):
    configure_didit(monkeypatch)
    monkeypatch.setattr(routes_kyc.settings, "didit_webhook_secret", "unit-webhook-secret")
    monkeypatch.setattr(routes_kyc, "time", lambda: 1_800_000_000)
    if payload is None:
        payload = {
            "timestamp": 1_800_000_000,
            "webhook_type": "status.updated",
            "session_id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
            "vendor_data": "user-123",
            "workflow_id": WORKFLOW_ID,
            "environment": "live",
            "status": "Approved",
        }
    if raw is None:
        raw = json.dumps(payload).encode()
    signed = routes_kyc.canonical_didit_payload(payload).encode() if signature_kind == "v2" else raw
    signature = hmac.new(b"unit-webhook-secret", signed, hashlib.sha256).hexdigest()
    name = b"x-signature-v2" if signature_kind == "v2" else b"x-didit-signature"

    async def receive():
        return {"type": "http.request", "body": raw, "more_body": False}

    return Request({"type": "http", "headers": [(name, signature.encode())]}, receive)


def bind_session(row):
    row.didit_session_id = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
    return row


@pytest.mark.parametrize("score", [-1, 101, 32768, float("inf"), float("nan"), "NaN", "Infinity"])
def test_aml_scores_outside_supported_range_do_not_mutate_state(score):
    row = make_verification_row()
    with pytest.raises(ValueError):
        apply_didit_session_update(row, {
            "session_id": "session", "decision": "approved", "aml": {"risk_score": score}
        })
    assert row.aml_score is None
    assert row.didit_session_id is None


@pytest.mark.parametrize("signature_kind", ["v2", "raw"])
def test_header_refresh_cannot_replay_stale_signed_body(signature_kind):
    payload = {"timestamp": 1_800_000_000 - 301}
    raw = json.dumps(payload).encode()
    signed = routes_kyc.canonical_didit_payload(payload).encode() if signature_kind == "v2" else raw
    signature = hmac.new(b"secret", signed, hashlib.sha256).hexdigest()
    header = "X-Signature-V2" if signature_kind == "v2" else "X-Didit-Signature"
    assert not routes_kyc.verify_didit_signature(
        payload, raw, {header: signature, "X-Timestamp": "1800000000"}, "secret", 1_800_000_000
    )


@pytest.mark.parametrize("timestamp", [None, True, 1_800_000_000.5, "bad", 1_800_000_301])
def test_signature_rejects_missing_invalid_or_future_signed_timestamp(timestamp):
    payload = {"timestamp": timestamp}
    signature = hmac.new(
        b"secret", routes_kyc.canonical_didit_payload(payload).encode(), hashlib.sha256
    ).hexdigest()
    assert not routes_kyc.verify_didit_signature(
        payload, b"{}", {"X-Signature-V2": signature}, "secret", 1_800_000_000
    )


@pytest.mark.parametrize("active_id", [None, "other-session"])
def test_webhook_rejects_unbound_or_superseded_session(monkeypatch, active_id, kyc_role_calls):
    row = make_verification_row()
    row.didit_session_id = active_id
    db = FakeKycDb(row)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes_kyc.didit_webhook(webhook_request(monkeypatch), db))
    assert exc.value.status_code == 409
    assert db.commits == 0
    assert kyc_role_calls == []


def test_signed_old_approval_uses_current_rejection_and_duplicate_is_noop(monkeypatch, kyc_role_calls):
    row = bind_session(make_verification_row())
    row.aml_status = "clear"
    row.aml_score = 12
    row.id_verified_at = datetime(2026, 5, 31)
    row.aml_checked_at = datetime(2026, 5, 31)
    db = FakeKycDb(row)
    fetches = []

    async def current_decision(session_id):
        fetches.append(session_id)
        return provider_decision(session_id, "Declined")

    monkeypatch.setattr(routes_kyc, "get_decision", current_decision)
    for _ in range(2):
        result = asyncio.run(routes_kyc.didit_webhook(webhook_request(monkeypatch), db))
        assert result == {"ok": True}
    assert row.aml_status == "reject"
    assert row.id_verified_at is None
    assert row.aml_score is None
    assert db.commits == 1
    assert kyc_role_calls == [("revoke", "user-123", "member")]
    assert fetches == ["aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"] * 2


def test_current_approval_grants_once_and_preserves_verification_time_on_retry(monkeypatch, kyc_role_calls):
    row = bind_session(make_verification_row())
    db = FakeKycDb(row)

    async def current_decision(session_id):
        return provider_decision(session_id)

    monkeypatch.setattr(routes_kyc, "get_decision", current_decision)
    asyncio.run(routes_kyc.didit_webhook(webhook_request(monkeypatch), db))
    verified_at = row.id_verified_at
    asyncio.run(routes_kyc.didit_webhook(webhook_request(monkeypatch), db))
    assert row.aml_status == "clear"
    assert row.id_verified_at == verified_at
    assert db.commits == 1
    assert kyc_role_calls == [("assign", "user-123", "member")]


@pytest.mark.parametrize("response", [
    {}, [], {"session_id": "wrong", "decision": "declined"},
    {"session_id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee", "decision": "approved"},
    {"session_id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee", "decision": "unknown"},
    {"session_id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee", "decision": "approved", "aml": {"risk_score": -1}},
])
def test_bad_provider_decision_cannot_grant_access(monkeypatch, response, kyc_role_calls):
    async def current_decision(session_id):
        return response

    monkeypatch.setattr(routes_kyc, "get_decision", current_decision)
    row = bind_session(make_verification_row())
    db = FakeKycDb(row)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes_kyc.didit_webhook(webhook_request(monkeypatch), db))
    assert exc.value.status_code == 503
    assert db.commits == 0
    assert row.aml_status == "pending"
    assert kyc_role_calls == []


@pytest.mark.parametrize("error", [httpx.ConnectError("unavailable"), TimeoutError()])
def test_provider_failure_is_retryable_without_state_change(monkeypatch, error, kyc_role_calls):
    async def current_decision(session_id):
        raise error

    monkeypatch.setattr(routes_kyc, "get_decision", current_decision)
    db = FakeKycDb(bind_session(make_verification_row()))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes_kyc.didit_webhook(webhook_request(monkeypatch), db))
    assert exc.value.status_code == 503
    assert db.commits == 0
    assert kyc_role_calls == []


@pytest.mark.parametrize("response", [None, {"session_id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee", "decision": "unsupported"}])
def test_provider_failure_suspends_existing_clearance(monkeypatch, response, kyc_role_calls):
    async def current_decision(session_id):
        if response is None:
            raise httpx.ConnectError("unavailable")
        return response

    monkeypatch.setattr(routes_kyc, "get_decision", current_decision)
    row = bind_session(make_verification_row())
    row.aml_status = "clear"
    row.aml_score = 12
    row.id_verified_at = datetime(2026, 5, 31)
    row.aml_checked_at = datetime(2026, 5, 31)
    db = FakeKycDb(row)
    for _ in range(2):
        with pytest.raises(HTTPException) as exc:
            asyncio.run(routes_kyc.didit_webhook(webhook_request(monkeypatch), db))
        assert exc.value.status_code == 503
    assert row.aml_status == "pending"
    assert row.id_verified_at is None
    assert row.aml_score is None
    assert row.aml_checked_at is None
    assert db.commits == 1
    assert kyc_role_calls == [("revoke", "user-123", "member")]


@pytest.mark.parametrize("raw", [b"[]", b"null", b"{", b'{"timestamp":NaN}', b'{"session":{},"session":{}}', b'"\xff"'])
def test_webhook_rejects_malformed_json_before_db_access(monkeypatch, raw):
    db = FakeKycDb()
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes_kyc.didit_webhook(webhook_request(monkeypatch, raw=raw), db))
    assert exc.value.status_code == 400
    assert db.locks == []


@pytest.mark.parametrize("session", [None, {}, {"session_id": 123}, {"session_id": "s", "metadata": []}])
def test_webhook_rejects_bad_session_shape(monkeypatch, session):
    db = FakeKycDb()
    payload = {"timestamp": 1_800_000_000, "session": session}
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes_kyc.didit_webhook(webhook_request(monkeypatch, payload), db))
    assert exc.value.status_code == 400
    assert db.locks == []


@pytest.mark.parametrize("session", [{}, {"session_id": "new", "url": "http://invalid"}])
def test_failed_start_preserves_previous_verification(monkeypatch, session, kyc_role_calls):
    async def create(user_id, email):
        return session

    monkeypatch.setattr(routes_kyc, "create_verification_session", create)
    row = make_verification_row()
    row.didit_session_id = "old"
    row.aml_status = "clear"
    row.id_verified_at = datetime(2026, 5, 31)
    db = FakeKycDb(row)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes_kyc.start_kyc(db, SimpleNamespace(id="user-123", email="u@example.com")))
    assert exc.value.status_code == 503
    assert row.didit_session_id == "old"
    assert row.aml_status == "clear"
    assert db.commits == 0
    assert kyc_role_calls == []


def test_start_can_resume_the_same_unfinished_provider_session(monkeypatch):
    row = bind_session(make_verification_row())

    async def create(user_id, email):
        return {"session_id": row.didit_session_id, "url": "https://verify.example/resume"}

    monkeypatch.setattr(routes_kyc, "create_verification_session", create)
    db = FakeKycDb(row)
    result = asyncio.run(routes_kyc.start_kyc(db, SimpleNamespace(id="user-123", email=None)))
    assert result == {"url": "https://verify.example/resume"}
    assert row.aml_status == "pending"
    assert db.commits == 1


@pytest.mark.parametrize("status", ["Not Started", "In Progress", "In Review", "Resubmitted", "Awaiting User"])
def test_nonterminal_webhook_preserves_pending_and_revokes_clearance(monkeypatch, status, kyc_role_calls):
    async def decision(session_id):
        return provider_decision(session_id, status)

    monkeypatch.setattr(routes_kyc, "get_decision", decision)
    row = bind_session(make_verification_row())
    row.aml_status = "clear"
    row.id_verified_at = datetime(2026, 5, 31)
    db = FakeKycDb(row)
    asyncio.run(routes_kyc.didit_webhook(webhook_request(monkeypatch), db))
    assert row.aml_status == "pending"
    assert row.id_verified_at is None
    assert kyc_role_calls == [("revoke", "user-123", "member")]


def test_sandbox_webhook_never_persists_approval(monkeypatch, kyc_role_calls):
    async def decision(session_id):
        return {**provider_decision(session_id), "environment": "sandbox"}

    monkeypatch.setattr(routes_kyc, "get_decision", decision)
    payload = {
        "timestamp": 1_800_000_000, "webhook_type": "status.updated",
        "session_id": "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee", "vendor_data": "user-123",
        "workflow_id": WORKFLOW_ID, "environment": "sandbox", "status": "Approved",
    }
    request = webhook_request(monkeypatch, payload)
    monkeypatch.setattr(didit.settings, "didit_environment", "sandbox")
    row = bind_session(make_verification_row())
    asyncio.run(routes_kyc.didit_webhook(request, FakeKycDb(row)))
    assert row.aml_status == "pending"
    assert row.id_verified_at is None
    assert kyc_role_calls == [("revoke", "user-123", "member")]


def test_auth0_settings_are_removed_from_active_config():
    fields = set(Settings.model_fields)

    assert "auth0_domain" not in fields
    assert "auth0_client_id" not in fields
    assert "auth0_client_secret" not in fields
    assert "auth0_m2m_client_id" not in fields
    assert "auth0_m2m_client_secret" not in fields
    assert "auth0_sync_hmac" not in fields


def test_auth0_service_file_is_removed():
    backend_dir = Path(__file__).resolve().parents[1]
    assert not (backend_dir / "app/services/auth0_mgmt.py").exists()
