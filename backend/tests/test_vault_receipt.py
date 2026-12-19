import pytest
from eth_abi import encode
from eth_utils import keccak

from app.services.vault_receipt import match_vault_created


FACTORY = "0x" + "11" * 20
VAULT = "0x" + "22" * 20
NFT = "0x" + "33" * 20
CREATOR = "0x" + "44" * 20


def make_receipt():
    return {
        "status": "0x1",
        "logs": [{
            "address": FACTORY,
            "topics": [
                "0x" + keccak(text="VaultCreated(address,address,uint256,uint256,address)").hex(),
                "0x" + encode(["address"], [VAULT]).hex(),
                "0x" + encode(["address"], [NFT]).hex(),
                "0x" + encode(["uint256"], [7]).hex(),
            ],
            "data": "0x" + encode(["uint256", "address"], [100, CREATOR]).hex(),
        }],
    }


def matches(receipt, **overrides):
    values = dict(factory=FACTORY, vault=VAULT, nft=NFT, token_id=7, shares=100)
    values.update(overrides)
    return match_vault_created(receipt, **values)


def test_valid_receipt_returns_creator():
    assert matches(make_receipt()) == CREATOR


@pytest.mark.parametrize("field,value", [
    ("factory", "0x" + "55" * 20),
    ("vault", "0x" + "55" * 20),
    ("nft", "0x" + "55" * 20),
    ("token_id", 8),
    ("shares", 101),
])
def test_mismatched_event_is_rejected(field, value):
    assert matches(make_receipt(), **{field: value}) is None


def test_failed_or_missing_receipt_is_rejected():
    receipt = make_receipt()
    receipt["status"] = "0x0"
    assert matches(receipt) is None
    assert matches(None) is None


def test_malformed_log_is_rejected():
    receipt = make_receipt()
    receipt["logs"][0]["data"] = "0x12"
    assert matches(receipt) is None
