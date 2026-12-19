from typing import Literal
from uuid import UUID
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi.responses import JSONResponse

from app.auth.creator_actions import require_creator_action_ready
from app.auth.deps import get_current_user, get_db
from app.core.addresses import CHAINS
from app.core.chain_controls import require_chain_confirmations_available, require_chain_recovery_enabled, require_chain_submissions_available
from app.models import AppAsset, ChainReservation, FractionalListing
from app.services.chain_finality import ChainPending
from app.services.reservation_proof import read_pending_nonce, verify_mint_reservation_nonce, verify_reservation_prediction, verify_reservation_transaction
from app.api import routes_nfts


router = APIRouter(prefix="/chain-reservations", tags=["chain recovery"])
ADDRESS = r"^0x[a-fA-F0-9]{40}$"
HASH = r"^0x[a-fA-F0-9]{64}$"


class MintIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: int = Field(gt=0, strict=True)
    nft: str = Field(pattern=ADDRESS)


class VaultIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nft: str = Field(pattern=ADDRESS)
    token_id: int = Field(ge=0, le=9007199254740991, strict=True)
    shares: int = Field(gt=0, le=2147483647, strict=True)
    predicted_vault: str = Field(pattern=ADDRESS)
    name: str = Field(default="BMN", max_length=100)
    symbol: str = Field(default="BMNS", max_length=32)
    round_price: float | None = Field(default=None, ge=0, lt=10000000000, allow_inf_nan=False)

    @field_validator("round_price")
    @classmethod
    def supported_price(cls, value):
        if value is not None and Decimal(str(value)) != Decimal(str(value)).quantize(Decimal("0.00000001")):
            raise ValueError("Round price supports at most eight decimal places")
        return value


class ReservationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    wallet_address: str = Field(pattern=ADDRESS)
    chain_id: Literal[1, 11155111]
    kind: Literal["mint", "vault"]
    intent: MintIntent | VaultIntent

    @model_validator(mode="after")
    def match_kind(self):
        if (self.kind == "mint") != isinstance(self.intent, MintIntent):
            raise ValueError("Intent does not match action kind")
        return self


class HashIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phase: Literal["mint", "approval", "deployment"]
    tx_hash: str = Field(pattern=HASH)
    previous_hash: str | None = Field(default=None, pattern=HASH)

    @field_validator("tx_hash", "previous_hash")
    @classmethod
    def nonzero_hash(cls, value):
        if value is None:
            return None
        value = value.lower()
        if value == "0x" + "0" * 64:
            raise ValueError("Transaction hash cannot be zero")
        return value


class DeploymentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approval_hash: str = Field(pattern=HASH)

    @field_validator("approval_hash")
    @classmethod
    def normalize_hash(cls, value):
        return HashIn.nonzero_hash(value)


def serialize(record: ChainReservation) -> dict:
    return {
        "id": record.id,
        "wallet_address": record.wallet_address,
        "chain_id": record.chain_id,
        "nonce": record.nonce,
        "approval_nonce": record.approval_nonce,
        "kind": record.kind,
        "phase": record.phase,
        "state": record.state,
        "intent": record.intent,
        "tx_hash": record.tx_hash,
        "approval_tx_hash": record.approval_tx_hash,
        "resolution": record.resolution,
    }


