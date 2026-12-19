import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api import routes_admin, routes_auctions
from app.schemas.auction import ReplaceBidRequest
from app.services import auctions


TERMS_HASH = "b" * 64
WALLET = "0x" + "2" * 40


class FakeScalars:
    def __init__(self, items):
        self._items = items

    def all(self):
        return list(self._items)

    def first(self):
        return self._items[0] if self._items else None


class FakeResult:
    def __init__(self, rows=None, scalar_value=None):
        self._rows = rows if rows is not None else []
        self._scalar_value = scalar_value

    def all(self):
        return list(self._rows)

    def scalars(self):
        return FakeScalars(self._rows)

    def scalar_one(self):
        return self._scalar_value

    def scalar_one_or_none(self):
        return self._scalar_value


class FakeSession:
    def __init__(self, results=None):
        self._results = list(results or [])
        self.added = []

    def add(self, obj):
        self.added.append(obj)

    def add_all(self, objs):
        self.added.extend(objs)

    async def flush(self):
        return None

    async def execute(self, _stmt):
        if self._results:
            return self._results.pop(0)
        return FakeResult(scalar_value=0)


def test_replace_bid_schema_validation():
    req = ReplaceBidRequest(quantity=10, unit_price="2.5", wallet_address="0x" + "A" * 40)
    assert req.quantity == 10
    assert req.wallet_address == "0x" + "a" * 40
    with pytest.raises(ValidationError):
        ReplaceBidRequest(quantity=0, unit_price="1")
    with pytest.raises(ValidationError):
        ReplaceBidRequest(quantity=1, unit_price="-1")


def test_replace_auction_bid_atomically_cancels_and_replaces_with_fresh_priority(monkeypatch):
    journals_posted = []

    async def fake_ensure(_db, _asset_id, _decimals, _accounts):
        return None

    async def fake_post_journal(_db, *, event_key, event_type, reference, entries):
        assert sum(units for _, units in entries) == 0
        jid = str(uuid4())
        journals_posted.append((event_key, event_type, reference, entries))
        return SimpleNamespace(id=jid)

    monkeypatch.setattr(auctions, "ensure_asset_and_accounts", fake_ensure)
    monkeypatch.setattr(auctions, "post_journal", fake_post_journal)

    offering_id = str(uuid4())
    auction = SimpleNamespace(
        offering_id=offering_id,
        creator_id="creator-1",
        status="open",
        payment_asset_id="offering:usdc:d6",
        payment_asset_label="USDC",
        payment_decimals=6,
        terms_hash=TERMS_HASH,
        funding_deadline=datetime.now(timezone.utc) + timedelta(days=2),
        next_priority=4,
        version=2,
    )
    old_bid = SimpleNamespace(
        id=str(uuid4()),
        offering_id=offering_id,
        bidder_id="buyer-1",
        wallet_address=WALLET,
        accepted_terms_hash=TERMS_HASH,
        quantity=5,
        unit_price_units=10_000_000,
        secured_funds_units=50_000_000,
        priority=1,
        status="active",
        allocated_quantity=None,
        accepted_principal_units=None,
        refund_due_units=None,
        cancel_journal_id=None,
        updated_at=None,
    )

    db = FakeSession(results=[FakeResult(scalar_value=1)])
    new_bid = asyncio.run(
        auctions.replace_auction_bid(
            db,
            auction=auction,
            bid=old_bid,
            bidder_id="buyer-1",
            quantity=8,
            unit_price="12.5",
            wallet_address=WALLET,
            funding_reference=None,
        )
    )

    assert old_bid.status == "cancelled"
    assert old_bid.refund_due_units == 50_000_000
    assert new_bid.status == "active"
    assert new_bid.quantity == 8
    assert new_bid.unit_price_units == 12_500_000
    assert new_bid.secured_funds_units == 100_000_000
    assert new_bid.priority == 4
    assert auction.next_priority == 5
    assert [item[1] for item in journals_posted] == ["auction_bid_cancel", "auction_bid_hold"]

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            auctions.replace_auction_bid(
                db,
                auction=auction,
                bid=old_bid,
                bidder_id="buyer-1",
                quantity=2,
                unit_price="10",
                wallet_address=WALLET,
                funding_reference=None,
            )
        )
    assert exc.value.status_code == 409


