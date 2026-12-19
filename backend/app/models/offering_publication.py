from uuid import uuid4

from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, JSON, String, func

from .base import Base


class OfferingPolicy(Base):
    __tablename__ = "offering_policies"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    version = Column(String(80), nullable=False, unique=True)
    rules = Column(JSON, nullable=False)
    created_by = Column(String, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class OfferingPolicyState(Base):
    __tablename__ = "offering_policy_state"
    __table_args__ = (CheckConstraint("id = 1", name="ck_offering_policy_state_singleton"),)

    id = Column(Integer, primary_key=True)
    active_policy_id = Column(String(36), ForeignKey("offering_policies.id", ondelete="RESTRICT"), nullable=True)


class OfferingPublication(Base):
    __tablename__ = "offering_publications"
    __table_args__ = (
        CheckConstraint("publication_status = 'published'", name="ck_offering_publications_status"),
        CheckConstraint("creator_type IN ('individual', 'business')", name="ck_offering_publications_creator_type"),
        Index("ix_offering_publications_published", "publication_status", "published_at", "id"),
    )

    id = Column(String(36), ForeignKey("offering_drafts.id", ondelete="RESTRICT"), primary_key=True)
    creator_id = Column(String, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    application_id = Column(String(36), ForeignKey("creator_applications.id", ondelete="RESTRICT"), nullable=False)
    approved_application_version = Column(Integer, nullable=False)
    wallet_address = Column(String(42), nullable=False)
    policy_id = Column(String(36), ForeignKey("offering_policies.id", ondelete="RESTRICT"), nullable=False)
    creator_type = Column(String(16), nullable=False)
    rules_snapshot = Column(JSON, nullable=False)
    terms = Column(JSON, nullable=False)
    terms_hash = Column(String(66), nullable=False)
    publication_status = Column(String(16), nullable=False, default="published", server_default="published")
    published_at = Column(DateTime(timezone=True), nullable=False)
