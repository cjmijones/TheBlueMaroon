from copy import deepcopy

import pytest
from eth_abi import encode

from app.services.mint_receipt import MINT_SELECTOR, TRANSFER, matches_mint, matches_mint_call, minted_token_id


CONTRACT = "0x" + "1" * 40
WALLET = "0x" + "2" * 40
TX_HASH = "0x" + "a" * 64
URI = "https://example.invalid/media/nfts/asset.json"


def topic(types, value):
    return "0x" + encode([types], [value]).hex()


def inputs():
    tx = {"hash": TX_HASH, "to": CONTRACT, "from": WALLET,
          "input": "0x" + (MINT_SELECTOR + encode(["string"], [URI])).hex()}
    receipt = {"transactionHash": TX_HASH, "status": "0x1", "logs": [{
        "address": CONTRACT, "topics": [TRANSFER, topic("address", "0x" + "0" * 40),
                                       topic("address", WALLET), topic("uint256", 42)]
    }]}
    return tx, receipt


def verify(tx, receipt, **overrides):
    expected = {"tx_hash": TX_HASH, "contract": CONTRACT, "wallet": WALLET, "token_id": "42", "metadata_uri": URI}
    expected.update(overrides)
    return matches_mint(tx, receipt, **expected)


def test_valid_mint_matches_draft_and_receipt():
    assert verify(*inputs())


def test_mint_token_is_derived_and_ambiguous_mints_are_rejected():
    transaction, receipt = inputs()
    assert minted_token_id(receipt, CONTRACT, WALLET) == "42"
    assert matches_mint_call(transaction, tx_hash=TX_HASH, contract=CONTRACT, wallet=WALLET, metadata_uri=URI)
    receipt["logs"].append(deepcopy(receipt["logs"][0]))
    assert minted_token_id(receipt, CONTRACT, WALLET) is None


def test_reverted_transaction_intent_must_still_match():
    transaction, _ = inputs()
    transaction["to"] = "0x" + "3" * 40
    assert not matches_mint_call(transaction, tx_hash=TX_HASH, contract=CONTRACT, wallet=WALLET, metadata_uri=URI)


@pytest.mark.parametrize("field,value", [
    ("tx_hash", "0x" + "b" * 64),
    ("contract", "0x" + "3" * 40),
    ("wallet", "0x" + "4" * 40),
    ("token_id", "43"),
    ("token_id", str(2**256)),
    ("metadata_uri", "https://example.invalid/different"),
])
def test_mint_rejects_mismatched_details(field, value):
    assert not verify(*inputs(), **{field: value})


@pytest.mark.parametrize("change", ["failed", "missing", "wrong_from", "wrong_to", "transfer", "bad_input"])
def test_mint_rejects_invalid_receipts(change):
    tx, receipt = deepcopy(inputs())
    if change == "failed":
        receipt["status"] = "0x0"
    elif change == "missing":
        receipt = None
    elif change == "wrong_from":
        tx["from"] = "0x" + "3" * 40
    elif change == "wrong_to":
        tx["to"] = "0x" + "3" * 40
    elif change == "transfer":
        receipt["logs"][0]["topics"][1] = topic("address", WALLET)
    else:
        tx["input"] = "0x00"
    assert not verify(tx, receipt)
