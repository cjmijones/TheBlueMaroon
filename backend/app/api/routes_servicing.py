from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes_auctions import parse_uuid_or_404
from app.api.routes_offering_publications import locked_role
from app.auth.deps import get_current_user, get_db
from app.models.auction import OfferingAuction
from app.models.offering_publication import OfferingPublication
from app.models.servicing import DistributionEntitlement, MonthlyReport
from app.models.user import User
from app.schemas.servicing import (
    EntitlementOut,
    MonthlyReportCreate,
    MonthlyReportOut,
    MonthlyReportsResponse,
    MyEntitlementsResponse,
)
from app.services.auctions import units_to_amount
from app.services.servicing import claim_holder_entitlement, fund_monthly_distribution, submit_monthly_report


router = APIRouter(tags=["monthly servicing"])


def serialize_report(
    report: MonthlyReport,
    auction: OfferingAuction,
    entitlement_count: int,
    offering_title: str | None = None,
) -> MonthlyReportOut:
    decimals = int(auction.payment_decimals)
    return MonthlyReportOut(
        id=report.id,
        offering_id=report.offering_id,
        offering_title=offering_title,
        period_month=report.period_month,
        payment_asset_label=auction.payment_asset_label,
        gross_revenue=units_to_amount(int(report.gross_revenue_units), decimals) or "0",
        agreed_expenses=units_to_amount(int(report.agreed_expenses_units), decimals) or "0",
        net_profit=units_to_amount(int(report.net_profit_units), decimals) or "0",
        offered_share_bps=int(report.offered_share_bps),
        distribution_fee_bps=int(report.distribution_fee_bps),
        holder_pool_gross=units_to_amount(int(report.holder_pool_gross_units), decimals) or "0",
        evidence_summary=report.evidence_summary,
        evidence_url=report.evidence_url,
        status=report.status,
        entitlement_count=entitlement_count,
        created_at=report.created_at,
        funded_at=report.funded_at,
        distributed_at=report.distributed_at,
    )


def serialize_entitlement(
    ent: DistributionEntitlement,
    report: MonthlyReport,
    auction: OfferingAuction,
    offering_title: str | None = None,
) -> EntitlementOut:
    decimals = int(auction.payment_decimals)
    return EntitlementOut(
        id=ent.id,
        report_id=ent.report_id,
        offering_id=ent.offering_id,
        offering_title=offering_title,
        period_month=report.period_month,
        payment_asset_label=auction.payment_asset_label,
        snapshot_fractions=int(ent.snapshot_fractions),
        gross_entitlement=units_to_amount(int(ent.gross_entitlement_units), decimals) or "0",
        distribution_fee=units_to_amount(int(ent.distribution_fee_units), decimals) or "0",
        net_payout=units_to_amount(int(ent.net_payout_units), decimals) or "0",
        status=ent.status,
        created_at=ent.created_at,
        updated_at=ent.updated_at,
    )


