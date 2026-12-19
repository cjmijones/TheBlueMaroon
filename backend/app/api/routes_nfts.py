import json
import shutil
import uuid
import asyncio
import httpx
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.creator_actions import require_creator_action_ready, require_creator_kyc_ready
from app.auth.deps import get_current_user, get_db
from app.core.config import get_settings
from app.core.chain_controls import reject_legacy_confirmation, require_chain_confirmations_available, require_chain_submissions_available, server_recovery_enabled
from app.core.addresses import CHAINS
from app.models import AppAsset, Wallet
from app.services.mint_receipt import matches_mint, matches_mint_call, minted_token_id
from app.services.chain_finality import ChainPending, require_finalized_receipt

settings = get_settings()
router = APIRouter(prefix="/nfts", tags=["nfts"])

IMAGE_SUFFIX_BY_TYPE = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}


class MetadataIn(BaseModel):
    name: str = Field(..., max_length=80, strip_whitespace=True)
    description: str = Field(..., max_length=5_000, strip_whitespace=True)
    chain_id: int | None = None
    nft_contract: str | None = Field(None, pattern=r"^0x[a-fA-F0-9]{40}$")
    owner_wallet_address: str | None = Field(None, pattern=r"^0x[a-fA-F0-9]{40}$")

    @classmethod
    def as_form(
        cls,
        name: str = Form(...),
        description: str = Form(...),
        chain_id: int | None = Form(None),
        nft_contract: str | None = Form(None),
        owner_wallet_address: str | None = Form(None),
    ):
        return cls(
            name=name,
            description=description,
            chain_id=chain_id,
            nft_contract=nft_contract,
            owner_wallet_address=owner_wallet_address,
        )


class MintedAssetIn(BaseModel):
    tx_hash: str = Field(..., pattern=r"^0x[a-fA-F0-9]{64}$")
    token_id: str | None = Field(None, pattern=r"^(0|[1-9][0-9]{0,77})$")
    nft_contract: str | None = Field(None, pattern=r"^0x[a-fA-F0-9]{40}$")
    owner_wallet_address: str | None = Field(None, pattern=r"^0x[a-fA-F0-9]{40}$")
    chain_id: int | None = None
    status: Literal["mint_submitted", "minted", "mint_failed"] = "mint_submitted"


async def require_linked_wallet(db: AsyncSession, user_id: str, address: str | None) -> Wallet:
    if not address:
        raise HTTPException(status_code=403, detail="Linked wallet is required")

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


def nft_media_folder() -> Path:
    return Path(settings.media_root) / "nfts"


def safe_nft_image_suffix(image: UploadFile) -> str:
    image_type = image.content_type or ""
    suffix = IMAGE_SUFFIX_BY_TYPE.get(image_type)
    if not suffix:
        raise HTTPException(status_code=415, detail="Unsupported NFT image type")
    return suffix


async def validate_nft_image_upload(image: UploadFile) -> None:
    if image.content_type not in settings.nft_allowed_image_types:
        raise HTTPException(status_code=415, detail="Unsupported NFT image type")
    contents = await image.read(settings.nft_max_image_bytes + 1)
    if len(contents) == 0:
        raise HTTPException(status_code=400, detail="NFT image upload is empty")
    if len(contents) > settings.nft_max_image_bytes:
        raise HTTPException(status_code=413, detail="NFT image exceeds maximum size")
    await image.seek(0)


async def verify_mint_transaction(asset, payload):
    if not asset.chain_id or not asset.nft_contract or not asset.owner_wallet_address or not asset.metadata_uri:
        raise HTTPException(409, "Asset is missing mint verification details")
    config = CHAINS().get(asset.chain_id)
    if not config or not config.get("nft") or not config.get("alchemy"):
        raise HTTPException(503, "Chain verification is unavailable")
    if config["nft"].lower() != asset.nft_contract.lower():
        raise HTTPException(400, "Asset contract does not match the configured NFT contract")
    try:
        async with asyncio.timeout(8), httpx.AsyncClient(timeout=3) as client:
            async def rpc(method, params):
                response = await client.post(config["alchemy"], json={
                    "jsonrpc": "2.0", "id": 1, "method": method, "params": params,
                })
                response.raise_for_status()
                body = response.json()
                if not isinstance(body, dict) or "error" in body or "result" not in body:
                    raise ValueError("Invalid RPC response")
                return body["result"]

            if int(await rpc("eth_chainId", []), 16) != asset.chain_id:
                raise ValueError("RPC chain mismatch")
            transaction = await rpc("eth_getTransactionByHash", [payload.tx_hash])
            receipt = await rpc("eth_getTransactionReceipt", [payload.tx_hash])
            await require_finalized_receipt(rpc, receipt, payload.tx_hash)
    except (httpx.HTTPError, ValueError, TypeError, KeyError, TimeoutError):
        raise HTTPException(503, "Chain verification is unavailable") from None

    if receipt["status"] == "0x0":
        if not matches_mint_call(transaction, tx_hash=payload.tx_hash, contract=asset.nft_contract, wallet=asset.owner_wallet_address, metadata_uri=asset.metadata_uri):
            raise HTTPException(400, "Reverted transaction does not match this mint")
        raise HTTPException(400, {"code": "transaction_reverted", "message": "Mint transaction reverted"})
    token_id = minted_token_id(receipt, asset.nft_contract, asset.owner_wallet_address)
    if payload.token_id is not None and token_id != payload.token_id:
        raise HTTPException(400, "Minted token does not match the submitted token")
    if not matches_mint(
        transaction, receipt, tx_hash=payload.tx_hash, contract=asset.nft_contract,
        wallet=asset.owner_wallet_address, token_id=token_id, metadata_uri=asset.metadata_uri,
    ):
        raise HTTPException(400, "Transaction does not match the expected mint")
    return token_id


