# Eligibility, Trading, And Token-Linked Rights

Status: D-022 through D-025 establish token-linked revenue rights, all transfers through TheBlueMaroon, and retained amounts owed during suspension. D-023 supersedes D-020. Enforcement architecture below is proposed; no new transfer restriction or payout behavior is implemented.

## Confirmed Policy

- Revenue rights follow the tokens.
- A receiving wallet must be verified on the platform and meet KYC and account authorization requirements before payouts.
- Trading is restricted to eligible platform wallets and must use TheBlueMaroon.
- All revenue-token transfers use the app, including gifts and moves between a person's own wallets.
- Suspension holds payouts while preserving amounts owed; payment resumes only after eligibility restoration under procedures to define.
- The primary purchase-and-holdings milestone precedes enabled buyer-to-buyer resale.
- Verified accepted purchases deliver fixed-right tokens, which stay locked until the fundraising deadline and verified target success. Initial delivery is distinct from a holder transfer.

There is no selected direct-transfer exception for gifts or same-owner wallets. Controlled recovery and mint/burn rules still need explicit design. The requirement that transfers use the app does not automatically enable gift or wallet-move features in the standalone milestone. Token ownership, amounts owed, current eligibility, and action authorization are separate facts.

## Proposed Trade And Rights Flow

```mermaid
flowchart TD
    I["Trade, gift, or own-wallet move requested through TheBlueMaroon"]
    E["Check authenticated account, wallet proof, KYC, and action permission for both sides"]
    G["Check primary/resale gate and accepted terms"]
    A["Authorize specific settlement and token movement: mechanism OPEN"]
    C["Enforce authorized movement on chain and verify final settlement"]
    H["Update token-linked rights and position history"]
    P["Calculate entitlement under terms; check current recipient eligibility"]
    S["Eligible: authorize payout and verify actual settlement"]
    U["Suspended: retain amount owed and hold payout"]
    V["Re-verification and authorized eligibility restoration"]

    I -->|"Proposed action"| E
    E -->|"Eligible participants only"| G
    G -->|"Action enabled"| A
    A -->|"Bound authorization"| C
    C -->|"Proven outcome"| H
    H -->|"Relevant holding history"| P
    P -->|"Payment permitted"| S
    P -->|"Suspended eligibility"| U
    U -->|"Holder seeks restoration"| V
    V -->|"Eligibility restored with evidence"| P
```

This is a target responsibility map, not an implemented transaction protocol. A connected wallet alone does not establish a verified platform link, current KYC, or authorization to trade. The exact role matrix, session requirements for interactive actions, and automatic versus claimed payouts remain open.

## Enforcement Gap

The current [share contract](../../contracts/FractionalVault.sol) inherits ordinary ERC-20 transfers without an eligibility or app-authorization hook. Frontend/API restrictions cannot by themselves enforce the new policy on direct contract calls. An allowlist alone also lets eligible addresses move tokens without proving an app-authorized trade.

The proposed contract design must consistently enforce the selected movement rules, including transfers initiated using allowances. OpenZeppelin 5.x identifies `_update` as the shared customization point for transfer, mint, and burn behavior; those action types require separately defined permissions. This is a design reference, not a selected implementation. [OpenZeppelin ERC-20 documentation](https://docs.openzeppelin.com/contracts/5.x/api/token/erc20).

Candidate responsibilities:

- Application authorization checks current account, linked wallet, KYC, actor permissions, and the applicable action/release gate for every movement type.
- Contract-level controls recognize only permitted movements and verify the chosen authorization mechanism. Exact trusted authorities, grants, expiry/replay protection, revocation, and failure behavior require design and review.
- Settlement binds token movement and payment to the accepted trade; a transfer event alone does not prove purchase payment.
- Position records follow proven token movements; stored month-end snapshots determine monthly allocation. Historical amounts owed must not be duplicated or reassigned by later transfer.
- Payout checks current recipient eligibility separately from calculating what is owed. Suspended amounts remain owed and are not forfeited or reassigned merely because eligibility is suspended.

Contract authorization can constrain recognized token movements. It cannot establish whether unrelated consideration or private agreements occurred elsewhere. Define the enforceable movement rule precisely rather than claim that a UI can prevent all off-platform economic arrangements.

## Proposed Suspension And Restoration Controls

| Information or event | Required distinction |
| --- | --- |
| Token-linked entitlement | Continues to be determined under the accepted terms and position history; suspension does not erase amounts owed. |
| Payout permission | Held while the holder is ineligible. Exact suspension and restoration authorities remain open. |
| Payment already submitted | Reconcile the real transaction outcome separately; changing account status is not evidence that a payment was cancelled. |
| Restoration | Recheck wallet/account association and current KYC/authorization before authorizing a held payment. |
| Amount already paid | Retain settlement evidence and exclude it from unpaid amounts; restoration must not cause duplicate payment. |

This control design implements the agreed policy at a logical level only. Exact accounting cutoffs, actor permissions, revocation behavior, scheduling, and proof remain to be specified and tested.

## Decisions Still Needed

1. Which app-routed non-trading features belong in each milestone, plus controlled recovery and mint/burn permissions.
2. Role/capability matrix, KYC freshness/suspension, and wallet/account changes.
3. Authorization authority, contract enforcement, revocation, and emergency controls.
4. Monthly holding cutoff, pending-transfer treatment, and rights-term start/expiry.
5. Eligibility-restoration evidence, held-payment scheduling, and reconciliation of retained amounts and pending payments.

See the [decision log](README.md), [release gates](04-release-gates.md), and [revenue flow](03-revenue-flow.md).
