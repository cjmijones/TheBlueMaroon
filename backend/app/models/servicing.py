from uuid import uuid4

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, func

from .base import Base
from .journal import MAX_UNITS


class MonthlyReport(Base):
    __tablename__ = "monthly_reports"
    __table_args__ = (
        UniqueConstraint("offering_id", "period_month", name="uq_monthly_reports_offering_period"),
        CheckConstraint("period_month ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'", name="ck_monthly_reports_period_month"),
        CheckConstraint("status IN ('reported', 'funded', 'distributed', 'zero_profit')", name="ck_monthly_reports_status"),
        CheckConstraint(f"gross_revenue_units >= 0 AND gross_revenue_units = trunc(gross_revenue_units) AND gross_revenue_units <= {MAX_UNITS}", name="ck_monthly_reports_gross"),
        CheckConstraint(f"agreed_expenses_units >= 0 AND agreed_expenses_units = trunc(agreed_expenses_units) AND agreed_expenses_units <= {MAX_UNITS}", name="ck_monthly_reports_expenses"),
        CheckConstraint(f"net_profit_units >= 0 AND net_profit_units = trunc(net_profit_units) AND net_profit_units <= {MAX_UNITS}", name="ck_monthly_reports_net"),
        CheckConstraint("offered_share_bps BETWEEN 1 AND 10000", name="ck_monthly_reports_share_bps"),
        CheckConstraint("distribution_fee_bps BETWEEN 0 AND 10000", name="ck_monthly_reports_dist_fee_bps"),
        CheckConstraint(f"holder_pool_gross_units >= 0 AND holder_pool_gross_units = trunc(holder_pool_gross_units) AND holder_pool_gross_units <= {MAX_UNITS}", name="ck_monthly_reports_pool"),
        Index("ix_monthly_reports_offering_created", "offering_id", "created_at"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    offering_id = Column(String(36), ForeignKey("offering_auctions.offering_id", ondelete="RESTRICT"), nullable=False)
    creator_id = Column(String, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    period_month = Column(String(7), nullable=False)
    gross_revenue_units = Column(Numeric(), nullable=False)
    agreed_expenses_units = Column(Numeric(), nullable=False)
    net_profit_units = Column(Numeric(), nullable=False)
    offered_share_bps = Column(Integer, nullable=False)
    distribution_fee_bps = Column(Integer, nullable=False, default=200, server_default="200")
    holder_pool_gross_units = Column(Numeric(), nullable=False)
    evidence_summary = Column(Text, nullable=False)
    evidence_url = Column(String(500), nullable=True)
    status = Column(String(24), nullable=False, default="reported", server_default="reported")
    funding_journal_id = Column(String(36), ForeignKey("journals.id", ondelete="RESTRICT"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    funded_at = Column(DateTime(timezone=True), nullable=True)
    distributed_at = Column(DateTime(timezone=True), nullable=True)


class DistributionEntitlement(Base):
    __tablename__ = "distribution_entitlements"
    __table_args__ = (
        UniqueConstraint("report_id", "holder_id", name="uq_distribution_entitlements_report_holder"),
        CheckConstraint("status IN ('pending_funding', 'payable', 'held_ineligible', 'paid')", name="ck_distribution_entitlements_status"),
        CheckConstraint(f"snapshot_fractions >= 1 AND snapshot_fractions = trunc(snapshot_fractions) AND snapshot_fractions <= {MAX_UNITS}", name="ck_distribution_entitlements_fractions"),
        CheckConstraint(f"gross_entitlement_units >= 0 AND gross_entitlement_units = trunc(gross_entitlement_units) AND gross_entitlement_units <= {MAX_UNITS}", name="ck_distribution_entitlements_gross"),
        CheckConstraint(f"distribution_fee_units >= 0 AND distribution_fee_units = trunc(distribution_fee_units) AND distribution_fee_units <= {MAX_UNITS}", name="ck_distribution_entitlements_fee"),
        CheckConstraint(f"net_payout_units >= 0 AND net_payout_units = trunc(net_payout_units) AND net_payout_units <= {MAX_UNITS}", name="ck_distribution_entitlements_net"),
        Index("ix_distribution_entitlements_holder_status", "holder_id", "status"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    report_id = Column(String(36), ForeignKey("monthly_reports.id", ondelete="RESTRICT"), nullable=False)
    offering_id = Column(String(36), ForeignKey("offering_auctions.offering_id", ondelete="RESTRICT"), nullable=False)
    holder_id = Column(String, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    snapshot_fractions = Column(Numeric(), nullable=False)
    gross_entitlement_units = Column(Numeric(), nullable=False)
    distribution_fee_units = Column(Numeric(), nullable=False)
    net_payout_units = Column(Numeric(), nullable=False)
    status = Column(String(24), nullable=False, default="pending_funding", server_default="pending_funding")
    payout_journal_id = Column(String(36), ForeignKey("journals.id", ondelete="RESTRICT"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
