# Initial Internal Rulebook

Status: the current functional-build focus under D-038. Confirmed rules below summarize owner decisions; controls and state names are design proposals. Unanswered economic choices and numerical bounds remain explicitly open. This document is not an implemented rule engine.

## Working Sequence

Define internal rules, resolve implementation-critical choices, exercise them with worked scenarios, and then encode them in application/contract behavior and meaningful tests. Detailed regulatory-limit work is deferred until the app is working. Preserve a separate later launch-planning workstream; do not remove the already-selected auth/KYC, wallet, transfer, or payment controls.

## Confirmed Business Rules

| Area | Initial rule | Decision references |
| --- | --- | --- |
| Public access | Published offering pages are public. Buying requires sign-in, verified wallet, KYC, and applicable internal eligibility. Private records remain private. | D-030, D-031 |
| Participants | The pilot targets U.S. individual buyers and individual/business creators. Business actions require a person/entity authority model still to specify. | D-033, D-035 |
| Creator admission | Approve creators manually once, with creator/content review and KYC. Later offerings publish after automated checks. | D-029, D-032 |
| Offered asset | One specified planned content item per offering. Buyers receive token-linked revenue rights; no content ownership/control grant is selected. | D-002, D-005, D-006, D-015 |
| Creator choices | Creator chooses permitted sale option, share, duration, target, and deadline within platform limits. Expense categories/caps are disclosed before purchase. | D-009, D-012, D-026, D-027 |
| Funding | Initial purchases use stablecoins, with the coin/network pair deliberately open. Release creator funding after target success; return buyer payments after target failure. | D-016, D-018, D-021, D-028 |
| Publication risk | Buyers bear ordinary delay/non-publication risk after successful funding, with no automatic platform remedy solely for that outcome. Misconduct and reporting/payment failures are separate questions. | D-019 |
| Token movement | Revenue rights follow tokens. All revenue-token transfers, including gifts and own-wallet moves, must use TheBlueMaroon. Exact permitted movement types and controlled recovery remain to specify. | D-022, D-023, D-024 |
| Monthly economics | Revenue can come from all sources and reaches the creator first. Use profit after agreed, evidenced expenses. Each month stands alone; no loss carryforward. Creators report and fund distributions monthly. | D-007, D-008, D-010 through D-014 |
| Payout eligibility | Recipient wallet/account/KYC eligibility is required. Suspension holds payout while preserving amounts owed; restoration must not pay the same obligation twice. | D-022, D-025 |
| Fees | Fees apply to transactions, initial funding, and monthly distributions. The platform configures fees by action; rates, bases, payers, and timing remain open. | D-034, D-036 |
| Delivery | The first standalone system includes primary funding/purchases, refunds, holdings, monthly reporting, and distributions. Resale follows a separate gate. | D-017, D-037 |
| Close and maximum | Keep fundraising open to the deadline after early target success, accepting no more than the disclosed maximum. | D-039 |
| Rights start | The offered rights duration starts when the funding target is reached. | D-040 |
| Terms lock | Core terms lock after the first buyer commits. Changing them requires a new offering. | D-041 |
| Creator release and fee | After deadline and final verification, release successful fundraising proceeds less the creator-paid funding fee. Measure target success using gross accepted contributions before fees. | D-042, D-048, D-049 |
| Partial fills | Fill remaining maximum capacity and return excess; excess grants no tokens or accepted contribution credit. | D-043 |
| Fixed fractions | Each fraction represents a fixed portion of the offered rights; the creator keeps unsold rights. Buyer delivery follows verified accepted purchase payment. | D-045, D-046 |
| Funding transfer lock | Delivered tokens stay locked until deadline and verified funding success. Other app, eligibility, and resale gates continue after the funding lock clears. | D-047 |
| Monthly allocation and fee | Use month-end holdings snapshots, calculate gross fixed-right entitlement, then deduct the holder-paid distribution fee. | D-044, D-050 |

D-020 is historical and superseded. Do not use it to allow unrestricted direct transfers in the target design.

## Proposed Funding States

