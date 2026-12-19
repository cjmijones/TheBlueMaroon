from uuid import uuid4

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, Numeric, String, Text, func

from .base import Base


class OfferingDraft(Base):
    __tablename__ = "offering_drafts"
    __table_args__ = (
        CheckConstraint("status IN ('draft', 'published')", name="ck_offering_drafts_status"),
        CheckConstraint("version >= 1", name="ck_offering_drafts_version"),
        CheckConstraint("length(trim(title)) > 0", name="ck_offering_drafts_title"),
        CheckConstraint("revenue_share_bps IS NULL OR revenue_share_bps BETWEEN 1 AND 10000", name="ck_offering_drafts_share"),
        CheckConstraint("duration_months IS NULL OR duration_months > 0", name="ck_offering_drafts_duration"),
        CheckConstraint("funding_target IS NULL OR funding_target > 0", name="ck_offering_drafts_target"),
        CheckConstraint("funding_maximum IS NULL OR funding_maximum > 0", name="ck_offering_drafts_maximum"),
        CheckConstraint("funding_target IS NULL OR funding_maximum IS NULL OR funding_target <= funding_maximum", name="ck_offering_drafts_target_maximum"),
        Index("ix_offering_drafts_creator_created", "creator_id", "created_at", "id"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    creator_id = Column(String, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    status = Column(String(16), nullable=False, default="draft", server_default="draft")
    version = Column(Integer, nullable=False, default=1, server_default="1")
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False, default="", server_default="")
    content_reference = Column(String(2048), nullable=True)
    revenue_share_bps = Column(Integer, nullable=True)
    duration_months = Column(Integer, nullable=True)
    funding_target = Column(Numeric(36, 18), nullable=True)
    funding_maximum = Column(Numeric(36, 18), nullable=True)
    proposed_payment_asset = Column(String(32), nullable=True)
    funding_deadline = Column(DateTime(timezone=True), nullable=True)
    expense_policy = Column(Text, nullable=False, default="", server_default="")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
