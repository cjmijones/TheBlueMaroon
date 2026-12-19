from fastapi import APIRouter, Response

from app.core.chain_controls import chain_action_status

router = APIRouter()

@router.get("/health", tags=["System"])
def health_check():
    return {"status": "ok"}


@router.get("/chain-actions/status", tags=["System"])
def chain_actions_status(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return chain_action_status()
