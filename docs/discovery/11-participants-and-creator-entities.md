# Participants And Creator Entities

Status: D-033 targets a U.S.-only pilot. D-035 selects individuals as buyers and individuals or businesses as creators. Verification, organization authority, precise geography, and legal operating rules remain open. This is a target domain model, not a migration or implemented business-onboarding feature.

## Actors And Responsibilities

| Actor | Intended capability | Identity/authority to establish |
| --- | --- | --- |
| Visitor | Read approved public offering data. | Public read scope; no financial permission implied. |
| Individual member/buyer | Acquire and hold revenue interests, receive eligible payouts. | U.S. participant eligibility, account authentication, wallet control/link, KYC, and current action permission. |
| Individual creator | Apply once for approval, publish offerings after automated checks, receive funding, report and fund distributions. | Individual identity, content/revenue authority, linked wallets, creator approval, and current eligibility. |
| Business creator | Offer content-related rights and fulfill creator obligations. | Entity identity/eligibility, ownership/control evidence as required by the final policy, content authority, authorized representatives, and controlled wallets. |
| Business representative | Act for an approved business within assigned capabilities. | The person's identity/KYC, authenticated account, wallet control, business relationship, and permission for the specific action. |
| Reviewer/operator | Approve creators and handle configured review, policy, servicing, and recovery actions. | Privileged account/capability, evidence, authority boundaries, and audit record. |

## Proposed Authority Flow

```mermaid
flowchart TD
    P["Authenticated person and verified wallet"]
    I["Individual creator or buyer eligibility"]
    B["Business creator identity and eligibility"]
    M["Authorized representative relationship and action capability"]
    A["Authorize offering, wallet, funding, or servicing action"]
    E["Record acting person, creator entity, terms, and proven outcome"]

    P -->|"Acts personally"| I
    P -->|"Acts for business"| M
    B -->|"Verified entity relationship"| M
    I -->|"Permitted personal action"| A
    M -->|"Permitted business action"| A
    A -->|"Execution and evidence"| E
```

This is a logical authority model, not a selected organization library or schema. Company existence, account sign-in, wallet control, and authority to commit that company are separate facts. A person's successful KYC does not by itself prove business identity or representation rights.

## Current Source Boundary

The inspected [creator guard](../../backend/app/auth/creator_actions.py) authorizes a local user by creator role, KYC, and a wallet linked to that user. That check does not establish the business/representative relationships described above. A full organization-domain and provider-capability review is still required; the current individual KYC integration is not evidence of a completed business verification flow.

## Decisions Needed

1. Meaning and evidence of U.S. eligibility for individuals, businesses, and representatives; state scope and legal structure.
2. Business verification process/provider, control/ownership evidence, authorized-signatory proof, and refresh/revocation.
3. Whether several representatives may act, their capabilities, business wallet ownership, and recovery/change authority.
4. Who is the contractual creator/issuer and who is responsible for content rights, funding receipt, reports, and distributions.
5. Public creator profile versus private individual/entity evidence and audit access.

Business creators do not imply business buyers under the selected pilot scope. Entity support also does not authorize new custodial wallets, account deletion, role grants, or production data changes.

See [access and review](09-access-and-review.md), [eligibility/transfers](06-eligibility-and-transfers.md), [offering policy](08-offering-policy.md), and the [decision log](README.md).
