# Standalone Primary System And Gated Resale

Status: current decisions through D-025 establish the standalone primary milestone before resale, all revenue-token transfers through TheBlueMaroon, and retained amounts owed during suspension. D-020 is superseded. Controlled recovery and exact enforcement remain open. No runtime gate, contract restriction, or payment behavior is implemented by this document.

## Delivery Boundaries

| Milestone | Intended outcome | Boundary |
| --- | --- | --- |
| A: standalone primary and servicing | Approved U.S. individual/business creators offer planned-content rights. Eligible U.S. individual buyers purchase with stablecoins, track holdings, and receive the working monthly reporting/distribution lifecycle. | Must function without resale, an order book, matching, or a secondary buyer. Includes failed-target returns, held amounts during suspension, and fee handling under rules to define. |
| B: gated buyer-to-buyer resale | Eligible platform wallets trade interests through TheBlueMaroon under a defined settlement model. | Requires Milestone A acceptance plus resale readiness and enforceable authorization. Every token transfer must use the app; non-trading feature availability is separately scoped. |
| Wider exchange | Expand the market and operating capabilities toward the long-term exchange destination. | Builds on evidenced primary and resale capabilities; no exchange infrastructure is selected by this staging decision. |

Monthly reporting and holder distributions are required in the first standalone system under D-037. Gate A therefore covers primary funding/purchases, refunds, holdings, profit reporting, creator-funded distributions, held payouts, and supporting controls. Exact acceptance evidence, test versus real funds, and operating launch permission remain open.

```mermaid
flowchart TD
    O["Planned-content offering: terms, expense policy, and eligibility"]
    P["Stablecoin initial purchase and proven settlement"]
    H["Durable holdings, accepted terms, history, and recovery"]
    M["Working monthly reports, creator-funded distributions, and held payouts"]
    A["Gate A: standalone primary and servicing acceptance"]
    S["Standalone primary-and-servicing system"]
    R["Separate resale readiness review"]
    B["Gate B: enable buyer-to-buyer resale"]

    O -->|"Approved offering"| P
    P -->|"Verified successful purchase"| H
    H -->|"Ongoing rights lifecycle"| M
    M -->|"End-to-end acceptance evidence"| A
    A -->|"Accepted under agreed criteria"| S
    S -->|"Optional next capability"| R
    R -->|"Resale criteria and authorization satisfied"| B
```

This is a dependency and release map. The standalone milestone remains usable while resale is unavailable. A path to Gate B is not evidence that either gate has passed.

## Proposed Gate A Acceptance Evidence

- Agreed scope for the pilot: participants, test versus real funds, supported stablecoin/network, and required revenue-servicing coverage.
- One planned item has a stable identity and accepted, versioned offering terms, including share, duration, expense policy, funding target, buyer-borne publication risk, and failed-fundraising handling.
- Creator and buyer permissions, linked wallets, and applicable eligibility are enforced at the chosen boundaries.
- Purchase intent, accepted terms, stablecoin payment, allocation, effective holding, and target-based creator release or failed-funding resolution reconcile without duplicate fulfillment.
- Holdings and history survive retries, reloads, account changes, and lost responses. Unresolved payment outcomes remain recoverable and are not presented as settled positions.
- Failed funding, unsuccessful payments, cancelled offerings, delayed/unpublished content, and authorized repairs have defined states and responsible operators.
- Monthly reporting, expense verification, creator funding, fee records, distribution/held-payment behavior, statements, and support have complete milestone evidence.
- Creator/entity admission, automated later-offering checks, public/private data boundaries, and U.S. individual buyer eligibility have defined and verified controls.
- No secondary market component is needed to complete the primary journey or reconstruct its records.
- Continued fundraising after target success, one recorded term start, maximum enforcement, deadline close/failure, and atomic core-term locking have explicit scenarios and evidence. Deadline creator release and fixed-unit additional-purchase allocation are selected; exact proof, precision, and protocol details remain to implement.
- Verify the now-selected deadline creator release, gross target basis, fixed-unit rights, verified-payment buyer delivery, pre-close transfer lock, partial-fill/excess returns, creator-paid funding fee, month-end snapshot, and holder-paid distribution fee. Remaining precision, formulas, unwind, and evidence rules still need completion.

These are candidate acceptance areas, not completion claims or permission to use real funds. Current NFT receipt verification and wallet-recovery tests do not prove stablecoin purchase behavior.

## Proposed Gate B Acceptance Evidence

- Gate A is accepted and remains independently operable.
- Resale pricing/order model, fees, cancellation, expiry, matching or acceptance, and buyer/seller settlement are specified and verified.
- The seller's transferable position cannot be oversold or simultaneously committed to conflicting sales.
- Buyer/seller eligibility, accepted terms, direct-transfer policy, and rights transfer are consistent across application and contract boundaries.
- Monthly entitlement cutoffs distinguish prior and new holders, with defined handling of pending trades, corrections, and failed settlement.
- Recovery, incident controls, reconciliation, and operator actions cover secondary trades without rewriting primary purchase evidence.
- A reviewed rollout decision explicitly enables resale; the primary system remains usable if resale is subsequently paused.

## Gate Enforcement To Design

Gate A is a delivery acceptance boundary. Gate B also requires product enforcement wherever resale orders or settlement can be initiated. UI controls alone do not establish an enforceable resale gate. Server-side initiation and settlement checks are candidate controls; their exact design follows the market model.

The latest rules require all revenue-token transfers through TheBlueMaroon, including gifts and own-wallet moves, under D-023/D-024. The existing [fractional vault](../../contracts/FractionalVault.sol) allows ordinary ERC-20 transfers and does not enforce this requirement. An allowlist alone would not prove app authorization. Design transfer and settlement controls together, including allowance/transferFrom paths, revocation, and controlled recovery. App-routed gifts or wallet moves are not automatically enabled in the initial milestone. See the [eligibility flow](06-eligibility-and-transfers.md). Existing chain-recovery and incident flags are not resale authorization gates.

Keep Gate B separate from primary purchase availability. Do not use an unimplemented resale service as the authority for accepted primary terms, settled positions, or primary recovery.

## Planned-Content Decisions Before Detailed Implementation

1. Target measurement, contribution custody, release evidence, failed-target deadlines/refunds, cancellation, and oversubscription.
2. Disclosure and status of buyer-borne publication risk, plus separate reporting, misleading-claim, and owed-payout procedures.
3. Pre-publication item identity and its later binding to published platform identifiers; ownership/provenance evidence and change control.
4. Start of rights duration and monthly reporting, treatment of months before revenue, and content removal/replacement.
5. Stablecoin/network, payment recipient/custody, settlement proof, allocation, precision, fees, and refund implementation.

The [discovery record](README.md) owns confirmed decisions and unresolved questions.
