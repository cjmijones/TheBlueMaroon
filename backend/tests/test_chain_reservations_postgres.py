import asyncio
import os
import subprocess
import sys
import ssl
from urllib.parse import urlparse
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException, Response
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import routes_chain_reservations as routes
from app.models import AppAsset, ChainReservation, FractionalListing, User
from test_kyc_concurrency import postgres_url


pytestmark = pytest.mark.skipif(os.environ.get("BLUEMAROON_RECOVERY_POSTGRES_TEST") != "1", reason="Opt-in disposable recovery database checks")
WALLET = "0x" + "a" * 40
NFT = "0x" + "1" * 40
FACTORY = "0x" + "2" * 40
VAULT = "0x" + "3" * 40
TX = "0x" + "b" * 64


def migrate(url, revision):
    env = dict(os.environ, MIGRATION_DATABASE_URL=url.replace("postgresql+asyncpg://", "postgresql://"))
    result = subprocess.run([sys.executable, "-m", "alembic", "upgrade" if revision == "head" else "downgrade", revision],
                            cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True)
    return result.returncode


@pytest.fixture
def recovery_url(request):
    remote = os.environ.get("BLUEMAROON_RECOVERY_TEST_DATABASE_URL")
    if remote:
        host = urlparse(remote).hostname
        assert host == os.environ.get("BLUEMAROON_RECOVERY_TEST_HOST")
        assert host not in {"ep-dark-snowflake-a4btof3s.us-east-1.aws.neon.tech", "ep-hidden-meadow-a4np6ucp.us-east-1.aws.neon.tech"}
        assert os.environ.get("BLUEMAROON_RECOVERY_TEST_BRANCH_ID") not in {None, "br-purple-art-a4r92egx", "br-damp-tree-a4nuwqu5"}
        return remote
    return request.getfixturevalue("postgres_url")


