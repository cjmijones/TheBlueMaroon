from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import re
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auction import AuctionBidRecord, OfferingAuction
from app.models.auditEvent import AuditEvent
from app.models.journal import Account, Asset, MAX_UNITS
from app.models.offering_publication import OfferingPublication
from app.services.auction_allocation import AuctionBid, MAX_BIDS, allocate_auction
from app.services.journal import post_journal


def amount_to_units(value: str | Decimal, decimals: int) -> int:
    try:
        dec = Decimal(str(value).strip())
    except InvalidOperation:
        raise HTTPException(status_code=422, detail="Invalid decimal amount") from None
    if not dec.is_finite() or dec <= 0:
        raise HTTPException(status_code=422, detail="Amount must be positive")
    scaled = dec * (Decimal(10) ** decimals)
    if scaled != scaled.to_integral_value():
        raise HTTPException(status_code=422, detail=f"Amount exceeds supported precision of {decimals} decimals")
    units = int(scaled)
    if units < 1 or units > MAX_UNITS:
        raise HTTPException(status_code=422, detail="Amount is out of bounds")
    return units


def units_to_amount(units: int | None, decimals: int) -> str | None:
    if units is None:
        return None
    whole = int(units)
    if decimals == 0:
        return str(whole)
    scaled = (Decimal(whole) / (Decimal(10) ** decimals)).normalize()
    text = format(scaled, "f")
    return text


def payment_asset_key(label: str, decimals: int) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", label.strip().lower()).strip("_") or "asset"
    return f"offering:{slug[:80]}:d{decimals}"


def funding_source_account(asset_id: str) -> str:
    return f"external:funding:{asset_id}"[:128]


def escrow_account(offering_id: str) -> str:
    return f"auction:{offering_id}:escrow"


def creator_payable_account(offering_id: str) -> str:
    return f"auction:{offering_id}:creator_payable"


def platform_fee_account(offering_id: str) -> str:
    return f"auction:{offering_id}:platform_fee"


def buyer_refund_account(offering_id: str, bidder_id: str) -> str:
    return f"auction:{offering_id}:refund:{bidder_id}"[:128]


async def ensure_asset_and_accounts(db: AsyncSession, asset_id: str, decimals: int, account_ids: list[str]) -> None:
    existing_asset = await db.get(Asset, asset_id)
    if existing_asset is None:
        db.add(Asset(id=asset_id, decimals=decimals))
        await db.flush()
    unique_accounts = sorted(set(account_ids))
    if not unique_accounts:
        return
    existing = set((await db.execute(select(Account.id).where(Account.id.in_(unique_accounts)))).scalars().all())
    missing = [Account(id=account_id, asset_id=asset_id) for account_id in unique_accounts if account_id not in existing]
    if missing:
        db.add_all(missing)
        await db.flush()


def build_close_journal_entries(
    *,
    offering_id: str,
    target_met: bool,
    allocations: list[tuple[str, int, int, int]],
    funding_fee_bps: int,
) -> tuple[list[tuple[str, int]], int, int, int]:
    total_escrow = sum(secured for _, _, secured, _ in allocations)
    if total_escrow == 0:
        return [], 0, 0, 0
    refunds_by_bidder: dict[str, int] = {}
    if target_met:
        gross = sum(accepted for _, accepted, _, _ in allocations)
        platform_fee = (gross * funding_fee_bps) // 10_000
        creator_net = gross - platform_fee
        for bidder_id, _, _, unallocated in allocations:
            if unallocated > 0:
                refunds_by_bidder[bidder_id] = refunds_by_bidder.get(bidder_id, 0) + unallocated
        entries: list[tuple[str, int]] = [(escrow_account(offering_id), -total_escrow)]
        if creator_net > 0:
            entries.append((creator_payable_account(offering_id), creator_net))
        if platform_fee > 0:
            entries.append((platform_fee_account(offering_id), platform_fee))
        for bidder_id, refund in sorted(refunds_by_bidder.items()):
            entries.append((buyer_refund_account(offering_id, bidder_id), refund))
        return entries, gross, platform_fee, creator_net

    for bidder_id, _, secured, _ in allocations:
        refunds_by_bidder[bidder_id] = refunds_by_bidder.get(bidder_id, 0) + secured
    entries = [(escrow_account(offering_id), -total_escrow)]
    for bidder_id, refund in sorted(refunds_by_bidder.items()):
        entries.append((buyer_refund_account(offering_id, bidder_id), refund))
    return entries, 0, 0, 0


