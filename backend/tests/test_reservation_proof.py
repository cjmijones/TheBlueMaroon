import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from eth_abi import encode
from fastapi import HTTPException

from app.services import reservation_proof
from app.services.chain_finality import ChainPending
from app.services.vault_receipt import CREATE_VAULT_SELECTOR, VAULT_CREATED


WALLET = "0x" + "2" * 40
NFT = "0x" + "1" * 40
FACTORY = "0x" + "3" * 40
VAULT = "0x" + "4" * 40
TX = "0x" + "a" * 64
BLOCK = "0x" + "b" * 64


def provider(monkeypatch, phase="approval", scenario="confirmed"):
    intent = {"factory": FACTORY, "nft": NFT, "token_id": 7, "shares": 100, "predicted_vault": VAULT, "name": "Test", "symbol": "TST"}
    if phase == "approval":
        calldata = reservation_proof.APPROVE_SELECTOR + encode(["address", "uint256"], [VAULT, 7])
    else:
        calldata = CREATE_VAULT_SELECTOR + encode(["address", "uint256", "uint256", "string", "string"], [NFT, 7, 100, "Test", "TST"])
    transaction = {"hash": TX, "from": WALLET, "to": NFT if phase == "approval" else FACTORY, "input": "0x" + calldata.hex(), "nonce": "0x9"}
    receipt = {"transactionHash": TX, "status": "0x0" if scenario == "reverted" else "0x1", "blockNumber": "0x10", "blockHash": BLOCK, "logs": []}
    if phase == "deployment":
        receipt["logs"] = [{"address": FACTORY, "topics": [VAULT_CREATED, "0x" + encode(["address"], [VAULT]).hex(), "0x" + encode(["address"], [NFT]).hex(), "0x" + encode(["uint256"], [7]).hex()], "data": "0x" + encode(["uint256", "address"], [100, WALLET]).hex()}]
    if scenario == "wrong_sender": transaction["from"] = NFT
    if scenario == "wrong_target": transaction["to"] = WALLET
    if scenario == "contract_creation": transaction["to"] = None
    if scenario == "wrong_hash": transaction["hash"] = "0x" + "c" * 64
    if scenario == "wrong_nonce": transaction["nonce"] = "0xa"
    if scenario == "wrong_call": transaction["input"] = "0x" + (b"\x00" * 4 + calldata[4:]).hex()
    if scenario == "short_calldata": transaction["input"] = "0x"
    if scenario == "wrong_selector_short": transaction["input"] = "0xdeadbeef"
    if scenario == "wrong_event" and phase == "deployment": receipt["logs"] = []
    real_client = httpx.AsyncClient

    def respond(request):
        body = json.loads(request.content)
        method = body["method"]
        if scenario == "rpc_error": return httpx.Response(200, json={"error": {"message": "unavailable"}})
        if method == "eth_chainId": result = "0x1" if scenario == "wrong_chain" else "0xaa36a7"
        elif method == "eth_getTransactionReceipt": result = None if scenario == "missing" else receipt
        elif method == "eth_getTransactionByHash": result = transaction
        elif method == "eth_getTransactionCount": result = "0x00" if scenario == "noncanonical_nonce" else hex(9007199254740992) if scenario == "overflow_nonce" else "0x9"
        elif method == "eth_getCode": result = "0x1234" if scenario == "existing_vault" else "0x"
        elif method == "eth_call": result = "0x" + encode(["address"], [NFT if scenario == "wrong_prediction" else VAULT]).hex()
        elif body["params"][0] == "finalized": result = {"number": "0xf" if scenario == "pending" else "0x20", "hash": "0x" + "c" * 64}
        else: result = {"number": "0x10", "hash": "0x" + "d" * 64 if scenario == "reorg" else BLOCK, "transactions": [TX]}
        return httpx.Response(200, json={"jsonrpc": "2.0", "result": result})

    monkeypatch.setattr(reservation_proof, "CHAINS", lambda: {11155111: {"factory": FACTORY, "alchemy": "https://rpc.example.test"}})
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real_client(transport=httpx.MockTransport(respond), **kwargs))
    return SimpleNamespace(chain_id=11155111, wallet_address=WALLET, intent=intent, phase=phase, tx_hash=TX, nonce=9)


@pytest.mark.parametrize("phase", ["approval", "deployment"])
@pytest.mark.parametrize("scenario", ["confirmed", "reverted", "missing", "pending", "reorg", "wrong_sender", "wrong_target", "wrong_hash", "wrong_nonce", "wrong_call", "wrong_prediction", "wrong_chain", "rpc_error"])
def test_proof_binds_phase_transaction_and_finality(monkeypatch, phase, scenario):
    record = provider(monkeypatch, phase, scenario)
    if scenario in ("confirmed", "reverted"):
        assert asyncio.run(reservation_proof.verify_reservation_transaction(record)) == scenario
    elif scenario in ("missing", "pending", "reorg"):
        with pytest.raises(ChainPending):
            asyncio.run(reservation_proof.verify_reservation_transaction(record))
    else:
        with pytest.raises(HTTPException):
            asyncio.run(reservation_proof.verify_reservation_transaction(record))


@pytest.mark.parametrize("phase", ["approval", "deployment"])
@pytest.mark.parametrize("scenario", ["short_calldata", "wrong_selector_short", "contract_creation"])
def test_mismatched_calldata_and_missing_target_return_400_not_503(monkeypatch, phase, scenario):
    record = provider(monkeypatch, phase, scenario)
    with pytest.raises(HTTPException) as error:
        asyncio.run(reservation_proof.verify_reservation_transaction(record))
    assert error.value.status_code == 400


def test_deployment_requires_matching_creation_event(monkeypatch):
    record = provider(monkeypatch, "deployment", "wrong_event")
    with pytest.raises(HTTPException) as error:
        asyncio.run(reservation_proof.verify_reservation_transaction(record))
    assert error.value.status_code == 400


@pytest.mark.parametrize("scenario", ["confirmed", "wrong_prediction", "existing_vault", "wrong_chain"])
def test_initial_prediction_requires_correct_unoccupied_vault(monkeypatch, scenario):
    record = provider(monkeypatch, scenario=scenario)
    if scenario == "confirmed":
        asyncio.run(reservation_proof.verify_reservation_prediction(record.chain_id, WALLET, record.intent))
    else:
        with pytest.raises(HTTPException):
            asyncio.run(reservation_proof.verify_reservation_prediction(record.chain_id, WALLET, record.intent))


@pytest.mark.parametrize("scenario", ["confirmed", "noncanonical_nonce", "overflow_nonce", "wrong_chain"])
def test_pending_nonce_is_chain_bound_canonical_and_safe(monkeypatch, scenario):
    record = provider(monkeypatch, scenario=scenario)
    if scenario == "confirmed":
        assert asyncio.run(reservation_proof.read_pending_nonce(record.chain_id, WALLET)) == 9
    else:
        with pytest.raises(HTTPException) as error:
            asyncio.run(reservation_proof.read_pending_nonce(record.chain_id, WALLET))
        assert error.value.status_code == 503


@pytest.mark.parametrize("scenario", ["confirmed", "wrong_sender", "wrong_nonce", "wrong_hash", "wrong_chain"])
def test_mint_nonce_proof_rejects_another_intent_family(monkeypatch, scenario):
    record = provider(monkeypatch, scenario=scenario)
    if scenario == "confirmed":
        asyncio.run(reservation_proof.verify_mint_reservation_nonce(record))
    else:
        with pytest.raises(HTTPException):
            asyncio.run(reservation_proof.verify_mint_reservation_nonce(record))