def test_atomic_reservations_and_migration_guards(recovery_url, monkeypatch):
    postgres_url = recovery_url
    assert migrate(postgres_url, "head") == 0
    monkeypatch.setattr(routes, "require_chain_recovery_enabled", lambda: None)
    monkeypatch.setattr(routes, "CHAINS", lambda: {11155111: {"nft": NFT, "factory": FACTORY}})

    async def allow(*args):
        return None

    async def nonce(*args):
        return 5

    monkeypatch.setattr(routes, "require_creator_action_ready", allow)
    monkeypatch.setattr(routes, "read_pending_nonce", nonce)

    async def run():
        engine = create_async_engine(postgres_url.split("?")[0], connect_args={"ssl": ssl.create_default_context()} if "neon.tech" in postgres_url else {})
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with engine.begin() as conn:
                await conn.execute(text("delete from chain_reservations where user_id in ('creator','other')"))
                await conn.execute(text("delete from fractional_listings where creator_id in ('creator','other')"))
                await conn.execute(text("delete from app_assets where creator_id in ('creator','other')"))
                await conn.execute(text("delete from users where id in ('creator','other')"))
            async with sessions() as db:
                db.add_all([User(id="creator"), User(id="other")])
                await db.commit()
                asset = AppAsset(creator_id="creator", title="test", metadata_uri="https://example.test/metadata", owner_wallet_address=WALLET, chain_id=11155111, nft_contract=NFT, status="metadata_ready")
                db.add(asset)
                await db.commit()
                asset_id = asset.id
            def payload():
                return routes.ReservationIn(id=uuid4(), wallet_address=WALLET.upper().replace("0X", "0x"), chain_id=11155111, kind="mint", intent={"asset_id": asset_id, "nft": NFT})

            async def create(body):
                async with sessions() as db:
                    try:
                        return await routes.create_reservation(body, Response(), db, SimpleNamespace(id="creator"))
                    except HTTPException as error:
                        return error.status_code

            bodies = [payload(), payload()]
            outcomes = await asyncio.gather(*(create(body) for body in bodies))
            assert sum(isinstance(value, dict) for value in outcomes) == 1
            assert outcomes.count(409) == 1
            winner = next(value for value in outcomes if isinstance(value, dict))
            winning_body = next(body for body in bodies if str(body.id) == winner["id"])
            assert await create(winning_body) == 409
            async with sessions() as db:
                db.add(ChainReservation(id=str(uuid4()), user_id="other", wallet_address=WALLET, chain_id=11155111,
                    kind="vault", phase="approval", state="unresolved", nonce=6, intent={}))
                with pytest.raises(IntegrityError):
                    await db.commit()
                await db.rollback()
            async with sessions() as db:
                active = await routes.active_reservation(Response(), WALLET, 11155111, "mint", db, SimpleNamespace(id="creator"))
                assert active["reservation"]["id"] == winner["id"]
                hidden = await routes.active_reservation(Response(), WALLET, 11155111, "mint", db, SimpleNamespace(id="other"))
                assert hidden["reservation"] is None
                with pytest.raises(HTTPException) as denied:
                    await routes.save_reservation_hash(winning_body.id, routes.HashIn(phase="mint", tx_hash=TX), Response(), db, SimpleNamespace(id="other"))
                assert denied.value.status_code == 404
            async with sessions() as db:
                await routes.save_reservation_hash(winning_body.id, routes.HashIn(phase="mint", tx_hash=TX), Response(), db, SimpleNamespace(id="creator"))
            async with sessions() as db:
                with pytest.raises(HTTPException) as stale:
                    await routes.save_reservation_hash(winning_body.id, routes.HashIn(phase="mint", tx_hash="0x" + "d" * 64, previous_hash=TX), Response(), db, SimpleNamespace(id="creator"))
                assert stale.value.status_code == 409
            assert await asyncio.to_thread(migrate, postgres_url, "2f4b7e9c1d2a") != 0
            async with sessions() as db:
                row = (await db.execute(select(ChainReservation))).scalar_one()
                assert row.state == "unresolved" and row.tx_hash == TX and row.nonce == 5
                assert {item["tx_hash"] for item in row.hash_history} == {TX}
                row.state = "resolved"
                row.resolution = "confirmed"
                await db.commit()
            assert await asyncio.to_thread(migrate, postgres_url, "2f4b7e9c1d2a") == 0
            assert await asyncio.to_thread(migrate, postgres_url, "head") == 0
            async with sessions() as db:
                record = ChainReservation(id=str(uuid4()), user_id="creator", wallet_address=WALLET, chain_id=11155111, kind="vault", phase="approval", state="unresolved", tx_hash=TX, nonce=3,
                    intent={"nft": NFT, "token_id": 7, "shares": 10, "name": "BMN", "symbol": "BMNS", "round_price": None, "predicted_vault": VAULT, "factory": FACTORY})
                db.add(record)
                db.add(FractionalListing(creator_id="creator", chain_id=11155111, nft_contract=NFT, token_id=7, shares=10, vault_salt=VAULT, status="draft"))
                await db.commit()
                record_id = record.id
            async def proof(*args):
                await asyncio.sleep(0.05)
                return "confirmed"
            monkeypatch.setattr(routes, "verify_reservation_transaction", proof)
            async def arm():
                async with sessions() as db:
                    try:
                        return await routes.arm_deployment(record_id, routes.DeploymentIn(approval_hash=TX), Response(), db, SimpleNamespace(id="creator"))
                    except HTTPException as error:
                        return error.status_code
            grants = await asyncio.gather(arm(), arm())
            assert sum(isinstance(value, dict) for value in grants) == 1 and grants.count(409) == 1
            async with sessions() as db:
                row = await db.get(ChainReservation, record_id)
                assert row.phase == "deployment" and row.tx_hash is None and row.approval_tx_hash == TX and row.nonce == 5 and row.approval_nonce == 3
        finally:
            await engine.dispose()

    asyncio.run(run())
