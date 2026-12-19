import asyncio
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api import routes_fractional, routes_health, routes_nfts
from app.core import chain_controls


def settings(monkeypatch, *, submissions=False, confirmations=False):
    monkeypatch.setattr(chain_controls, "get_settings", lambda: SimpleNamespace(
        chain_submissions_paused=submissions, chain_confirmations_paused=confirmations, chain_recovery_enabled=False,
    ))


def test_status_is_uncached_and_exposes_independent_controls(monkeypatch):
    app = FastAPI()
    app.include_router(routes_health.router)
    settings(monkeypatch, submissions=True, confirmations=False)
    with TestClient(app) as client:
        response = client.get("/chain-actions/status")
    assert response.json() == {"submissions_available": False, "confirmations_available": True, "recovery_available": False}
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("submissions,confirmations", [(False, False), (True, False), (False, True), (True, True)])
def test_submission_and_confirmation_controls_are_independent(monkeypatch, submissions, confirmations):
    settings(monkeypatch, submissions=submissions, confirmations=confirmations)
    for paused, guard in (
        (submissions, chain_controls.require_chain_submissions_available),
        (confirmations, chain_controls.require_chain_confirmations_available),
    ):
        if paused:
            with pytest.raises(HTTPException) as error:
                guard()
            assert error.value.status_code == 503
        else:
            guard()


def test_paused_submissions_reject_before_asset_or_draft_writes(monkeypatch):
    settings(monkeypatch, submissions=True)

    async def run():
        with pytest.raises(HTTPException) as mint:
            await routes_nfts.upload_metadata(request=None, image=None, payload=None, db=None, user=None)
        with pytest.raises(HTTPException) as vault:
            await routes_fractional.create_fractional_listing(payload=None, db=None, user=None)
        assert mint.value.status_code == vault.value.status_code == 503
        assert mint.value.headers["Cache-Control"] == "no-store"

    asyncio.run(run())


def test_confirmation_pause_preserves_pending_and_allows_idempotent_mint(monkeypatch):
    settings(monkeypatch, confirmations=True)
    tx = "0x" + "a" * 64
    asset = SimpleNamespace(id=1, creator_id="user", status="mint_submitted", mint_tx_hash=tx, token_id=None)

    class DB:
        async def get(self, *args, **kwargs):
            return asset

    async def run():
        payload = routes_nfts.MintedAssetIn(tx_hash=tx, status="minted")
        with pytest.raises(HTTPException) as error:
            await routes_nfts.mark_asset_minted(1, payload, DB(), SimpleNamespace(id="user"))
        assert error.value.status_code == 503
        assert asset.status == "mint_submitted" and asset.mint_tx_hash == tx
        asset.status = "minted"
        asset.token_id = "42"
        assert (await routes_nfts.mark_asset_minted(1, payload, DB(), SimpleNamespace(id="user")))["token_id"] == "42"

    asyncio.run(run())


def test_confirmation_pause_preserves_vault_draft_and_idempotent_active(monkeypatch):
    settings(monkeypatch, confirmations=True)
    tx = "0x" + "a" * 64
    vault = "0x" + "3" * 40

    async def allowed(*args):
        return None

    monkeypatch.setattr(routes_fractional, "require_creator_kyc_ready", allowed)

    class Result:
        def __init__(self, row):
            self.row = row

        def first(self):
            return self.row

    class DB:
        def __init__(self, row):
            self.row = row
            self.calls = 0

        async def execute(self, *args, **kwargs):
            self.calls += 1
            return Result(self.row)

    async def run():
        payload = routes_fractional.FractionalFinalize(tx_hash=tx)
        db = DB(None)
        with pytest.raises(HTTPException) as error:
            await routes_fractional.finalize_fractional_listing(vault, payload, db, SimpleNamespace(id="user"))
        assert error.value.status_code == 503 and db.calls == 1
        active = DB(SimpleNamespace(status="active", tx_hash=tx, id=1))
        assert (await routes_fractional.finalize_fractional_listing(vault, payload, active, SimpleNamespace(id="user")))["status"] == "active"

    asyncio.run(run())


def test_enabled_recovery_rejects_legacy_mint_upload_and_confirmation(monkeypatch):
    monkeypatch.setattr(chain_controls, "get_settings", lambda: SimpleNamespace(chain_submissions_paused=False, chain_confirmations_paused=False, chain_recovery_enabled=True))

    class DB:
        async def get(self, *args, **kwargs):
            return SimpleNamespace(id=1, creator_id="user", status="metadata_ready")

    async def run():
        with pytest.raises(HTTPException) as upload:
            await routes_nfts.upload_metadata(request=SimpleNamespace(headers={}), image=None, payload=None, db=None, user=None)
        with pytest.raises(HTTPException) as confirm:
            await routes_nfts.mark_asset_minted(1, routes_nfts.MintedAssetIn(tx_hash="0x" + "a" * 64, status="minted"), DB(), SimpleNamespace(id="user"))
        assert upload.value.status_code == confirm.value.status_code == 409

    asyncio.run(run())
