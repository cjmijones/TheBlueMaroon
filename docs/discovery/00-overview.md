# TheBlueMaroon Target Overview

Status: first target capability map with decisions through D-057 linked below. D-020 is superseded. Agreed direction and proposed processing are shown together; no deployment or operating readiness is claimed.

## Product Goal

Help creators with semi-established audiences fund planned content by offering token-linked revenue rights. The pilot targets U.S. individual buyers and U.S. individual/business creators under eligibility criteria still to define. The standalone primary-and-servicing system includes stablecoin funding/purchases, holdings, monthly reporting, and distributions before gated resale. The broader exchange remains the destination.

D-051 through D-057 include auctions in the first funding flow: quantity and price-per-fraction bids, pay-as-bid winners, verified covering funds before activation, proportional equal-price allocation, largest-remainder rounding with verified-order ties, and stopping at an unaffordable highest unfilled price. Bid custody/proof, changes, acceptance and closing still need definition; published pages keep funding closed.

```mermaid
flowchart TD
    C["Creator: individual/business onboarding and one-time manual approval"]
    R["Offering: automated checks and platform-policy validation"]
    O["Offering: creator-selected terms, sale option, target, and deadline"]
    V["Public: browse approved published offerings"]
    B["Eligible buyer: verified accepted purchase delivers locked fixed-right tokens"]
    F["Track target attainment and fundraising-window outcome separately"]
    RF["Target missed: return buyer payments"]
    H["Target attained: rights term starts; fundraising remains open"]
    M["Standalone scope: monthly reports and creator-funded profit payouts"]
    P["Holder: eligible payout or retained amount owed during suspension"]
    G["Later gate: app-mediated buyer-to-buyer resale"]
    X["Long-term destination: broader exchange"]

    C -->|"Approved creator submits offering"| R
    R -->|"Pass automated rules to define"| O
    O -->|"Publish permitted terms"| V
    V -->|"Purchase intent"| B
    B -->|"Stablecoin purchase flow"| F
    F -->|"Target reached under accepted rules"| H
    F -->|"Target missed under accepted rules"| RF
    H -->|"Ongoing revenue-rights servicing"| M
    M -->|"Verified entitlement and payment process"| P
    P -->|"Primary and servicing accepted; resale readiness required"| G
    G -->|"Further capability expansion"| X
```

This is a capability/dependency view, not a complete transaction sequence. Effective holding time, fundraising close/allocation, and payment implementation remain open. No publication or profit guarantee follows from successful funding. Buyers bear late/non-publication risk after funding; misconduct and reporting failures need separate policies.

Current funding/allocation rules through D-050: target success uses gross accepted principal before fees; rights start then, while fundraising stays open to deadline within the maximum. Partial fills return excess. Verified accepted purchases deliver fixed per-unit rights; unsold rights stay with the creator. Tokens stay locked until deadline and verified success. Creator proceeds release then after verification and the funding-fee deduction. Monthly holder shares use month-end snapshots with holder-paid distribution fees. Core terms lock after first buyer commitment. See the [internal rulebook](12-internal-rules.md) for remaining evidence, precision, formula, and unwind details.

All revenue-token transfers, including gifts and own-wallet moves, must use the app. Gifts or wallet-move functionality is not automatically part of the first milestone. Revenue rights follow tokens subject to recipient wallet verification, KYC, and authorization. Suspended holders retain amounts owed until eligibility is restored. The current share contract does not enforce this target movement policy.

## Read The Views By Question

| Question | View |
| --- | --- |
| What has the owner decided, and what is still open? | [Decision log and charter](README.md) |
| What does the first complete creator-to-buyer path look like? | [Product journey](01-product-journey.md) |
| Which systems exist in source, and where are the gaps? | [Existing foundation](02-system-context.md) |
| How are profit, creator funding, and holder payments separated? | [Revenue flow](03-revenue-flow.md) |
| What stands alone, and when does resale become available? | [Release gates](04-release-gates.md) |
| How do target success, failure, and publication risk differ? | [Funding lifecycle](05-funding-lifecycle.md) |
| What controls token movements and payout eligibility? | [Eligibility and transfers](06-eligibility-and-transfers.md) |
| Which payment assets are candidates? | [Stablecoin shortlist](07-stablecoin-shortlist.md), pair deliberately deferred |
| What may creators choose, and who sets the boundaries? | [Offering policy](08-offering-policy.md) |
| Who can browse, buy, and publish? | [Access and review](09-access-and-review.md) |
| How do configured fees relate to payments and refunds? | [Fees and settlement](10-fees-and-settlement.md) |
| Who signs for an individual or business creator? | [Participants and creator entities](11-participants-and-creator-entities.md) |
| Why use each technology and how do the systems interact? | [Stack and system design](13-stack-system-design.md) |
| Does the structure still fit, and what should we keep or change? | [Architecture review and recommendations](14-architecture-review.md) |

## Next Design Gates

Current focus is the [internal rulebook](12-internal-rules.md): offering close/term/change rules, fee formulas, monthly allocation, internal bounds, automated checks, actor/entity authority, and payment/recovery behavior. Detailed regulatory-limit work is deferred under D-038 and is not a prerequisite to functional/synthetic development. Monthly reports/distributions remain required in the standalone milestone. The coin/network decision stays open until its integration/deployment is addressed.

Actual rollout still needs its own verification and authorization. Earlier local tests of auth, KYC, finality, and wallet recovery do not establish that this complete revenue-rights product is operational.

## Proposed Implementation Sequence

This is a dependency outline for review, not a completion claim. Internal rules and a working, testable system come first under D-038; detailed regulatory limits are parked for later. Synthetic/local verification and operating launch remain separate milestones.

| Order | Work package | Completion evidence to define |
| --- | --- | --- |
| 1 | Internal rules and worked offering | Rights/term/start/change rules, actor/entity authority, internal participant eligibility, first sale formats, policy bounds, fees, and worked funding/refund/monthly profit scenarios. |
| 2 | Access and creator admission | Public published-only reads; private records protected; individual/business creator admission, authorized representatives, wallet/KYC/entity readiness, and later automated offering checks. |
| 3 | Offering terms and policy | Versioned creator choices, permitted sale adapters, target/deadline validation, public disclosures, and recorded buyer acceptance with defined change/cancellation rules. |
| 4 | Controlled token movement and primary funding | Enforcement for every app-authorized token movement; proven stablecoin payment/allocation, target success/release, failed-target returns, and unresolved-outcome recovery. Coin/network chosen before its integration/deployment. |
| 5 | Holdings and monthly servicing | Token-linked position history/cutoffs, evidenced revenue/expenses, independent monthly profit, creator funding, configured fees, distributions, suspended amounts held, and statements. |
| 6 | Standalone end-to-end gate | Complete public-to-private creator/buyer journey, target failure, account/entity changes, concurrent/duplicate requests, payment uncertainty, suspended/restored eligibility, and operator recovery under the agreed test/launch scope. |
| 7 | Gated resale | Separately specified orders/pricing, seller commitment, payment-versus-token settlement, entitlement changes, cancellation, fees, and recovery; primary and servicing remain independently usable. |

Use the existing source gaps to size these packages; do not treat all source-defined NFT/wallet/KYC components as replacements for the missing revenue-rights, business-creator, payment, or review workflows. Detailed implementation tasks remain in the local task board.
