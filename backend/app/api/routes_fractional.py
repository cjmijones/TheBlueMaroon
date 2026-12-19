import logging
import httpx
import asyncio
from decimal import Decimal
from eth_abi import decode, encode
from eth_abi.exceptions import DecodingError, EncodingError

from fastapi import APIRouter, Body, Depends, HTTPException, Path
from fastapi.responses import JSONResponse
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.creator_actions import require_creator_action_ready, require_creator_kyc_ready
from app.auth.deps import get_current_user, get_db
from app.core.addresses import CHAINS
from app.core.chain_controls import reject_legacy_confirmation, require_chain_confirmations_available, require_chain_submissions_available, server_recovery_enabled
from app.models import ChainReservation, User, Wallet
from app.schemas.fractional import FractionalCreate, FractionalFinalize
from app.services.vault_receipt import PREDICT_VAULT_SELECTOR, match_vault_created, vault_call_creator
from app.services.chain_finality import ChainPending, require_finalized_receipt

log = logging.getLogger("api.fractional")
router = APIRouter(prefix="/fractional", tags=["fractional"])


async def verify_vault_transaction(db, user_id, draft, vault, tx_hash):
    cfg = CHAINS().get(draft.chain_id)
    if not cfg or not cfg.get("factory") or not cfg.get("alchemy"):
        raise HTTPException(503, "Chain verification is unavailable")
    try:
        async with asyncio.timeout(8), httpx.AsyncClient(timeout=3) as client:
            async def rpc(method, params):
                response = await client.post(cfg["alchemy"], json={
                    "jsonrpc": "2.0", "id": 1, "method": method, "params": params,
                })
                response.raise_for_status()
                body = response.json()
                if not isinstance(body, dict) or "error" in body or "result" not in body:
                    raise ValueError("Invalid RPC response")
                return body["result"]

            chain_id = await rpc("eth_chainId", [])
            if int(chain_id, 16) != draft.chain_id:
                raise ValueError("RPC chain mismatch")
            receipt = await rpc("eth_getTransactionReceipt", [tx_hash])
            await require_finalized_receipt(rpc, receipt, tx_hash)
            transaction = await rpc("eth_getTransactionByHash", [tx_hash]) if receipt["status"] == "0x0" else None
            failed_creator = vault_call_creator(transaction, tx_hash=tx_hash, factory=cfg["factory"], nft=draft.nft_contract, token_id=draft.token_id, shares=draft.shares) if transaction is not None else None
            predicted = None
            if failed_creator is not None:
                calldata = "0x" + (PREDICT_VAULT_SELECTOR + encode(["address", "uint256", "address"], [draft.nft_contract, draft.token_id, failed_creator])).hex()
                result = await rpc("eth_call", [{"to": cfg["factory"], "data": calldata}, receipt["blockNumber"]])
                predicted = decode(["address"], bytes.fromhex(result[2:]))[0]
    except (httpx.HTTPError, ValueError, TypeError, KeyError, TimeoutError, DecodingError, EncodingError):
        raise HTTPException(503, "Chain verification is unavailable") from None

    if receipt["status"] == "0x0":
        if failed_creator is None or predicted is None or predicted.lower() != vault.lower():
            raise HTTPException(400, "Reverted transaction does not match this vault")
        await require_linked_wallet(db, user_id, failed_creator)
        raise HTTPException(400, {"code": "transaction_reverted", "message": "Vault transaction reverted"})
    creator = match_vault_created(
        receipt, factory=cfg["factory"], vault=vault, nft=draft.nft_contract,
        token_id=draft.token_id, shares=draft.shares,
    )
    if creator is None:
        raise HTTPException(400, "Transaction does not contain the expected successful vault creation")
    await require_linked_wallet(db, user_id, creator)


async def require_linked_wallet(
    db: AsyncSession,
    user_id: str,
    address: str,
) -> Wallet:
    result = await db.execute(
        select(Wallet).where(
            Wallet.user_id == user_id,
            Wallet.address == address.lower(),
        )
    )
    wallet = result.scalar_one_or_none()
    if not wallet:
        raise HTTPException(status_code=403, detail="Wallet is not linked to this account")
    return wallet


