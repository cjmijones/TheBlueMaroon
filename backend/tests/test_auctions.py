import asyncio
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.api import routes_auctions
from app.schemas.auction import OpenAuctionRequest, PlaceBidRequest
from app.services import auctions


TERMS_HASH = "a" * 64
WALLET = "0x" + "1" * 40


def test_amount_and_unit_conversions_preserve_exact_decimals():
    assert auctions.amount_to_units("100.01", 6) == 100_010_000
    assert auctions.amount_to_units("1", 0) == 1
    assert auctions.units_to_amount(100_010_000, 6) == "100.01"
    assert auctions.units_to_amount(100_000_000, 6) == "100"
    assert auctions.units_to_amount(0, 6) == "0"
    assert auctions.units_to_amount(None, 6) is None

    with pytest.raises(HTTPException) as exc:
        auctions.amount_to_units("1.0000001", 6)
    assert exc.value.status_code == 422

    with pytest.raises(HTTPException):
        auctions.amount_to_units("0", 6)


def test_auction_schemas_enforce_strict_inputs():
    req = OpenAuctionRequest(fraction_supply=1000, payment_decimals=6, funding_fee_bps=250)
    assert req.fraction_supply == 1000
    with pytest.raises(ValidationError):
        OpenAuctionRequest(fraction_supply=True)
    with pytest.raises(ValidationError):
        OpenAuctionRequest(fraction_supply=100, funding_fee_bps=10001)

    bid = PlaceBidRequest(
        quantity=5,
        unit_price="12.50",
        wallet_address="0x" + "A" * 40,
        accepted_terms_hash=TERMS_HASH,
    )
    assert bid.wallet_address == "0x" + "a" * 40
    with pytest.raises(ValidationError):
        PlaceBidRequest(quantity=0, unit_price="1", wallet_address=WALLET, accepted_terms_hash=TERMS_HASH)
    with pytest.raises(ValidationError):
        PlaceBidRequest(quantity=1, unit_price="-2", wallet_address=WALLET, accepted_terms_hash=TERMS_HASH)
    with pytest.raises(ValidationError):
        PlaceBidRequest(quantity=1, unit_price="1", wallet_address=WALLET, accepted_terms_hash="not-a-hash")


def test_build_close_journal_entries_balances_on_funded_and_failed_outcomes():
    offering_id = str(uuid4())
    entries, gross, fee, net = auctions.build_close_journal_entries(
        offering_id=offering_id,
        target_met=True,
        allocations=[
            ("buyer-1", 900, 1200, 300),
            ("buyer-1", 100, 200, 100),
            ("buyer-2", 600, 600, 0),
        ],
        funding_fee_bps=250,
    )
    assert gross == 1600
    assert fee == 40
    assert net == 1560
    assert sum(units for _, units in entries) == 0
    by_acct = dict(entries)
    assert by_acct[auctions.escrow_account(offering_id)] == -2000
    assert by_acct[auctions.creator_payable_account(offering_id)] == 1560
    assert by_acct[auctions.platform_fee_account(offering_id)] == 40
    assert by_acct[auctions.buyer_refund_account(offering_id, "buyer-1")] == 400
    assert auctions.buyer_refund_account(offering_id, "buyer-2") not in by_acct

    fail_entries, fail_gross, fail_fee, fail_net = auctions.build_close_journal_entries(
        offering_id=offering_id,
        target_met=False,
        allocations=[("buyer-1", 900, 1200, 300), ("buyer-2", 600, 600, 0)],
        funding_fee_bps=250,
    )
    assert (fail_gross, fail_fee, fail_net) == (0, 0, 0)
    assert sum(units for _, units in fail_entries) == 0
    fail_map = dict(fail_entries)
    assert fail_map[auctions.escrow_account(offering_id)] == -1800
    assert fail_map[auctions.buyer_refund_account(offering_id, "buyer-1")] == 1200
    assert fail_map[auctions.buyer_refund_account(offering_id, "buyer-2")] == 600


class FakeScalarResult:
    def __init__(self, value):
        self._value = value

    def scalar_one(self):
        return self._value

    def scalar_one_or_none(self):
        return self._value

    def scalars(self):
        return self

    def all(self):
        return self._value


class FakeDB:
    def __init__(self, execute_values=None):
        self.execute_values = list(execute_values or [])
        self.added = []
        self.flushed = 0

    async def execute(self, stmt):
        return FakeScalarResult(self.execute_values.pop(0))

    def add(self, obj):
        self.added.append(obj)

    def add_all(self, objs):
        self.added.extend(objs)

    async def flush(self):
        self.flushed += 1