```mermaid
flowchart TD
    D["Draft: proposed terms and creator choices"]
    O["Open: approved creator and automated checks passed"]
    V["Verify purchase payment"]
    A["Partial-fill capacity and deliver accepted fixed fractions under lock"]
    EX["Record excess return due"]
    C["Record gross accepted contributions and funding progress"]
    F["First verified target attainment: record rights-term start"]
    K["Fundraising stays open to deadline within disclosed maximum"]
    Z["Deadline reached: fundraising closed"]
    U["At deadline after verification: creator amount due less funding fee"]
    L["Verified success at deadline: funding lock clears; other gates remain"]
    P["Creator release pending"]
    S["Creator release verified"]
    X["Target failure under deadline rules"]
    R["Buyer refund due"]
    RP["Refund pending"]
    RS["Refund verified"]

    D -->|"Valid publish action"| O
    O -->|"Buyer payment evidence"| V
    V -->|"Verified payment principal"| A
    A -->|"Accepted amount and delivery"| C
    A -->|"Excess amount"| EX
    C -->|"First verified target crossing"| F
    F -->|"Continue accepting within capacity"| K
    K -->|"Further contribution evidence"| C
    C -->|"Target already reached"| K
    K -->|"Deadline reached"| Z
    Z -->|"Final accepted amounts and success verified"| U
    Z -->|"Funding success verified"| L
    U -->|"Authorized transfer submitted"| P
    P -->|"Settlement proof"| S
    C -->|"Fundraising fails"| X
    X -->|"Return obligation established"| R
    R -->|"Authorized return submitted"| RP
    RP -->|"Settlement proof"| RS
```

These are separate information states, not an assumption that one database enum or transaction covers them all. A payment intent, verified contribution, reached target, amount due, submitted transfer, and settled transfer require distinct evidence. Unknown or failed transfers need explicit recovery states; missing evidence never proves successful settlement. Partial returns, cancellation, overpayment, fee/gas handling, and late-payment races remain to specify.

## Independent Offering Facts

| Fact | Initial rule or design interpretation |
| --- | --- |
| Funding window | Open until the disclosed deadline; reaching the target does not close it. Capacity can be exhausted while the window remains open. |
| Minimum target | The threshold for successful fundraising and the rights-term start. Target amount/accounting evidence must be specified. |
| Maximum raise | The ceiling for accepted fundraising, distinct from the target. Partially fill remaining capacity and return excess under D-043; respect unit/lot and precision rules still to define. |
| Term start | Record first verified target attainment once. Repeated requests or later contributions must not create another start event. |
| Term expiry | Working interpretation: one offering start and expiry under the locked duration. Later buyers enter the remaining offering term; exact calculation/allocation rules remain to specify. |
| Creator release | Wait for deadline and verified final success/amounts. Deduct the configured funding fee from creator proceeds; do not release excess-return money to the creator. |
| Terms lock | Core terms become immutable at first qualifying buyer commitment. Define that event for each sale format and preserve it atomically. |

This separation permits funding-open/target-reached/rights-active/tokens-locked while creator release still waits for deadline. Initial buyer token delivery is permitted; subsequent transfer is locked. Clearing that lock does not enable resale before its separate gate.

## Proposed System Controls

- Apply financial-action permissions on the server and at the selected contract movement boundary. UI visibility is not transaction authorization.
- Bind actions to an actor, wallet/entity authority, offering, applicable terms/policy version, network/asset, and concrete intent.
- Preserve accepted terms and their evidence. Lock core terms after first buyer commitment; changes require a new offering. Define the full core-field set and commitment event before implementation. Operational state changes must not silently rewrite locked economics.
- Record amounts in a declared asset/precision and preserve original economic events. Separate fees, creator expenses, funding, amounts owed, and actual payments.
- Make retries recover the same intended action and outcome rather than create duplicate allocation, release, refund, or distribution.
- Preserve ownership/entitlement history and held amounts through account changes, transfer, suspension, and restoration.
- Determine publication status, reporting completeness, revenue/expense evidence, and actual profit independently. Lack of a report is not proof of zero revenue.
- Define reviewer, policy-change, recovery, and payout permissions explicitly, with evidence of the authorized action. No unrestricted administrative transfer authority is selected.

These are engineering design responsibilities. Exact mechanisms, event schemas, storage, and implementation checks are not finalized here.

## Configurable Internal Policy

