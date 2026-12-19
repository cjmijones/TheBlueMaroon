from uuid import uuid4

from sqlalchemy import BigInteger, Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, Numeric, String, UniqueConstraint, func

from .base import Base
from .journal import MAX_UNITS


class OfferingAuction(Base):
    __tablename__ = "offering_auctions"
    __table_args__ = (
        CheckConstraint("status IN ('open', 'closed_funded', 'closed_failed')", name="ck_offering_auctions_status"),
        CheckConstraint(f"fraction_supply >= 1 AND fraction_supply = trunc(fraction_supply) AND fraction_supply <= {MAX_UNITS}", name="ck_offering_auctions_supply"),
        CheckConstraint("payment_decimals BETWEEN 0 AND 18", name="ck_offering_auctions_decimals"),
        CheckConstraint("funding_fee_bps BETWEEN 0 AND 10000", name="ck_offering_auctions_fee_bps"),
        CheckConstraint(f"min_target_units >= 1 AND min_target_units = trunc(min_target_units) AND min_target_units <= max_raise_units AND max_raise_units <= {MAX_UNITS}", name="ck_offering_auctions_bounds"),
        CheckConstraint("next_priority >= 0", name="ck_offering_auctions_priority"),
        CheckConstraint("version >= 1", name="ck_offering_auctions_version"),
        Index("ix_offering_auctions_status_deadline", "status", "funding_deadline"),
    )

    offering_id = Column(String(36), ForeignKey("offering_publications.id", ondelete="RESTRICT"), primary_key=True)
    creator_id = Column(String, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    status = Column(String(24), nullable=False, default="open", server_default="open")
    fraction_supply = Column(Numeric(), nullable=False)
    payment_asset_id = Column(String(128), ForeignKey("journal_assets.id", ondelete="RESTRICT"), nullable=False)
    payment_asset_label = Column(String(32), nullable=False)
    payment_decimals = Column(Integer, nullable=False)
    min_target_units = Column(Numeric(), nullable=False)
    max_raise_units = Column(Numeric(), nullable=False)
    funding_fee_bps = Column(Integer, nullable=False, default=0, server_default="0")
    funding_deadline = Column(DateTime(timezone=True), nullable=False)
    terms_hash = Column(String(66), nullable=False)
    next_priority = Column(BigInteger, nullable=False, default=0, server_default="0")
    opened_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    target_reached_at = Column(DateTime(timezone=True), nullable=True)
    closed_at = Column(DateTime(timezone=True), nullable=True)
    gross_accepted_units = Column(Numeric(), nullable=True)
    platform_fee_units = Column(Numeric(), nullable=True)
    creator_net_proceeds_units = Column(Numeric(), nullable=True)
    remaining_fractions = Column(Numeric(), nullable=True)
    close_journal_id = Column(String(36), ForeignKey("journals.id", ondelete="RESTRICT"), nullable=True)
    version = Column(Integer, nullable=False, default=1, server_default="1")


class AuctionBidRecord(Base):
    __tablename__ = "auction_bids"
    __table_args__ = (
        UniqueConstraint("offering_id", "priority", name="uq_auction_bids_offering_priority"),
        UniqueConstraint("funding_reference", name="uq_auction_bids_funding_reference"),
        CheckConstraint("status IN ('active', 'cancelled', 'allocated', 'refund_due')", name="ck_auction_bids_status"),
        CheckConstraint("funding_mode IN ('synthetic_hold', 'verified_escrow')", name="ck_auction_bids_funding_mode"),
        CheckConstraint(f"quantity >= 1 AND quantity = trunc(quantity) AND quantity <= {MAX_UNITS}", name="ck_auction_bids_quantity"),
        CheckConstraint(f"unit_price_units >= 1 AND unit_price_units = trunc(unit_price_units) AND unit_price_units <= {MAX_UNITS}", name="ck_auction_bids_unit_price"),
        CheckConstraint(f"secured_funds_units >= 1 AND secured_funds_units = trunc(secured_funds_units) AND secured_funds_units <= {MAX_UNITS}", name="ck_auction_bids_secured"),
        CheckConstraint("priority >= 0", name="ck_auction_bids_priority"),
        Index("ix_auction_bids_offering_status", "offering_id", "status"),
        Index("ix_auction_bids_bidder_created", "bidder_id", "created_at"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    offering_id = Column(String(36), ForeignKey("offering_auctions.offering_id", ondelete="RESTRICT"), nullable=False)
    bidder_id = Column(String, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    wallet_address = Column(String(42), nullable=False)
    accepted_terms_hash = Column(String(66), nullable=False)
    quantity = Column(Numeric(), nullable=False)
    unit_price_units = Column(Numeric(), nullable=False)
    secured_funds_units = Column(Numeric(), nullable=False)
    priority = Column(BigInteger, nullable=False)
    funding_mode = Column(String(24), nullable=False, default="synthetic_hold", server_default="synthetic_hold")
    funding_reference = Column(String(128), nullable=False)
    hold_journal_id = Column(String(36), ForeignKey("journals.id", ondelete="RESTRICT"), nullable=True)
    cancel_journal_id = Column(String(36), ForeignKey("journals.id", ondelete="RESTRICT"), nullable=True)
    status = Column(String(24), nullable=False, default="active", server_default="active")
    allocated_quantity = Column(Numeric(), nullable=True)
    accepted_principal_units = Column(Numeric(), nullable=True)
    refund_due_units = Column(Numeric(), nullable=True)
    tokens_locked = Column(Boolean, nullable=False, default=True, server_default="true")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
