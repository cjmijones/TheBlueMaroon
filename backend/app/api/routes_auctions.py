from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes_offering_publications import locked_role, visibility_conditions
from app.auth.deps import get_current_user, get_db
from app.models.auction import AuctionBidRecord, OfferingAuction
from app.models.offering_publication import OfferingPublication
from app.models.servicing import DistributionEntitlement
from app.models.user import User
from app.models.verification import UserVerification
from app.models.wallet import Wallet
from app.schemas.auction import (
    AuctionBidOut,
    BuyerAssetSummaryOut,
    MyBidsResponse,
    MyFundingSummaryResponse,
    OpenAuctionRequest,
    PlaceBidRequest,
    PublicAuctionOut,
    ReplaceBidRequest,
)
from app.services.auctions import (
    cancel_auction_bid,
    close_offering_auction,
    open_offering_auction,
    place_auction_bid,
    replace_auction_bid,
    units_to_amount,
)


router = APIRouter(tags=["offering auctions"])


def parse_uuid_or_404(value: str, detail: str) -> str:
    try:
        return str(UUID(value))
    except ValueError:
        raise HTTPException(status_code=404, detail=detail) from None


async def serialize_public_auction(db: AsyncSession, auction: OfferingAuction) -> PublicAuctionOut:
    agg = (
        await db.execute(
            select(
                func.count(AuctionBidRecord.id),
                func.coalesce(func.sum(AuctionBidRecord.quantity), 0),
                func.coalesce(func.sum(AuctionBidRecord.secured_funds_units), 0),
            ).where(
                AuctionBidRecord.offering_id == auction.offering_id,
                AuctionBidRecord.status == "active",
            )
        )
    ).one()
    decimals = int(auction.payment_decimals)
    return PublicAuctionOut(
        offering_id=auction.offering_id,
        status=auction.status,
        fraction_supply=int(auction.fraction_supply),
        payment_asset_label=auction.payment_asset_label,
        payment_decimals=decimals,
        min_target=units_to_amount(int(auction.min_target_units), decimals),
        max_raise=units_to_amount(int(auction.max_raise_units), decimals),
        funding_fee_bps=int(auction.funding_fee_bps),
        funding_deadline=auction.funding_deadline,
        terms_hash=auction.terms_hash,
        active_bid_count=int(agg[0] or 0),
        total_active_quantity=int(agg[1] or 0),
        total_active_secured=units_to_amount(int(agg[2] or 0), decimals),
        opened_at=auction.opened_at,
        target_reached_at=auction.target_reached_at,
        closed_at=auction.closed_at,
        gross_accepted=units_to_amount(auction.gross_accepted_units, decimals),
        platform_fee=units_to_amount(auction.platform_fee_units, decimals),
        creator_net_proceeds=units_to_amount(auction.creator_net_proceeds_units, decimals),
        remaining_fractions=int(auction.remaining_fractions) if auction.remaining_fractions is not None else None,
    )


def serialize_bid(bid: AuctionBidRecord, auction: OfferingAuction, offering_title: str | None = None) -> AuctionBidOut:
    decimals = int(auction.payment_decimals)
    return AuctionBidOut(
        id=bid.id,
        offering_id=bid.offering_id,
        offering_title=offering_title,
        wallet_address=bid.wallet_address,
        accepted_terms_hash=bid.accepted_terms_hash,
        quantity=int(bid.quantity),
        unit_price=units_to_amount(int(bid.unit_price_units), decimals) or "0",
        secured_funds=units_to_amount(int(bid.secured_funds_units), decimals) or "0",
        payment_asset_label=auction.payment_asset_label,
        priority=int(bid.priority),
        funding_mode=bid.funding_mode,
        funding_reference=bid.funding_reference,
        status=bid.status,
        allocated_quantity=int(bid.allocated_quantity) if bid.allocated_quantity is not None else None,
        accepted_principal=units_to_amount(bid.accepted_principal_units, decimals),
        refund_due=units_to_amount(bid.refund_due_units, decimals),
        tokens_locked=bool(bid.tokens_locked),
        auction_status=auction.status,
        created_at=bid.created_at,
        updated_at=bid.updated_at,
    )


async def require_buyer_ready(db: AsyncSession, user_id: str, wallet_address: str) -> None:
    verification = await db.get(UserVerification, user_id, populate_existing=True)
    if not verification or verification.aml_status != "clear" or not verification.id_verified_at:
        raise HTTPException(status_code=403, detail="Current identity verification is required to bid")
    wallet = (
        await db.execute(
            select(Wallet.address).where(
                Wallet.user_id == user_id,
                func.lower(Wallet.address) == wallet_address.lower(),
            )
        )
    ).scalars().first()
    if wallet is None:
        raise HTTPException(status_code=403, detail="Wallet is not linked to this account")


