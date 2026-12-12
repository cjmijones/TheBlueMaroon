# First Creator-To-Buyer Journey

Status: proposed flow using current decisions through D-025; D-020 is superseded. Each offering covers one planned item. Stablecoin funding is released after target success, and failed-target payments are returned. Buyers bear post-funding publication risk. All revenue-token transfers use TheBlueMaroon. Token-linked payouts require verification/KYC/authorization; suspension preserves amounts owed and holds payment. Monthly profit uses evidenced expenses under disclosed categories/caps without loss carryforward. Exact policies, issuance, and settlement remain open.

## Purpose

Show how planned-content rights become an offering an eligible U.S. individual can acquire and track. The first standalone system includes funding/purchases, holdings, monthly reporting, and holder distributions. Approved individual/business creators publish later offerings after automated checks. Buyer-to-buyer resale follows a separate gate; exit mechanics remain open. See [access](09-access-and-review.md), [creator entities](11-participants-and-creator-entities.md), and [release gates](04-release-gates.md).

Creator proceeds from initial buyer funding and later content revenue are separate flows. Content revenue can come from all sources and reaches the creator first. The creator then funds payouts through TheBlueMaroon for distribution to holders. The [revenue flow](03-revenue-flow.md) separates those confirmed choices from proposed reporting, expense review, and payment implementation.

```mermaid
flowchart TD
    C["Creator: submit a planned item and chosen offering terms"]
    V["Approved creator: automated policy, eligibility, rights-evidence, and terms checks"]
    O["Platform: prepare offering and token representation"]
    B["Buyer: review rights, expense categories and caps; complete eligibility"]
    P["Buyer: acquire interests using stablecoins"]
    S["System: verify purchase and record position/funding status"]
    H["Buyer: view holdings, entitlements, and history"]
    R["Review required or submission rejected"]
    W["Pending or uncertain outcome: preserve evidence and recover"]
    L["Monthly: creator reports revenue and evidenced expenses, then funds holder payouts through TheBlueMaroon"]

    C -->|"Submission"| V
    V -->|"Approved under policy to define"| O
    V -->|"Missing evidence or declined"| R
    O -->|"Offering available"| B
    B -->|"Eligible and accepts terms"| P
    P -->|"Verified purchase outcome"| S
    P -->|"Outcome unresolved"| W
    W -->|"Outcome verified"| S
    S -->|"Position established"| H
    H -->|"Ongoing entitlement lifecycle"| L
```

All boxes represent target capabilities. Initial purchases use stablecoins; coin, network, settlement route, contract, and custody remain open. A successful payment does not by itself establish that the target was reached. The [funding lifecycle](05-funding-lifecycle.md) separates contribution proof, target status, creator release, refunds, and publication risk. Holding activation time remains open. Resale is a later gated capability. Gifts and own-wallet moves must also use the app; their feature availability and controlled recovery are separately scoped. The earlier unrestricted-transfer interpretation is superseded.

## What Each Participant Needs To Understand

Creators choose sale options, funding targets, and deadlines within platform limits. The [offering-policy view](08-offering-policy.md) separates that choice from the still-open formats and numerical rules. The coin/network pair is explicitly deferred under D-028.

| Participant | Information or outcome to design |
| --- | --- |
| Creator | Which content and revenue are covered, obligations, rights retained, fees, funding conditions, proceeds timing, reporting, and recourse. |
| Buyer | What is acquired, sources of revenue, terms and risks, price/fees, eligibility, settlement state, distribution process, transfer/exit rules, and records. |
| Operator | Evidence and authority for approval, offer changes, disputes, corrections, failed payments, pauses, and recovery. |

These are discovery topics; terms and policy have not yet been selected.

## Design Gates Before Detailed Sequences

1. Define one concrete offering for a specified content item, including entitlement, duration, and collection source.
2. Define what makes the creator, content, and buyer eligible and who decides.
3. Define payment, issuance/allocation, creator proceeds, holdings effectiveness, and failed funding as a single consistent settlement model.
4. Define how subsequent revenue and holder changes are reconciled, including what happens when content is removed or revenue stops.
5. Decide which ongoing lifecycle steps must work in Stage 1 and what evidence constitutes a successful pilot.

See the [discovery record](README.md) for confirmed decisions and open questions.
