from pydantic import BaseModel, Field
from uuid import UUID


class FractionalCreate(BaseModel):
    reservation_id: UUID | None = None
    nft_contract: str = Field(
        ...,
        pattern=r"^0x[a-fA-F0-9]{40}$",
    )
    token_id:   int   = Field(..., ge=0)
    shares:     int   = Field(..., gt=0)
    chain_id:   int   = 11155111
    round_price: float | None = None
    creator_wallet_address: str = Field(
        ...,
        pattern=r"^0x[a-fA-F0-9]{40}$",
    )
    predicted_vault: str = Field(
        ...,
        pattern=r"^0x[a-fA-F0-9]{40}$",
    )

    model_config = {"from_attributes": True}


class FractionalFinalize(BaseModel):
    tx_hash: str = Field(
        ...,
        pattern=r"^0x[a-fA-F0-9]{64}$",
        description="Transaction hash of VaultFactory.createVault",
    )
