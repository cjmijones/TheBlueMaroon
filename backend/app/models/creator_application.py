from uuid import uuid4

from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint, func

from .base import Base


class CreatorApplication(Base):
    __tablename__ = "creator_applications"
    __table_args__ = (
        UniqueConstraint("applicant_id", name="uq_creator_applications_applicant"),
        CheckConstraint("applicant_type IN ('individual', 'business')", name="ck_creator_applications_type"),
        CheckConstraint("status IN ('draft', 'submitted', 'changes_requested', 'approved')", name="ck_creator_applications_status"),
        CheckConstraint("version >= 1", name="ck_creator_applications_version"),
        CheckConstraint("length(trim(display_name)) > 0", name="ck_creator_applications_name"),
        Index("ix_creator_applications_status_created", "status", "created_at", "id"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    applicant_id = Column(String, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    applicant_type = Column(String(16), nullable=False)
    display_name = Column(String(120), nullable=False)
    business_name = Column(String(200), nullable=True)
    representative_role = Column(String(200), nullable=True)
    creator_summary = Column(Text, nullable=False, default="", server_default="")
    audience_summary = Column(Text, nullable=False, default="", server_default="")
    sample_content_title = Column(String(200), nullable=False, default="", server_default="")
    sample_content_summary = Column(Text, nullable=False, default="", server_default="")
    rights_statement = Column(Text, nullable=False, default="", server_default="")
    content_reference = Column(String(2048), nullable=True)
    status = Column(String(24), nullable=False, default="draft", server_default="draft")
    version = Column(Integer, nullable=False, default=1, server_default="1")
    submitted_at = Column(DateTime(timezone=True), nullable=True)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    feedback = Column(Text, nullable=False, default="", server_default="")
    reviewer_id = Column(String, ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)
    review_notes = Column(Text, nullable=False, default="", server_default="")
    business_identity_notes = Column(Text, nullable=False, default="", server_default="")
    representative_authority_notes = Column(Text, nullable=False, default="", server_default="")
    content_rights_checked = Column(Boolean, nullable=False, default=False, server_default="false")
    business_identity_checked = Column(Boolean, nullable=False, default=False, server_default="false")
    representative_authority_checked = Column(Boolean, nullable=False, default=False, server_default="false")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class CreatorApplicationEvent(Base):
    __tablename__ = "creator_application_events"
    __table_args__ = (
        UniqueConstraint("application_id", "version", name="uq_creator_application_events_version"),
        CheckConstraint("event_type IN ('submitted', 'approved', 'changes_requested')", name="ck_creator_application_events_type"),
        Index("ix_creator_application_events_application", "application_id", "version"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    application_id = Column(String(36), ForeignKey("creator_applications.id", ondelete="RESTRICT"), nullable=False)
    actor_id = Column(String, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    event_type = Column(String(24), nullable=False)
    version = Column(Integer, nullable=False)
    snapshot = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
