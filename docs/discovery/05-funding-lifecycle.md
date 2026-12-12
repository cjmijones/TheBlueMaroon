# Initial Funding And Publication Risk

Status: current decisions through D-050; D-020 is superseded. Gross accepted contributions determine target success. Rights start at target attainment; fundraising continues to deadline within the maximum. Creator funds release at deadline after verification, less the creator-paid funding fee. Partial fills return excess, fixed fractions are delivered after verified purchase, and tokens remain locked until deadline plus verified success. Implementation/proof details remain open.

## Separate Funding And Production Outcomes

Target attainment starts the rights duration and establishes the success threshold using gross accepted contribution principal before fees. Fundraising continues until deadline within the maximum. Creator release waits for the deadline and verification of final accepted amounts. Target success and term start do not prove publication or revenue. Failed fundraising and post-funding publication failure remain distinct.

```mermaid
flowchart TD
    O["Offering: creator-selected terms, target, and deadline within platform limits"]
    P["Buyer makes a stablecoin contribution"]
    V["Verify payment and preserve contribution evidence"]
    A["Allocate remaining capacity; deliver accepted fixed fractions under transfer lock"]
    EX["Record and return excess payment; no tokens for excess"]
    F["Record gross accepted contributions and buyer holdings"]
    W["Target not reached: wait until creator-selected deadline under platform rules"]
    X["Funding target missed: return buyer payments"]
    T["First target attainment: record revenue-rights start"]
    K["Continue fundraising until deadline within disclosed maximum"]
    Z["Deadline reached: close fundraising"]
    C["Verify final amounts; release creator proceeds less funding fee"]
    R["Production/publication: buyer bears delay and non-publication risk"]
    M["Monthly reporting and profit-based payout process"]

    O -->|"Buyer accepts terms"| P
    P -->|"Payment evidence"| V
    V -->|"Verified purchase principal"| A
    A -->|"Accepted portion and locked delivery"| F
    A -->|"Excess portion"| EX
    F -->|"Target unmet"| W
    W -->|"Fundraising fails under deadline rules to define"| X
    F -->|"First verified target crossing"| T
    F -->|"Target already attained"| K
    T -->|"Fundraising remains open"| K
    K -->|"Further purchases within capacity"| P
    K -->|"Deadline reached"| Z
    Z -->|"Verified funding success and final amounts"| C
    C -->|"Funded content outcome is uncertain"| R
    R -->|"Reporting and actual revenue outcomes"| M
```

This is a proposed process, not an on-chain transaction sequence. It selects neither a custody contract nor a platform wallet. Target failure requires payment returns; refund authorization, execution, gas/fees, and cancellation details remain open. The monthly reporting start date and treatment of periods before publication require explicit operating rules.

Target state, funding-window state, capacity, rights-term state, and creator-payment state are independent. Rights start at the first verified target attainment, even if fundraising remains open and content is not yet published. Core terms lock after first buyer commitment under D-041. Do not treat an unpaid or unverified contribution as target evidence or reset the start on later contributions.

Initial buyer delivery under D-046 is permitted while the offering's subsequent transfer lock remains active. A holder's gift, own-wallet move, or resale stays blocked until the deadline and verified success, then remains subject to app authorization and applicable feature/eligibility gates. If funding fails, payments return and the token/rights unwind must be defined; this document does not select a burn or refund contract.

## Confirmed Product Policy

| Topic | Decision | Boundary |
| --- | --- | --- |
| Creator funding | At deadline after final amount verification and target success, deduct the funding fee from creator proceeds and release the creator amount. | Rate/base, other charges, proof, custody, and settlement/recovery details remain open. |
| Cap overflow | Fill remaining capacity and return the excess; only the accepted portion grants fixed rights. | Lot/precision, allocation races, return recipients/execution, fees/gas, and recovery remain open. |
| Buyer tokens | Delivered when the accepted purchase payment is verified; locked until deadline and verified success. | Issuance/inventory, proof/finality, atomicity, and failure unwind remain open. |
| Rights duration | Begins when the funding target is reached. | First verified attainment evidence, duration arithmetic, expiry, and later-entry allocation remain open. |
| Core terms | Locked after the first buyer commits; changes require a new offering. | Exact commitment event, full core-field set, and permitted non-core updates remain open. |
| Target failure | Return buyer payments after target failure under the creator-selected deadline and platform rules. | Deadline limits/timezone, refund recipient/authorization, execution, fees/gas, and allocation reversal remain open. |
| Publication risk | Buyers bear ordinary delay/non-publication risk; no automatic platform refund or compensation solely for that outcome. | Failed-target returns are separately required by D-021; unsuccessful payments and cancellation still need explicit procedures. |
| Trading and rights | All revenue-token transfers use TheBlueMaroon; rights follow tokens subject to recipient verification/KYC/authorization. Suspension holds payouts and preserves amounts owed. | Controlled recovery, entitlement cutoffs, restoration procedure, and exact enforcement remain open. |

The publication-risk choice does not settle handling of false claims, false revenue/expense reports, missing owed payouts, or other misconduct. Those require separate policies. The design should present the publication-risk choice in the terms and buyer journey without presenting funding success as a publication or return guarantee.

## Partial Fill And Excess Example

Arithmetic-only fixture with compatible units/lots and no test fees: maximum 100 principal units, already accepted 90, next received principal 20. Accept 10, grant only the rights attached to 10, and record an excess-return obligation of 10. Accepted funding becomes 100. Returning the excess remains a separate due/pending/verified process; the creator cannot receive it as fundraising proceeds.

This example selects no live prices, fee rates, minimum lots, or token precision. Actual fee/gas treatment, allocation order, and amount rounding need explicit rules. Reusing the same payment proof must not create another allocation or return. A later failed-target refund must also reconcile earlier returns without paying the same original principal twice.

## Proposed Information To Preserve

Funding fees are creator-paid and monthly distribution fees holder-paid. Exact fee formulas, transaction-fee payers, and refund fee/gas treatment remain open. See [fees and settlement](10-fees-and-settlement.md); a selected fee category is not approval of a refund deduction.

- Accepted offering terms, funding target, content identity, and buyer acknowledgment of the stated publication-risk allocation.
- Each payment's verification state, contribution amount, applicable coin/network, and relationship to an allocation or holding.
- Target measurement evidence, including treatment of pending payments, duplicate attempts, fees, reversals, and oversubscription.
- Creator release instruction, authorization, actual payment evidence, and recovery state.
- Offering failure, refund entitlement, payment attempts, and proven refund outcomes; refund due and refund settled are separate states.
- Content publication/status evidence and monthly revenue/expense reports, including periods with no publication or revenue.
- Position history and recipient eligibility when authorized transfers change the relevant holder.

These are logical requirements for discussion, not approved fields, tables, provider integrations, or implemented services.

## Next Decisions

1. Platform bounds for creator-selected targets/deadlines, return execution, cancellation, and pre-success custody.
2. When an allocation becomes effective and what happens to it if fundraising fails.
3. How to enforce app-authorized transfers and token-linked eligible-holder rights, and reconcile retained amounts after eligibility restoration.
4. Deferred coin/network selection before integration/deployment; token contract, precision, finality, custody, and payment/refund implementation.
5. Start of the rights term and monthly reporting, publication/status updates, and separate dispute or misconduct procedures.

See the [decision log](README.md), [primary journey](01-product-journey.md), and [release gates](04-release-gates.md).
