import asyncio
import hashlib
import hmac
import json
import logging
import math
from datetime import datetime, timezone
from time import time
from typing import Any, Mapping

from fastapi import APIRouter, Depends, HTTPException, Request, status
import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_current_user, get_db
from app.crud.roles import assign_role_slug, revoke_role_slug
from app.services.didit import (
    create_verification_session,
    get_decision,
    normalize_decision,
    validate_session_binding,
)
from app.core.config import get_settings
from app.models.user import User
from app.models.verification import UserVerification

settings = get_settings()
router = APIRouter(prefix="/kyc", tags=["kyc"])
log = logging.getLogger("kyc")
SIGNATURE_WINDOW_SECONDS = 300


def _redact_id(value: object) -> str:
    text = str(value)
    return text[-6:] if len(text) > 6 else text


def _parse_aml_score(value) -> int:
    if value is None or isinstance(value, bool):
        raise ValueError("Invalid AML risk score")

    if isinstance(value, int):
        if 0 <= value <= 100:
            return value
        raise ValueError("Invalid AML risk score")

    if isinstance(value, float):
        if math.isfinite(value) and value.is_integer() and 0 <= value <= 100:
            return int(value)
        raise ValueError("Invalid AML risk score")

    if isinstance(value, str):
        try:
            parsed = float(value)
        except ValueError as exc:
            raise ValueError("Invalid AML risk score") from exc
        if math.isfinite(parsed) and parsed.is_integer() and 0 <= parsed <= 100:
            return int(parsed)

    raise ValueError("Invalid AML risk score")


def _header(headers: Mapping[str, str], name: str) -> str | None:
    return headers.get(name) or headers.get(name.lower()) or headers.get(name.upper())