@router.post("/metadata")
async def upload_metadata(
    request: Request,
    image: UploadFile = File(...),
    payload: MetadataIn = Depends(MetadataIn.as_form),
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    require_chain_submissions_available()
    if server_recovery_enabled() and request.headers.get("X-Chain-Recovery") != "1":
        raise HTTPException(409, "Reload the application before starting a mint")
    await require_creator_action_ready(db, user.id, payload.owner_wallet_address)
    await validate_nft_image_upload(image)

    folder = nft_media_folder()
    folder.mkdir(parents=True, exist_ok=True)

    img_name = f"{uuid.uuid4()}{safe_nft_image_suffix(image)}"
    img_path = folder / img_name
    with img_path.open("wb") as f:
        shutil.copyfileobj(image.file, f)

    host = settings.public_base_url or str(request.base_url).rstrip("/")
    image_url = f"{host}/media/nfts/{img_name}"
    meta_name = f"{Path(img_name).stem}.json"
    token_uri = f"{host}/media/nfts/{meta_name}"

    (folder / meta_name).write_text(
        json.dumps(
            {
                "name": payload.name,
                "description": payload.description,
                "image": image_url,
            }
        )
    )

    app_asset = AppAsset(
        creator_id=user.id,
        owner_wallet_address=payload.owner_wallet_address.lower() if payload.owner_wallet_address else None,
        chain_id=payload.chain_id,
        nft_contract=payload.nft_contract.lower() if payload.nft_contract else None,
        title=payload.name,
        description=payload.description,
        metadata_uri=token_uri,
        image_url=image_url,
        status="metadata_ready",
    )
    db.add(app_asset)
    await db.commit()
    await db.refresh(app_asset)

    return {
        "asset_id": app_asset.id,
        "token_uri": token_uri,
        "image_url": image_url,
    }


@router.patch("/assets/{asset_id}/minted")
async def mark_asset_minted(
    asset_id: int,
    payload: MintedAssetIn,
    db: AsyncSession = Depends(get_db),
    user=Depends(get_current_user),
):
    app_asset = await db.get(AppAsset, asset_id, with_for_update=True, populate_existing=True)
    if not app_asset or app_asset.creator_id != user.id:
        raise HTTPException(status_code=404, detail="Asset not found")
    if app_asset.status == "minted":
        if app_asset.mint_tx_hash and app_asset.mint_tx_hash.lower() == payload.tx_hash.lower() and payload.status == "minted":
            return {"id": app_asset.id, "status": "minted", "mint_tx_hash": app_asset.mint_tx_hash, "token_id": app_asset.token_id}
        raise HTTPException(status_code=409, detail="Asset is already minted")
    reject_legacy_confirmation()
    if payload.status in ("minted", "mint_failed"):
        require_chain_confirmations_available()
    for existing, supplied in (
        (app_asset.chain_id, payload.chain_id),
        (app_asset.nft_contract, payload.nft_contract),
        (app_asset.owner_wallet_address, payload.owner_wallet_address),
    ):
        if existing is not None and supplied is not None and str(existing).lower() != str(supplied).lower():
            raise HTTPException(400, "Mint details do not match the asset")
    if payload.owner_wallet_address:
        await require_creator_action_ready(db, user.id, payload.owner_wallet_address)
    else:
        await require_creator_kyc_ready(db, user.id)
    next_status = payload.status
    token_id = None
    pending = False
    if payload.status == "minted":
        await require_creator_action_ready(db, user.id, app_asset.owner_wallet_address)
        try:
            token_id = await verify_mint_transaction(app_asset, payload)
        except ChainPending:
            pending = True
            next_status = "mint_submitted"
            token_id = None
    elif payload.status == "mint_failed":
        await require_creator_action_ready(db, user.id, app_asset.owner_wallet_address)
        try:
            await verify_mint_transaction(app_asset, payload)
        except ChainPending:
            pending = True
            next_status = "mint_submitted"
        except HTTPException as exc:
            if not (exc.status_code == 400 and isinstance(exc.detail, dict) and exc.detail.get("code") == "transaction_reverted"):
                raise
        else:
            raise HTTPException(409, "Mint transaction succeeded on-chain")

    app_asset.status = next_status
    app_asset.mint_tx_hash = payload.tx_hash.lower()
    if token_id is not None:
        app_asset.token_id = token_id
    if payload.nft_contract:
        app_asset.nft_contract = payload.nft_contract.lower()
    if payload.owner_wallet_address:
        app_asset.owner_wallet_address = payload.owner_wallet_address.lower()
    if payload.chain_id:
        app_asset.chain_id = payload.chain_id

    await db.commit()
    await db.refresh(app_asset)

    result = {
        "id": app_asset.id,
        "status": app_asset.status,
        "mint_tx_hash": app_asset.mint_tx_hash,
        "token_id": app_asset.token_id,
    }
    if pending:
        return JSONResponse({**result, "retry_after": 15}, status_code=202, headers={"Retry-After": "15"})
    return result
