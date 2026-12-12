# Content Revenue Flow

Status: target servicing is included in the first standalone system under D-037. Monthly profit uses evidenced expenses under pre-disclosed categories/caps, without loss carryforward. Revenue reaches the creator first; creators fund platform distributions to eligible token-linked holders. Suspension retains amounts owed and holds payouts. Configured distribution fees apply under a policy still to define. Exact calculations, fees, entity authority, payment implementation, and operating readiness remain open; no servicing implementation is claimed.

## Two Separate Money Flows

Fees on transactions, initial funding, and monthly distributions are selected, with platform configuration by action type. Rates, payers, bases, and failure treatment remain open. The [fee view](10-fees-and-settlement.md) separates fee records from creator expenses, holder entitlements, and actual payments; no final payout arithmetic should assume an unspecified fee ordering.

Initial funding pays the creator in exchange for the offered rights. Later content revenue creates the ongoing economic basis for holder payments. Both need their own settlement evidence and must not be counted as the same receipt.

Initial purchases use stablecoins under D-016; the currency/rail for monthly creator-funded payouts has not been selected. Initial funding is released after target success under D-018; D-021 returns payments after target failure. Buyers bear post-funding publication risk under D-019. Token-linked payouts require recipient wallet verification, KYC, and account authorization. D-025 retains amounts owed while suspension holds payouts until eligibility is restored. Monthly servicing must handle pre-publication periods, app-authorized ownership changes, retained amounts, and real payment outcomes separately. See [funding](05-funding-lifecycle.md) and [eligibility](06-eligibility-and-transfers.md).

The map below concerns later content revenue. Source coverage is broad product intent. The revenue attribution rules, actual launch sources, and available evidence/integrations remain open; there is no assumption that every source is automatically observable.

```mermaid
flowchart LR
    Sources["Content revenue sources: broad coverage agreed; attribution OPEN"]
    Creator["Creator receives revenue first: CONFIRMED"]
    Route["Creator-funded payout through TheBlueMaroon: CONFIRMED route; implementation OPEN"]
    Holders["Holders receive profit-based distributions under offering terms"]

    Sources -->|"Revenue payment to creator"| Creator
    Creator -->|"Creator funds monthly holder portion; deadlines OPEN"| Route
    Route -->|"Proposed holder payments"| Holders
```

Arrows in this view mean money movement. Creator-first receipt and creator-funded distribution through TheBlueMaroon are confirmed product choices. Payment rails, currency, provider, custody, and settlement mechanisms remain open. No automatic debit, escrow, or on-chain payout has been selected.

## Proposed Information And Evidence Flow

```mermaid
flowchart TD
    Evidence["Source reports and creator receipt evidence"]
    Expenses["Actual expense records and evidence: required"]
    Report["Monthly revenue and expense report for the specified content item"]
    Review["Verify attribution, evidence, expense categories/caps, and adjustments"]
    Terms["Accepted terms: share, duration, disclosed expense categories and caps"]
    History["Stored month-end holdings snapshot: exact cutoff rules OPEN"]
    Due["Calculate independent monthly profit and fixed-rights gross entitlements"]
    Fees["Apply configured holder-paid distribution fees; preserve gross, fee, and net"]
    Funding["Creator payout funding: receipt and availability evidence"]
    Payment["Payment evidence from the selected payout route"]
    Statement["Holder statement: amounts due, paid, unpaid, or disputed"]

    Evidence -->|"Proposed report inputs"| Report
    Expenses -->|"Proposed expense inputs"| Report
    Report -->|"Reported amounts and evidence"| Review
    Review -->|"Verified calculation inputs"| Due
    Terms -->|"Share, term, and agreed expense policy"| Due
    History -->|"Recorded month-end holdings"| Due
    Due -->|"Gross holder amount"| Fees
    Fees -->|"Gross, fee, and net obligations"| Statement
    Funding -->|"Verified amount funded; not proof of holder payment"| Statement
    Payment -->|"Verified settlement outcomes"| Statement
```

Arrows in this view mean information or evidence, not funds. Each processing box is a proposed logical responsibility; it does not select a microservice, database table, provider, or manual versus automated implementation.

Reporting revenue, agreeing expenses, calculating an amount due, receiving payout funding, and completing a holder payment are distinct events. The proposed statements preserve those distinctions. How to handle missing or contested evidence, insufficient funding, and unsuccessful payment remains a discovery question.