async def open_offering_auction(
    db: AsyncSession,
    *,
    publication: OfferingPublication,
    actor_id: str,
    fraction_supply: int,
    payment_decimals: int,
    funding_fee_bps: int,
) -> OfferingAuction:
    existing = await db.get(OfferingAuction, publication.id, with_for_update=True, populate_existing=True)
    if existing is not None:
        raise HTTPException(status_code=409, detail="Auction is already configured for this offering")
    terms = publication.terms
    label = str(terms["proposed_payment_asset"])
    min_target_units = amount_to_units(terms["funding_target"], payment_decimals)
    max_raise_units = amount_to_units(terms["funding_maximum"], payment_decimals)
    if min_target_units > max_raise_units:
        raise HTTPException(status_code=422, detail="Offering target exceeds maximum raise")
    deadline = datetime.fromisoformat(str(terms["funding_deadline"]))
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=timezone.utc)
    asset_id = payment_asset_key(label, payment_decimals)
    await ensure_asset_and_accounts(
        db,
        asset_id,
        payment_decimals,
        [
            funding_source_account(asset_id),
            escrow_account(publication.id),
            creator_payable_account(publication.id),
            platform_fee_account(publication.id),
        ],
    )
    now = datetime.now(timezone.utc)
    auction = OfferingAuction(
        offering_id=publication.id,
        creator_id=publication.creator_id,
        status="open",
        fraction_supply=fraction_supply,
        payment_asset_id=asset_id,
        payment_asset_label=label,
        payment_decimals=payment_decimals,
        min_target_units=min_target_units,
        max_raise_units=max_raise_units,
        funding_fee_bps=funding_fee_bps,
        funding_deadline=deadline,
        terms_hash=publication.terms_hash,
        opened_at=now,
    )
    db.add(auction)
    db.add(
        AuditEvent(
            user_id=actor_id,
            action="offering.auction_opened",
            audit_event_metadata={
                "offering_id": publication.id,
                "fraction_supply": fraction_supply,
                "payment_decimals": payment_decimals,
                "funding_fee_bps": funding_fee_bps,
            },
        )
    )
    await db.flush()
    return auction


async def place_auction_bid(
    db: AsyncSession,
    *,
    auction: OfferingAuction,
    bidder_id: str,
    wallet_address: str,
    accepted_terms_hash: str,
    quantity: int,
    unit_price: str,
    funding_reference: str | None,
) -> AuctionBidRecord:
    if auction.status != "open":
        raise HTTPException(status_code=409, detail="Auction is not open for bidding")
    now = datetime.now(timezone.utc)
    if auction.funding_deadline <= now:
        raise HTTPException(status_code=409, detail="Auction funding deadline has passed")
    if auction.creator_id == bidder_id:
        raise HTTPException(status_code=403, detail="Creator cannot bid on their own offering")
    if accepted_terms_hash != auction.terms_hash:
        raise HTTPException(status_code=409, detail="Accepted terms hash does not match the published offering")
    active_count = (
        await db.execute(
            select(func.count())
            .select_from(AuctionBidRecord)
            .where(AuctionBidRecord.offering_id == auction.offering_id, AuctionBidRecord.status == "active")
        )
    ).scalar_one()
    if active_count >= MAX_BIDS:
        raise HTTPException(status_code=409, detail="Auction has reached the maximum active bid limit")
    unit_price_units = amount_to_units(unit_price, auction.payment_decimals)
    secured_funds_units = quantity * unit_price_units
    if secured_funds_units > MAX_UNITS:
        raise HTTPException(status_code=422, detail="Bid principal exceeds technical unit bound")

    bid_id = str(uuid4())
    reference = (funding_reference or f"synthetic:{bid_id}").strip()
    priority = int(auction.next_priority)
    auction.next_priority = priority + 1
    auction.version = int(auction.version) + 1

    src_account = funding_source_account(auction.payment_asset_id)
    dst_account = escrow_account(auction.offering_id)
    await ensure_asset_and_accounts(db, auction.payment_asset_id, auction.payment_decimals, [src_account, dst_account])
    hold_journal = await post_journal(
        db,
        event_key=f"auction.bid.hold:{bid_id}",
        event_type="auction_bid_hold",
        reference=f"offering:{auction.offering_id}:bid:{bid_id}",
        entries=[(src_account, -secured_funds_units), (dst_account, secured_funds_units)],
    )
    bid = AuctionBidRecord(
        id=bid_id,
        offering_id=auction.offering_id,
        bidder_id=bidder_id,
        wallet_address=wallet_address.lower(),
        accepted_terms_hash=accepted_terms_hash,
        quantity=quantity,
        unit_price_units=unit_price_units,
        secured_funds_units=secured_funds_units,
        priority=priority,
        funding_mode="synthetic_hold",
        funding_reference=reference,
        hold_journal_id=hold_journal.id,
        status="active",
        tokens_locked=True,
        created_at=now,
        updated_at=now,
    )
    db.add(bid)
    db.add(
        AuditEvent(
            user_id=bidder_id,
            action="auction.bid_placed",
            audit_event_metadata={
                "offering_id": auction.offering_id,
                "bid_id": bid_id,
                "quantity": quantity,
                "unit_price_units": str(unit_price_units),
                "priority": priority,
            },
        )
    )
    await db.flush()
    return bid


