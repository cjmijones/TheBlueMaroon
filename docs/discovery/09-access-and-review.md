# Public Access, Member Onboarding, And Creator Review

Status: D-029 through D-033 and D-035 define public offerings, eligible U.S. individual buyers, individual/business creators, one-time manual creator approval, and automated checks for later offerings. This is a target model; exact evidence, roles, rules, legal scope, and implementation remain open.

## Proposed User Access Flow

```mermaid
flowchart TD
    P["Visitor: browse public approved offerings"]
    A["Create account or sign in"]
    W["Link wallet and prove control"]
    K["Complete hosted KYC and obtain current application clearance"]
    E["Member action gate: valid account, verified wallet, and clear KYC"]
    B["Eligible member: initial purchase under offering rules"]
    C["Individual/business creator application and one-time manual review"]
    G["Publishing: approved creator, current eligibility, and automated offering checks"]
    O["Publish approved offering to public read view"]

    P -->|"Buy or become a creator"| A
    A -->|"Wallet onboarding"| W
    A -->|"Verification onboarding"| K
    W -->|"Linked wallet evidence"| E
    K -->|"Current clearance"| E
    E -->|"Purchase enabled under launch rules"| B
    A -->|"Creator application"| C
    C -->|"Manual approval required"| G
    E -->|"Current financial-action readiness"| G
    G -->|"Publishing permitted"| O
    O -->|"Approved public projection"| P
```

Wallet linking, KYC, and creator review can progress independently. Financial-action gates require the applicable conditions together; one incoming arrow is not sufficient approval. Creators pass manual admission once, then later offerings publish after automated checks. Exact checks and flagged/failing-case handling remain open. Business creators additionally need entity and representative-authority procedures; an individual's KYC alone does not establish those facts.

## Proposed Capability And Data Boundaries

| Action/data | Target access |
| --- | --- |
| Published offering pages | Public, limited to a defined published-data projection. Drafts are not included. |
| Account creation/sign-in | Existing identity provider flow; exact access/launch policies remain to define. |
| Wallet linking and KYC start | Authenticated account, with wallet ownership proof for linking. KYC is not a prerequisite to starting KYC. |
| Initial purchase | Eligible U.S. individual, current account authorization, verified wallet, clear KYC, accepted terms, and offering/launch rules. |
| Publish offering | Approved individual/business creator, current account/wallet/KYC/entity readiness, authorized representative where applicable, and automated offering checks. |
| Resale | Eligible participants plus the later resale gate and enforced app authorization. |
| Gifts/own-wallet moves | Must use app authorization; feature availability in each milestone remains to define. |
| Own holdings, statements, and amounts owed | Owner-scoped private data. Suspension preserves records; exact viewing/restoration access needs policy. |
| Holder payout | Token-linked entitlement plus current recipient eligibility; suspended amounts remain owed and payment waits. |
| Review/KYC evidence and administrative actions | Restricted authorized access, with reviewer/admin capabilities and audit requirements to define. Not public offering data. |

Member buying requires neither invitation nor a creator role. Buyers are individuals; business creator access is a separate capability. KYC alone does not grant publishing or prove authority for a business. A signed-in session and durable eligibility are distinct; automatic payouts versus claims still need an authorization design.

## U.S. Scope And Entity Eligibility

Detailed regulatory-limit discovery below is deferred under D-038. Current build work uses the agreed internal participant rules and keeps this external workstream separate; it does not block functional/synthetic development or remove existing auth/KYC controls.

The first pilot's creator/buyer scope is U.S.-only. Residency, entity establishment, state coverage, representative eligibility, and supporting evidence still need definitions. A public page is not an admission decision. See [participants and creator entities](11-participants-and-creator-entities.md).

The U.S. operating structure remains a separate design dependency. SEC staff explains that tokenized format does not change the application of securities laws to an instrument that is a security. That staff statement is not a binding rule and does not classify this project's content-revenue rights. Qualified review must establish the actual structure and participant/operating rules; KYC completion is not recorded as launch authorization here. [SEC staff statement, January 28, 2026](https://www.sec.gov/newsroom/speeches-statements/corp-fin-statement-tokenized-securities-012826-statement-tokenized-securities).

## Identity And Verification Boundaries

The browser owns the sign-in/session interaction with Supabase; FastAPI validates access tokens and applies application permissions. Wallet connection is separate from proving and linking wallet ownership. The Didit integration supplies verification decisions; the application reconciles those into current clearance. Provider callbacks use their signed webhook contract rather than a browser user's bearer token. Human creator/content review adds a separate publishing decision.

These responsibilities follow the [existing foundation](02-system-context.md), [auth dependency](../../backend/app/auth/deps.py), [wallet routes](../../backend/app/api/routes_wallets.py), [KYC routes](../../backend/app/api/routes_kyc.py), and [creator guard](../../backend/app/auth/creator_actions.py). Provider configuration and end-to-end readiness still require separate checks.

## Current Source Gaps

- `/explore` and `/asset/:id` are currently under [PrivateAppLayout](../../frontend/src/layout/PrivateAppLayout.tsx) in the [route tree](../../frontend/src/App.tsx), and [ProtectedRoute](../../frontend/src/components/auth/ProtectedRoute.tsx) requires sign-in. The target public offering experience is not established by those routes today.
- KYC synchronization assigns/revokes the `member` role. Creator actions separately require the durable `creator` role and clear KYC. These source checks do not establish a completed creator application/content-review workflow.
- Public access needs an explicit published-only API/data projection and routes. Simply exposing the existing private data surface would not specify the selected access boundary.

These are source observations, not runtime/browser verification in this discovery pass. No auth guard or route was changed.

## Review Decisions Still Needed

1. One-time admission criteria, reviewer authority, evidence, approval validity/revocation, and automated later-offering checks.
2. U.S. individual/business criteria and evidence, remaining legal/participant eligibility, and representative authority.
3. Public offering fields and private submission/KYC/financial evidence.
4. Review outcomes, revision/resubmission, changes to approved terms, withdrawal, and revocation.
5. Support, eligibility restoration, and actor-specific audit evidence.

See the [overview](00-overview.md), [decision log](README.md), [offering policy](08-offering-policy.md), and [eligibility flow](06-eligibility-and-transfers.md).
