# app/auth/deps.py
import os
import time
from urllib.parse import urljoin

import httpx
from jose import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime

from app.db.session import get_db
from app.models.user import User
from app.core.config import get_settings

settings = get_settings()
bearer_scheme = HTTPBearer()


def _supabase_jwks_url() -> str:
    if settings.supabase_jwks_url:
        return settings.supabase_jwks_url
    if not settings.supabase_url:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Supabase auth is not configured",
        )
    return urljoin(settings.supabase_url.rstrip("/") + "/", "auth/v1/.well-known/jwks.json")


def _supabase_issuer() -> str | None:
    if settings.supabase_jwt_issuer:
        return settings.supabase_jwt_issuer
    if settings.supabase_url:
        return urljoin(settings.supabase_url.rstrip("/") + "/", "auth/v1")
    return None


def _jwks(force: bool = False):
    ttl_key = "_fetched_at"
    if not force and ttl_key in _jwks.__dict__ and time.time() - _jwks.__dict__[ttl_key] < 300:
        return _jwks.__dict__["jwks"]

    resp = httpx.get(_supabase_jwks_url(), timeout=10)
    resp.raise_for_status()
    _jwks.__dict__.update(jwks=resp.json(), _fetched_at=time.time())
    return _jwks.__dict__["jwks"]


def _decode_token(token: str):
    issuer = _supabase_issuer()
    if not issuer:
        raise HTTPException(status_code=503, detail="Supabase token issuer is not configured")
    decode_kwargs = {
        "audience": settings.supabase_jwt_audience,
        "issuer": issuer,
        "options": {"require_exp": True, "require_sub": True, "require_aud": True, "require_iss": True},
    }
    unverified = jwt.get_unverified_header(token)
    algorithm = unverified.get("alg")
    if algorithm == "HS256" and settings.supabase_jwt_secret:
        return jwt.decode(
            token,
            settings.supabase_jwt_secret,
            algorithms=["HS256"],
            **decode_kwargs,
        )

    if algorithm not in ("RS256", "ES256") or algorithm not in settings.supabase_jwt_algorithms:
        raise HTTPException(status_code=401, detail="Unsupported token signing algorithm")
    kid = unverified.get("kid")
    if not kid:
        raise HTTPException(status_code=401, detail="Missing token signing key")
    try:
        keys = _jwks().get("keys", [])
        key = next((candidate for candidate in keys if candidate.get("kid") == kid), None)
        if not key and time.monotonic() - getattr(_decode_token, "_last_key_refresh", float("-inf")) >= 30:
            _decode_token._last_key_refresh = time.monotonic()
            keys = _jwks(force=True).get("keys", [])
            key = next((candidate for candidate in keys if candidate.get("kid") == kid), None)
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
        raise HTTPException(status_code=503, detail="Supabase signing keys are unavailable") from None
    if not key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unable to find matching Supabase signing key",
        )

    return jwt.decode(
        token,
        key,
        algorithms=[algorithm],
        **decode_kwargs,
    )


async def _handle_user_integrity_error(db, sub, email, error, *, creating):
    await db.rollback()
    if email:
        result = await db.execute(select(User.id).where(User.email == email))
        owner_id = result.scalar_one_or_none()
        if owner_id is not None and owner_id != sub:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This account requires identity reconciliation. Contact support.",
            ) from None
    if creating:
        result = await db.execute(select(User).where(User.id == sub))
        user = result.scalar_one_or_none()
        if user is not None:
            return user
    raise error


async def get_current_user(
    creds: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    try:
        payload = _decode_token(creds.credentials)
    except HTTPException as exc:
        if exc.status_code >= 500:
            raise
        raise HTTPException(status_code=401, detail="Invalid or expired token") from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc

    sub = payload.get("sub")
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject",
        )
    email = payload.get("email")
    user_metadata = payload.get("user_metadata") or {}
    name = (
        user_metadata.get("name")
        or user_metadata.get("full_name")
        or payload.get("name")
        or email
    )
    picture = (
        user_metadata.get("picture")
        or user_metadata.get("avatar_url")
        or payload.get("picture")
    )
    now = datetime.utcnow()

    result = await db.execute(select(User).where(User.id == sub))
    user = result.scalar_one_or_none()

    if user:
        updates = {}
        if email and user.email != email:
            updates["email"] = email
        if name and user.name != name:
            updates["name"] = name
        if picture and user.picture != picture:
            updates["picture"] = picture
        if not user.last_login or (now - user.last_login).total_seconds() > 300:
            updates["last_login"] = now

        if updates:
            try:
                await db.execute(update(User).where(User.id == sub).values(**updates))
                await db.commit()
            except IntegrityError as exc:
                await _handle_user_integrity_error(db, sub, email, exc, creating=False)
        return user

    try:
        await db.execute(
            insert(User).values(
                id=sub,
                email=email,
                name=name,
                picture=picture,
                created_at=now,
                last_login=now,
            )
        )
        await db.commit()
    except IntegrityError as exc:
        return await _handle_user_integrity_error(db, sub, email, exc, creating=True)
    return (await db.execute(select(User).where(User.id == sub))).scalar_one()


def get_redis() -> Redis:
    return Redis.from_url(os.getenv("REDIS_URL", "redis://localhost:6379/0"))