@router.get("/public/offerings/{offering_id}/auction", response_model=PublicAuctionOut)
async def get_public_auction(offering_id: str, db: AsyncSession = Depends(get_db)):
    normalized_id = parse_uuid_or_404(offering_id, "Offering not found")
    publication = (
        await db.execute(
            select(OfferingPublication.id).where(
                OfferingPublication.id == normalized_id,
                *visibility_conditions(),
            )
        )
    ).scalar_one_or_none()
    if publication is None:
        raise HTTPException(status_code=404, detail="Offering not found")
    auction = await db.get(OfferingAuction, normalized_id)
    if auction is None:
        return PublicAuctionOut(offering_id=normalized_id, status="not_open")
    return await serialize_public_auction(db, auction)


@router.post("/offerings/{offering_id}/auction", response_model=PublicAuctionOut, status_code=status.HTTP_201_CREATED)
async def open_auction(
    offering_id: str,
    body: OpenAuctionRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    normalized_id = parse_uuid_or_404(offering_id, "Offering not found")
    publication = (
        await db.execute(
            select(OfferingPublication)
            .where(OfferingPublication.id == normalized_id, *visibility_conditions())
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if publication is None:
        raise HTTPException(status_code=404, detail="Published offering not found")
    if publication.creator_id != user.id and not await locked_role(db, user.id, "admin"):
        raise HTTPException(status_code=403, detail="Only the offering creator or an admin can open the auction")
    auction = await open_offering_auction(
        db,
        publication=publication,
        actor_id=user.id,
        fraction_supply=body.fraction_supply,
        payment_decimals=body.payment_decimals,
        funding_fee_bps=body.funding_fee_bps,
    )
    output = await serialize_public_auction(db, auction)
    await db.commit()
    return output


@router.post("/offerings/{offering_id}/auction/bids", response_model=AuctionBidOut, status_code=status.HTTP_201_CREATED)
async def submit_bid(
    offering_id: str,
    body: PlaceBidRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    normalized_id = parse_uuid_or_404(offering_id, "Offering not found")
    publication = (
        await db.execute(
            select(OfferingPublication).where(
                OfferingPublication.id == normalized_id,
                *visibility_conditions(),
            )
        )
    ).scalar_one_or_none()
    if publication is None:
        raise HTTPException(status_code=404, detail="Offering not found")
    await require_buyer_ready(db, user.id, body.wallet_address)
    auction = await db.get(OfferingAuction, normalized_id, with_for_update=True, populate_existing=True)
    if auction is None:
        raise HTTPException(status_code=409, detail="Funding is not open for this offering")
    try:
        bid = await place_auction_bid(
            db,
            auction=auction,
            bidder_id=user.id,
            wallet_address=body.wallet_address,
            accepted_terms_hash=body.accepted_terms_hash,
            quantity=body.quantity,
            unit_price=body.unit_price,
            funding_reference=body.funding_reference,
        )
        title = str(publication.terms.get("title", "")) if isinstance(publication.terms, dict) else None
        output = serialize_bid(bid, auction, offering_title=title)
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Funding reference was already used") from None
    return output


@router.post("/offerings/{offering_id}/auction/bids/{bid_id}/cancel", response_model=AuctionBidOut)
async def cancel_bid(
    offering_id: str,
    bid_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    normalized_offering = parse_uuid_or_404(offering_id, "Offering not found")
    normalized_bid = parse_uuid_or_404(bid_id, "Bid not found")
    auction = await db.get(OfferingAuction, normalized_offering, with_for_update=True, populate_existing=True)
    if auction is None:
        raise HTTPException(status_code=404, detail="Auction not found")
    bid = (
        await db.execute(
            select(AuctionBidRecord)
            .where(AuctionBidRecord.id == normalized_bid, AuctionBidRecord.offering_id == normalized_offering)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if bid is None:
        raise HTTPException(status_code=404, detail="Bid not found")
    updated = await cancel_auction_bid(db, auction=auction, bid=bid, bidder_id=user.id)
    publication = await db.get(OfferingPublication, normalized_offering)
    title = str(publication.terms.get("title", "")) if publication and isinstance(publication.terms, dict) else None
    output = serialize_bid(updated, auction, offering_title=title)
    await db.commit()
    return output


@router.put("/offerings/{offering_id}/auction/bids/{bid_id}", response_model=AuctionBidOut)
async def replace_bid(
    offering_id: str,
    bid_id: str,
    body: ReplaceBidRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    normalized_offering = parse_uuid_or_404(offering_id, "Offering not found")
    normalized_bid = parse_uuid_or_404(bid_id, "Bid not found")
    auction = await db.get(OfferingAuction, normalized_offering, with_for_update=True, populate_existing=True)
    if auction is None:
        raise HTTPException(status_code=404, detail="Auction not found")
    bid = (
        await db.execute(
            select(AuctionBidRecord)
            .where(AuctionBidRecord.id == normalized_bid, AuctionBidRecord.offering_id == normalized_offering)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if bid is None:
        raise HTTPException(status_code=404, detail="Bid not found")
    wallet_address = body.wallet_address or bid.wallet_address
    await require_buyer_ready(db, user.id, wallet_address)
    try:
        replacement = await replace_auction_bid(
            db,
            auction=auction,
            bid=bid,
            bidder_id=user.id,
            quantity=body.quantity,
            unit_price=body.unit_price,
            wallet_address=wallet_address,
            funding_reference=body.funding_reference,
        )
        publication = await db.get(OfferingPublication, normalized_offering)
        title = str(publication.terms.get("title", "")) if publication and isinstance(publication.terms, dict) else None
        output = serialize_bid(replacement, auction, offering_title=title)
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Funding reference was already used") from None
    return output


@router.post("/offerings/{offering_id}/auction/close", response_model=PublicAuctionOut)
async def close_auction(
    offering_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    normalized_id = parse_uuid_or_404(offering_id, "Offering not found")
    auction = await db.get(OfferingAuction, normalized_id, with_for_update=True, populate_existing=True)
    if auction is None:
        raise HTTPException(status_code=404, detail="Auction not found")
    if auction.creator_id != user.id and not await locked_role(db, user.id, "admin"):
        raise HTTPException(status_code=403, detail="Only the offering creator or an admin can close the auction")
    closed = await close_offering_auction(db, auction=auction, actor_id=user.id)
    output = await serialize_public_auction(db, closed)
    await db.commit()
    return output


@router.get("/auctions/my-bids", response_model=MyBidsResponse)
async def my_bids(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    rows = (
        await db.execute(
            select(AuctionBidRecord, OfferingAuction, OfferingPublication)
            .join(OfferingAuction, OfferingAuction.offering_id == AuctionBidRecord.offering_id)
            .join(OfferingPublication, OfferingPublication.id == OfferingAuction.offering_id)
            .where(AuctionBidRecord.bidder_id == user.id)
            .order_by(AuctionBidRecord.created_at.desc(), AuctionBidRecord.priority.desc())
        )
    ).all()
    items = [
        serialize_bid(
            bid,
            auction,
            offering_title=str(publication.terms.get("title", "")) if isinstance(publication.terms, dict) else None,
        )
        for bid, auction, publication in rows
    ]
    return MyBidsResponse(items=items)


@router.get("/auctions/my-summary", response_model=MyFundingSummaryResponse)
async def my_funding_summary(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    bid_rows = (
        await db.execute(
            select(AuctionBidRecord, OfferingAuction)
            .join(OfferingAuction, OfferingAuction.offering_id == AuctionBidRecord.offering_id)
            .where(AuctionBidRecord.bidder_id == user.id)
        )
    ).all()
    entitlement_rows = (
        await db.execute(
            select(DistributionEntitlement, OfferingAuction)
            .join(OfferingAuction, OfferingAuction.offering_id == DistributionEntitlement.offering_id)
            .where(DistributionEntitlement.holder_id == user.id)
        )
    ).all()

    totals: dict[tuple[str, int], dict[str, int]] = {}

    def bucket(label: str, decimals: int) -> dict[str, int]:
        key = (label, decimals)
        if key not in totals:
            totals[key] = {
                "active_held": 0,
                "allocated_principal": 0,
                "refund_due": 0,
                "claimable_payouts": 0,
                "held_ineligible_payouts": 0,
                "claimed_payouts": 0,
                "allocated_fractions": 0,
            }
        return totals[key]

    for bid, auction in bid_rows:
        entry = bucket(auction.payment_asset_label, int(auction.payment_decimals))
        if bid.status == "active":
            entry["active_held"] += int(bid.secured_funds_units)
        elif bid.status == "allocated":
            entry["allocated_principal"] += int(bid.accepted_principal_units or 0)
            entry["allocated_fractions"] += int(bid.allocated_quantity or 0)
            entry["refund_due"] += int(bid.refund_due_units or 0)
        elif bid.status in ("cancelled", "refund_due"):
            entry["refund_due"] += int(bid.refund_due_units or 0)

    for ent, auction in entitlement_rows:
        entry = bucket(auction.payment_asset_label, int(auction.payment_decimals))
        net_units = int(ent.net_payout_units)
        if ent.status == "payable":
            entry["claimable_payouts"] += net_units
        elif ent.status == "held_ineligible":
            entry["held_ineligible_payouts"] += net_units
        elif ent.status == "paid":
            entry["claimed_payouts"] += net_units

    by_asset = [
        BuyerAssetSummaryOut(
            payment_asset_label=label,
            active_held=units_to_amount(values["active_held"], decimals) or "0",
            allocated_principal=units_to_amount(values["allocated_principal"], decimals) or "0",
            refund_due=units_to_amount(values["refund_due"], decimals) or "0",
            claimable_payouts=units_to_amount(values["claimable_payouts"], decimals) or "0",
            held_ineligible_payouts=units_to_amount(values["held_ineligible_payouts"], decimals) or "0",
            claimed_payouts=units_to_amount(values["claimed_payouts"], decimals) or "0",
            allocated_fractions=values["allocated_fractions"],
        )
        for (label, decimals), values in sorted(totals.items())
    ]
    return MyFundingSummaryResponse(by_asset=by_asset)
