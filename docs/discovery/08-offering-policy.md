# Creator Offering Choices And Platform Policy

Status: confirmed owner choices through D-057 are recorded below. D-028 leaves the stablecoin/network pair open. The [publication controls](../offering-publication.md) and [internal allocation component](../auction-allocation.md) are implemented separately; the buyer acceptance/settlement flows below remain proposed, and no numerical business limits are selected here.

## Choice And Authority

| Dimension | Creator choice or disclosure | Platform responsibility still to define |
| --- | --- | --- |
| Sale/pricing option | D-051 through D-057 select first-flow quantity/unit-price auctions, pay-as-bid, covered active bids, proportional ties, largest remainder and cap-stop rules. | Bid custody/proof, changes, acceptance, closing mechanics and any additional initial formats. |
| Revenue share and duration | Creator chooses within platform limits. | Bounds, rights start/expiry, payout cap policy, and eligibility. |
| Funding target | Creator sets the target within platform limits. | Bounds, denomination, target measurement, oversubscription, and success evidence. |
| Fundraising deadline | Creator sets the deadline within platform limits. | Allowed window, timezone, changes/extensions, close conditions, and refund triggers. |
| Maximum raise | Disclose the maximum; continue to deadline, partially fill remaining capacity, and return excess. | Exact limits, lots/precision, concurrent allocation, and return/settlement proof. |
| Expense policy | Categories and caps are disclosed before purchase; actual expenses require evidence. | Permitted categories, who sets specific caps, allocation, verification, and corrections. |
| Payment asset/network | Not selected under D-028. | Approved asset/network and test equivalent before integration/deployment. Do not silently treat all stablecoins as equivalent. |

Creator choice does not mean arbitrary unsupported sale logic. Each permitted format needs defined terms, settlement, failure/refund behavior, and acceptance evidence. D-051 requires auctions in the first funding flow; it does not choose an auction model or require an initial fixed-price format.

D-052 specifies bids for a quantity of fractions at a price per fraction. D-053 through D-057 subsequently select winner pricing, tie allocation, covering funds and rounding. No escrow protocol is selected by those choices.

D-053 through D-057 refine that choice: each winner pays their bid price, active bids require verified covering funds, equal-price demand shares available units proportionally, and indivisible units use largest remainder then earlier verified order. If remaining raise capacity cannot fill another unit of the highest unfilled price group, stop instead of skipping to cheaper demand. Custody/proof, bid changes, acceptance and closing remain open. See [auction allocation](../auction-allocation.md) for the internal calculation boundary.

## Proposed Policy And Acceptance Flow

```mermaid
flowchart TD
    P["Platform policy version: permitted choices and limits"]
    C["Creator selects sale option, economics, target, deadline, and expense terms"]
    V["Approved creator: automated offering validation under rules to define"]
    O["Publish terms and record applicable policy version"]
    B["Buyer reviews and accepts a specific terms version"]
    S["Bind purchase, target outcome, rights, and refunds to accepted terms"]

    P -->|"Permitted menu and bounds"| C
    C -->|"Proposed offering"| V
    V -->|"Valid and approved under rules to define"| O
    O -->|"Disclosed terms"| B
    B -->|"Recorded acceptance"| S
```

D-029/D-032 require one-time manual creator approval, then automated checks for later offerings. Verified U.S. individual members may buy; individual/business creators may publish subject to the selected checks. Offering pages are public. Review criteria/authority, entity evidence, automated checks, and public field boundaries remain open. See [access and review](09-access-and-review.md).

## Proposed Versioning Controls

- Preserve the terms accepted by each buyer and the policy version used to validate them.
- Show economic terms before payment: sale format, share, duration, expenses/caps, target/deadline, failed-target returns, and buyer-borne publication risk.
- Revalidate and bind terms at the applicable purchase/settlement boundary so a stale or changed preview is not silently used.
- Keep target/deadline rules and auction closing/allocation rules distinct. A successful bid, contribution payment, reached target, and creator payment are separate states.
- Core terms lock after the first buyer commits under D-041. Changes require a new offering; do not modify the locked offer or rewrite prior commitments through a later policy version. Define the full core-field set and commitment event for each sale format.
- Define authority and evidence for policy/offer changes, extensions, cancellation, and repairs before implementing administrative controls.

These are candidate controls, not approved consent rules, database fields, endpoints, or a completed policy engine.

D-039 through D-041 settle continued fundraising to deadline within a maximum, term start at target attainment, and core-term locking after first commitment. Creator control over the initial deadline does not allow extending that locked term after commitment; changed core terms require a new offering.

D-042 through D-050 settle deadline creator release after final verification, gross accepted-principal target basis, partial fills/excess returns, fixed unit rights and verified-payment delivery, the pre-close transfer lock, month-end snapshots, creator-paid successful-funding fee, and holder-paid distribution fee. Replace earlier open-method questions with the remaining execution, precision, formula, and unwind details.

## Remaining Scope

The review/admission direction, U.S.-only target, fee categories, configurable fee actions, and standalone reporting/payout scope are selected. Define review/entity evidence, automated checks, fee rates/bases/payers, supported sale formats, numerical bounds, settlement/refund rules, public fields, and acceptance examples. The coin/network pair remains deliberately deferred.

See the [decision log](README.md), [primary journey](01-product-journey.md), [funding lifecycle](05-funding-lifecycle.md), and [release gates](04-release-gates.md).
