from decimal import Decimal, InvalidOperation, ROUND_CEILING
from urllib.parse import urlsplit
from uuid import UUID

import httpx

from app.core.config import get_settings


settings = get_settings()
SESSION_STATUSES = {
    "approved", "declined", "in review", "not started", "in progress",
    "resubmitted", "awaiting user", "expired", "abandoned", "kyc expired",
}


def _status(value: object) -> str:
    if not isinstance(value, str) or value.lower() not in SESSION_STATUSES:
        raise ValueError("Unsupported verification status")
    return value.lower()


def _uuid(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("Invalid verification identifier")
    return str(UUID(value))


def require_didit_configuration() -> tuple[str, str]:
    workflow_id = _uuid(settings.didit_workflow_id)
    if not settings.didit_api_key or not settings.didit_webhook_secret:
        raise ValueError("Verification credentials are not configured")
    if settings.didit_environment not in ("sandbox", "live"):
        raise ValueError("Verification environment is not configured")
    base_url = urlsplit(settings.didit_verify_base_url)
    if (
        base_url.scheme != "https" or base_url.hostname != "verification.didit.me"
        or base_url.username or base_url.password or base_url.port not in (None, 443)
        or base_url.path not in ("", "/") or base_url.query or base_url.fragment
    ):
        raise ValueError("Unsupported verification API origin")
    return workflow_id, settings.didit_verify_base_url.rstrip("/")


def validate_session_binding(
    payload: dict, user_id: str, session_id: str | None = None, *, require_environment: bool = True
) -> str:
    workflow_id, _ = require_didit_configuration()
    if not isinstance(payload, dict):
        raise ValueError("Invalid verification session")
    actual_id = _uuid(payload.get("session_id"))
    if session_id is not None and actual_id != _uuid(session_id):
        raise ValueError("Verification session mismatch")
    if payload.get("vendor_data") != user_id:
        raise ValueError("Verification user mismatch")
    if _uuid(payload.get("workflow_id")) != workflow_id:
        raise ValueError("Verification workflow mismatch")
    if (require_environment or "environment" in payload) and payload.get("environment") != settings.didit_environment:
        raise ValueError("Verification environment mismatch")
    if payload.get("session_kind", "user") != "user" or payload.get("business_session_id"):
        raise ValueError("Business verification is unsupported")
    return actual_id


async def create_verification_session(user_id: str, email: str | None) -> dict:
    if not settings.didit_session_creation_enabled:
        raise ValueError("Verification session creation is disabled")
    workflow_id, base_url = require_didit_configuration()
    async with httpx.AsyncClient(timeout=5) as client:
        response = await client.post(
            f"{base_url}/v3/session/",
            headers={"x-api-key": settings.didit_api_key},
            json={"workflow_id": workflow_id, "vendor_data": user_id},
        )
        response.raise_for_status()
        payload = response.json()
    session_id = validate_session_binding(payload, user_id, require_environment=False)
    if _status(payload.get("status")) not in ("not started", "in progress", "resubmitted", "awaiting user"):
        raise ValueError("Unexpected new-session status")
    url = payload.get("url")
    if not isinstance(url, str):
        raise ValueError("Missing verification URL")
    hosted = urlsplit(url)
    if hosted.scheme != "https" or hosted.hostname != "verify.didit.me" or hosted.username or hosted.password:
        raise ValueError("Unsupported hosted verification URL")
    current = await get_decision(session_id)
    validate_session_binding(current, user_id, session_id)
    if current.get("session_kind") != "user":
        raise ValueError("Missing user-session discriminator")
    return {"session_id": session_id, "url": url}


async def get_decision(session_id: str) -> dict:
    _, base_url = require_didit_configuration()
    session_id = _uuid(session_id)
    async with httpx.AsyncClient(timeout=2.5) as client:
        response = await client.get(
            f"{base_url}/v3/session/{session_id}/decision/",
            headers={"x-api-key": settings.didit_api_key},
        )
        response.raise_for_status()
        return response.json()


def _screening_score(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError("Invalid AML risk score")
    try:
        score = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("Invalid AML risk score") from None
    if not score.is_finite() or not 0 <= score <= 100:
        raise ValueError("Invalid AML risk score")
    return int(score.to_integral_value(rounding=ROUND_CEILING))


def normalize_decision(payload: dict, user_id: str, session_id: str) -> dict:
    actual_id = validate_session_binding(payload, user_id, session_id)
    if payload.get("session_kind") != "user":
        raise ValueError("Missing user-session discriminator")
    decision = _status(payload.get("status"))
    normalized = {"session_id": actual_id, "decision": "pending"}
    if decision != "approved":
        normalized["decision"] = "declined" if decision in ("declined", "expired", "abandoned", "kyc expired") else "pending"
        return normalized
    screenings = payload.get("aml_screenings")
    identities = payload.get("id_verifications")
    if not isinstance(screenings, list) or not screenings or not isinstance(identities, list) or not identities:
        raise ValueError("Missing identity or AML verification results")
    scores = []
    for screening in screenings:
        if not isinstance(screening, dict):
            raise ValueError("Invalid AML verification result")
        if _status(screening.get("status")) != "approved":
            normalized["decision"] = "in_review"
            return normalized
        scores.append(_screening_score(screening.get("score")))
    for identity in identities:
        if not isinstance(identity, dict):
            raise ValueError("Invalid identity verification result")
        if _status(identity.get("status")) != "approved":
            normalized["decision"] = "in_review"
            return normalized
    if settings.didit_environment == "sandbox":
        return normalized
    normalized.update(decision="approved", aml={"risk_score": max(scores)})
    return normalized
