# Auction Allocation Component

The backend contains an internal, deterministic allocation calculation for the first primary funding auctions. It implements the owner choices D-051 through D-057. It is not yet connected to bid submission, custody, payment proof, auction closing, holdings or refunds. Public offerings remain funding not open.

## Selected Rules

Buyers bid for a quantity of fractions at a price per fraction. Higher prices are considered first. Each winner pays their own bid price. A bid must have verified funds covering its entire requested principal before it becomes active; the calculation requires that coverage as an input precondition and cannot verify it independently.

Within an equal-price group, allocate available whole units proportionally to requested quantities. Take each bid's floor allocation, then assign remaining units by largest fractional remainder. If remainders tie, use the earlier trusted verified-bid order. The input's list order never determines priority.

Both disclosed fraction supply and gross maximum-raise capacity constrain allocations. For each price group, the available quantity is the minimum of remaining supply, total group demand, and the whole units affordable under the remaining raise capacity.

If a group remains unfilled and the remaining capacity cannot afford one more unit at that price, stop the entire allocation. Do not skip its higher-priced demand to fill cheaper bids. If a group is fully filled, the next lower-price group is considered normally. Leave unusable capacity unallocated.

## Exact Units And Inputs

All quantities and money amounts use integers. Quantity is expressed in a declared indivisible allocation unit; the eventual offering terms must fix that unit and its rights. Unit prices and secured funds use the same explicitly configured payment denomination. No token/network, decimal conversion, foreign exchange, fee, gas charge, or reserve price is inferred here.

Supply, target and maximum are explicit inputs. The target must be positive and no greater than the maximum. Each bid has a bounded unique identifier, positive quantity and unit price, covering secured funds, and a unique nonnegative trusted priority. All bids are validated, including bids that would receive nothing. Booleans, floats, Decimal objects, duplicate identifiers/priorities, underfunding, and invalid limits are rejected.

The technical amount/quantity bound is `10**78 - 1`; bid principal must also fit that bound. Exact Python integer intermediates prevent rounding or overflow in proportional allocation. Aggregate demand and secured funds across many bids can exceed a single amount's bound. Up to 1,000 bids are accepted per calculation. These are technical bounds, not configured platform economics.

## Result And Conservation

The immutable result includes each bid's allocated quantity, accepted principal at its own price, and unallocated secured amount, including zero-allocation bidders. It also reports total accepted principal, remaining supply/capacity and whether the allocation's gross principal reaches the explicit target before fees. Total allocated quantity is the sum of its per-bid quantities.

For every bid:

`secured funds = allocated quantity * bid price + unallocated secured amount`

Total allocated quantity cannot exceed supply, and total accepted principal cannot exceed the maximum raise. Identical bids and priorities produce the same result even when the input list is rearranged. The calculation does not mutate the input or assign priority from user-controlled ordering.

The target result is a calculation, not durable target-attainment evidence or a rights-start timestamp. A funded bid reservation is not an accepted contribution until the eventual auction and settlement workflow establish that fact.

## Worked Example

Assume eight whole allocation units, a maximum raise of 16 payment units, and a target of 12. These numbers are test examples, not platform defaults.

| Bid | Quantity | Price per unit | Covering funds | Allocated quantity | Accepted principal | Unallocated funds |
| --- | --- | --- | --- | --- | --- | --- |
| A | 4 | 3 | 12 | 3 | 9 | 3 |
| B | 2 | 3 | 6 | 2 | 6 | 0 |
| C | 2 | 1 | 2 | 0 | 0 | 2 |

The price-3 group can receive five units under the cap. Its proportional shares are 3 1/3 and 1 2/3, so largest remainder gives B the final whole unit. Principal is 15. The remaining capacity of 1 cannot fill A's remaining price-3 demand, so C receives nothing even though its lower price fits that capacity. Three supply units remain. The target of 12 is reached by this allocation; a target of 16 would not be.

## Integration Still Required

The eventual caller must persist and freeze the eligible bid set, accepted terms, verified funding evidence, trusted ordering and closing cutoff before applying results. Repeated invocation is deterministic but does not provide database serialization, duplicate-payment protection or authoritative bid admission. Multiple bids per member, replacements, cancellation, bid visibility, reserve prices and late-arrival treatment remain to define.

Unallocated secured funds are not proof of an executed return. If a raise fails, accepted principal must also be included in the failed-offering return workflow; the unallocated amount alone is not the full return. Payment eligibility, custody, settlement, fee treatment, token delivery/unwind and journal posting require their own authorized, durable workflows.

This component adds no auction endpoint, database migration or external transaction. Tests exercise arithmetic and invariants rather than provider readiness. See the local task board for verification results and the [financial journal](financial-journal.md), [funding lifecycle](discovery/05-funding-lifecycle.md), and [decision log](discovery/README.md) for adjacent responsibilities.
