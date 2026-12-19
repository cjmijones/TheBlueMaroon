import asyncio

import httpx
from eth_abi import decode, encode
from eth_abi.exceptions import DecodingError, EncodingError
from eth_utils import keccak
from fastapi import HTTPException

from app.core.addresses import CHAINS
from app.services.chain_finality import ChainPending, block_hash, block_number, require_finalized_receipt
from app.services.vault_receipt import CREATE_VAULT_SELECTOR, PREDICT_VAULT_SELECTOR, match_vault_created


APPROVE_SELECTOR = keccak(text="approve(address,uint256)")[:4]
MAX_NONCE = 9007199254740991


def chain_config(chain_id, factory):
    config = CHAINS().get(chain_id)
    if not config or not config.get("alchemy") or not config.get("factory"):
        raise HTTPException(503, "Chain verification is unavailable")
    if config["factory"].lower() != factory.lower():
        raise HTTPException(409, "Reservation factory differs from current configuration")
    return config


async def _prediction(rpc, intent, wallet, block):
    data = "0x" + (PREDICT_VAULT_SELECTOR + encode(
        ["address", "uint256", "address"], [intent["nft"], intent["token_id"], wallet],
    )).hex()
    value = await rpc("eth_call", [{"to": intent["factory"], "data": data}, block])
    predicted = decode(["address"], bytes.fromhex(value[2:]))[0]
    return predicted.lower() == intent["predicted_vault"].lower()


