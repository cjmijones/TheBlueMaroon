import asyncio
from copy import deepcopy

import pytest

from app.services.chain_finality import ChainPending, require_finalized_receipt


TX = "0x" + "a" * 64
BLOCK = "0x" + "b" * 64


def fixtures():
    return (
        {"transactionHash": TX, "blockNumber": "0x10", "blockHash": BLOCK, "status": "0x1"},
        {"number": "0x11", "hash": "0x" + "c" * 64},
        {"number": "0x10", "hash": BLOCK, "transactions": [TX]},
    )


def verify(receipt, finalized, canonical):
    calls = []

    async def rpc(method, params):
        calls.append((method, params))
        return finalized if params[0] == "finalized" else canonical

    asyncio.run(require_finalized_receipt(rpc, receipt, TX))
    return calls


def test_finalized_canonical_receipt_is_required():
    assert verify(*fixtures()) == [
        ("eth_getBlockByNumber", ["finalized", False]),
        ("eth_getBlockByNumber", ["0x10", False]),
    ]


@pytest.mark.parametrize("kind", ["missing", "unfinalized", "reorg", "missing_block"])
def test_pending_and_reorganized_receipts_never_confirm(kind):
    receipt, finalized, canonical = fixtures()
    if kind == "missing": receipt = None
    elif kind == "unfinalized": finalized["number"] = "0xf"
    elif kind == "reorg": canonical["hash"] = "0x" + "d" * 64
    else: canonical = None
    with pytest.raises(ChainPending):
        verify(receipt, finalized, canonical)


@pytest.mark.parametrize("part,key,value", [
    (0, "transactionHash", "0x" + "d" * 64), (0, "blockHash", "bad"),
    (0, "blockNumber", "0x00"), (0, "blockNumber", None), (0, "status", "bad"),
    (1, "hash", None), (1, "number", "bad"),
    (2, "number", "0x9"), (2, "transactions", []), (2, "transactions", ["bad"]),
])
def test_malformed_or_inconsistent_rpc_data_fails_closed(part, key, value):
    values = deepcopy(fixtures())
    values[part][key] = value
    with pytest.raises(ValueError):
        verify(*values)


def test_provider_without_finalized_support_is_unavailable():
    receipt, _, canonical = fixtures()
    with pytest.raises(ValueError):
        verify(receipt, None, canonical)


def test_inconsistent_finalized_hash_is_unavailable():
    receipt, finalized, canonical = fixtures()
    finalized["number"] = "0x10"
    with pytest.raises(ValueError):
        verify(receipt, finalized, canonical)


def test_finalized_revert_can_be_classified_by_caller():
    receipt, finalized, canonical = fixtures()
    receipt["status"] = "0x0"
    verify(receipt, finalized, canonical)