| Configuration | Still to choose |
| --- | --- |
| Sale menu | D-051 through D-057 select quantity/unit-price auctions, pay-as-bid, verified covering funds, proportional equal-price allocation, largest-remainder rounding with verified-order ties, and stopping at an unaffordable highest unfilled price. Custody/proof, active bid changes/closing, other formats, and rights/supply treatment still need implementation rules. |
| Share/term bounds | Permitted shares/durations, exact target-start evidence, duration arithmetic, cap policy, and expiry/later-entry treatment. |
| Funding bounds | Minimum target and maximum raise, deadline range/timezone, gross accepted-principal accounting, precision/lot handling, cancellation, and refund execution. Release is at deadline after verification; cap overflow is partially filled/returned. |
| Expense policy | Allowed categories, cap setting, shared-cost allocation, evidence, recognition, review, and corrections. |
| Monthly allocation | Month-end snapshot timezone/evidence, fixed unit entitlement and inventory, profit recognition, partial/zero/negative months, fee/rounding, payout timing, and restoration. No time weighting is selected. |
| Fee schedule | Enabled actions, payer, base, rate/minimum/cap, timing, refunds/reversals, and interaction with creator expenses. |
| Actor policy | Creator/entity evidence, automated checks, role/capability matrix, approval validity, suspension/restoration, recovery. |
| Payment setup | Coin/network intentionally deferred; custody, settlement, supported asset/precision, fees/gas, refunds, and payout route. |

No production numerical defaults are selected by this table. Use explicit labeled test fixtures to exercise candidate bounds. Missing required configuration should be handled deliberately, rather than silently becoming unlimited permission or a hidden economic assumption.

## Worked Scenario Checklist

Use symbolic target T, collected verified amount C, monthly covered receipts R, agreed eligible expenses E, offered share S, holder position history H, and fee policy F. Exact values and formulas follow the remaining decisions.

| Scenario | Required internal outcome |
| --- | --- |
| C is below T and the offering remains open | Preserve contributions and visible funding status. Do not release creator funds. |
| C reaches T before the deadline | Record term start once; continue to deadline within the maximum. Delivered buyer tokens remain locked and creator funds wait for deadline verification. |
| A purchase exceeds remaining capacity | Accept only the remaining valid allocation, deliver only its fixed-right tokens, and record/return the excess separately. Never credit excess toward T. |
| C reaches the maximum before deadline | Accepted capacity is full; distinguish this from window close. Any received amount above valid capacity becomes a return obligation. |
| More buyers enter after target attainment | Preserve term start and the fixed right per fraction. Creator-unsold inventory decreases; prior buyers' per-unit rights do not shrink. Use the selected month-end snapshot. |
| Deadline failure with C below T | Establish buyer return obligations. Show due, pending, and proven return outcomes separately. |
| Funded content is late or unpublished | Apply buyer-borne publication risk; keep status/reporting/misconduct questions separate from failed-target returns. |
| Monthly report supplies R and E | Verify attribution and agreed expense policy, then calculate the independent period under S, H, and F. No earlier loss carries forward. |
| Holder becomes suspended with an amount owed | Retain the obligation and hold payment. Eligibility restoration rechecks permission and excludes amounts already paid. |
| A transfer is attempted outside the app | Target contract policy rejects unauthorized movement. The current source contract does not yet implement this. |
| The same action or payment proof is retried | Recover its state; do not create a second economic effect. |
| A creator attempts to edit core terms after first commitment | Reject modification of that offering's locked core terms. A changed proposal requires a new offering and cannot rewrite the original commitments. |

## Fixed Rights And Monthly Calculation Outline

The following is a proposed calculation representation of the selected model, not a complete implementation or numerical default. Let P be covered period profit under the agreed expense/recognition rules, S the offered share, N the fixed total fraction units representing that offered share, and B the holder's balance in the stored month-end snapshot. The conceptual gross entitlement is P multiplied by S/N multiplied by B, subject to rules for nonpositive and partial periods. Unsold rights stay with the creator; do not shrink N to the number sold and unintentionally change a previously purchased unit's entitlement.

Record the gross holder amount, configured holder-paid distribution fee, and net payable separately. Fee formulas, rounding, minimum payouts, creator-retained-right handling, and exact snapshot/time/chain evidence still need specification. A later transfer or eligibility change must not silently rewrite the stored snapshot or redistribute suspended amounts.

## Immediate Discovery Questions

The normal-path choices are now settled: deadline creator release, partial fill and excess return, fixed-right buyer delivery after verification, transfer lock through successful close, gross target basis, creator-paid funding fee, month-end snapshots, and holder-paid distribution fee.

Next specify failed-offering token unwind, exact snapshot/time evidence, first/last partial months and expense recognition, fee/rounding formulas, concrete bounds, and supported sale formats. These are internal implementation decisions; detailed regulatory-limit research remains parked under D-038.

See the [decision log](README.md), [offering policy](08-offering-policy.md), [funding lifecycle](05-funding-lifecycle.md), [fees](10-fees-and-settlement.md), and [overview](00-overview.md).