async def _rpc(client, url, method, params):
    response = await client.post(url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    response.raise_for_status()
    body = response.json()
    if not isinstance(body, dict) or "error" in body or "result" not in body:
        raise ValueError("Invalid RPC response")
    return body["result"]


async def read_pending_nonce(chain_id, wallet, factory=None):
    config = chain_config(chain_id, factory) if factory else CHAINS().get(chain_id)
    if not config or not config.get("alchemy"):
        raise HTTPException(503, "Chain verification is unavailable")
    try:
        async with asyncio.timeout(8), httpx.AsyncClient(timeout=3) as client:
            if int(await _rpc(client, config["alchemy"], "eth_chainId", []), 16) != chain_id:
                raise ValueError("RPC chain mismatch")
            value = await _rpc(client, config["alchemy"], "eth_getTransactionCount", [wallet, "pending"])
            nonce = block_number(value)
            if nonce > MAX_NONCE:
                raise ValueError("Unsupported transaction nonce")
    except (httpx.HTTPError, ValueError, TypeError, KeyError, TimeoutError):
        raise HTTPException(503, "Transaction nonce is unavailable") from None
    return nonce


async def verify_mint_reservation_nonce(record):
    config = CHAINS().get(record.chain_id)
    if not config or not config.get("alchemy"):
        raise HTTPException(503, "Chain verification is unavailable")
    try:
        async with asyncio.timeout(8), httpx.AsyncClient(timeout=3) as client:
            if int(await _rpc(client, config["alchemy"], "eth_chainId", []), 16) != record.chain_id:
                raise ValueError("RPC chain mismatch")
            transaction = await _rpc(client, config["alchemy"], "eth_getTransactionByHash", [record.tx_hash])
            if transaction is None:
                raise ChainPending("transaction_pending")
            bound = (transaction["hash"].lower() == record.tx_hash.lower()
                     and transaction["from"].lower() == record.wallet_address.lower()
                     and block_number(transaction["nonce"]) == record.nonce)
    except (httpx.HTTPError, ValueError, TypeError, KeyError, TimeoutError, AttributeError):
        raise HTTPException(503, "Chain verification is unavailable") from None
    if not bound:
        raise HTTPException(400, "Transaction does not match the reserved nonce")


async def verify_reservation_prediction(chain_id, wallet, intent):
    config = chain_config(chain_id, intent["factory"])
    try:
        async with asyncio.timeout(8), httpx.AsyncClient(timeout=3) as client:
            async def rpc(method, params):
                return await _rpc(client, config["alchemy"], method, params)

            if int(await rpc("eth_chainId", []), 16) != chain_id:
                raise ValueError("RPC chain mismatch")
            head = await rpc("eth_getBlockByNumber", ["finalized", False])
            block_number(head["number"])
            block_hash(head["hash"])
            matches = await _prediction(rpc, intent, wallet, head["number"])
            code = await rpc("eth_getCode", [intent["predicted_vault"], head["number"]])
            if not isinstance(code, str) or not code.startswith("0x"):
                raise ValueError("Invalid bytecode response")
    except (httpx.HTTPError, ValueError, TypeError, KeyError, TimeoutError, DecodingError, EncodingError, IndexError):
        raise HTTPException(503, "Chain verification is unavailable") from None
    if not matches:
        raise HTTPException(400, "Predicted vault does not match the intended wallet and NFT")
    if code != "0x":
        raise HTTPException(409, "Vault already exists for this NFT and wallet")


async def verify_reservation_transaction(record):
    intent = record.intent
    config = chain_config(record.chain_id, intent["factory"])
    try:
        async with asyncio.timeout(8), httpx.AsyncClient(timeout=3) as client:
            async def rpc(method, params):
                return await _rpc(client, config["alchemy"], method, params)

            if int(await rpc("eth_chainId", []), 16) != record.chain_id:
                raise ValueError("RPC chain mismatch")
            receipt = await rpc("eth_getTransactionReceipt", [record.tx_hash])
            await require_finalized_receipt(rpc, receipt, record.tx_hash)
            transaction = await rpc("eth_getTransactionByHash", [record.tx_hash])
            if not isinstance(transaction, dict) or not isinstance(transaction.get("input"), str) or not transaction["input"].startswith("0x"):
                raise ValueError("Invalid transaction response")
            calldata = bytes.fromhex(transaction["input"][2:])
            target = intent["nft"] if record.phase == "approval" else intent["factory"]
            tx_to = transaction.get("to")
            bound = (
                isinstance(tx_to, str)
                and transaction["hash"].lower() == record.tx_hash.lower()
                and transaction["from"].lower() == record.wallet_address.lower()
                and tx_to.lower() == target.lower()
                and block_number(transaction["nonce"]) == record.nonce
            )
            if record.phase == "approval":
                if bound and calldata[:4] == APPROVE_SELECTOR:
                    try:
                        approved, token_id = decode(["address", "uint256"], calldata[4:])
                        bound = approved.lower() == intent["predicted_vault"].lower() and token_id == intent["token_id"]
                    except (DecodingError, ValueError, IndexError):
                        bound = False
                else:
                    bound = False
            elif record.phase == "deployment":
                if bound and calldata[:4] == CREATE_VAULT_SELECTOR:
                    try:
                        nft, token_id, shares, name, symbol = decode(
                            ["address", "uint256", "uint256", "string", "string"], calldata[4:],
                        )
                        bound = (
                            nft.lower() == intent["nft"].lower()
                            and token_id == intent["token_id"]
                            and shares == intent["shares"]
                            and name == intent["name"]
                            and symbol == intent["symbol"]
                        )
                    except (DecodingError, ValueError, IndexError):
                        bound = False
                else:
                    bound = False
            else:
                raise ValueError("Unsupported reservation phase")
            predicted = await _prediction(rpc, intent, record.wallet_address, receipt["blockNumber"])
            if receipt["status"] == "0x1" and record.phase == "deployment":
                creator = match_vault_created(
                    receipt, factory=intent["factory"], vault=intent["predicted_vault"],
                    nft=intent["nft"], token_id=intent["token_id"], shares=intent["shares"],
                )
                bound = bound and creator is not None and creator.lower() == record.wallet_address.lower()
    except (httpx.HTTPError, ValueError, TypeError, KeyError, TimeoutError, DecodingError, EncodingError, IndexError, AttributeError):
        raise HTTPException(503, "Chain verification is unavailable") from None
    if not bound or not predicted:
        raise HTTPException(400, "Transaction does not match the reserved action")
    return "confirmed" if receipt["status"] == "0x1" else "reverted"
