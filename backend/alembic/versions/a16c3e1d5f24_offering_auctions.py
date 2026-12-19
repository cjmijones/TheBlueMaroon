from alembic import op
import sqlalchemy as sa


revision = "a16c3e1d5f24"
down_revision = "9f5b2d0c4e13"
branch_labels = None
depends_on = None
MAX_UNITS = 10**78 - 1


def upgrade() -> None:
    op.create_table(
        "offering_auctions",
        sa.Column("offering_id", sa.String(36), sa.ForeignKey("offering_publications.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("creator_id", sa.String(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="open"),
        sa.Column("fraction_supply", sa.Numeric(), nullable=False),
        sa.Column("payment_asset_id", sa.String(128), sa.ForeignKey("journal_assets.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("payment_asset_label", sa.String(32), nullable=False),
        sa.Column("payment_decimals", sa.Integer(), nullable=False),
        sa.Column("min_target_units", sa.Numeric(), nullable=False),
        sa.Column("max_raise_units", sa.Numeric(), nullable=False),
        sa.Column("funding_fee_bps", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("funding_deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column("terms_hash", sa.String(66), nullable=False),
        sa.Column("next_priority", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("target_reached_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("gross_accepted_units", sa.Numeric(), nullable=True),
        sa.Column("platform_fee_units", sa.Numeric(), nullable=True),
        sa.Column("creator_net_proceeds_units", sa.Numeric(), nullable=True),
        sa.Column("remaining_fractions", sa.Numeric(), nullable=True),
        sa.Column("close_journal_id", sa.String(36), sa.ForeignKey("journals.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.CheckConstraint("status IN ('open', 'closed_funded', 'closed_failed')", name="ck_offering_auctions_status"),
        sa.CheckConstraint(f"fraction_supply >= 1 AND fraction_supply = trunc(fraction_supply) AND fraction_supply <= {MAX_UNITS}", name="ck_offering_auctions_supply"),
        sa.CheckConstraint("payment_decimals BETWEEN 0 AND 18", name="ck_offering_auctions_decimals"),
        sa.CheckConstraint("funding_fee_bps BETWEEN 0 AND 10000", name="ck_offering_auctions_fee_bps"),
        sa.CheckConstraint(f"min_target_units >= 1 AND min_target_units = trunc(min_target_units) AND min_target_units <= max_raise_units AND max_raise_units <= {MAX_UNITS}", name="ck_offering_auctions_bounds"),
        sa.CheckConstraint("next_priority >= 0", name="ck_offering_auctions_priority"),
        sa.CheckConstraint("version >= 1", name="ck_offering_auctions_version"),
    )
    op.create_index("ix_offering_auctions_status_deadline", "offering_auctions", ["status", "funding_deadline"])

    op.create_table(
        "auction_bids",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("offering_id", sa.String(36), sa.ForeignKey("offering_auctions.offering_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("bidder_id", sa.String(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("wallet_address", sa.String(42), nullable=False),
        sa.Column("accepted_terms_hash", sa.String(66), nullable=False),
        sa.Column("quantity", sa.Numeric(), nullable=False),
        sa.Column("unit_price_units", sa.Numeric(), nullable=False),
        sa.Column("secured_funds_units", sa.Numeric(), nullable=False),
        sa.Column("priority", sa.BigInteger(), nullable=False),
        sa.Column("funding_mode", sa.String(24), nullable=False, server_default="synthetic_hold"),
        sa.Column("funding_reference", sa.String(128), nullable=False),
        sa.Column("hold_journal_id", sa.String(36), sa.ForeignKey("journals.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("cancel_journal_id", sa.String(36), sa.ForeignKey("journals.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("status", sa.String(24), nullable=False, server_default="active"),
        sa.Column("allocated_quantity", sa.Numeric(), nullable=True),
        sa.Column("accepted_principal_units", sa.Numeric(), nullable=True),
        sa.Column("refund_due_units", sa.Numeric(), nullable=True),
        sa.Column("tokens_locked", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("offering_id", "priority", name="uq_auction_bids_offering_priority"),
        sa.UniqueConstraint("funding_reference", name="uq_auction_bids_funding_reference"),
        sa.CheckConstraint("status IN ('active', 'cancelled', 'allocated', 'refund_due')", name="ck_auction_bids_status"),
        sa.CheckConstraint("funding_mode IN ('synthetic_hold', 'verified_escrow')", name="ck_auction_bids_funding_mode"),
        sa.CheckConstraint(f"quantity >= 1 AND quantity = trunc(quantity) AND quantity <= {MAX_UNITS}", name="ck_auction_bids_quantity"),
        sa.CheckConstraint(f"unit_price_units >= 1 AND unit_price_units = trunc(unit_price_units) AND unit_price_units <= {MAX_UNITS}", name="ck_auction_bids_unit_price"),
        sa.CheckConstraint(f"secured_funds_units >= 1 AND secured_funds_units = trunc(secured_funds_units) AND secured_funds_units <= {MAX_UNITS}", name="ck_auction_bids_secured"),
        sa.CheckConstraint("priority >= 0", name="ck_auction_bids_priority"),
    )
    op.create_index("ix_auction_bids_offering_status", "auction_bids", ["offering_id", "status"])
    op.create_index("ix_auction_bids_bidder_created", "auction_bids", ["bidder_id", "created_at"])


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("LOCK TABLE auction_bids, offering_auctions IN ACCESS EXCLUSIVE MODE"))
    for table in ("auction_bids", "offering_auctions"):
        if bind.execute(sa.text(f"SELECT 1 FROM {table} LIMIT 1")).first() is not None:
            raise RuntimeError(f"Refusing to drop populated {table} table")
    op.drop_index("ix_auction_bids_bidder_created", table_name="auction_bids")
    op.drop_index("ix_auction_bids_offering_status", table_name="auction_bids")
    op.drop_table("auction_bids")
    op.drop_index("ix_offering_auctions_status_deadline", table_name="offering_auctions")
    op.drop_table("offering_auctions")