async def cancel_auction_bid(
    db: AsyncSession,
    *,
    auction: OfferingAuction,
    bid: AuctionBidRecord,
    bidder_id: str,
) -> AuctionBidRecord:
    if bid.bidder_id != bidder_id:
        raise HTTPException(status_code=404, detail="Bid not found")
    if auction.status != "open":
        raise HTTPException(status_code=409, detail="Bids cannot be cancelled after the auction closes")
    if bid.status != "active":
        raise HTTPException(status_code=409, detail="Bid is no longer active")

    secured = int(bid.secured_funds_units)
    refund_acct = buyer_refund_account(auction.offering_id, bidder_id)
    escrow_acct = escrow_account(auction.offering_id)
    await ensure_asset_and_accounts(db, auction.payment_asset_id, auction.payment_decimals, [escrow_acct, refund_acct])
    cancel_journal = await post_journal(
        db,
        event_key=f"auction.bid.cancel:{bid.id}",
        event_type="auction_bid_cancel",
        reference=f"offering:{auction.offering_id}:bid:{bid.id}",
        entries=[(escrow_acct, -secured), (refund_acct, secured)],
    )
    now = datetime.now(timezone.utc)
    bid.status = "cancelled"
    bid.allocated_quantity = 0
    bid.accepted_principal_units = 0
    bid.refund_due_units = secured
    bid.cancel_journal_id = cancel_journal.id
    bid.updated_at = now
    auction.version = int(auction.version) + 1
    db.add(
        AuditEvent(
            user_id=bidder_id,
            action="auction.bid_cancelled",
            audit_event_metadata={"offering_id": auction.offering_id, "bid_id": bid.id},
        )
    )
    await db.flush()
    return bid


async def replace_auction_bid(
    db: AsyncSession,
    *,
    auction: OfferingAuction,
    bid: AuctionBidRecord,
    bidder_id: str,
    quantity: int,
    unit_price: str,
    wallet_address: str,
    funding_reference: str | None,
) -> AuctionBidRecord:
    if bid.bidder_id != bidder_id:
        raise HTTPException(status_code=404, detail="Bid not found")
    if auction.status != "open":
        raise HTTPException(status_code=409, detail="Bids cannot be replaced after the auction closes")
    now = datetime.now(timezone.utc)
    if auction.funding_deadline <= now:
        raise HTTPException(status_code=409, detail="Auction funding deadline has passed")
    if bid.status != "active":
        raise HTTPException(status_code=409, detail="Bid is no longer active")

    await cancel_auction_bid(db, auction=auction, bid=bid, bidder_id=bidder_id)
    replacement = await place_auction_bid(
        db,
        auction=auction,
        bidder_id=bidder_id,
        wallet_address=wallet_address,
        accepted_terms_hash=bid.accepted_terms_hash,
        quantity=quantity,
        unit_price=unit_price,
        funding_reference=funding_reference,
    )
    db.add(
        AuditEvent(
            user_id=bidder_id,
            action="auction.bid_replaced",
            audit_event_metadata={
                "offering_id": auction.offering_id,
                "replaced_bid_id": bid.id,
                "new_bid_id": replacement.id,
            },
        )
    )
    await db.flush()
    return replacement


