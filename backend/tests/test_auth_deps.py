import asyncio
from datetime import datetime, timedelta

import pytest
from ecdsa import NIST256p, SigningKey
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from jose import jwk, jwt
from jose.exceptions import JWTError
from sqlalchemy.exc import IntegrityError

from app.auth import deps
from app.models.user import User


class FakeSession:
    def __init__(self):
        self.commits = 0
        self.inserted = None
        self.updated = None
        self.user = None

    async def execute(self, statement):
        visit_name = getattr(statement, "__visit_name__", "")
        if visit_name == "select":
            return FakeResult(self.user)
        if visit_name == "insert":
            self.inserted = dict(statement.compile().params)
            self.user = User(
                id=self.inserted["id"],
                email=self.inserted["email"],
                name=self.inserted["name"],
                picture=self.inserted["picture"],
                created_at=self.inserted["created_at"],
                last_login=self.inserted["last_login"],
            )
            return FakeResult(None)
        if visit_name == "update":
            self.updated = dict(statement.compile().params)
            return FakeResult(None)
        raise AssertionError(f"Unexpected statement: {statement}")

    def add(self, value):
        raise AssertionError("get_current_user should use explicit insert/update statements")

    async def commit(self):
        self.commits += 1


class FakeResult:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value

    def scalar_one(self):
        return self.value


@pytest.fixture(autouse=True)
def supabase_secret_settings(monkeypatch):
    monkeypatch.setattr(deps.settings, "supabase_jwt_secret", "unit-secret")
    monkeypatch.setattr(deps.settings, "supabase_jwt_audience", "authenticated")
    monkeypatch.setattr(deps.settings, "supabase_jwt_issuer", "https://project.supabase.co/auth/v1")
    monkeypatch.setattr(deps.settings, "supabase_url", None)


def make_token(claims: dict) -> str:
    base_claims = {
        "aud": "authenticated",
        "exp": datetime.utcnow() + timedelta(minutes=5),
        "iat": datetime.utcnow(),
        "iss": "https://project.supabase.co/auth/v1",
    }
    base_claims.update(claims)
    return jwt.encode(base_claims, "unit-secret", algorithm="HS256")


def test_get_current_user_upserts_local_user_from_supabase_claims():
    token = make_token(
        {
            "sub": "user-123",
            "email": "artist@example.com",
            "user_metadata": {
                "name": "Blue Artist",
                "picture": "https://example.com/avatar.png",
            },
        }
    )
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
    db = FakeSession()

    user = asyncio.run(deps.get_current_user(creds=creds, db=db))

    assert user.id == "user-123"
    assert user.email == "artist@example.com"
    assert user.name == "Blue Artist"
    assert user.picture == "https://example.com/avatar.png"
    assert db.commits == 1
    assert db.inserted["id"] == "user-123"


@pytest.mark.parametrize("creating", [True, False])
def test_email_collision_requires_review_without_linking_accounts(creating):
    class CollisionSession(FakeSession):
        def __init__(self):
            super().__init__()
            self.user = None if creating else User(id="user-123", email="old@example.com")
            self.failed = False
            self.rollbacks = 0

        async def execute(self, statement):
            if statement.__visit_name__ in ("insert", "update"):
                self.failed = True
                raise IntegrityError("statement", {}, Exception("constraint"))
            if self.failed:
                return FakeResult("legacy-subject")
            return FakeResult(self.user)

        async def rollback(self):
            self.rollbacks += 1

    db = CollisionSession()
    token = make_token({"sub": "user-123", "email": "same@example.com"})
    with pytest.raises(HTTPException) as exc:
        asyncio.run(deps.get_current_user(
            creds=HTTPAuthorizationCredentials(scheme="Bearer", credentials=token), db=db
        ))
    assert exc.value.status_code == 409
    assert db.rollbacks == 1
    assert db.commits == 0


def test_concurrent_first_request_uses_existing_same_subject():
    class ConcurrentSession(FakeSession):
        def __init__(self):
            super().__init__()
            self.failed = False
            self.rollbacks = 0

        async def execute(self, statement):
            if statement.__visit_name__ == "insert":
                self.failed = True
                raise IntegrityError("statement", {}, Exception("constraint"))
            if not self.failed:
                return FakeResult(None)
            if list(statement.selected_columns.keys()) == ["id"]:
                return FakeResult("user-123")
            return FakeResult(User(id="user-123", email="same@example.com"))

        async def rollback(self):
            self.rollbacks += 1

    db = ConcurrentSession()
    token = make_token({"sub": "user-123", "email": "same@example.com"})
    user = asyncio.run(deps.get_current_user(
        creds=HTTPAuthorizationCredentials(scheme="Bearer", credentials=token), db=db
    ))
    assert user.id == "user-123"
    assert db.rollbacks == 1


def test_unrelated_integrity_error_is_not_treated_as_identity_collision():
    class BrokenSession(FakeSession):
        async def execute(self, statement):
            if statement.__visit_name__ == "insert":
                raise IntegrityError("statement", {}, Exception("other constraint"))
            return FakeResult(None)

        async def rollback(self):
            pass

    token = make_token({"sub": "user-123", "email": "new@example.com"})
    with pytest.raises(IntegrityError):
        asyncio.run(deps.get_current_user(
            creds=HTTPAuthorizationCredentials(scheme="Bearer", credentials=token), db=BrokenSession()
        ))


