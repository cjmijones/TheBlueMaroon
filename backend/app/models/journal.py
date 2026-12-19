from uuid import uuid4

from sqlalchemy import Boolean, CheckConstraint, Column, DateTime, ForeignKey, Integer, Numeric, String, UniqueConstraint, func

from .base import Base


MAX_UNITS = 10**78 - 1


class Asset(Base):
    __tablename__ = "journal_assets"
    __table_args__ = (
        CheckConstraint("length(trim(id)) > 0", name="ck_journal_assets_id"),
        CheckConstraint("decimals BETWEEN 0 AND 255", name="ck_journal_assets_decimals"),
    )

    id = Column(String(128), primary_key=True)
    decimals = Column(Integer, nullable=False)


class Account(Base):
    __tablename__ = "journal_accounts"
    __table_args__ = (CheckConstraint("length(trim(id)) > 0", name="ck_journal_accounts_id"),)

    id = Column(String(128), primary_key=True)
    asset_id = Column(String(128), ForeignKey("journal_assets.id", ondelete="RESTRICT"), nullable=False)


class Journal(Base):
    __tablename__ = "journals"
    __table_args__ = (
        UniqueConstraint("event_key", name="uq_journals_event_key"),
        CheckConstraint("id ~ '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'", name="ck_journals_id"),
        CheckConstraint("length(trim(event_key)) > 0", name="ck_journals_event_key"),
        CheckConstraint("length(trim(event_type)) > 0", name="ck_journals_event_type"),
        CheckConstraint("length(trim(reference)) > 0", name="ck_journals_reference"),
        CheckConstraint("request_hash ~ '^[0-9a-f]{64}$'", name="ck_journals_request_hash"),
    )

    id = Column(String(36), primary_key=True, default=lambda: str(uuid4()))
    event_key = Column(String(128), nullable=False)
    event_type = Column(String(64), nullable=False)
    reference = Column(String(200), nullable=False)
    request_hash = Column(String(64), nullable=False)
    sealed = Column(Boolean, nullable=False, default=False, server_default="false")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class JournalEntry(Base):
    __tablename__ = "journal_entries"
    __table_args__ = (
        CheckConstraint(
            f"units <> 0 AND units = trunc(units) AND units >= -{MAX_UNITS} AND units <= {MAX_UNITS}",
            name="ck_journal_entries_units",
        ),
    )

    journal_id = Column(String(36), ForeignKey("journals.id", ondelete="RESTRICT"), primary_key=True)
    account_id = Column(String(128), ForeignKey("journal_accounts.id", ondelete="RESTRICT"), primary_key=True)
    units = Column(Numeric(), nullable=False)
