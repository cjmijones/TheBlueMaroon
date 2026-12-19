from eth_abi import decode
from eth_abi.exceptions import DecodingError
from eth_utils import keccak


VAULT_CREATED = "0x" + keccak(
    text="VaultCreated(address,address,uint256,uint256,address)"
).hex()
CREATE_VAULT_SELECTOR = keccak(text="createVault(address,uint256,uint256,string,string)")[:4]
PREDICT_VAULT_SELECTOR = keccak(text="predictVault(address,uint256,address)")[:4]


def vault_call_creator(transaction, *, tx_hash, factory, nft, token_id, shares):
    try:
        calldata = bytes.fromhex(transaction["input"][2:])
        if transaction["hash"].lower() != tx_hash.lower() or transaction["to"].lower() != factory.lower() or calldata[:4] != CREATE_VAULT_SELECTOR:
            return None
        actual_nft, actual_token, actual_shares, _, _ = decode(["address", "uint256", "uint256", "string", "string"], calldata[4:])
        if actual_nft.lower() == nft.lower() and actual_token == token_id and actual_shares == shares:
            return transaction["from"].lower()
    except (DecodingError, ValueError, TypeError, KeyError, AttributeError, IndexError):
        return None
    return None


def match_vault_created(receipt, *, factory, vault, nft, token_id, shares):
    if not isinstance(receipt, dict) or receipt.get("status") != "0x1":
        return None
    logs = receipt.get("logs")
    if not isinstance(logs, list):
        return None
    for entry in logs:
        try:
            topics = entry["topics"]
            if entry["address"].lower() != factory.lower() or len(topics) != 4:
                continue
            if topics[0].lower() != VAULT_CREATED:
                continue
            event_vault = decode(["address"], bytes.fromhex(topics[1][2:]))[0]
            event_nft = decode(["address"], bytes.fromhex(topics[2][2:]))[0]
            event_token = decode(["uint256"], bytes.fromhex(topics[3][2:]))[0]
            event_shares, creator = decode(
                ["uint256", "address"], bytes.fromhex(entry["data"][2:])
            )
            if (event_vault.lower() == vault.lower() and event_nft.lower() == nft.lower()
                    and event_token == token_id and event_shares == shares):
                return creator.lower()
        except (DecodingError, KeyError, TypeError, ValueError, IndexError, AttributeError):
            continue
    return None
