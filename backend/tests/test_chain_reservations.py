import asyncio
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException, Response
from pydantic import ValidationError

from app.api import routes_chain_reservations as routes
from app.services.chain_finality import ChainPending


WALLET = "0x" + "2" * 40
NFT = "0x" + "1" * 40
VAULT = "0x" + "3" * 40
FACTORY = "0x" + "4" * 40
TX = "0x" + "a" * 64
OTHER_TX = "0x" + "b" * 64
USER = SimpleNamespace(id="user")


def record(kind="vault", phase="approval", tx_hash=TX):
    intent = {"nft": NFT, "token_id": 7, "shares": 100, "predicted_vault": VAULT, "factory": FACTORY, "name": "BMN", "symbol": "BMNS", "round_price": None}
    if kind == "mint": intent = {"asset_id": 7, "nft": NFT, "metadata_uri": "https://example.test/meta"}
    return SimpleNamespace(id=str(uuid4()), user_id=USER.id, wallet_address=WALLET, chain_id=11155111, kind=kind, phase=phase,
                           state="unresolved", intent=intent, tx_hash=tx_hash, approval_tx_hash=None, hash_history=[], resolution=None, nonce=9, approval_nonce=None)


class Result:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value

    def scalars(self):
        return self

    def all(self):
        return self.value


class DB:
    def __init__(self, *values, asset=None):
        self.values = list(values)
        self.asset = asset
        self.commits = 0
        self.rollbacks = 0

    async def execute(self, *args, **kwargs):
        return Result(self.values.pop(0))

    async def get(self, *args, **kwargs):
        return self.asset

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


@pytest.fixture(autouse=True)
def enabled(monkeypatch):
    for name in ("require_chain_recovery_enabled", "require_chain_submissions_available", "require_chain_confirmations_available"):
        monkeypatch.setattr(routes, name, lambda: None)

    async def allowed(*args):
        return None

    monkeypatch.setattr(routes, "require_creator_action_ready", allowed)
    monkeypatch.setattr(routes, "verify_mint_reservation_nonce", allowed)

    async def nonce(*args):
        return 10

    monkeypatch.setattr(routes, "read_pending_nonce", nonce)
    monkeypatch.setattr(routes, "CHAINS", lambda: {11155111: {"nft": NFT, "factory": FACTORY}})


def test_reservation_replay_cannot_grant_new_signing(monkeypatch):
    async def predicted(*args):
        return None

    monkeypatch.setattr(routes, "verify_reservation_prediction", predicted)
    current = record(tx_hash=None)
    payload = routes.ReservationIn(id=current.id, wallet_address=WALLET.upper().replace("0X", "0x"), chain_id=11155111, kind="vault", intent={key: value for key, value in current.intent.items() if key != "factory"})

    async def run():
        fresh = DB(current)
        assert (await routes.create_reservation(payload, Response(), fresh, USER))["id"] == current.id
        assert fresh.commits == 1
        replay = DB(None)
        with pytest.raises(HTTPException) as error:
            await routes.create_reservation(payload, Response(), replay, USER)
        assert error.value.status_code == 409 and replay.rollbacks == 1 and replay.commits == 0

    asyncio.run(run())


def test_hash_replacement_is_blocked_and_initial_phase_hash_is_retained():
    current = record()
    current.hash_history = [{"phase": "approval", "tx_hash": TX}]

    async def run():
        db = DB(current)
        with pytest.raises(HTTPException) as error:
            await routes.save_reservation_hash(UUID(current.id), routes.HashIn(phase="approval", tx_hash=OTHER_TX), Response(), db, USER)
        assert error.value.status_code == 409 and current.tx_hash == TX and db.commits == 0
        db = DB(current)
        with pytest.raises(HTTPException) as error:
            await routes.save_reservation_hash(UUID(current.id), routes.HashIn(phase="approval", tx_hash=OTHER_TX, previous_hash=TX), Response(), db, USER)
        assert error.value.status_code == 409 and current.tx_hash == TX and db.commits == 0
        current.phase = "deployment"
        current.tx_hash = None
        db = DB(current)
        await routes.save_reservation_hash(UUID(current.id), routes.HashIn(phase="deployment", tx_hash=OTHER_TX), Response(), db, USER)
        assert current.tx_hash == OTHER_TX
        assert current.hash_history == [{"phase": "approval", "tx_hash": TX}, {"phase": "deployment", "tx_hash": OTHER_TX}]
        assert db.commits == 1

    asyncio.run(run())