def _shorten_floats(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _shorten_floats(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_shorten_floats(item) for item in value]
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def canonical_didit_payload(payload: dict[str, Any]) -> str:
    return json.dumps(
        _shorten_floats(payload),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def _fresh_timestamp(timestamp_value: object, now: int | None = None) -> bool:
    if isinstance(timestamp_value, bool) or not isinstance(timestamp_value, (str, int)):
        return False
    try:
        timestamp = int(timestamp_value)
    except (TypeError, ValueError):
        return False
    current = int(time() if now is None else now)
    return abs(current - timestamp) <= SIGNATURE_WINDOW_SECONDS


def _hmac_matches(signature: str | None, body: bytes, secret: str) -> bool:
    if not signature or not secret:
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(signature.encode("utf-8"), expected.encode("ascii"))


def verify_didit_signature(
    payload: dict[str, Any],
    raw_body: bytes,
    headers: Mapping[str, str],
    secret: str,
    now: int | None = None,
) -> bool:
    if not isinstance(payload, dict) or not _fresh_timestamp(payload.get("timestamp"), now):
        return False
    timestamp = _header(headers, "X-Timestamp")
    if timestamp and timestamp != str(payload["timestamp"]):
        return False
    signature_v2 = _header(headers, "X-Signature-V2")
    if signature_v2:
        try:
            canonical = canonical_didit_payload(payload).encode("utf-8")
        except (TypeError, ValueError, OverflowError, RecursionError):
            return False
        return _hmac_matches(signature_v2, canonical, secret)

    raw_signature = _header(headers, "X-Signature") or _header(headers, "X-Didit-Signature")
    return _hmac_matches(raw_signature, raw_body, secret)


def apply_didit_session_update(
    row: UserVerification,
    session: dict,
    now: datetime | None = None,
) -> None:
    session_id, decision, aml_score = _decision_state(session)
    timestamp = now or datetime.now(timezone.utc).replace(tzinfo=None)
    local_status = _local_kyc_status(decision, aml_score)
    is_clear = local_status == "clear"

    row.didit_session_id = session_id
    row.aml_score = aml_score
    row.aml_status = local_status
    row.id_verified_at = timestamp if is_clear else None
    row.aml_checked_at = timestamp


def _required_text(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Invalid session identifier")
    return value


def _local_kyc_status(decision: str, score: int | None) -> str:
    if decision in ("pending", "in_review"):
        return "pending"
    return "clear" if decision == "approved" and score < 60 else "reject"


def _decision_state(session: dict) -> tuple[str, str, int | None]:
    if not isinstance(session, dict):
        raise ValueError("Invalid verification decision")
    session_id = _required_text(session.get("session_id"))
    decision = session.get("decision")
    if decision not in ("approved", "declined", "rejected", "in_review", "pending"):
        raise ValueError("Unsupported verification decision")
    aml = session.get("aml")
    if decision == "approved":
        if not isinstance(aml, dict):
            raise ValueError("Missing AML risk score")
        score = _parse_aml_score(aml.get("risk_score"))
    else:
        score = None
    return session_id, decision, score


async def _lock_user(db: AsyncSession, user_id: str) -> None:
    user = await db.get(User, user_id, with_for_update=True, populate_existing=True)
    if user is None:
        raise HTTPException(404, "User not found")


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _invalid_json_constant(value: str) -> None:
    raise ValueError("Invalid JSON number")


async def sync_kyc_role_state(db: AsyncSession, user_id: str, aml_status: str) -> None:
    if aml_status == "clear":
        await assign_role_slug(db, user_id, "member")
    elif aml_status in ("reject", "pending"):
        await revoke_role_slug(db, user_id, "member")


@router.post("/start", status_code=status.HTTP_201_CREATED)
async def start_kyc(db: AsyncSession = Depends(get_db),
                    user=Depends(get_current_user)) -> dict:
    await _lock_user(db, user.id)
    row = await db.get(UserVerification, user.id, populate_existing=True)
    try:
        async with asyncio.timeout(8):
            session = await create_verification_session(user.id, user.email)
        session_id = _required_text(session["session_id"])
        url = _required_text(session["url"])
        if not url.startswith("https://"):
            raise ValueError("Invalid verification URL")
    except (httpx.HTTPError, TimeoutError, KeyError, TypeError, ValueError):
        raise HTTPException(503, "Verification session is unavailable") from None
    log.info("KYC session started")
    log.debug(
        "KYC session started session_suffix=%s user_suffix=%s",
        _redact_id(session["session_id"]),
        _redact_id(user.id),
    )

    if not row:
        row = UserVerification(user_id=user.id)
        db.add(row)
    row.didit_session_id = session_id
    row.aml_status = "pending"
    row.aml_score = None
    row.id_verified_at = None
    row.aml_checked_at = None
    await revoke_role_slug(db, user.id, "member")
    await db.commit()

    return {"url": url}


@router.post("/webhook", include_in_schema=False)
async def didit_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    raw = await request.body()
    try:
        payload = json.loads(
            raw, object_pairs_hook=_unique_json_object, parse_constant=_invalid_json_constant
        )
        if not isinstance(payload, dict):
            raise ValueError("Expected JSON object")
    except (ValueError, UnicodeDecodeError, RecursionError) as exc:
        raise HTTPException(400, "Invalid webhook payload") from exc

    if not verify_didit_signature(
        payload=payload,
        raw_body=raw,
        headers=request.headers,
        secret=settings.didit_webhook_secret,
    ):
        raise HTTPException(401, "Invalid signature")

    try:
        if payload.get("webhook_type") not in ("status.updated", "data.updated"):
            raise ValueError("Unsupported verification event")
        user_id = _required_text(payload["vendor_data"])
        session_id = validate_session_binding(payload, user_id)
    except (KeyError, TypeError, ValueError):
        raise HTTPException(400, "Unsupported webhook session payload") from None

    log.info("KYC webhook received")
    log.debug(
        "KYC webhook received session_suffix=%s user_suffix=%s",
        _redact_id(session_id),
        _redact_id(user_id),
    )

    await _lock_user(db, user_id)
    row = await db.get(UserVerification, user_id, populate_existing=True)
    if not row:
        raise HTTPException(404, "User verification row missing")
    if not row.didit_session_id or row.didit_session_id != session_id:
        raise HTTPException(409, "Verification session does not match the active session")

    try:
        async with asyncio.timeout(3):
            current = normalize_decision(await get_decision(session_id), user_id, session_id)
        current_id, decision, score = _decision_state(current)
        if current_id != session_id:
            raise ValueError("Provider session mismatch")
    except (httpx.HTTPError, TimeoutError, KeyError, TypeError, ValueError):
        if row.aml_status == "clear" or row.id_verified_at is not None:
            row.aml_status = "pending"
            row.aml_score = None
            row.id_verified_at = None
            row.aml_checked_at = None
            await revoke_role_slug(db, user_id, "member")
            await db.commit()
        raise HTTPException(503, "Current verification decision is unavailable") from None

    next_status = _local_kyc_status(decision, score)
    if (
        row.aml_checked_at is not None
        and row.aml_status == next_status
        and row.aml_score == score
        and bool(row.id_verified_at) == (next_status == "clear")
    ):
        return {"ok": True}
    apply_didit_session_update(row, current)
    await sync_kyc_role_state(db, user_id, row.aml_status)
    await db.commit()

    return {"ok": True}
