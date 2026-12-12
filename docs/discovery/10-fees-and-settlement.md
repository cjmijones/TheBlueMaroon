# Configurable Fees And Settlement

Status: D-034 selects fees on transactions, initial funding, and monthly distributions. D-036 lets the platform configure fees by action type. Rates, bases, payers, timing, and failure/refund treatment are not selected. No fee engine or payment behavior is implemented.

## Selected Scope And Open Rules

| Action/category | Selected direction | Remaining decisions |
| --- | --- | --- |
| Initial funding | Deduct from creator proceeds after successful fundraising, with creator release at verified deadline close. Target uses gross accepted principal before fees. | Rate/base, other action fees, exact settlement/reversal, and fee/gas refund rules remain open. |
| Purchases and later resale | Transaction fees are in scope. Resale remains behind its later gate. | Buyer/seller allocation, basis, rate, minimum/cap, quote lifetime, and failed/partial settlement. |
| Monthly distributions | Deduct the configured fee from holder distribution amounts. | Flat/percentage formula, minimum/cap, rounding, assessment timing, and held/failed-payment rules remain open. |
| Gifts, own-wallet moves, recovery, and other actions | Fees are configurable by action; no mandatory nonzero charge selected for every action. | Which actions are chargeable, exact configuration, authorized changes, and exceptions. |

Network gas and platform fees are different costs. An initial purchase, fundraising success, and holder distribution are different economic events; an action-based fee policy must not accidentally assess the same intended charge twice.

D-048 through D-050 refine the selected rules: the initial funding fee is deducted from creator proceeds after successful fundraising; target success uses gross accepted contributions before fees; monthly distribution fees are deducted from holder amounts. Excess returns and separate fee/gas charges are not accepted contribution principal. Rates, bases, fee settlement timing, refunds/reversals, and minimum/rounding rules remain open.

## Proposed Fee Processing Flow

```mermaid
flowchart TD
    A["Action request and accepted offering terms"]
    P["Resolve configured fee action and policy version"]
    Q["Disclose payer, basis, rate, amount, and applicable failure rules"]
    C["Record acceptance and bind the action to the quote/terms"]
    S["Verify settlement or funding outcome"]
    F["Record fee assessed, paid, outstanding, refunded, or reversed"]
    R["Reconcile creator, buyer/holder, and platform records"]

    A -->|"Proposed action"| P
    P -->|"Applicable policy"| Q
    Q -->|"Informed commitment under rules to define"| C
    C -->|"Authorized execution"| S
    S -->|"Actual outcome"| F
    F -->|"Separate economic records"| R
```

This is a proposed responsibility flow. It does not choose a contract, custody route, payment priority, accounting schema, or fee schedule.

## Proposed Consistency Requirements

- Preserve the action type, applicable policy/quote version, payer, base amount, denomination, computed fee, and settlement evidence.
- Define whether each fee changes the funding target calculation, creator proceeds, distributable profit, holder amount due, or payment amount. Disclose those effects in the relevant terms.
- Keep allowed creator expenses distinct from platform fee records. Define whether any platform fee is an agreed deductible expense to avoid unintended duplicate deductions.
- Required failed-target returns must have explicit fee and gas treatment; do not assume a retained fee or a particular refund deduction.
- Holding a suspended recipient's payout does not by itself establish that a distribution fee was earned or paid. Select assessment and retry/reversal rules separately.
- Bind accepted purchases/offerings to their agreed economic rules. Prospective fee changes and changes affecting existing rights require a policy still to define.
- Keep amounts owed, available funding, actual payments, and platform fee settlement independently reconcilable.

These are proposed controls and information requirements, not completed features or selected legal/accounting treatment.

See [offering policy](08-offering-policy.md), [funding](05-funding-lifecycle.md), [revenue flow](03-revenue-flow.md), and the [decision log](README.md).