def test_deployment_grant_is_one_time_and_keeps_approval_evidence(monkeypatch):
    current = record()
    draft = SimpleNamespace(status="draft", vault=None, round_price=None)

    async def proved(*args):
        return "confirmed"

    monkeypatch.setattr(routes, "verify_reservation_transaction", proved)

    async def run():
        db = DB(current, [draft])
        grant = await routes.arm_deployment(UUID(current.id), routes.DeploymentIn(approval_hash=TX), Response(), db, USER)
        assert grant["phase"] == "deployment" and grant["tx_hash"] is None and grant["approval_tx_hash"] == TX
        assert grant["approval_nonce"] == 9 and grant["nonce"] == 10
        assert current.state == "unresolved" and db.commits == 1
        replay = DB(current)
        with pytest.raises(HTTPException) as error:
            await routes.arm_deployment(UUID(current.id), routes.DeploymentIn(approval_hash=TX), Response(), replay, USER)
        assert error.value.status_code == 409 and replay.commits == 0

    asyncio.run(run())


@pytest.mark.parametrize("proof", ["confirmed", "reverted", "pending", "unavailable"])
def test_mint_resolution_requires_finalized_intent_proof(monkeypatch, proof):
    current = record("mint", "mint")
    asset = SimpleNamespace(creator_id=USER.id, chain_id=11155111, owner_wallet_address=WALLET, nft_contract=NFT,
                            metadata_uri=current.intent["metadata_uri"], status="metadata_ready", mint_tx_hash=None, token_id=None)

    async def verify(*args):
        if proof == "pending": raise ChainPending()
        if proof == "unavailable": raise HTTPException(503, "unavailable")
        if proof == "reverted": raise HTTPException(400, {"code": "transaction_reverted"})
        return "42"

    monkeypatch.setattr(routes.routes_nfts, "verify_mint_transaction", verify)

    async def run():
        db = DB(current, asset=asset)
        if proof == "unavailable":
            with pytest.raises(HTTPException):
                await routes.reconcile_reservation(UUID(current.id), Response(), db, USER)
            assert current.state == "unresolved" and db.commits == 0
        else:
            result = await routes.reconcile_reservation(UUID(current.id), Response(), db, USER)
            if proof == "pending":
                assert result.status_code == 202 and current.state == "unresolved" and asset.status == "mint_submitted"
            else:
                assert result == {"status": proof}
                assert current.state == "resolved" and current.resolution == proof
                assert asset.status == ("minted" if proof == "confirmed" else "mint_failed")
            assert db.commits == 1

    asyncio.run(run())


def test_approval_confirmation_never_grants_deployment(monkeypatch):
    current = record()

    async def confirmed(*args):
        return "confirmed"

    monkeypatch.setattr(routes, "verify_reservation_transaction", confirmed)
    result = asyncio.run(routes.reconcile_reservation(UUID(current.id), Response(), DB(current), USER))
    assert result == {"status": "approval_confirmed"}
    assert current.phase == "approval" and current.tx_hash == TX and current.state == "unresolved"


def test_unknown_wallet_result_has_no_automatic_release():
    current = record(tx_hash=None)
    with pytest.raises(HTTPException) as error:
        asyncio.run(routes.reconcile_reservation(UUID(current.id), Response(), DB(current), USER))
    assert error.value.status_code == 409 and current.state == "unresolved"


def test_resolved_response_is_idempotent_and_owner_lookup_is_required():
    current = record()
    current.state = "resolved"
    current.resolution = "reverted"
    assert asyncio.run(routes.reconcile_reservation(UUID(current.id), Response(), DB(current), USER)) == {"status": "reverted"}
    with pytest.raises(HTTPException) as error:
        asyncio.run(routes.get_reservation(UUID(current.id), Response(), DB(None), USER))
    assert error.value.status_code == 404


def test_schema_rejects_kind_mismatch_unknown_fields_and_zero_hash():
    with pytest.raises(ValidationError):
        routes.ReservationIn(id=uuid4(), wallet_address=WALLET, chain_id=11155111, kind="vault", intent={"asset_id": 1, "nft": NFT})
    with pytest.raises(ValidationError):
        routes.HashIn(phase="approval", tx_hash="0x" + "0" * 64)
    with pytest.raises(ValidationError):
        routes.HashIn(phase="approval", tx_hash=TX, user_id="another")
    with pytest.raises(ValidationError):
        routes.VaultIntent(nft=NFT, token_id=7, shares=100, predicted_vault=VAULT, round_price=0.000000001)
