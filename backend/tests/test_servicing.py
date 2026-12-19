import asyncio
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.schemas.servicing import MonthlyReportCreate
from app.services import servicing


def test_monthly_report_schema_validation():
    valid = MonthlyReportCreate(
        period_month="2026-12",
        gross_revenue="1000.50",
        agreed_expenses="200.25",
        distribution_fee_bps=200,
        evidence_summary="YouTube AdSense December statement",
        evidence_url="https://example.com/report",
    )
    assert valid.period_month == "2026-12"
    with pytest.raises(ValidationError):
        MonthlyReportCreate(
            period_month="2026-13",
            gross_revenue="100",
            agreed_expenses="0",
            evidence_summary="summary",
        )
    with pytest.raises(ValidationError):
        MonthlyReportCreate(
            period_month="2026-12",
            gross_revenue="-5",
            agreed_expenses="0",
            evidence_summary="summary",
        )
    with pytest.raises(ValidationError):
        MonthlyReportCreate(
            period_month="2026-12",
            gross_revenue="100",
            agreed_expenses="0",
            evidence_summary="summary",
            evidence_url="javascript:alert(1)",
        )


def test_compute_monthly_entitlements_enforces_no_loss_carryforward_and_fixed_rights():
    net_loss, pool_loss, ents_loss = servicing.compute_monthly_entitlements(
        gross_revenue_units=500,
        agreed_expenses_units=800,
        offered_share_bps=2000,
        fraction_supply=100,
        distribution_fee_bps=200,
        holdings_by_holder={"h1": 50},
    )
    assert net_loss == 0
    assert pool_loss == 0
    assert ents_loss == [("h1", 50, 0, 0, 0)]

    net, pool, ents = servicing.compute_monthly_entitlements(
        gross_revenue_units=100_000,
        agreed_expenses_units=20_000,
        offered_share_bps=2500,
        fraction_supply=100,
        distribution_fee_bps=200,
        holdings_by_holder={"h1": 40, "h2": 20},
    )
    assert net == 80_000
    assert pool == 12_000
    assert ents == [
        ("h1", 40, 8_000, 160, 7_840),
        ("h2", 20, 4_000, 80, 3_920),
    ]


class FakeResult:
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
    def __init__(self, values):
        self.values = list(values)
        self.added = []

    async def execute(self, stmt):
        return FakeResult(self.values.pop(0))

    def add(self, obj):
        self.added.append(obj)

    def add_all(self, objs):
        self.added.extend(objs)

    async def flush(self):
        return None


def test_fund_distribution_holds_ineligible_and_claim_prevents_double_payout(monkeypatch):
    posted = []

    async def fake_ensure(*args, **kwargs):
        return None

    async def fake_post(db, **kwargs):
        posted.append(kwargs)
        return SimpleNamespace(id=f"journal-{len(posted)}")

    eligibility = {"h1": True, "h2": False}

    async def fake_eligible(db, holder_id):
        return eligibility[holder_id]

    monkeypatch.setattr(servicing, "ensure_asset_and_accounts", fake_ensure)
    monkeypatch.setattr(servicing, "post_journal", fake_post)
    monkeypatch.setattr(servicing, "is_holder_payout_eligible", fake_eligible)

    offering_id = str(uuid4())
    auction = SimpleNamespace(offering_id=offering_id, payment_asset_id="offering:usdc:d6", payment_decimals=6)
    report = SimpleNamespace(id="rep-1", offering_id=offering_id, period_month="2026-12", status="reported", funding_journal_id=None, funded_at=None, distributed_at=None)
    ent1 = SimpleNamespace(id="e1", report_id="rep-1", offering_id=offering_id, holder_id="h1", gross_entitlement_units=8000, distribution_fee_units=160, net_payout_units=7840, status="pending_funding", payout_journal_id=None, updated_at=None)
    ent2 = SimpleNamespace(id="e2", report_id="rep-1", offering_id=offering_id, holder_id="h2", gross_entitlement_units=4000, distribution_fee_units=80, net_payout_units=3920, status="pending_funding", payout_journal_id=None, updated_at=None)

    db = FakeDB([[ent1, ent2]])
    asyncio.run(servicing.fund_monthly_distribution(db, auction=auction, report=report, actor_id="creator-1"))
    assert report.status == "funded"
    assert ent1.status == "payable"
    assert ent2.status == "held_ineligible"
    assert sum(units for _, units in posted[0]["entries"]) == 0

    with pytest.raises(HTTPException) as exc:
        asyncio.run(servicing.claim_holder_entitlement(FakeDB([1]), auction=auction, report=report, entitlement=ent2, holder_id="h2"))
    assert exc.value.status_code == 403

    eligibility["h2"] = True
    asyncio.run(servicing.claim_holder_entitlement(FakeDB([1]), auction=auction, report=report, entitlement=ent1, holder_id="h1"))
    assert ent1.status == "paid"
    assert report.status == "funded"

    with pytest.raises(HTTPException) as exc:
        asyncio.run(servicing.claim_holder_entitlement(FakeDB([1]), auction=auction, report=report, entitlement=ent1, holder_id="h1"))
    assert exc.value.status_code == 409

    asyncio.run(servicing.claim_holder_entitlement(FakeDB([0]), auction=auction, report=report, entitlement=ent2, holder_id="h2"))
    assert ent2.status == "paid"
    assert report.status == "distributed"
    assert sum(units for _, units in posted[1]["entries"]) == 0
    assert sum(units for _, units in posted[2]["entries"]) == 0