def test_get_current_user_rejects_missing_subject_claim():
    token = make_token({"email": "artist@example.com"})
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(deps.get_current_user(creds=creds, db=FakeSession()))

    assert exc.value.status_code == 401


def test_get_current_user_rejects_wrong_issuer_when_secret_fallback_is_configured(monkeypatch):
    monkeypatch.setattr(
        deps.settings,
        "supabase_jwt_issuer",
        "https://project.supabase.co/auth/v1",
    )
    token = make_token(
        {
            "sub": "user-123",
            "email": "artist@example.com",
            "iss": "https://other-project.supabase.co/auth/v1",
        }
    )
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)

    with pytest.raises(HTTPException) as exc:
        asyncio.run(deps.get_current_user(creds=creds, db=FakeSession()))

    assert exc.value.status_code == 401


@pytest.mark.parametrize("missing", ["exp", "aud", "iss", "sub"])
def test_decode_rejects_missing_required_claim(missing):
    claims = {
        "sub": "user-123", "aud": "authenticated",
        "iss": "https://project.supabase.co/auth/v1",
        "exp": datetime.utcnow() + timedelta(minutes=5),
    }
    del claims[missing]
    token = jwt.encode(claims, "unit-secret", algorithm="HS256")
    with pytest.raises(JWTError):
        deps._decode_token(token)


def test_asymmetric_key_is_used_even_with_legacy_secret_configured(monkeypatch):
    monkeypatch.setattr(deps.settings, "supabase_jwt_algorithms", ["ES256"])
    monkeypatch.setattr(deps.jwt, "get_unverified_header", lambda token: {"alg": "ES256", "kid": "new-key"})
    monkeypatch.setattr(deps, "_jwks", lambda: {"keys": [{"kid": "new-key"}]})
    calls = []
    monkeypatch.setattr(deps.jwt, "decode", lambda token, key, **kwargs: calls.append((key, kwargs)) or {"sub": "user-123"})
    assert deps._decode_token("token")["sub"] == "user-123"
    assert calls[0][0] == {"kid": "new-key"}
    assert calls[0][1]["algorithms"] == ["ES256"]


def test_unknown_signing_key_refreshes_cached_jwks(monkeypatch):
    monkeypatch.setattr(deps.settings, "supabase_jwt_algorithms", ["ES256"])
    monkeypatch.setattr(deps.jwt, "get_unverified_header", lambda token: {"alg": "ES256", "kid": "rotated"})
    monkeypatch.setattr(deps._decode_token, "_last_key_refresh", float("-inf"), raising=False)
    calls = []
    def fake_jwks(force=False):
        calls.append(force)
        return {"keys": [{"kid": "rotated"}]} if force else {"keys": []}
    monkeypatch.setattr(deps, "_jwks", fake_jwks)
    monkeypatch.setattr(deps.jwt, "decode", lambda token, key, **kwargs: {"sub": "user-123"})
    assert deps._decode_token("token")["sub"] == "user-123"
    assert calls == [False, True]


def test_real_asymmetric_supabase_style_token_is_verified(monkeypatch):
    private = SigningKey.generate(curve=NIST256p)
    private_pem = private.to_pem()
    public_pem = private.verifying_key.to_pem()
    key = jwk.construct(public_pem, "ES256").to_dict()
    key["kid"] = "test-key"
    monkeypatch.setattr(deps.settings, "supabase_jwt_algorithms", ["ES256"])
    monkeypatch.setattr(deps, "_jwks", lambda: {"keys": [key]})
    token = jwt.encode({
        "sub": "user-123", "aud": "authenticated",
        "iss": "https://project.supabase.co/auth/v1",
        "exp": datetime.utcnow() + timedelta(minutes=5),
    }, private_pem, algorithm="ES256", headers={"kid": "test-key"})
    assert deps._decode_token(token)["sub"] == "user-123"


def test_missing_issuer_is_configuration_error(monkeypatch):
    monkeypatch.setattr(deps.settings, "supabase_jwt_issuer", None)
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials=make_token({"sub": "user-123"}))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(deps.get_current_user(creds=creds, db=FakeSession()))
    assert exc.value.status_code == 503


def test_signing_key_unavailability_is_not_invalid_credentials(monkeypatch):
    monkeypatch.setattr(deps.settings, "supabase_jwt_algorithms", ["ES256"])
    monkeypatch.setattr(deps.jwt, "get_unverified_header", lambda token: {"alg": "ES256", "kid": "key"})
    monkeypatch.setattr(deps, "_jwks", lambda: (_ for _ in ()).throw(ValueError("bad response")))
    creds = HTTPAuthorizationCredentials(scheme="Bearer", credentials="token")
    with pytest.raises(HTTPException) as exc:
        asyncio.run(deps.get_current_user(creds=creds, db=FakeSession()))
    assert exc.value.status_code == 503
