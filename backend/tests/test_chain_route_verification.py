import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from eth_abi import encode
from fastapi import HTTPException

from app.api import routes_fractional, routes_nfts
from app.services.chain_finality import ChainPending
from app.services.vault_receipt import CREATE_VAULT_SELECTOR
from test_mint_receipt import CONTRACT, TX_HASH, URI, WALLET, inputs


BLOCK = "0x" + "b" * 64


def rpc_provider(monkeypatch, transaction, receipt, *, finalized=True, canonical=True, predicted="0x" + "3" * 40):
    client_type = httpx.AsyncClient

    def respond(request):
        body = json.loads(request.content)
        method = body["method"]
        if method == "eth_chainId": result = "0xaa36a7"
        elif method == "eth_getTransactionByHash": result = transaction
        elif method == "eth_getTransactionReceipt": result = receipt
        elif method == "eth_call": result = "0x" + encode(["address"], [predicted]).hex()
        elif body["params"][0] == "finalized": result = {"number": "0x11" if finalized else "0xf", "hash": "0x" + "c" * 64}
        else: result = {"number": "0x10", "hash": BLOCK if canonical else "0x" + "d" * 64, "transactions": [TX_HASH]}
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client_type(transport=httpx.MockTransport(respond), **kwargs))


@pytest.mark.parametrize("scenario", ["confirmed", "unfinalized", "reorg", "missing", "reverted", "unrelated_revert"])
def test_mint_confirmation_uses_real_finality_and_intent_checks(monkeypatch, scenario):
    transaction, receipt = inputs()
    receipt.update(blockNumber="0x10", blockHash=BLOCK)
    if scenario in ("reverted", "unrelated_revert"):
        receipt.update(status="0x0", logs=[])
    if scenario == "unrelated_revert": transaction["to"] = "0x" + "3" * 40
    rpc_provider(monkeypatch, transaction, None if scenario == "missing" else receipt, finalized=scenario != "unfinalized", canonical=scenario != "reorg")
    monkeypatch.setattr(routes_nfts, "CHAINS", lambda: {11155111: {"alchemy": "https://rpc.example.test", "nft": CONTRACT}})
    asset = SimpleNamespace(chain_id=11155111, nft_contract=CONTRACT, owner_wallet_address=WALLET, metadata_uri=URI)
    payload = routes_nfts.MintedAssetIn(tx_hash=TX_HASH, status="minted")
    if scenario == "confirmed":
        assert asyncio.run(routes_nfts.verify_mint_transaction(asset, payload)) == "42"
    elif scenario in ("unfinalized", "reorg", "missing"):
        with pytest.raises(ChainPending): asyncio.run(routes_nfts.verify_mint_transaction(asset, payload))
    else:
        with pytest.raises(HTTPException) as error: asyncio.run(routes_nfts.verify_mint_transaction(asset, payload))
        assert error.value.status_code == 400
        assert isinstance(error.value.detail, dict) == (scenario == "reverted")


@pytest.mark.parametrize("scenario", ["reverted", "wrong_nft", "wrong_shares", "unlinked_caller", "wrong_predicted_vault"])
def test_failed_vault_call_is_bound_before_authoritative_revert(monkeypatch, scenario):
    nft = "0x" + "1" * 40
    factory = "0x" + "3" * 40
    calldata = CREATE_VAULT_SELECTOR + encode(["address", "uint256", "uint256", "string", "string"], ["0x" + "4" * 40 if scenario == "wrong_nft" else nft, 7, 200 if scenario == "wrong_shares" else 100, "name", "symbol"])
    transaction = {"hash": TX_HASH, "to": factory, "from": WALLET, "input": "0x" + calldata.hex()}
    receipt = {"transactionHash": TX_HASH, "blockNumber": "0x10", "blockHash": BLOCK, "status": "0x0", "logs": []}
    rpc_provider(monkeypatch, transaction, receipt, predicted="0x" + "4" * 40 if scenario == "wrong_predicted_vault" else factory)
    monkeypatch.setattr(routes_fractional, "CHAINS", lambda: {11155111: {"alchemy": "https://rpc.example.test", "factory": factory}})

    async def linked(*args):
        if scenario == "unlinked_caller": raise HTTPException(403, "Wallet not linked")

    monkeypatch.setattr(routes_fractional, "require_linked_wallet", linked)
    draft = SimpleNamespace(chain_id=11155111, nft_contract=nft, token_id=7, shares=100)
    with pytest.raises(HTTPException) as error:
        asyncio.run(routes_fractional.verify_vault_transaction(object(), "creator", draft, factory, TX_HASH))
    assert isinstance(error.value.detail, dict) == (scenario == "reverted")
