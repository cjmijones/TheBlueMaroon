from dataclasses import FrozenInstanceError
from decimal import Decimal
from itertools import permutations
from random import Random

import pytest

from app.services.auction_allocation import AuctionBid, MAX_UNITS, allocate_auction


def bid(bid_id, quantity, price, priority, extra=0):
    return AuctionBid(bid_id=bid_id, quantity=quantity, unit_price_units=price, verified_funds_units=quantity * price + extra, priority=priority)


def allocation_map(result):
    return {allocation.bid_id: allocation for allocation in result.allocations}


def test_equal_price_uses_proportional_largest_remainders():
    bids = [bid("large", 3, 10, 0), bid("small", 2, 10, 1)]
    result = allocate_auction(fraction_supply=2, max_raise_units=100, min_target_units=20, bids=bids)
    lines = allocation_map(result)
    assert (lines["large"].quantity, lines["small"].quantity) == (1, 1)
    assert (lines["large"].accepted_principal_units, lines["small"].accepted_principal_units) == (10, 10)
    assert (lines["large"].unallocated_secured_funds_units, lines["small"].unallocated_secured_funds_units) == (20, 10)
    assert result.gross_accepted_units == 20 and result.target_met
    assert result.remaining_fractions == 0 and result.remaining_capacity_units == 80


def test_equal_remainders_use_earlier_verified_priority():
    bids = [bid("third", 1, 10, 3), bid("first", 1, 10, 1), bid("second", 1, 10, 2)]
    result = allocate_auction(fraction_supply=2, max_raise_units=100, min_target_units=1, bids=bids)
    assert [(line.bid_id, line.quantity) for line in result.allocations] == [("first", 1), ("second", 1), ("third", 0)]


def test_cap_partial_high_price_group_stops_before_cheaper_bids():
    result = allocate_auction(fraction_supply=10, max_raise_units=11, min_target_units=7,
                              bids=[bid("high", 2, 6, 1), bid("low", 1, 5, 2)])
    lines = allocation_map(result)
    assert (lines["high"].quantity, lines["low"].quantity) == (1, 0)
    assert result.gross_accepted_units == 6 and result.remaining_capacity_units == 5
    assert result.remaining_fractions == 9 and not result.target_met


def test_fully_filled_high_price_group_allows_next_lower_price():
    result = allocate_auction(fraction_supply=10, max_raise_units=11, min_target_units=11,
                              bids=[bid("high", 1, 6, 1), bid("low", 1, 5, 2)])
    lines = allocation_map(result)
    assert (lines["high"].quantity, lines["low"].quantity) == (1, 1)
    assert result.gross_accepted_units == 11 and result.remaining_capacity_units == 0 and result.target_met


def test_cannot_afford_next_unfilled_price_does_not_skip_to_cheaper():
    result = allocate_auction(fraction_supply=10, max_raise_units=150, min_target_units=125,
                              bids=[bid("high", 1, 100, 1), bid("middle", 1, 80, 2), bid("low", 1, 20, 3)])
    assert [line.quantity for line in result.allocations] == [1, 0, 0]
    assert result.gross_accepted_units == 100 and result.remaining_capacity_units == 50


def test_unsold_fractions_and_unallocated_secured_funds_are_reported():
    result = allocate_auction(fraction_supply=5, max_raise_units=100, min_target_units=60,
                              bids=[bid("only", 2, 10, 7, extra=13)])
    line = result.allocations[0]
    assert (line.quantity, line.accepted_principal_units, line.unallocated_secured_funds_units) == (2, 20, 13)
    assert (result.remaining_fractions, result.remaining_capacity_units, result.gross_accepted_units, result.target_met) == (3, 80, 20, False)
    empty = allocate_auction(fraction_supply=5, max_raise_units=100, min_target_units=1, bids=[])
    assert empty.allocations == () and not empty.target_met
    with pytest.raises(FrozenInstanceError):
        line.quantity = 5
    with pytest.raises(FrozenInstanceError):
        result.target_met = True


@pytest.mark.parametrize("field,value", [
    ("bid_id", ""), ("bid_id", " " * 3), ("bid_id", "x" * 129), ("bid_id", "a\x00b"), ("bid_id", "\ud800"),
    ("quantity", True), ("quantity", 1.0), ("quantity", Decimal("1")), ("quantity", 0), ("quantity", MAX_UNITS + 1),
    ("unit_price_units", False), ("unit_price_units", 0), ("unit_price_units", -1), ("unit_price_units", MAX_UNITS + 1),
    ("verified_funds_units", True), ("verified_funds_units", 1.0), ("verified_funds_units", -1), ("verified_funds_units", MAX_UNITS + 1),
    ("priority", True), ("priority", Decimal("1")), ("priority", -1),
])
def test_bid_inputs_are_strict_and_bounded(field, value):
    values = {"bid_id": "a", "quantity": 1, "unit_price_units": 1, "verified_funds_units": 1, "priority": 0}
    values[field] = value
    with pytest.raises(ValueError):
        AuctionBid(**values)


def test_bid_exposure_must_fit_technical_bound_and_verified_funds():
    with pytest.raises(ValueError):
        AuctionBid("a", 2, MAX_UNITS, MAX_UNITS, 0)
    with pytest.raises(ValueError):
        AuctionBid("a", 2, 10, 19, 0)
    result = allocate_auction(fraction_supply=MAX_UNITS, max_raise_units=MAX_UNITS, min_target_units=MAX_UNITS,
                              bids=[AuctionBid("max", MAX_UNITS, 1, MAX_UNITS, 0)])
    assert result.gross_accepted_units == MAX_UNITS and result.target_met