@router.get("/offerings/{offering_id}/reports", response_model=MonthlyReportsResponse)
async def list_offering_reports(
    offering_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    normalized_id = parse_uuid_or_404(offering_id, "Offering not found")
    auction = await db.get(OfferingAuction, normalized_id)
    if auction is None:
        return MonthlyReportsResponse(items=[])
    publication = await db.get(OfferingPublication, normalized_id)
    title = str(publication.terms.get("title", "")) if publication and isinstance(publication.terms, dict) else None
    rows = (
        await db.execute(
            select(MonthlyReport, func.count(DistributionEntitlement.id))
            .outerjoin(DistributionEntitlement, DistributionEntitlement.report_id == MonthlyReport.id)
            .where(MonthlyReport.offering_id == normalized_id)
            .group_by(MonthlyReport.id)
            .order_by(MonthlyReport.period_month.desc())
        )
    ).all()
    return MonthlyReportsResponse(
        items=[serialize_report(report, auction, int(count), offering_title=title) for report, count in rows]
    )


@router.post("/offerings/{offering_id}/reports", response_model=MonthlyReportOut, status_code=status.HTTP_201_CREATED)
async def create_offering_report(
    offering_id: str,
    body: MonthlyReportCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    normalized_id = parse_uuid_or_404(offering_id, "Offering not found")
    auction = await db.get(OfferingAuction, normalized_id, with_for_update=True, populate_existing=True)
    if auction is None:
        raise HTTPException(status_code=404, detail="Auction not found")
    if auction.creator_id != user.id and not await locked_role(db, user.id, "admin"):
        raise HTTPException(status_code=403, detail="Only the offering creator or an admin can submit monthly reports")
    publication = await db.get(OfferingPublication, normalized_id)
    if publication is None:
        raise HTTPException(status_code=404, detail="Offering publication not found")
    report, entitlements = await submit_monthly_report(
        db,
        auction=auction,
        publication=publication,
        actor_id=user.id,
        period_month=body.period_month,
        gross_revenue=body.gross_revenue,
        agreed_expenses=body.agreed_expenses,
        distribution_fee_bps=body.distribution_fee_bps,
        evidence_summary=body.evidence_summary,
        evidence_url=body.evidence_url,
    )
    title = str(publication.terms.get("title", "")) if isinstance(publication.terms, dict) else None
    output = serialize_report(report, auction, len(entitlements), offering_title=title)
    await db.commit()
    return output


@router.post("/offerings/{offering_id}/reports/{report_id}/fund", response_model=MonthlyReportOut)
async def fund_report(
    offering_id: str,
    report_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    normalized_offering = parse_uuid_or_404(offering_id, "Offering not found")
    normalized_report = parse_uuid_or_404(report_id, "Report not found")
    auction = await db.get(OfferingAuction, normalized_offering, with_for_update=True, populate_existing=True)
    if auction is None:
        raise HTTPException(status_code=404, detail="Auction not found")
    if auction.creator_id != user.id and not await locked_role(db, user.id, "admin"):
        raise HTTPException(status_code=403, detail="Only the offering creator or an admin can fund distributions")
    report = (
        await db.execute(
            select(MonthlyReport)
            .where(MonthlyReport.id == normalized_report, MonthlyReport.offering_id == normalized_offering)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    updated, entitlements = await fund_monthly_distribution(db, auction=auction, report=report, actor_id=user.id)
    publication = await db.get(OfferingPublication, normalized_offering)
    title = str(publication.terms.get("title", "")) if publication and isinstance(publication.terms, dict) else None
    output = serialize_report(updated, auction, len(entitlements), offering_title=title)
    await db.commit()
    return output


@router.get("/servicing/my-entitlements", response_model=MyEntitlementsResponse)
async def my_entitlements(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    rows = (
        await db.execute(
            select(DistributionEntitlement, MonthlyReport, OfferingAuction, OfferingPublication)
            .join(MonthlyReport, MonthlyReport.id == DistributionEntitlement.report_id)
            .join(OfferingAuction, OfferingAuction.offering_id == DistributionEntitlement.offering_id)
            .join(OfferingPublication, OfferingPublication.id == OfferingAuction.offering_id)
            .where(DistributionEntitlement.holder_id == user.id)
            .order_by(MonthlyReport.period_month.desc(), DistributionEntitlement.created_at.desc())
        )
    ).all()
    return MyEntitlementsResponse(
        items=[
            serialize_entitlement(
                ent,
                report,
                auction,
                offering_title=str(publication.terms.get("title", "")) if isinstance(publication.terms, dict) else None,
            )
            for ent, report, auction, publication in rows
        ]
    )


@router.post("/servicing/entitlements/{entitlement_id}/claim", response_model=EntitlementOut)
async def claim_entitlement(
    entitlement_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    normalized_id = parse_uuid_or_404(entitlement_id, "Entitlement not found")
    entitlement = await db.get(DistributionEntitlement, normalized_id, with_for_update=True, populate_existing=True)
    if entitlement is None:
        raise HTTPException(status_code=404, detail="Entitlement not found")
    report = await db.get(MonthlyReport, entitlement.report_id, with_for_update=True, populate_existing=True)
    auction = await db.get(OfferingAuction, entitlement.offering_id)
    if report is None or auction is None:
        raise HTTPException(status_code=404, detail="Offering report not found")
    updated = await claim_holder_entitlement(
        db,
        auction=auction,
        report=report,
        entitlement=entitlement,
        holder_id=user.id,
    )
    publication = await db.get(OfferingPublication, auction.offering_id)
    title = str(publication.terms.get("title", "")) if publication and isinstance(publication.terms, dict) else None
    output = serialize_entitlement(updated, report, auction, offering_title=title)
    await db.commit()
    return output