@router.post("/", status_code=201)
async def create_fractional_listing(
    payload: FractionalCreate,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    require_chain_submissions_available()
    log.info("stage-1 payload received %s", payload.model_dump())

    cfg = CHAINS().get(payload.chain_id)
    if not cfg or not cfg["factory"]:
        raise HTTPException(400, "Unsupported chain or missing factory address")
    await require_creator_action_ready(db, user.id, payload.creator_wallet_address)
    if server_recovery_enabled():
        reservation = await db.get(ChainReservation, str(payload.reservation_id)) if payload.reservation_id else None
        if reservation is None or reservation.user_id != user.id:
            raise HTTPException(409, "Resume the server reservation before creating a vault draft")
        intent = reservation.intent
        expected_price = Decimal(str(intent["round_price"])) if intent.get("round_price") is not None else None
        price = Decimal(str(payload.round_price)) if payload.round_price is not None else None
        if (reservation.kind != "vault" or reservation.phase != "approval" or reservation.state != "unresolved"
                or reservation.chain_id != payload.chain_id or reservation.wallet_address != payload.creator_wallet_address.lower()
                or intent.get("nft") != payload.nft_contract.lower() or intent.get("token_id") != payload.token_id
                or intent.get("shares") != payload.shares or intent.get("predicted_vault") != payload.predicted_vault.lower()
                or expected_price != price):
            raise HTTPException(409, "Vault draft differs from its server reservation")
    if await db.get(User, user.id, with_for_update=True, populate_existing=True) is None:
        raise HTTPException(404, "User not found")

    predicted_vault = payload.predicted_vault.lower()

    duplicate_row = await db.execute(
        text(
            """
            SELECT id, status, shares, round_price
            FROM fractional_listings
            WHERE creator_id = :creator_id
              AND chain_id = :chain
              AND lower(nft_contract) = :nft
              AND token_id = :token
              AND (
                    lower(COALESCE(vault, '')) = :predicted_vault
                 OR lower(COALESCE(vault_salt, '')) = :predicted_vault
              )
            LIMIT 1
            """
        ),
        {
            "creator_id": user.id,
            "chain": payload.chain_id,
            "nft": payload.nft_contract.lower(),
            "token": payload.token_id,
            "predicted_vault": predicted_vault,
        },
    )
    existing = duplicate_row.first()
    if existing:
        price = Decimal(str(payload.round_price)) if payload.round_price is not None else None
        if existing.status == "draft" and getattr(existing, "shares", None) == payload.shares and getattr(existing, "round_price", None) == price:
            return {"status": "draft_created", "predicted_vault": predicted_vault}
        raise HTTPException(
            status_code=409,
            detail="Fractional listing already exists for this predicted vault",
        )

    await db.execute(
        text(
            """
            INSERT INTO fractional_listings
              (creator_id, vault, vault_salt, nft_contract, token_id, shares,
               chain_id, round_price, status, created_at, expires_at, updated_at)
            VALUES
              (:creator_id, NULL, :predicted_vault, :nft, :token, :shares,
               :chain, :price, 'draft', NOW(), NOW() + INTERVAL '7 days', NOW())
            """
        ),
        {
            "creator_id": user.id,
            "predicted_vault": predicted_vault,
            "nft": payload.nft_contract.lower(),
            "token": payload.token_id,
            "shares": payload.shares,
            "chain": payload.chain_id,
            "price": payload.round_price,
        },
    )
    await db.commit()
    log.info("draft created for %s #%s by %s", payload.nft_contract, payload.token_id, user.id)
    return {"status": "draft_created", "predicted_vault": predicted_vault}


@router.patch(
    "/{vault}",
    status_code=200,
    summary="Finalize a draft once the on-chain vault is deployed",
)
async def finalize_fractional_listing(
    vault: str = Path(
        ...,
        pattern=r"^0x[a-fA-F0-9]{40}$",
        description="Deterministic address of the newly deployed vault",
    ),
    body: FractionalFinalize = Body(...),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    await require_creator_kyc_ready(db, user.id)
    vault_address = vault.lower()

    active_row = await db.execute(
        text(
            """
            SELECT id, status, tx_hash
            FROM fractional_listings
            WHERE creator_id = :creator
              AND lower(COALESCE(vault, '')) = :vault
              AND COALESCE(status, 'draft') <> 'draft'
            LIMIT 1
            """
        ),
        {"creator": user.id, "vault": vault_address},
    )
    active = active_row.first()
    if active:
        if getattr(active, "tx_hash", None) == body.tx_hash.lower() and active.status == "active":
            return {"status": "active", "vault": vault_address}
        raise HTTPException(409, "Listing already finalised")

    reject_legacy_confirmation()
    require_chain_confirmations_available()

    draft_row = await db.execute(
        text(
            """
            SELECT id, vault, chain_id, nft_contract, token_id, shares
            FROM fractional_listings
            WHERE creator_id = :creator
              AND vault IS NULL
              AND lower(COALESCE(vault_salt, '')) = :vault
              AND COALESCE(status, 'draft') = 'draft'
            LIMIT 1
            FOR UPDATE
            """
        ),
        {"creator": user.id, "vault": vault_address},
    )
    draft = draft_row.first()

    if not draft:
        raise HTTPException(404, "Draft listing not found")

    try:
        await verify_vault_transaction(db, user.id, draft, vault_address, body.tx_hash.lower())
    except ChainPending:
        await db.execute(text("UPDATE fractional_listings SET tx_hash = :tx, updated_at = NOW() WHERE id = :id AND status = 'draft'"), {"tx": body.tx_hash.lower(), "id": draft.id})
        await db.commit()
        return JSONResponse({"status": "pending", "vault": vault_address, "tx_hash": body.tx_hash.lower(), "retry_after": 15}, status_code=202, headers={"Retry-After": "15"})

    updated = await db.execute(
        text(
            """
            UPDATE fractional_listings
            SET vault      = :vault,
                tx_hash    = :tx,
                status     = 'active',
                updated_at = NOW()
            WHERE id       = :id AND vault IS NULL AND COALESCE(status, 'draft') = 'draft'
            RETURNING id
            """
        ),
        {
            "vault": vault_address,
            "tx": body.tx_hash.lower(),
            "id": draft.id,
        },
    )
    if not updated.first():
        raise HTTPException(409, "Listing already finalised")
    await db.commit()

    log.info("listing %s finalised by %s (vault %s)", draft.id, user.id, vault_address)
    return {"status": "active", "vault": vault_address}
