from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auction import AuctionBidRecord, OfferingAuction
from app.models.auditEvent import AuditEvent
from app.models.journal import MAX_UNITS
from app.models.offering_publication import OfferingPublication
from app.models.servicing import DistributionEntitlement, MonthlyReport
from app.models.verification import UserVerification
from app.models.wallet import Wallet
from app.services.auctions import ensure_asset_and_accounts, units_to_amount
from app.services.journal import post_journal


def nonneg_amount_to_units(value: str | Decimal, decimals: int) -> int:
    try:
        dec = Decimal(str(value).strip())
    except InvalidOperation:
        raise HTTPException(status_code=422, detail="Invalid decimal amount") from None
    if not dec.is_finite() or dec < 0:
        raise HTTPException(status_code=422, detail="Amount must be non-negative")
    scaled = dec * (Decimal(10) ** decimals)
    if scaled != scaled.to_integral_value():
        raise HTTPException(status_code=422, detail=f"Amount exceeds supported precision of {decimals} decimals")
    units = int(scaled)
    if units < 0 or units > MAX_UNITS:
        raise HTTPException(status_code=422, detail="Amount is out of bounds")
    return units


def compute_monthly_entitlements(
    *,
    gross_revenue_units: int,
    agreed_expenses_units: int,
    offered_share_bps: int,
    fraction_supply: int,
    distribution_fee_bps: int,
    holdings_by_holder: dict[str, int],
) -> tuple[int, int, list[tuple[str, int, int, int, int]]]:
    net_profit = max(0, gross_revenue_units - agreed_expenses_units)
    results: list[tuple[str, int, int, int, int]] = []
    pool_gross = 0
    for holder_id in sorted(holdings_by_holder):
        fractions = holdings_by_holder[holder_id]
        if fractions <= 0:
            continue
        gross = (net_profit * offered_share_bps * fractions) // (10_000 * fraction_supply)
        fee = (gross * distribution_fee_bps) // 10_000
        net_payout = gross - fee
        pool_gross += gross
        results.append((holder_id, fractions, gross, fee, net_payout))
    return net_profit, pool_gross, results


def creator_distribution_source(asset_id: str) -> str:
    return f"external:distribution:{asset_id}"[:128]


def servicing_fee_account(offering_id: str) -> str:
    return f"servicing:{offering_id}:dist_fee"[:128]


def holder_payable_account(offering_id: str, holder_id: str) -> str:
    return f"servicing:{offering_id}:payable:{holder_id}"[:128]


def holder_held_account(offering_id: str, holder_id: str) -> str:
    return f"servicing:{offering_id}:held:{holder_id}"[:128]


def holder_settled_account(offering_id: str, holder_id: str) -> str:
    return f"servicing:{offering_id}:settled:{holder_id}"[:128]


async def is_holder_payout_eligible(db: AsyncSession, holder_id: str) -> bool:
    verification = await db.get(UserVerification, holder_id, populate_existing=True)
    if not verification or verification.aml_status != "clear" or not verification.id_verified_at:
        return False
    wallet = (await db.execute(select(Wallet.address).where(Wallet.user_id == holder_id).limit(1))).scalar_one_or_none()
    return wallet is not None