@pytest.mark.parametrize("field,value", [
    ("fraction_supply", True), ("fraction_supply", Decimal("1")), ("fraction_supply", 0), ("fraction_supply", MAX_UNITS + 1),
    ("max_raise_units", False), ("max_raise_units", 0), ("max_raise_units", MAX_UNITS + 1),
    ("min_target_units", 0), ("min_target_units", 2.0), ("min_target_units", MAX_UNITS + 1),
])
def test_auction_configuration_is_strict_and_bounded(field, value):
    values = {"fraction_supply": 1, "max_raise_units": 1, "min_target_units": 1, "bids": []}
    values[field] = value
    with pytest.raises(ValueError):
        allocate_auction(**values)


def test_all_bids_are_checked_even_after_allocation_would_stop():
    first = bid("first", 1, 10, 0)
    second = bid("second", 1, 1, 0)
    with pytest.raises(ValueError):
        allocate_auction(fraction_supply=1, max_raise_units=10, min_target_units=1, bids=[first, second])
    duplicate = bid("first", 1, 1, 1)
    with pytest.raises(ValueError):
        allocate_auction(fraction_supply=1, max_raise_units=10, min_target_units=1, bids=[first, duplicate])
    with pytest.raises(ValueError):
        allocate_auction(fraction_supply=1, max_raise_units=1, min_target_units=2, bids=[])
    with pytest.raises(ValueError):
        allocate_auction(fraction_supply=1, max_raise_units=1, min_target_units=1, bids=[{"bid_id": "unvalidated"}])
    many = [bid(str(index), 1, 1, index) for index in range(1001)]
    with pytest.raises(ValueError):
        allocate_auction(fraction_supply=1, max_raise_units=1, min_target_units=1, bids=many)


def test_input_permutations_produce_same_auditable_result():
    bids = [bid("a", 5, 7, 4), bid("b", 2, 7, 1), bid("c", 3, 4, 3), bid("d", 1, 1, 0)]
    results = [allocate_auction(fraction_supply=5, max_raise_units=35, min_target_units=20, bids=ordering) for ordering in permutations(bids)]
    assert all(result == results[0] for result in results)
    assert [line.bid_id for line in results[0].allocations] == ["b", "a", "c", "d"]


def test_large_aggregate_demand_and_proportional_products_stay_exact():
    bids = [bid("later", MAX_UNITS, 1, 9), bid("earlier", MAX_UNITS, 1, 3)]
    result = allocate_auction(fraction_supply=MAX_UNITS, max_raise_units=MAX_UNITS, min_target_units=MAX_UNITS, bids=bids)
    lines = allocation_map(result)
    assert lines["earlier"].quantity == (MAX_UNITS + 1) // 2
    assert lines["later"].quantity == (MAX_UNITS - 1) // 2
    assert result.gross_accepted_units == MAX_UNITS and result.target_met
    three = allocate_auction(fraction_supply=MAX_UNITS, max_raise_units=MAX_UNITS, min_target_units=1,
                             bids=[bid(str(index), MAX_UNITS, 1, index) for index in range(3)])
    assert sum(line.unallocated_secured_funds_units for line in three.allocations) == 2 * MAX_UNITS
    assert sum(line.quantity for line in three.allocations) == MAX_UNITS


def test_documented_proportional_cap_example():
    result = allocate_auction(fraction_supply=8, max_raise_units=16, min_target_units=12,
                              bids=[bid("A", 4, 3, 0), bid("B", 2, 3, 1), bid("C", 2, 1, 2)])
    assert [(line.bid_id, line.quantity, line.accepted_principal_units, line.unallocated_secured_funds_units)
            for line in result.allocations] == [("A", 3, 9, 3), ("B", 2, 6, 0), ("C", 0, 0, 2)]
    assert (result.gross_accepted_units, result.remaining_fractions, result.remaining_capacity_units, result.target_met) == (15, 3, 1, True)


def test_many_integer_scenarios_conserve_units_and_respect_priority_groups():
    random = Random(287)
    for case in range(200):
        bids = [bid(str(index), random.randint(1, 9), random.randint(1, 10), index, random.randint(0, 5)) for index in range(random.randint(0, 12))]
        supply = random.randint(1, 25)
        cap = random.randint(1, 100)
        target = random.randint(1, cap)
        result = allocate_auction(fraction_supply=supply, max_raise_units=cap, min_target_units=target, bids=bids)
        lines = allocation_map(result)
        assert [line.bid_id for line in result.allocations] == [item.bid_id for item in sorted(bids, key=lambda item: (-item.unit_price_units, item.priority))]
        assert sum(line.quantity for line in result.allocations) + result.remaining_fractions == supply
        assert sum(line.accepted_principal_units for line in result.allocations) == result.gross_accepted_units
        assert result.gross_accepted_units + result.remaining_capacity_units == cap
        assert result.target_met == (result.gross_accepted_units >= target)
        for original in bids:
            line = lines[original.bid_id]
            assert 0 <= line.quantity <= original.quantity
            assert line.unit_price_units == original.unit_price_units
            assert line.accepted_principal_units == line.quantity * original.unit_price_units
            assert line.accepted_principal_units + line.unallocated_secured_funds_units == original.verified_funds_units
            if line.quantity < original.quantity:
                assert all(lines[other.bid_id].quantity == 0 for other in bids if other.unit_price_units < original.unit_price_units)