@router.post("/", status_code=201)
async def create_reservation(
    payload: ReservationIn,
    response: Response,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    require_chain_recovery_enabled()
    response.headers["Cache-Control"] = "no-store"
    require_chain_submissions_available()
    wallet = payload.wallet_address.lower()
    await require_creator_action_ready(db, user.id, wallet)
    config = CHAINS().get(payload.chain_id)
    if not config or not config.get("nft" if payload.kind == "mint" else "factory"):
        raise HTTPException(400, "Chain action is unavailable")

    intent = payload.intent.model_dump(mode="json")
    intent["nft"] = intent["nft"].lower()
    if isinstance(payload.intent, MintIntent):
        asset = await db.get(AppAsset, payload.intent.asset_id, with_for_update=True, populate_existing=True)
        if not asset or asset.creator_id != user.id:
            raise HTTPException(404, "Asset not found")
        if (asset.status != "metadata_ready" or asset.mint_tx_hash
                or asset.chain_id != payload.chain_id
                or (asset.owner_wallet_address or "").lower() != wallet
                or (asset.nft_contract or "").lower() != intent["nft"]
                or config["nft"].lower() != intent["nft"]):
            raise HTTPException(409, "Mint intent does not match the prepared asset")
        if not asset.metadata_uri:
            raise HTTPException(409, "Asset is missing its mint metadata")
        intent["metadata_uri"] = asset.metadata_uri
    else:
        intent["predicted_vault"] = intent["predicted_vault"].lower()
        intent["factory"] = config["factory"].lower()
        await verify_reservation_prediction(payload.chain_id, wallet, intent)

    nonce = await read_pending_nonce(payload.chain_id, wallet, intent.get("factory"))
    values = {
        "id": str(payload.id), "user_id": user.id, "wallet_address": wallet,
        "chain_id": payload.chain_id, "kind": payload.kind, "nonce": nonce,
        "phase": "mint" if payload.kind == "mint" else "approval",
        "state": "unresolved", "intent": intent, "hash_history": [],
    }
    result = await db.execute(insert(ChainReservation).values(**values).on_conflict_do_nothing().returning(ChainReservation))
    reservation = result.scalar_one_or_none()
    if reservation is None:
        await db.rollback()
        raise HTTPException(409, "An action is already reserved or the request was already used. Check recovery before signing.")
    await db.commit()
    return serialize(reservation)


@router.get("/active")
async def active_reservation(
    response: Response,
    wallet_address: str = Query(pattern=ADDRESS),
    chain_id: Literal[1, 11155111] = Query(),
    kind: Literal["mint", "vault"] = Query(),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    require_chain_recovery_enabled()
    response.headers["Cache-Control"] = "no-store"
    result = await db.execute(select(ChainReservation).where(
        ChainReservation.user_id == user.id,
        ChainReservation.wallet_address == wallet_address.lower(),
        ChainReservation.chain_id == chain_id,
        ChainReservation.kind == kind,
        ChainReservation.state == "unresolved",
    ))
    record = result.scalar_one_or_none()
    return {"reservation": serialize(record) if record else None}


@router.patch("/{reservation_id}/hash")
async def save_reservation_hash(
    reservation_id: UUID,
    payload: HashIn,
    response: Response,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    require_chain_recovery_enabled()
    response.headers["Cache-Control"] = "no-store"
    result = await db.execute(select(ChainReservation).where(
        ChainReservation.id == str(reservation_id),
        ChainReservation.user_id == user.id,
    ).with_for_update().execution_options(populate_existing=True))
    record = result.scalar_one_or_none()
    if record is None:
        raise HTTPException(404, "Reservation not found")
    if record.state != "unresolved" or record.phase != payload.phase:
        raise HTTPException(409, "Reservation stage has changed")
    if record.tx_hash == payload.tx_hash:
        return serialize(record)
    if record.tx_hash is not None:
        raise HTTPException(409, "A hash is already saved; replacement requires operator reconciliation")
    if record.tx_hash != payload.previous_hash:
        raise HTTPException(409, "The saved hash changed; refresh recovery before updating it")
    history = list(record.hash_history or [])
    if len(history) >= 20:
        raise HTTPException(409, "Transaction history requires operator reconciliation")
    history.append({"phase": record.phase, "tx_hash": payload.tx_hash})
    record.hash_history = history
    record.tx_hash = payload.tx_hash
    await db.commit()
    return serialize(record)


async def owned_reservation(db, user_id, reservation_id, *, lock=False):
    query = select(ChainReservation).where(ChainReservation.id == str(reservation_id), ChainReservation.user_id == user_id)
    if lock:
        query = query.with_for_update()
    record = (await db.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    if record is None:
        raise HTTPException(404, "Reservation not found")
    return record


@router.get("/{reservation_id}")
async def get_reservation(reservation_id: UUID, response: Response, db: AsyncSession = Depends(get_db), user=Depends(get_current_user)):
    require_chain_recovery_enabled()
    response.headers["Cache-Control"] = "no-store"
    return serialize(await owned_reservation(db, user.id, reservation_id))


async def reserved_draft(db, record):
    intent = record.intent
    query = select(FractionalListing).where(
        FractionalListing.creator_id == record.user_id,
        FractionalListing.chain_id == record.chain_id,
        FractionalListing.nft_contract == intent["nft"],
        FractionalListing.token_id == intent["token_id"],
        FractionalListing.shares == intent["shares"],
        FractionalListing.vault_salt == intent["predicted_vault"],
    ).with_for_update().execution_options(populate_existing=True)
    rows = (await db.execute(query)).scalars().all()
    if len(rows) != 1:
        raise HTTPException(409, "Reserved vault draft is missing or ambiguous")
    draft = rows[0]
    price = Decimal(str(intent["round_price"])) if intent["round_price"] is not None else None
    if draft.round_price != price:
        raise HTTPException(409, "Reserved vault economics changed")
    return draft


@router.post("/{reservation_id}/deployment", status_code=201)
async def arm_deployment(
    reservation_id: UUID, payload: DeploymentIn, response: Response,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    require_chain_recovery_enabled()
    require_chain_submissions_available()
    require_chain_confirmations_available()
    response.headers["Cache-Control"] = "no-store"
    record = await owned_reservation(db, user.id, reservation_id, lock=True)
    if record.state != "unresolved" or record.kind != "vault" or record.phase != "approval" or record.tx_hash != payload.approval_hash:
        raise HTTPException(409, "Deployment was already granted or approval changed; check recovery before signing")
    await require_creator_action_ready(db, user.id, record.wallet_address)
    try:
        proof = await verify_reservation_transaction(record)
    except ChainPending:
        raise HTTPException(409, "Approval is not finalized; check confirmation before signing") from None
    if proof != "confirmed":
        raise HTTPException(409, "Approval reverted; reconcile it before proceeding")
    draft = await reserved_draft(db, record)
    if draft.status != "draft" or draft.vault is not None:
        raise HTTPException(409, "Vault draft is not available for deployment")
    nonce = await read_pending_nonce(record.chain_id, record.wallet_address, record.intent["factory"])
    if nonce <= record.nonce:
        raise HTTPException(503, "Deployment nonce is not available")
    record.approval_tx_hash = record.tx_hash
    record.approval_nonce = record.nonce
    record.nonce = nonce
    record.tx_hash = None
    record.phase = "deployment"
    await db.commit()
    return serialize(record)


@router.post("/{reservation_id}/reconcile")
async def reconcile_reservation(
    reservation_id: UUID, response: Response,
    db: AsyncSession = Depends(get_db), user=Depends(get_current_user),
):
    require_chain_recovery_enabled()
    response.headers["Cache-Control"] = "no-store"
    record = await owned_reservation(db, user.id, reservation_id, lock=True)
    if record.state == "resolved":
        return {"status": record.resolution}
    if not record.tx_hash:
        raise HTTPException(409, "Recover the transaction hash before continuing; do not submit again")
    intent = record.intent
    asset = draft = None
    token_id = None
    if record.kind == "mint":
        asset = await db.get(AppAsset, intent["asset_id"], with_for_update=True, populate_existing=True)
        if (asset is None or asset.creator_id != user.id or asset.chain_id != record.chain_id
                or (asset.owner_wallet_address or "").lower() != record.wallet_address
                or (asset.nft_contract or "").lower() != intent["nft"]
                or asset.metadata_uri != intent["metadata_uri"]):
            raise HTTPException(409, "Reserved mint details changed")
        if asset.status == "minted" and asset.mint_tx_hash != record.tx_hash:
            raise HTTPException(409, "Mint already confirmed with a different transaction")
    elif record.phase == "deployment":
        draft = await reserved_draft(db, record)
        if draft.status == "active" and (draft.tx_hash != record.tx_hash or draft.vault != intent["predicted_vault"]):
            raise HTTPException(409, "Vault already confirmed with a different transaction")
        if draft.status not in ("draft", "active"):
            raise HTTPException(409, "Vault draft state changed")
    require_chain_confirmations_available()
    await require_creator_action_ready(db, user.id, record.wallet_address)
    try:
        if asset is not None:
            await verify_mint_reservation_nonce(record)
            try:
                token_id = await routes_nfts.verify_mint_transaction(asset, routes_nfts.MintedAssetIn(tx_hash=record.tx_hash, status="minted"))
                proof = "confirmed"
            except HTTPException as exc:
                if exc.status_code != 400 or not isinstance(exc.detail, dict) or exc.detail.get("code") != "transaction_reverted":
                    raise
                proof = "reverted"
        else:
            proof = await verify_reservation_transaction(record)
    except ChainPending:
        if asset is not None and asset.status != "minted":
            asset.status = "mint_submitted"
            asset.mint_tx_hash = record.tx_hash
        if draft is not None and draft.status == "draft":
            draft.tx_hash = record.tx_hash
        await db.commit()
        return JSONResponse({"status": "pending"}, status_code=202, headers={"Retry-After": "15", "Cache-Control": "no-store"})
    if record.phase == "approval" and proof == "confirmed":
        return {"status": "approval_confirmed"}
    if asset is not None:
        asset.status = "minted" if proof == "confirmed" else "mint_failed"
        asset.mint_tx_hash = record.tx_hash
        if token_id is not None:
            asset.token_id = token_id
    if draft is not None:
        draft.tx_hash = record.tx_hash
        if proof == "confirmed":
            draft.status = "active"
            draft.vault = intent["predicted_vault"]
    record.state = "resolved"
    record.resolution = proof
    await db.commit()
    return {"status": proof}