def _open_auction():
    return SimpleNamespace(
        offering_id=str(uuid4()),
        creator_id="creator-1",
        status="open",
        fraction_supply=8,
        payment_asset_id="offering:usdc:d0",
        payment_asset_label="USDC",
        payment_decimals=0,
        min_target_units=12,
        max_raise_units=16,
        funding_fee_bps=500,
        funding_deadline=datetime.now(timezone.utc) + timedelta(hours=2),
        terms_hash=TERMS_HASH,
        next_priority=0,
        target_reached_at=None,
        closed_at=None,
        gross_accepted_units=None,
        platform_fee_units=None,
        creator_net_proceeds_units=None,
        remaining_fractions=None,
        close_journal_id=None,
        version=1,
    )


def test_place_bid_enforces_rules_and_posts_hold_journal(monkeypatch):
    posted = []

    async def fake_ensure(*args, **kwargs):
        return None

    async def fake_post_journal(db, **kwargs):
        posted.append(kwargs)
        return SimpleNamespace(id=str(uuid4()))

    monkeypatch.setattr(auctions, "ensure_asset_and_accounts", fake_ensure)
    monkeypatch.setattr(auctions, "post_journal", fake_post_journal)

    auction = _open_auction()
    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            auctions.place_auction_bid(
                FakeDB([0]),
                auction=auction,
                bidder_id="creator-1",
                wallet_address=WALLET,
                accepted_terms_hash=TERMS_HASH,
                quantity=2,
                unit_price="3",
                funding_reference=None,
            )
        )
    assert exc.value.status_code == 403

    with pytest.raises(HTTPException) as exc:
        asyncio.run(
            auctions.place_auction_bid(
                FakeDB([0]),
                auction=auction,
                bidder_id="buyer-1",
                wallet_address=WALLET,
                accepted_terms_hash="b" * 64,
                quantity=2,
                unit_price="3",
                funding_reference=None,
            )
        )
    assert exc.value.status_code == 409

    db = FakeDB([0])
    bid = asyncio.run(
        auctions.place_auction_bid(
            db,
            auction=auction,
            bidder_id="buyer-1",
            wallet_address=WALLET,
            accepted_terms_hash=TERMS_HASH,
            quantity=4,
            unit_price="3",
            funding_reference="ref-1",
        )
    )
    assert bid.priority == 0
    assert auction.next_priority == 1
    assert bid.secured_funds_units == 12
    assert bid.status == "active"
    assert bid.tokens_locked is True
    assert len(posted) == 1
    assert sum(units for _, units in posted[0]["entries"]) == 0


def test_close_auction_runs_pay_as_bid_allocation_and_posts_balanced_journal(monkeypatch):
    posted = []

    async def fake_ensure(*args, **kwargs):
        return None

    async def fake_post_journal(db, **kwargs):
        posted.append(kwargs)
        return SimpleNamespace(id="journal-close-1")

    monkeypatch.setattr(auctions, "ensure_asset_and_accounts", fake_ensure)
    monkeypatch.setattr(auctions, "post_journal", fake_post_journal)

    auction = _open_auction()
    bids = [
        SimpleNamespace(id="bid-a", bidder_id="buyer-a", quantity=4, unit_price_units=3, secured_funds_units=12, priority=0, status="active", allocated_quantity=None, accepted_principal_units=None, refund_due_units=None, tokens_locked=True, updated_at=None),
        SimpleNamespace(id="bid-b", bidder_id="buyer-b", quantity=2, unit_price_units=3, secured_funds_units=6, priority=1, status="active", allocated_quantity=None, accepted_principal_units=None, refund_due_units=None, tokens_locked=True, updated_at=None),
        SimpleNamespace(id="bid-c", bidder_id="buyer-c", quantity=2, unit_price_units=1, secured_funds_units=2, priority=2, status="active", allocated_quantity=None, accepted_principal_units=None, refund_due_units=None, tokens_locked=True, updated_at=None),
    ]
    db = FakeDB([bids])
    closed = asyncio.run(auctions.close_offering_auction(db, auction=auction, actor_id="creator-1"))
    assert closed.status == "closed_funded"
    assert closed.gross_accepted_units == 15
    assert closed.platform_fee_units == 0
    assert closed.creator_net_proceeds_units == 15
    assert closed.remaining_fractions == 3
    assert closed.close_journal_id == "journal-close-1"
    assert (bids[0].allocated_quantity, bids[0].accepted_principal_units, bids[0].refund_due_units, bids[0].status, bids[0].tokens_locked) == (3, 9, 3, "allocated", False)
    assert (bids[1].allocated_quantity, bids[1].accepted_principal_units, bids[1].refund_due_units, bids[1].status, bids[1].tokens_locked) == (2, 6, 0, "allocated", False)
    assert (bids[2].allocated_quantity, bids[2].accepted_principal_units, bids[2].refund_due_units, bids[2].status, bids[2].tokens_locked) == (0, 0, 2, "refund_due", False)
    assert len(posted) == 1
    assert sum(units for _, units in posted[0]["entries"]) == 0


def test_public_auction_returns_404_for_non_uuid():
    with pytest.raises(HTTPException) as exc:
        asyncio.run(routes_auctions.get_public_auction("not-a-uuid", db=None))
    assert exc.value.status_code == 404
