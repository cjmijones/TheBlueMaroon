import re


HASH = re.compile(r"^0x[0-9a-fA-F]{64}$")
QUANTITY = re.compile(r"^0x(?:0|[1-9a-fA-F][0-9a-fA-F]*)$")


class ChainPending(Exception):
    pass


def block_number(value):
    if not isinstance(value, str) or not QUANTITY.fullmatch(value):
        raise ValueError("Invalid block number")
    return int(value, 16)


def block_hash(value):
    if not isinstance(value, str) or not HASH.fullmatch(value):
        raise ValueError("Invalid block hash")
    return value.lower()


async def require_finalized_receipt(rpc, receipt, tx_hash):
    if receipt is None:
        raise ChainPending("transaction_pending")
    if not isinstance(receipt, dict):
        raise ValueError("Invalid transaction receipt")
    if block_hash(receipt.get("transactionHash")) != block_hash(tx_hash):
        raise ValueError("Receipt transaction mismatch")
    height = block_number(receipt.get("blockNumber"))
    expected_hash = block_hash(receipt.get("blockHash"))
    if receipt.get("status") not in ("0x0", "0x1"):
        raise ValueError("Invalid transaction status")
    finalized = await rpc("eth_getBlockByNumber", ["finalized", False])
    if not isinstance(finalized, dict):
        raise ValueError("Finalized block unavailable")
    finalized_height = block_number(finalized.get("number"))
    block_hash(finalized.get("hash"))
    if height > finalized_height:
        raise ChainPending("awaiting_finality")
    canonical = await rpc("eth_getBlockByNumber", [hex(height), False])
    if canonical is None:
        raise ChainPending("chain_reorganization")
    if not isinstance(canonical, dict) or block_number(canonical.get("number")) != height:
        raise ValueError("Invalid canonical block")
    if block_hash(canonical.get("hash")) != expected_hash:
        raise ChainPending("chain_reorganization")
    if height == finalized_height and block_hash(finalized["hash"]) != expected_hash:
        raise ValueError("Inconsistent finalized block")
    transactions = canonical.get("transactions")
    if not isinstance(transactions, list) or tx_hash.lower() not in [block_hash(item) for item in transactions]:
        raise ValueError("Transaction is not in the canonical block")
