from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth.admin import get_admin_user
from app.auth.authorization import build_current_user_summary
from app.db.session import get_db
from app.models.auction import AuctionBidRecord, OfferingAuction
from app.models.journal import Account, Asset, Journal, JournalEntry
from app.models.offering_publication import OfferingPublication
from app.models.servicing import DistributionEntitlement, MonthlyReport
from app.models.user import User
from app.services.auctions import units_to_amount

router = APIRouter(prefix="/admin", tags=["Admin"])


def _iso(value: Any) -> str | None:
    if isinstance(value, datetime):
        return value.isoformat()
    if value is None:
        return None
    return str(value)


def _wallet_payload(wallet: Any) -> dict[str, Any]:
    return {
        "address": getattr(wallet, "address", None),
        "chain_id": getattr(wallet, "chain_id", None),
        "ens_name": getattr(wallet, "ens_name", None),
        "is_primary": bool(getattr(wallet, "is_primary", False)),
        "linked_at": _iso(getattr(wallet, "linked_at", None)),
    }


def _verification_payload(user: Any, summary: dict[str, Any]) -> dict[str, Any]:
    verification = getattr(user, "verification", None)
    return {
        **summary["verification"],
        "aml_status": getattr(verification, "aml_status", None),
        "aml_score": getattr(verification, "aml_score", None),
        "aml_checked_at": _iso(getattr(verification, "aml_checked_at", None)),
        "didit_session_id": getattr(verification, "didit_session_id", None),
    }


def admin_user_payload(user: Any) -> dict[str, Any]:
    summary = build_current_user_summary(user)
    wallets = list(getattr(user, "wallets", None) or [])
    return {
        **summary,
        "verification": _verification_payload(user, summary),
        "wallets": {
            **summary["wallets"],
            "items": [_wallet_payload(wallet) for wallet in wallets],
        },
    }


def _with_admin_user_loads(statement):
    return statement.options(
        selectinload(User.roles),
        selectinload(User.wallets),
        selectinload(User.verification),
    )


@router.get("/me", response_model=dict)
async def get_admin_me(
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        _with_admin_user_loads(select(User).where(User.id == admin.id))
    )
    full_admin = result.scalar_one()
    return {"admin": admin_user_payload(full_admin)}


@router.get("/users", response_model=dict)
async def list_admin_users(
    q: str | None = Query(default=None, min_length=1, max_length=120),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
):
    del admin

    statement = _with_admin_user_loads(
        select(User).order_by(User.created_at.desc(), User.id).limit(limit).offset(offset)
    )
    if q:
        pattern = f"%{q.lower()}%"
        statement = statement.where(
            or_(
                func.lower(User.id).like(pattern),
                func.lower(User.email).like(pattern),
                func.lower(User.name).like(pattern),
            )
        )

    result = await db.execute(statement)
    users = result.scalars().all()
    return {
        "users": [admin_user_payload(user) for user in users],
        "limit": limit,
        "offset": offset,
    }