def test_my_funding_summary_aggregates_bids_and_entitlements_by_asset():
    auction = SimpleNamespace(payment_asset_label="USDC", payment_decimals=6)
    bid_rows = [
        (SimpleNamespace(status="active", secured_funds_units=25_000_000, accepted_principal_units=None, allocated_quantity=None, refund_due_units=None), auction),
        (SimpleNamespace(status="allocated", secured_funds_units=100_000_000, accepted_principal_units=80_000_000, allocated_quantity=10, refund_due_units=20_000_000), auction),
        (SimpleNamespace(status="cancelled", secured_funds_units=15_000_000, accepted_principal_units=0, allocated_quantity=0, refund_due_units=15_000_000), auction),
    ]
    entitlement_rows = [
        (SimpleNamespace(status="payable", net_payout_units=4_500_000), auction),
        (SimpleNamespace(status="held_ineligible", net_payout_units=1_250_000), auction),
        (SimpleNamespace(status="paid", net_payout_units=7_000_000), auction),
    ]
    db = FakeSession(results=[FakeResult(rows=bid_rows), FakeResult(rows=entitlement_rows)])
    user = SimpleNamespace(id="buyer-1")

    res = asyncio.run(routes_auctions.my_funding_summary(db=db, user=user))
    assert len(res.by_asset) == 1
    item = res.by_asset[0]
    assert item.payment_asset_label == "USDC"
    assert item.active_held == "25"
    assert item.allocated_principal == "80"
    assert item.refund_due == "35"
    assert item.allocated_fractions == 10
    assert item.claimable_payouts == "4.5"
    assert item.held_ineligible_payouts == "1.25"
    assert item.claimed_payouts == "7"


def test_admin_operations_and_journals_endpoints_verify_balance():
    now = datetime.now(timezone.utc)
    offering_id = str(uuid4())
    pub = SimpleNamespace(
        id=offering_id,
        creator_id="creator-1",
        public_creator_name="Studio Alpha",
        published_at=now,
        terms={"title": "Pilot Doc", "funding_target": "100", "funding_maximum": "500", "proposed_payment_asset": "USDC"},
    )
    auction = SimpleNamespace(
        offering_id=offering_id,
        status="closed_funded",
        fraction_supply=1000,
        payment_asset_label="USDC",
        payment_decimals=6,
        gross_accepted_units=200_000_000,
        platform_fee_units=5_000_000,
        creator_net_proceeds_units=195_000_000,
    )
    ops_db = FakeSession(
        results=[
            FakeResult(rows=[pub]),
            FakeResult(rows=[auction]),
            FakeResult(rows=[]),
            FakeResult(rows=[(offering_id, 2)]),
            FakeResult(rows=[(offering_id, 1)]),
        ]
    )
    admin_user = SimpleNamespace(id="admin-1")
    ops = asyncio.run(routes_admin.list_admin_offering_operations(limit=25, offset=0, admin=admin_user, db=ops_db))
    assert len(ops["items"]) == 1
    row = ops["items"][0]
    assert row["title"] == "Pilot Doc"
    assert row["auction_status"] == "closed_funded"
    assert row["gross_accepted"] == "200"
    assert row["platform_fee"] == "5"
    assert row["creator_net_proceeds"] == "195"
    assert row["monthly_report_count"] == 2
    assert row["held_ineligible_entitlements"] == 1

    jid = str(uuid4())
    journal = SimpleNamespace(
        id=jid,
        event_key=f"auction.close:{offering_id}",
        event_type="auction_close_funded",
        reference=f"offering:{offering_id}",
        sealed=True,
        created_at=now,
    )
    entry_rows = [
        (SimpleNamespace(journal_id=jid, account_id=f"auction:{offering_id}:escrow", units=-200_000_000), "offering:usdc:d6", 6),
        (SimpleNamespace(journal_id=jid, account_id=f"auction:{offering_id}:creator_payable", units=195_000_000), "offering:usdc:d6", 6),
        (SimpleNamespace(journal_id=jid, account_id=f"auction:{offering_id}:platform_fee", units=5_000_000), "offering:usdc:d6", 6),
    ]
    j_db = FakeSession(results=[FakeResult(rows=[journal]), FakeResult(rows=entry_rows)])
    ledger = asyncio.run(routes_admin.list_admin_journals(event_type=None, limit=20, offset=0, admin=admin_user, db=j_db))
    assert len(ledger["items"]) == 1
    assert ledger["items"][0]["is_balanced"] is True
    assert len(ledger["items"][0]["entries"]) == 3