async def close_offering_auction(
    db: AsyncSession,
    *,
    auction: OfferingAuction,
    actor_id: str,
) -> OfferingAuction:
    if auction.status != "open":
        raise HTTPException(status_code=409, detail="Auction is already closed")
    active_bids = list(
        (
            await db.execute(
                select(AuctionBidRecord)
                .where(AuctionBidRecord.offering_id == auction.offering_id, AuctionBidRecord.status == "active")
                .order_by(AuctionBidRecord.priority.asc())
                .with_for_update()
            )
        )
        .scalars()
        .all()
    )
    engine_bids = [
        AuctionBid(
            bid_id=row.id,
            quantity=int(row.quantity),
            unit_price_units=int(row.unit_price_units),
            verified_funds_units=int(row.secured_funds_units),
            priority=int(row.priority),
        )
        for row in active_bids
    ]
    result = allocate_auction(
        fraction_supply=int(auction.fraction_supply),
        max_raise_units=int(auction.max_raise_units),
        min_target_units=int(auction.min_target_units),
        bids=engine_bids,
    )
    by_id = {row.id: row for row in active_bids}
    alloc_summary = [
        (by_id[item.bid_id].bidder_id, item.accepted_principal_units, int(by_id[item.bid_id].secured_funds_units), item.unallocated_secured_funds_units)
        for item in result.allocations
    ]
    entries, gross, platform_fee, creator_net = build_close_journal_entries(
        offering_id=auction.offering_id,
        target_met=result.target_met,
        allocations=alloc_summary,
        funding_fee_bps=int(auction.funding_fee_bps),
    )

    close_journal_id = None
    if entries:
        await ensure_asset_and_accounts(db, auction.payment_asset_id, auction.payment_decimals, [acct for acct, _ in entries])
        journal = await post_journal(
            db,
            event_key=f"auction.close:{auction.offering_id}",
            event_type="auction_close_funded" if result.target_met else "auction_close_failed",
            reference=f"offering:{auction.offering_id}",
            entries=entries,
        )
        close_journal_id = journal.id

    now = datetime.now(timezone.utc)
    for item in result.allocations:
        row = by_id[item.bid_id]
        if result.target_met:
            row.allocated_quantity = item.quantity
            row.accepted_principal_units = item.accepted_principal_units
            row.refund_due_units = item.unallocated_secured_funds_units
            row.status = "allocated" if item.quantity > 0 else "refund_due"
            row.tokens_locked = False
        else:
            row.allocated_quantity = 0
            row.accepted_principal_units = 0
            row.refund_due_units = int(row.secured_funds_units)
            row.status = "refund_due"
            row.tokens_locked = True
        row.updated_at = now

    auction.status = "closed_funded" if result.target_met else "closed_failed"
    auction.closed_at = now
    if result.target_met and auction.target_reached_at is None:
        auction.target_reached_at = now
    auction.gross_accepted_units = gross
    auction.platform_fee_units = platform_fee
    auction.creator_net_proceeds_units = creator_net
    auction.remaining_fractions = result.remaining_fractions if result.target_met else int(auction.fraction_supply)
    auction.close_journal_id = close_journal_id
    auction.version = int(auction.version) + 1
    db.add(
        AuditEvent(
            user_id=actor_id,
            action="offering.auction_closed",
            audit_event_metadata={
                "offering_id": auction.offering_id,
                "status": auction.status,
                "gross_accepted_units": str(gross),
                "platform_fee_units": str(platform_fee),
                "creator_net_proceeds_units": str(creator_net),
                "remaining_fractions": int(auction.remaining_fractions),
            },
        )
    )
    await db.flush()
    return auction