The proposed design preserves the expense policy accepted before purchase and attributes revenue and evidenced expenses to each month. Losses cannot reduce later months' profit under D-013. Exact recognition rules, nonpositive-period handling, prior-report corrections, cap enforcement, holder cutoffs, fees, and rounding are still open. No calculation formula is final merely because its basis has been selected.

## Monthly Operating Cycle

| Step | Responsibility and state | Decision status |
| --- | --- | --- |
| Before purchase | Disclose the offering's share, duration, allowed expense categories, and caps. | Creator-set share/duration within platform limits and upfront expense disclosure are agreed; exact limits/categories/caps remain open. |
| Monthly report | Creator supplies content-attributed revenue results and evidence for actual expenses. | Monthly reporting and expense evidence are agreed; revenue evidence standards and submission deadlines remain open. |
| Verification | Check attribution, duplicates, expense eligibility/caps, and disputed or corrected items. | Proposed logical responsibility; reviewer, tools, and authority remain open. |
| Calculate obligations | Apply accepted terms to the month's profit and eligible holder positions without carrying losses into later periods. | Profit basis and independent periods are agreed; precise formula, cutoffs, and rounding remain open. |
| Month-end snapshot | Use a stored snapshot of token holdings at the declared month-end cutoff. | D-044 selects the method; timezone, canonical evidence, partial months, and corrections remain open. |
| Distribution fee | Deduct the configured fee from holder distribution amounts while keeping gross and net distinct. | D-050 selects the payer; formula, timing, rounding, and held/failed-payment treatment remain open. |
| Creator funding | Creator funds that month's holder payout through TheBlueMaroon. | Product route and monthly funding are agreed; payment implementation and deadlines remain open. |
| Distribution and statements | Verify payments and show calculated, funded, paid, unpaid, and disputed amounts separately. | Proposed operational design; settlement timing and exception rules remain open. |

## Snapshot And Fixed-Right Interpretation

Each fraction represents a fixed unit of the offered rights; unsold rights stay with the creator. Additional buyers do not reduce the rights represented by an earlier buyer's unit. Month-end records must preserve the covered token balances and the fixed unit entitlement, rather than normalize only across sold or currently payable balances.

Proposed calculation outline: period profit after agreed expenses determines gross entitlement under the fixed per-unit right and snapshot balance. A holder-paid distribution fee then determines the net payable amount. Exact recognition, nonpositive periods, lot/precision, fee formula, rounding, and creator-retained-rights treatment still need specification; this is not a finalized formula.

The snapshot establishes the historical position used for the month's amount due. Later token movements must not silently rewrite it. Current eligibility is checked separately before payment: suspended amounts remain owed and are not redistributed among eligible holders. Exact correction and restoration protocols remain open.

## Proposed Records And States

These are logical information requirements for the target design, not approved tables or implemented features.

| Information | Distinction to preserve |
| --- | --- |
| Accepted offering terms | Creator-selected share/term, applicable platform limits, disclosed expense categories/caps, monthly independent periods, and the version accepted by buyers. |
| Period revenue and expense evidence | Reported, disputed, reviewed, and adjusted inputs attributed to the covered item. |
| Holder amount due | Calculated obligation under a particular terms version and position history. |
| Creator funding | Amount requested, received, available, short, or reversed; separate from amounts owed. |
| Holder payment | Attempted, pending, settled, failed, or reversed; separate from creator funding. |
| Holder statement | A reconciled view of entitlement, funded amounts, paid amounts, and outstanding or disputed amounts. |

## Decisions Needed For A Concrete Example

| Decision | Why it matters |
| --- | --- |
| Platform limits on creator-selected share and term | Defines offering creation, validation, approval, and the accepted version of terms. |
| Specific expense categories/caps, recognition, and corrections | Defines profit inputs, expense evidence/review, independent monthly boundaries, and prior-report adjustments without loss carryforward. |
| Content-level attribution across sources | Defines treatment of video-specific income and receipts covering several items, such as bundled sponsorships. |
| Report verification and collection process | Defines what the creator supplies, what can be independently checked, and how the holder portion is funded. |
| Payment implementation, monthly deadlines, and evidence | Defines operating responsibility for creator-funded platform payouts, reconciliation, failed payments, and holder records. |
| Termination, transfer, adjustments, and non-payment | Defines who is entitled to each period's revenue and how exceptions are handled. |

These are design questions rather than selected policies. Use the [discovery record](README.md) as the decision log.
