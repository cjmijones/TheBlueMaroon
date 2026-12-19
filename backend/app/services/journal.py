import hashlib
import json
from uuid import uuid4

from sqlalchemy import BigInteger, func, literal, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.journal import Account, Asset, Journal, JournalEntry, MAX_UNITS


class JournalConflictError(ValueError):
    pass


class JournalIsolationError(ValueError):
    pass


def validate_text(value, name, maximum, *, allow_blank=False):
    if not isinstance(value, str) or len(value) > maximum or (not allow_blank and not value.strip()) or "\x00" in value:
        raise ValueError(f"invalid {name}")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError(f"invalid {name}") from None
    return value


def validate_entries(entries):
    if not isinstance(entries, (list, tuple)) or not 2 <= len(entries) <= 1000:
        raise ValueError("journal requires between 2 and 1000 entries")
    cleaned = []
    seen = set()
    for entry in entries:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            raise ValueError("each entry requires an account and integer units")
        account_id, units = entry
        validate_text(account_id, "account id", 128)
        if account_id in seen:
            raise ValueError("journal account entries must be distinct")
        if type(units) is not int or units == 0 or abs(units) > MAX_UNITS:
            raise ValueError("entry units must be a nonzero bounded integer")
        seen.add(account_id)
        cleaned.append((account_id, units))
    return sorted(cleaned)


def canonical_hash(event_type, reference, entries):
    payload = {"event_type": event_type, "reference": reference, "entries": entries}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def advisory_key(event_key):
    return int.from_bytes(hashlib.sha256(event_key.encode("utf-8")).digest()[:8], byteorder="big", signed=True)


async def post_journal(db: AsyncSession, *, event_key: str, event_type: str, reference: str, entries: list[tuple[str, int]]) -> Journal:
    validate_text(event_key, "event key", 128)
    validate_text(event_type, "event type", 64)
    validate_text(reference, "reference", 200)
    entries = validate_entries(entries)
    with db.no_autoflush:
        isolation = (await db.execute(text("SHOW transaction_isolation"))).scalar_one()
    if isolation.lower() != "read committed":
        raise JournalIsolationError("journal posting requires READ COMMITTED transaction isolation")
    await db.execute(select(func.pg_advisory_xact_lock(literal(advisory_key(event_key), type_=BigInteger))))
    existing = (await db.execute(select(Journal).where(Journal.event_key == event_key).execution_options(populate_existing=True))).scalar_one_or_none()
    rows = (await db.execute(select(Account.id, Account.asset_id, Asset.decimals).join(Asset, Asset.id == Account.asset_id).where(Account.id.in_([account for account, _ in entries])))).all()
    assets_by_account = {account_id: (asset_id, decimals) for account_id, asset_id, decimals in rows}
    if len(assets_by_account) != len(entries):
        if existing is not None:
            raise JournalConflictError("event key already belongs to different journal content")
        raise ValueError("all journal accounts must already exist")
    canonical_entries = [{"account_id": account_id, "asset_id": assets_by_account[account_id][0], "decimals": assets_by_account[account_id][1], "units": str(units)} for account_id, units in entries]
    digest = canonical_hash(event_type, reference, canonical_entries)
    if existing is not None:
        if not existing.sealed:
            raise JournalConflictError("event key is not sealed")
        stored_rows = (await db.execute(select(JournalEntry.account_id, JournalEntry.units, Account.asset_id, Asset.decimals)
            .join(Account, Account.id == JournalEntry.account_id).join(Asset, Asset.id == Account.asset_id)
            .where(JournalEntry.journal_id == existing.id))).all()
        stored_rows = sorted(stored_rows, key=lambda row: row.account_id)
        stored_entries = [{"account_id": account_id, "asset_id": asset_id, "decimals": decimals, "units": str(int(units))} for account_id, units, asset_id, decimals in stored_rows]
        stored_digest = canonical_hash(existing.event_type, existing.reference, stored_entries)
        if existing.request_hash != digest or existing.request_hash != stored_digest:
            raise JournalConflictError("event key already belongs to different journal content")
        return existing
    totals = {}
    for account_id, units in entries:
        asset_id = assets_by_account[account_id][0]
        totals[asset_id] = totals.get(asset_id, 0) + units
    if any(total != 0 for total in totals.values()):
        raise ValueError("journal must balance separately for each asset")
    journal = Journal(id=str(uuid4()), event_key=event_key, event_type=event_type, reference=reference, request_hash=digest, sealed=False)
    db.add(journal)
    await db.flush()
    db.add_all([JournalEntry(journal_id=journal.id, account_id=account_id, units=units) for account_id, units in entries])
    await db.flush()
    journal.sealed = True
    await db.flush()
    return journal
