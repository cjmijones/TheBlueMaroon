from uuid import uuid4

from sqlalchemy import BigInteger, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, JSON, String, func, text

from .base import Base


class ChainReservation(Base):
    __tablename__ = "chain_reservations"
    __table_args__ = (
        CheckConstraint("wallet_address ~ '^0x[0-9a-f]{40}$'", name="ck_chain_reservations_wallet_address"),
        CheckConstraint("chain_id IN (1, 11155111)", name="ck_chain_reservations_chain_id"),
        CheckConstraint("nonce >= 0 AND nonce <= 9007199254740991", name="ck_chain_reservations_nonce"),
        CheckConstraint("approval_nonce IS NULL OR (approval_nonce >= 0 AND approval_nonce <= 9007199254740991)", name="ck_chain_reservations_approval_nonce"),
        CheckConstraint("kind IN ('mint', 'vault')", name="ck_chain_reservations_kind"),
        CheckConstraint("phase IN ('mint', 'approval', 'deployment')", name="ck_chain_reservations_phase"),
        CheckConstraint("state IN ('unresolved', 'resolved')", name="ck_chain_reservations_state"),
        CheckConstraint("(state = 'unresolved' AND resolution IS NULL) OR (state = 'resolved' AND resolution IS NOT NULL AND resolution IN ('confirmed', 'reverted'))", name="ck_chain_reservations_resolution"),
        CheckConstraint(
            "(kind = 'mint' AND phase = 'mint') OR "
            "(kind = 'vault' AND phase IN ('approval', 'deployment'))",
            name="ck_chain_reservations_kind_phase",
        ),
        CheckConstraint(
            "tx_hash IS NULL OR (tx_hash ~ '^0x[0-9a-f]{64}$' AND "
            "tx_hash <> '0x0000000000000000000000000000000000000000000000000000000000000000')",
            name="ck_chain_reservations_tx_hash",
        ),
        Index(
            "uq_chain_reservations_unresolved_scope",
            "wallet_address",
            "chain_id",
            unique=True,
            postgresql_where=text("state = 'unresolved'"),
        ),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    user_id = Column(String, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    wallet_address = Column(String(42), nullable=False)
    chain_id = Column(Integer, nullable=False)
    nonce = Column(BigInteger, nullable=False)
    approval_nonce = Column(BigInteger, nullable=True)
    kind = Column(String, nullable=False)
    phase = Column(String, nullable=False)
    state = Column(String, nullable=False)
    intent = Column(JSON, nullable=False)
    tx_hash = Column(String(66), nullable=True)
    approval_tx_hash = Column(String(66), nullable=True)
    hash_history = Column(JSON, nullable=False, default=list)
    resolution = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
