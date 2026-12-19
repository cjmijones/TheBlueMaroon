from eth_abi import decode
from eth_abi.exceptions import DecodingError
from eth_utils import keccak


TRANSFER = "0x" + keccak(text="Transfer(address,address,uint256)").hex()
MINT_SELECTOR = keccak(text="mint(string)")[:4]


def matches_mint_call(transaction, *, tx_hash, contract, wallet, metadata_uri):
    try:
        calldata = bytes.fromhex(transaction["input"][2:])
        return (
            transaction["hash"].lower() == tx_hash.lower()
            and transaction["to"].lower() == contract.lower()
            and transaction["from"].lower() == wallet.lower()
            and calldata[:4] == MINT_SELECTOR
            and decode(["string"], calldata[4:])[0] == metadata_uri
        )
    except (DecodingError, ValueError, TypeError, KeyError, AttributeError, IndexError):
        return False


def minted_token_id(receipt, contract, wallet):
    tokens = []
    try:
        for entry in receipt["logs"]:
            topics = entry["topics"]
            if entry.get("removed") or entry["address"].lower() != contract.lower() or len(topics) != 4:
                continue
            if topics[0].lower() != TRANSFER:
                continue
            source = decode(["address"], bytes.fromhex(topics[1][2:]))[0]
            destination = decode(["address"], bytes.fromhex(topics[2][2:]))[0]
            if source == "0x" + "0" * 40 and destination.lower() == wallet.lower():
                tokens.append(str(decode(["uint256"], bytes.fromhex(topics[3][2:]))[0]))
    except (DecodingError, ValueError, TypeError, KeyError, AttributeError, IndexError):
        return None
    return tokens[0] if len(tokens) == 1 else None


def matches_mint(transaction, receipt, *, tx_hash, contract, wallet, token_id, metadata_uri):
    try:
        if not isinstance(transaction, dict) or not isinstance(receipt, dict):
            return False
        if transaction["hash"].lower() != tx_hash.lower() or receipt["transactionHash"].lower() != tx_hash.lower():
            return False
        if receipt["status"] != "0x1":
            return False
        if transaction["to"].lower() != contract.lower() or transaction["from"].lower() != wallet.lower():
            return False
        calldata = bytes.fromhex(transaction["input"][2:])
        if calldata[:4] != MINT_SELECTOR or decode(["string"], calldata[4:])[0] != metadata_uri:
            return False
        token_number = int(token_id)
        if not 0 <= token_number < 2**256:
            return False
        logs = receipt["logs"]
        if not isinstance(logs, list):
            return False
        for log in logs:
            topics = log["topics"]
            if log["address"].lower() != contract.lower() or len(topics) != 4 or topics[0].lower() != TRANSFER:
                continue
            source = decode(["address"], bytes.fromhex(topics[1][2:]))[0]
            destination = decode(["address"], bytes.fromhex(topics[2][2:]))[0]
            emitted_id = decode(["uint256"], bytes.fromhex(topics[3][2:]))[0]
            if source == "0x" + "0" * 40 and destination.lower() == wallet.lower() and emitted_id == token_number:
                return True
    except (DecodingError, ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError):
        return False
    return False
