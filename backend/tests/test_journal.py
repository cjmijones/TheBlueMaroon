import asyncio
from decimal import Decimal

import pytest

from app.models.journal import MAX_UNITS
from app.services.journal import advisory_key, canonical_hash, post_journal, validate_entries, validate_text


@pytest.mark.parametrize("entries", [
    [], [("a", 1)], [("a", 1)] * 1001, [("a", 1), ("a", -1)],
    [("a", True), ("b", -1)], [("a", 1.0), ("b", -1)], [("a", Decimal("1")), ("b", -1)],
    [("a", 0), ("b", 1)], [("a", MAX_UNITS + 1), ("b", -1)],
    [("a", -MAX_UNITS - 1), ("b", 1)], [(" ", 1), ("b", -1)],
    [("a" * 129, 1), ("b", -1)], [("a\x00", 1), ("b", -1)],
    [("a", 1, 2), ("b", -1)],
])
def test_reject_invalid_entries(entries):
    with pytest.raises(ValueError):
        validate_entries(entries)


def test_bounds_and_canonical_account_order():
    assert validate_entries([("b", -MAX_UNITS), ("a", MAX_UNITS)]) == [("a", MAX_UNITS), ("b", -MAX_UNITS)]
    entries = [(str(index), 1) for index in range(1000)]
    assert len(validate_entries(entries)) == 1000


def test_hash_binds_asset_identity_decimals_and_economic_inputs():
    entries = [{"account_id": "a", "asset_id": "usd", "decimals": 6, "units": "1"}]
    original = canonical_hash("transfer", "source", entries)
    assert len(original) == 64
    for changed in [
        {"account_id": "b", "asset_id": "usd", "decimals": 6, "units": "1"},
        {"account_id": "a", "asset_id": "eur", "decimals": 6, "units": "1"},
        {"account_id": "a", "asset_id": "usd", "decimals": 18, "units": "1"},
        {"account_id": "a", "asset_id": "usd", "decimals": 6, "units": "2"},
    ]:
        assert canonical_hash("transfer", "source", [changed]) != original
    assert canonical_hash("other", "source", entries) != original
    assert canonical_hash("transfer", "other", entries) != original
    assert advisory_key("key") == advisory_key("key")
    assert -(2**63) <= advisory_key("key") < 2**63


@pytest.mark.parametrize("value", [None, "", " ", "x" * 129, "x\x00y", "\ud800"])
def test_event_keys_require_bounded_safe_text(value):
    with pytest.raises(ValueError):
        validate_text(value, "event key", 128)


def test_invalid_post_is_rejected_before_database_access():
    class UntouchedSession:
        async def execute(self, *args):
            raise AssertionError("invalid input reached the database")

    with pytest.raises(ValueError):
        asyncio.run(post_journal(UntouchedSession(), event_key="key", event_type="kind", reference="ref", entries=[("a", True), ("b", -1)]))
    with pytest.raises(ValueError):
        asyncio.run(post_journal(UntouchedSession(), event_key="key", event_type="kind", reference=" ", entries=[("a", 1), ("b", -1)]))
