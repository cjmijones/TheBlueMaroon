# Documentation And Delivery Status

Snapshot: December 12, 2026. This publication preserves the product discovery, system design, implementation notes and verification records produced in the project workspace. It also includes the agent memory setup and its supporting scripts.

## Publication Boundary

The documentation branch is based on the current remote `main`. Application source changes, migrations, frontend/admin changes and application tests still held in the development workspace are not part of this publication. Implementation notes below describe that local work and its recorded verification, not features newly delivered by this documentation branch.

The local task board `AGENT_TODO.md`, credentials, machine-specific connector settings, Screenpipe recordings and temporary logs are not published. This page is the portable delivery overview; ongoing local tasks remain in the task board.

## Local Work Recorded In The Notes

| Area | Implemented locally and documented | Remaining integration or rollout |
| --- | --- | --- |
| Offering preparation | Private persisted drafts with ownership and version checks. | Publish application source and migrations with their own review and release verification. |
| Creator admission | Individual/business application and manual review flows. | Provider readiness, operating evidence and deployed access checks. |
| Offering publication | Explicit versioned policy, immutable snapshots and public eligible-only catalogue/detail. | Configure real business limits and complete coordinated application/schema rollout. Funding remains closed. |
| Financial journal | Balanced exact-unit entries, immutable history and verified idempotent retries. | Domain accounts/posting templates, payment proof, reconciliation and financial adapters. |
| Auction allocation | Pay-as-bid, proportional equal-price allocation, largest remainder, verified-order ties and cap-stop calculations. | Persisted auction/bid lifecycle, accepted terms, authoritative funded holds, closing and settlement. |
| Auth, KYC and chain recovery | Local hardening and verification are recorded in the integration notes. | Real provider/session checks, remaining workflow readiness and coordinated deployment. |

The most recent recorded application regression on November 14 passed 501 backend checks, with 18 opt-in checks skipped and 34 warnings. The auction calculation had 43 focused passing checks. Earlier journal, publication, creator and recovery notes describe separate database/browser checks. These are historical local results; application tests have not been rerun merely to publish documentation.

## Confirmed Auction Direction

D-051 through D-057 require auctions in the first funding flow. Buyers bid for a quantity at a price per fraction. Winners pay their own bid prices; active bids require verified covering funds. Equal-price demand is allocated proportionally, with indivisible units assigned by largest remainder and earlier verified order for ties. Stop when the highest unfilled price cannot fit the remaining raise capacity, rather than skipping it for cheaper demand.

Custody and payment proof, bid replacement/cancellation, per-member rules, commitment/closing evidence, coin/network, fees and actual settlement remain open or unimplemented. The pure allocator neither verifies external funds nor executes refunds or token delivery.

## Next Application Work

1. Define and persist auction configuration, accepted terms and the bid/closing state machine.
2. Establish verified funding and durable holds, including replacement, cancellation and ordering evidence.
3. Apply allocations atomically with journal records, durable work and reconciliation.
4. Complete failed-target returns, creator release and controlled token delivery/transfers.
5. Build holdings, monthly reports, evidence, entitlements, held obligations and distributions.
6. Verify the standalone journey before enabling the separate resale gate or preparing operating rollout.

The [decision log](discovery/README.md) and [internal rules](discovery/12-internal-rules.md) remain the product-intent references. Provider configurations, deployment state and historical incidents require their own dated evidence; none is changed by this publication.
