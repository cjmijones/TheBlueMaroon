from fastapi import HTTPException

from app.core.config import get_settings


def chain_action_status() -> dict[str, bool]:
    settings = get_settings()
    return {
        "submissions_available": not settings.chain_submissions_paused,
        "confirmations_available": not settings.chain_confirmations_paused,
        "recovery_available": settings.chain_recovery_enabled,
    }


def require_chain_recovery_enabled() -> None:
    if not get_settings().chain_recovery_enabled:
        raise HTTPException(503, "Server transaction recovery is not enabled")


def server_recovery_enabled() -> bool:
    return get_settings().chain_recovery_enabled


def reject_legacy_confirmation() -> None:
    if server_recovery_enabled():
        raise HTTPException(409, "Use the server reservation to verify this transaction")


def require_chain_submissions_available() -> None:
    if not chain_action_status()["submissions_available"]:
        raise HTTPException(
            status_code=503,
            detail="New mint and vault submissions are temporarily paused. Try again later.",
            headers={"Cache-Control": "no-store"},
        )


def require_chain_confirmations_available() -> None:
    if not chain_action_status()["confirmations_available"]:
        raise HTTPException(
            status_code=503,
            detail="Mint and vault confirmations are temporarily paused. Keep any saved transaction and try again later.",
            headers={"Cache-Control": "no-store"},
        )
