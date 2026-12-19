from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


ADDRESS = r"^0x[a-fA-F0-9]{40}$"
HASH = r"^0x[a-fA-F0-9]{64}$"


class MintIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: int = Field(gt=0, strict=True)
    nft: str = Field(pattern=ADDRESS)


class VaultIntent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nft: str = Field(pattern=ADDRESS)
    token_id: int = Field(ge=0, le=9007199254740991, strict=True)
    shares: int = Field(gt=0, le=2147483647, strict=True)
    predicted_vault: str = Field(pattern=ADDRESS)
    name: str = Field(default="BMN", max_length=100)
    symbol: str = Field(default="BMNS", max_length=32)
    round_price: float | None = Field(default=None, ge=0, lt=10000000000, allow_inf_nan=False)

    @field_validator("round_price")
    @classmethod
    def supported_price(cls, value):
        if value is not None and Decimal(str(value)) != Decimal(str(value)).quantize(Decimal("0.00000001")):
            raise ValueError("Round price supports at most eight decimal places")
        return value


class ReservationIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    wallet_address: str = Field(pattern=ADDRESS)
    chain_id: Literal[1, 11155111]
    kind: Literal["mint", "vault"]
    intent: MintIntent | VaultIntent

    @model_validator(mode="after")
    def match_kind(self):
        if (self.kind == "mint") != isinstance(self.intent, MintIntent):
            raise ValueError("Intent does not match action kind")
        return self


class HashIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phase: Literal["mint", "approval", "deployment"]
    tx_hash: str = Field(pattern=HASH)
    previous_hash: str | None = Field(default=None, pattern=HASH)

    @field_validator("tx_hash", "previous_hash")
    @classmethod
    def nonzero_hash(cls, value):
        if value is None:
            return None
        value = value.lower()
        if value == "0x" + "0" * 64:
            raise ValueError("Transaction hash cannot be zero")
        return value


class DeploymentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approval_hash: str = Field(pattern=HASH)

    @field_validator("approval_hash")
    @classmethod
    def normalize_hash(cls, value):
        return HashIn.nonzero_hash(value)
