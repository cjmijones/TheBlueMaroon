from dataclasses import dataclass
from itertools import groupby


MAX_UNITS = 10**78 - 1
MAX_BIDS = 1000


def require_integer(value, name, *, minimum, maximum=None):
    if type(value) is not int or value < minimum or (maximum is not None and value > maximum):
        raise ValueError(f"invalid {name}")
    return value


def validate_bid_id(value):
    if type(value) is not str or not value.strip() or len(value) > 128 or "\x00" in value:
        raise ValueError("invalid bid id")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("invalid bid id") from None
    return value


@dataclass(frozen=True, slots=True)
class AuctionBid:
    bid_id: str
    quantity: int
    unit_price_units: int
    verified_funds_units: int
    priority: int

    def __post_init__(self):
        validate_bid(self)


def validate_bid(bid):
    if type(bid) is not AuctionBid:
        raise ValueError("bids must be AuctionBid records")
    validate_bid_id(bid.bid_id)
    require_integer(bid.quantity, "bid quantity", minimum=1, maximum=MAX_UNITS)
    require_integer(bid.unit_price_units, "bid price", minimum=1, maximum=MAX_UNITS)
    require_integer(bid.verified_funds_units, "verified funds", minimum=0, maximum=MAX_UNITS)
    require_integer(bid.priority, "bid priority", minimum=0)
    cost = bid.quantity * bid.unit_price_units
    if cost > MAX_UNITS:
        raise ValueError("bid principal exceeds the technical unit bound")
    if bid.verified_funds_units < cost:
        raise ValueError("verified funds must cover the entire bid")


@dataclass(frozen=True, slots=True)
class BidAllocation:
    bid_id: str
    quantity: int
    unit_price_units: int
    accepted_principal_units: int
    unallocated_secured_funds_units: int


@dataclass(frozen=True, slots=True)
class AuctionAllocation:
    allocations: tuple[BidAllocation, ...]
    gross_accepted_units: int
    remaining_fractions: int
    remaining_capacity_units: int
    target_met: bool


def validate_auction(fraction_supply, max_raise_units, min_target_units, bids):
    require_integer(fraction_supply, "fraction supply", minimum=1, maximum=MAX_UNITS)
    require_integer(max_raise_units, "maximum raise", minimum=1, maximum=MAX_UNITS)
    require_integer(min_target_units, "minimum target", minimum=1, maximum=MAX_UNITS)
    if min_target_units > max_raise_units:
        raise ValueError("minimum target must not exceed maximum raise")
    if type(bids) not in (list, tuple) or len(bids) > MAX_BIDS:
        raise ValueError("bids must be a collection of at most 1000 records")
    seen_ids = set()
    seen_priorities = set()
    for bid in bids:
        validate_bid(bid)
        if bid.bid_id in seen_ids:
            raise ValueError("bid ids must be unique")
        if bid.priority in seen_priorities:
            raise ValueError("bid priorities must be unique")
        seen_ids.add(bid.bid_id)
        seen_priorities.add(bid.priority)
    return tuple(sorted(bids, key=lambda bid: (-bid.unit_price_units, bid.priority)))


def allocate_auction(*, fraction_supply: int, max_raise_units: int, min_target_units: int, bids: list[AuctionBid] | tuple[AuctionBid, ...]) -> AuctionAllocation:
    ordered = validate_auction(fraction_supply, max_raise_units, min_target_units, bids)
    remaining_fractions = fraction_supply
    remaining_capacity = max_raise_units
    quantities = {bid.bid_id: 0 for bid in ordered}
    for price, group_iterator in groupby(ordered, key=lambda bid: bid.unit_price_units):
        group = tuple(group_iterator)
        group_demand = sum(bid.quantity for bid in group)
        available = min(remaining_fractions, remaining_capacity // price, group_demand)
        if available == 0:
            break
        remainder_order = []
        awarded = 0
        for bid in group:
            floor, remainder = divmod(bid.quantity * available, group_demand)
            quantities[bid.bid_id] = floor
            awarded += floor
            remainder_order.append((remainder, bid.priority, bid.bid_id))
        remainder_order.sort(key=lambda item: (-item[0], item[1]))
        for _, _, bid_id in remainder_order[:available - awarded]:
            quantities[bid_id] += 1
        remaining_fractions -= available
        remaining_capacity -= available * price
        if available < group_demand:
            break
    results = tuple(
        BidAllocation(
            bid_id=bid.bid_id,
            quantity=quantities[bid.bid_id],
            unit_price_units=bid.unit_price_units,
            accepted_principal_units=quantities[bid.bid_id] * bid.unit_price_units,
            unallocated_secured_funds_units=bid.verified_funds_units - quantities[bid.bid_id] * bid.unit_price_units,
        )
        for bid in ordered
    )
    gross = max_raise_units - remaining_capacity
    return AuctionAllocation(
        allocations=results,
        gross_accepted_units=gross,
        remaining_fractions=remaining_fractions,
        remaining_capacity_units=remaining_capacity,
        target_met=gross >= min_target_units,
    )