@router.get("/offerings/operations", response_model=dict)
async def list_admin_offering_operations(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
):
    del admin
    publications = (
        await db.execute(
            select(OfferingPublication)
            .order_by(OfferingPublication.published_at.desc(), OfferingPublication.id)
            .limit(limit)
            .offset(offset)
        )
    ).scalars().all()
    if not publications:
        return {"items": [], "limit": limit, "offset": offset}

    offering_ids = [pub.id for pub in publications]
    auctions = {
        row.offering_id: row
        for row in (
            await db.execute(select(OfferingAuction).where(OfferingAuction.offering_id.in_(offering_ids)))
        ).scalars().all()
    }
    bid_aggs = {
        row[0]: (int(row[1] or 0), int(row[2] or 0), int(row[3] or 0))
        for row in (
            await db.execute(
                select(
                    AuctionBidRecord.offering_id,
                    func.count(AuctionBidRecord.id),
                    func.coalesce(func.sum(AuctionBidRecord.quantity), 0),
                    func.coalesce(func.sum(AuctionBidRecord.secured_funds_units), 0),
                )
                .where(AuctionBidRecord.offering_id.in_(offering_ids), AuctionBidRecord.status == "active")
                .group_by(AuctionBidRecord.offering_id)
            )
        ).all()
    }
    report_counts = {
        row[0]: int(row[1] or 0)
        for row in (
            await db.execute(
                select(MonthlyReport.offering_id, func.count(MonthlyReport.id))
                .where(MonthlyReport.offering_id.in_(offering_ids))
                .group_by(MonthlyReport.offering_id)
            )
        ).all()
    }
    held_counts = {
        row[0]: int(row[1] or 0)
        for row in (
            await db.execute(
                select(DistributionEntitlement.offering_id, func.count(DistributionEntitlement.id))
                .where(
                    DistributionEntitlement.offering_id.in_(offering_ids),
                    DistributionEntitlement.status == "held_ineligible",
                )
                .group_by(DistributionEntitlement.offering_id)
            )
        ).all()
    }

    items = []
    for pub in publications:
        terms = pub.terms if isinstance(pub.terms, dict) else {}
        auction = auctions.get(pub.id)
        active_bids, active_qty, active_secured = bid_aggs.get(pub.id, (0, 0, 0))
        decimals = int(auction.payment_decimals) if auction is not None else 6
        items.append(
            {
                "offering_id": pub.id,
                "title": str(terms.get("title", "")),
                "public_creator_name": pub.public_creator_name,
                "creator_id": pub.creator_id,
                "payment_asset_label": auction.payment_asset_label if auction else str(terms.get("proposed_payment_asset", "")),
                "funding_target": str(terms.get("funding_target")) if terms.get("funding_target") is not None else None,
                "funding_maximum": str(terms.get("funding_maximum")) if terms.get("funding_maximum") is not None else None,
                "published_at": _iso(pub.published_at),
                "auction_status": auction.status if auction else "not_open",
                "fraction_supply": int(auction.fraction_supply) if auction else None,
                "active_bid_count": active_bids,
                "total_active_quantity": active_qty,
                "total_active_secured": units_to_amount(active_secured, decimals) if auction else None,
                "gross_accepted": units_to_amount(auction.gross_accepted_units, decimals) if auction else None,
                "platform_fee": units_to_amount(auction.platform_fee_units, decimals) if auction else None,
                "creator_net_proceeds": units_to_amount(auction.creator_net_proceeds_units, decimals) if auction else None,
                "monthly_report_count": report_counts.get(pub.id, 0),
                "held_ineligible_entitlements": held_counts.get(pub.id, 0),
            }
        )
    return {"items": items, "limit": limit, "offset": offset}


@router.get("/journals", response_model=dict)
async def list_admin_journals(
    event_type: str | None = Query(default=None, min_length=1, max_length=64),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    admin: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
):
    del admin
    statement = select(Journal).order_by(Journal.created_at.desc(), Journal.id).limit(limit).offset(offset)
    if event_type:
        statement = statement.where(Journal.event_type == event_type)
    journals = (await db.execute(statement)).scalars().all()
    if not journals:
        return {"items": [], "limit": limit, "offset": offset}

    journal_ids = [j.id for j in journals]
    entry_rows = (
        await db.execute(
            select(JournalEntry, Account.asset_id, Asset.decimals)
            .join(Account, Account.id == JournalEntry.account_id)
            .join(Asset, Asset.id == Account.asset_id)
            .where(JournalEntry.journal_id.in_(journal_ids))
            .order_by(JournalEntry.account_id.asc())
        )
    ).all()
    by_journal: dict[str, list[tuple[JournalEntry, str, int]]] = {}
    for entry, asset_id, decimals in entry_rows:
        by_journal.setdefault(entry.journal_id, []).append((entry, asset_id, int(decimals)))

    items = []
    for j in journals:
        legs = by_journal.get(j.id, [])
        sums_by_asset: dict[str, int] = {}
        serialized_legs = []
        for entry, asset_id, decimals in legs:
            raw_units = int(entry.units)
            sums_by_asset[asset_id] = sums_by_asset.get(asset_id, 0) + raw_units
            sign = "+" if raw_units > 0 else "-"
            mag = units_to_amount(abs(raw_units), decimals) or "0"
            serialized_legs.append(
                {
                    "account_id": entry.account_id,
                    "asset_id": asset_id,
                    "decimals": decimals,
                    "units": str(raw_units),
                    "amount": f"{sign}{mag}",
                }
            )
        items.append(
            {
                "id": j.id,
                "event_key": j.event_key,
                "event_type": j.event_type,
                "reference": j.reference,
                "sealed": bool(j.sealed),
                "is_balanced": bool(legs) and all(total == 0 for total in sums_by_asset.values()),
                "created_at": _iso(j.created_at),
                "entries": serialized_legs,
            }
        )
    return {"items": items, "limit": limit, "offset": offset}
