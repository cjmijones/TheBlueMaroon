import asyncio
import os
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import routes_fractional, routes_nfts
from app.models import AppAsset, Base, FractionalListing, User
from app.schemas.fractional import FractionalCreate, FractionalFinalize
from app.services.chain_finality import ChainPending
from test_kyc_concurrency import postgres_url


pytestmark = pytest.mark.skipif(os.environ.get("BLUEMAROON_CHAIN_POSTGRES_TEST") != "1", reason="Opt-in disposable chain confirmation database checks")
TX = "0x" + "a" * 64
WALLET = "0x" + "2" * 40
NFT = "0x" + "1" * 40
VAULT = "0x" + "3" * 40
USER = SimpleNamespace(id="creator")


@asynccontextmanager
async def database(url):
    engine = create_async_engine(url)
    tables = [User.__table__, AppAsset.__table__, FractionalListing.__table__]
    try:
        async with engine.begin() as connection:
            await connection.run_sync(lambda conn: Base.metadata.drop_all(conn, tables=tables))
            await connection.run_sync(lambda conn: Base.metadata.create_all(conn, tables=tables))
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with sessions() as db:
            db.add(User(id=USER.id))
            await db.commit()
        yield sessions
    finally:
        await engine.dispose()


@pytest.fixture(autouse=True)
def creator_policy(monkeypatch):
    async def allow(*args): return object()
    monkeypatch.setattr(routes_nfts, "require_creator_action_ready", allow)
    monkeypatch.setattr(routes_nfts, "require_creator_kyc_ready", allow)
    monkeypatch.setattr(routes_fractional, "require_creator_action_ready", allow)
    monkeypatch.setattr(routes_fractional, "require_creator_kyc_ready", allow)


def test_pending_mint_persists_and_same_hash_confirmation_is_idempotent(postgres_url, monkeypatch):
    finalized = False

    async def verify(*args):
        if not finalized: raise ChainPending("awaiting_finality")
        return "42"

    monkeypatch.setattr(routes_nfts, "verify_mint_transaction", verify)

    async def run():
        nonlocal finalized
        async with database(postgres_url) as sessions:
            async with sessions() as db:
                asset = AppAsset(creator_id=USER.id, title="test", metadata_uri="https://example.test/metadata", chain_id=11155111, nft_contract=NFT, owner_wallet_address=WALLET, status="metadata_ready")
                db.add(asset)
                await db.commit()
                asset_id = asset.id
            payload = routes_nfts.MintedAssetIn(tx_hash=TX, status="minted")
            async with sessions() as db:
                response = await routes_nfts.mark_asset_minted(asset_id, payload, db, USER)
                assert response.status_code == 202
            async with sessions() as db:
                asset = await db.get(AppAsset, asset_id)
                assert asset.status == "mint_submitted" and asset.mint_tx_hash == TX
                assert asset.token_id is None
            finalized = True
            for _ in range(2):
                async with sessions() as db:
                    result = await routes_nfts.mark_asset_minted(asset_id, payload, db, USER)
                    assert result["status"] == "minted" and result["token_id"] == "42"

    asyncio.run(run())


def test_vault_draft_retry_and_pending_finalization_are_durable(postgres_url, monkeypatch):
    finalized = False

    async def verify(*args):
        if not finalized: raise ChainPending("awaiting_finality")

    monkeypatch.setattr(routes_fractional, "verify_vault_transaction", verify)
    monkeypatch.setattr(routes_fractional, "CHAINS", lambda: {11155111: {"factory": VAULT}})

    async def run():
        nonlocal finalized
        async with database(postgres_url) as sessions:
            payload = FractionalCreate(nft_contract=NFT, token_id=7, shares=100, chain_id=11155111, predicted_vault=VAULT, creator_wallet_address=WALLET, round_price=0.1)
            for _ in range(2):
                async with sessions() as db:
                    assert (await routes_fractional.create_fractional_listing(payload, db, USER))["status"] == "draft_created"
            async with sessions() as db:
                assert len((await db.execute(select(FractionalListing))).scalars().all()) == 1
                response = await routes_fractional.finalize_fractional_listing(VAULT, FractionalFinalize(tx_hash=TX), db, USER)
                assert response.status_code == 202
            async with sessions() as db:
                row = (await db.execute(select(FractionalListing))).scalar_one()
                assert row.status == "draft" and row.tx_hash == TX and row.vault is None
            finalized = True
            for _ in range(2):
                async with sessions() as db:
                    assert (await routes_fractional.finalize_fractional_listing(VAULT, FractionalFinalize(tx_hash=TX), db, USER))["status"] == "active"

    asyncio.run(run())
