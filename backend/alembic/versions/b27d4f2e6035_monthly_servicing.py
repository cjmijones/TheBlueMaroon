from alembic import op
import sqlalchemy as sa


revision = "b27d4f2e6035"
down_revision = "a16c3e1d5f24"
branch_labels = None
depends_on = None
MAX_UNITS = 10**78 - 1


def upgrade() -> None:
    op.create_table(
        "monthly_reports",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("offering_id", sa.String(36), sa.ForeignKey("offering_auctions.offering_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("creator_id", sa.String(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("period_month", sa.String(7), nullable=False),
        sa.Column("gross_revenue_units", sa.Numeric(), nullable=False),
        sa.Column("agreed_expenses_units", sa.Numeric(), nullable=False),
        sa.Column("net_profit_units", sa.Numeric(), nullable=False),
        sa.Column("offered_share_bps", sa.Integer(), nullable=False),
        sa.Column("distribution_fee_bps", sa.Integer(), nullable=False, server_default="200"),
        sa.Column("holder_pool_gross_units", sa.Numeric(), nullable=False),
        sa.Column("evidence_summary", sa.Text(), nullable=False),
        sa.Column("evidence_url", sa.String(500), nullable=True),
        sa.Column("status", sa.String(24), nullable=False, server_default="reported"),
        sa.Column("funding_journal_id", sa.String(36), sa.ForeignKey("journals.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("funded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("distributed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("offering_id", "period_month", name="uq_monthly_reports_offering_period"),
        sa.CheckConstraint("period_month ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'", name="ck_monthly_reports_period_month"),
        sa.CheckConstraint("status IN ('reported', 'funded', 'distributed', 'zero_profit')", name="ck_monthly_reports_status"),
        sa.CheckConstraint(f"gross_revenue_units >= 0 AND gross_revenue_units = trunc(gross_revenue_units) AND gross_revenue_units <= {MAX_UNITS}", name="ck_monthly_reports_gross"),
        sa.CheckConstraint(f"agreed_expenses_units >= 0 AND agreed_expenses_units = trunc(agreed_expenses_units) AND agreed_expenses_units <= {MAX_UNITS}", name="ck_monthly_reports_expenses"),
        sa.CheckConstraint(f"net_profit_units >= 0 AND net_profit_units = trunc(net_profit_units) AND net_profit_units <= {MAX_UNITS}", name="ck_monthly_reports_net"),
        sa.CheckConstraint("offered_share_bps BETWEEN 1 AND 10000", name="ck_monthly_reports_share_bps"),
        sa.CheckConstraint("distribution_fee_bps BETWEEN 0 AND 10000", name="ck_monthly_reports_dist_fee_bps"),
        sa.CheckConstraint(f"holder_pool_gross_units >= 0 AND holder_pool_gross_units = trunc(holder_pool_gross_units) AND holder_pool_gross_units <= {MAX_UNITS}", name="ck_monthly_reports_pool"),
    )
    op.create_index("ix_monthly_reports_offering_created", "monthly_reports", ["offering_id", "created_at"])

    op.create_table(
        "distribution_entitlements",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("report_id", sa.String(36), sa.ForeignKey("monthly_reports.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("offering_id", sa.String(36), sa.ForeignKey("offering_auctions.offering_id", ondelete="RESTRICT"), nullable=False),
        sa.Column("holder_id", sa.String(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("snapshot_fractions", sa.Numeric(), nullable=False),
        sa.Column("gross_entitlement_units", sa.Numeric(), nullable=False),
        sa.Column("distribution_fee_units", sa.Numeric(), nullable=False),
        sa.Column("net_payout_units", sa.Numeric(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="pending_funding"),
        sa.Column("payout_journal_id", sa.String(36), sa.ForeignKey("journals.id", ondelete="RESTRICT"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("report_id", "holder_id", name="uq_distribution_entitlements_report_holder"),
        sa.CheckConstraint("status IN ('pending_funding', 'payable', 'held_ineligible', 'paid')", name="ck_distribution_entitlements_status"),
        sa.CheckConstraint(f"snapshot_fractions >= 1 AND snapshot_fractions = trunc(snapshot_fractions) AND snapshot_fractions <= {MAX_UNITS}", name="ck_distribution_entitlements_fractions"),
        sa.CheckConstraint(f"gross_entitlement_units >= 0 AND gross_entitlement_units = trunc(gross_entitlement_units) AND gross_entitlement_units <= {MAX_UNITS}", name="ck_distribution_entitlements_gross"),
        sa.CheckConstraint(f"distribution_fee_units >= 0 AND distribution_fee_units = trunc(distribution_fee_units) AND distribution_fee_units <= {MAX_UNITS}", name="ck_distribution_entitlements_fee"),
        sa.CheckConstraint(f"net_payout_units >= 0 AND net_payout_units = trunc(net_payout_units) AND net_payout_units <= {MAX_UNITS}", name="ck_distribution_entitlements_net"),
    )
    op.create_index("ix_distribution_entitlements_holder_status", "distribution_entitlements", ["holder_id", "status"])


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("LOCK TABLE distribution_entitlements, monthly_reports IN ACCESS EXCLUSIVE MODE"))
    for table in ("distribution_entitlements", "monthly_reports"):
        if bind.execute(sa.text(f"SELECT 1 FROM {table} LIMIT 1")).first() is not None:
            raise RuntimeError(f"Refusing to drop populated {table} table")
    op.drop_index("ix_distribution_entitlements_holder_status", table_name="distribution_entitlements")
    op.drop_table("distribution_entitlements")
    op.drop_index("ix_monthly_reports_offering_created", table_name="monthly_reports")
    op.drop_table("monthly_reports")