async def submit_monthly_report(
    db: AsyncSession,
    *,
    auction: OfferingAuction,
    publication: OfferingPublication,
    actor_id: str,
    period_month: str,
    gross_revenue: str,
    agreed_expenses: str,
    distribution_fee_bps: int,
    evidence_summary: str,
    evidence_url: str | None,
) -> tuple[MonthlyReport, list[DistributionEntitlement]]:
    if auction.status != "closed_funded":
        raise HTTPException(status_code=409, detail="Monthly reports require a funded offering")
    existing = (
        await db.execute(
            select(MonthlyReport.id).where(
                MonthlyReport.offering_id == auction.offering_id,
                MonthlyReport.period_month == period_month,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail="A report for this month already exists")

    decimals = int(auction.payment_decimals)
    gross_units = nonneg_amount_to_units(gross_revenue, decimals)
    expense_units = nonneg_amount_to_units(agreed_expenses, decimals)
    offered_share_bps = int(publication.terms["revenue_share_bps"])
    fraction_supply = int(auction.fraction_supply)

    rows = (
        await db.execute(
            select(AuctionBidRecord.bidder_id, func.coalesce(func.sum(AuctionBidRecord.allocated_quantity), 0))
            .where(
                AuctionBidRecord.offering_id == auction.offering_id,
                AuctionBidRecord.status == "allocated",
                AuctionBidRecord.allocated_quantity > 0,
            )
            .group_by(AuctionBidRecord.bidder_id)
        )
    ).all()
    holdings = {bidder_id: int(qty) for bidder_id, qty in rows if int(qty) > 0}
    net_profit, pool_gross, computed = compute_monthly_entitlements(
        gross_revenue_units=gross_units,
        agreed_expenses_units=expense_units,
        offered_share_bps=offered_share_bps,
        fraction_supply=fraction_supply,
        distribution_fee_bps=distribution_fee_bps,
        holdings_by_holder=holdings,
    )

    now = datetime.now(timezone.utc)
    report_id = str(uuid4())
    status = "zero_profit" if pool_gross == 0 else "reported"
    report = MonthlyReport(
        id=report_id,
        offering_id=auction.offering_id,
        creator_id=auction.creator_id,
        period_month=period_month,
        gross_revenue_units=gross_units,
        agreed_expenses_units=expense_units,
        net_profit_units=net_profit,
        offered_share_bps=offered_share_bps,
        distribution_fee_bps=distribution_fee_bps,
        holder_pool_gross_units=pool_gross,
        evidence_summary=evidence_summary,
        evidence_url=evidence_url,
        status=status,
        created_at=now,
    )
    db.add(report)
    await db.flush()

    entitlements: list[DistributionEntitlement] = []
    for holder_id, fractions, gross, fee, net_payout in computed:
        if gross <= 0:
            continue
        ent = DistributionEntitlement(
            id=str(uuid4()),
            report_id=report_id,
            offering_id=auction.offering_id,
            holder_id=holder_id,
            snapshot_fractions=fractions,
            gross_entitlement_units=gross,
            distribution_fee_units=fee,
            net_payout_units=net_payout,
            status="pending_funding",
            created_at=now,
            updated_at=now,
        )
        entitlements.append(ent)
    if entitlements:
        db.add_all(entitlements)
    db.add(
        AuditEvent(
            user_id=actor_id,
            action="servicing.report_submitted",
            audit_event_metadata={
                "offering_id": auction.offering_id,
                "report_id": report_id,
                "period_month": period_month,
                "net_profit_units": str(net_profit),
                "holder_pool_gross_units": str(pool_gross),
            },
        )
    )
    await db.flush()
    return report, entitlements


async def fund_monthly_distribution(
    db: AsyncSession,
    *,
    auction: OfferingAuction,
    report: MonthlyReport,
    actor_id: str,
) -> tuple[MonthlyReport, list[DistributionEntitlement]]:
    if report.status != "reported":
        raise HTTPException(status_code=409, detail="Report is not awaiting funding")
    entitlements = list(
        (
            await db.execute(
                select(DistributionEntitlement)
                .where(DistributionEntitlement.report_id == report.id)
                .order_by(DistributionEntitlement.holder_id.asc())
                .with_for_update()
            )
        )
        .scalars()
        .all()
    )
    total_gross = sum(int(item.gross_entitlement_units) for item in entitlements)
    if total_gross <= 0:
        raise HTTPException(status_code=409, detail="No positive holder entitlements to fund")

    src = creator_distribution_source(auction.payment_asset_id)
    fee_acct = servicing_fee_account(auction.offering_id)
    entries: list[tuple[str, int]] = [(src, -total_gross)]
    total_fee = 0
    now = datetime.now(timezone.utc)
    for ent in entitlements:
        eligible = await is_holder_payout_eligible(db, ent.holder_id)
        ent.status = "payable" if eligible else "held_ineligible"
        ent.updated_at = now
        total_fee += int(ent.distribution_fee_units)
        net = int(ent.net_payout_units)
        if net > 0:
            acct = holder_payable_account(auction.offering_id, ent.holder_id) if eligible else holder_held_account(auction.offering_id, ent.holder_id)
            entries.append((acct, net))
    if total_fee > 0:
        entries.append((fee_acct, total_fee))

    await ensure_asset_and_accounts(db, auction.payment_asset_id, int(auction.payment_decimals), [acct for acct, _ in entries])
    journal = await post_journal(
        db,
        event_key=f"servicing.fund:{report.id}",
        event_type="monthly_distribution_funded",
        reference=f"offering:{auction.offering_id}:period:{report.period_month}",
        entries=entries,
    )
    report.status = "funded"
    report.funding_journal_id = journal.id
    report.funded_at = now
    db.add(
        AuditEvent(
            user_id=actor_id,
            action="servicing.distribution_funded",
            audit_event_metadata={
                "offering_id": auction.offering_id,
                "report_id": report.id,
                "period_month": report.period_month,
                "total_gross_units": str(total_gross),
                "total_fee_units": str(total_fee),
            },
        )
    )
    await db.flush()
    return report, entitlements


async def claim_holder_entitlement(
    db: AsyncSession,
    *,
    auction: OfferingAuction,
    report: MonthlyReport,
    entitlement: DistributionEntitlement,
    holder_id: str,
) -> DistributionEntitlement:
    if entitlement.holder_id != holder_id:
        raise HTTPException(status_code=404, detail="Entitlement not found")
    if entitlement.status == "paid":
        raise HTTPException(status_code=409, detail="Entitlement has already been paid")
    if entitlement.status == "pending_funding":
        raise HTTPException(status_code=409, detail="Distribution has not been funded by the creator yet")
    if not await is_holder_payout_eligible(db, holder_id):
        raise HTTPException(status_code=403, detail="Current identity verification and a linked wallet are required to claim payouts")

    net = int(entitlement.net_payout_units)
    source_acct = (
        holder_payable_account(auction.offering_id, holder_id)
        if entitlement.status == "payable"
        else holder_held_account(auction.offering_id, holder_id)
    )
    dest_acct = holder_settled_account(auction.offering_id, holder_id)
    journal_id = None
    if net > 0:
        await ensure_asset_and_accounts(db, auction.payment_asset_id, int(auction.payment_decimals), [source_acct, dest_acct])
        journal = await post_journal(
            db,
            event_key=f"servicing.payout:{entitlement.id}",
            event_type="monthly_distribution_payout",
            reference=f"offering:{auction.offering_id}:period:{report.period_month}:holder:{holder_id}",
            entries=[(source_acct, -net), (dest_acct, net)],
        )
        journal_id = journal.id

    now = datetime.now(timezone.utc)
    entitlement.status = "paid"
    entitlement.payout_journal_id = journal_id
    entitlement.updated_at = now
    db.add(
        AuditEvent(
            user_id=holder_id,
            action="servicing.payout_claimed",
            audit_event_metadata={
                "offering_id": auction.offering_id,
                "report_id": report.id,
                "entitlement_id": entitlement.id,
                "net_payout_units": str(net),
            },
        )
    )
    await db.flush()

    unpaid = (
        await db.execute(
            select(func.count())
            .select_from(DistributionEntitlement)
            .where(DistributionEntitlement.report_id == report.id, DistributionEntitlement.status != "paid")
        )
    ).scalar_one()
    if unpaid == 0 and report.status == "funded":
        report.status = "distributed"
        report.distributed_at = now
        await db.flush()
    return entitlement
