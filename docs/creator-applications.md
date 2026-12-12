# Creator Applications And Manual Review

The existing member application now has a private `/creator-application` route and navigation entry. My offerings links to it. The existing admin application includes a Creator applications review panel. Both use the current FastAPI API, local user identities, KYC state and role model.

## Applicant Workflow

Each signed-in account may have one application. The applicant chooses individual or business, supplies a display name, and saves creator/audience information, one sample planned content item and a rights statement. A content URL is optional; the server validates HTTP(S) syntax and does not fetch it. Business applications also require the business name and representative role before submission.

The workflow is `draft -> submitted -> approved` or `submitted -> changes_requested -> submitted`. Draft and changes-requested records can be edited. Submitted and approved records are locked. Every mutation checks the expected application version. A submission records a snapshot and adds a history event; later edits and resubmissions do not rewrite earlier submission snapshots.

Preparing and submitting an application do not require completed KYC. Approval does require current application KYC clearance. Application submission does not grant creator or financial permissions. The frontend requires changes to be saved before submission and preserves unsaved work on conflicts or failed background refreshes. Requests, query state and editor state are scoped to the signed-in account.

## Reviewer Workflow

Admins can list submitted, changes-requested and approved applications and open a submitted application to review. Unsubmitted drafts are excluded from admin list/detail routes. Self-review is prohibited. The applicant sees explicit reviewer feedback, while reviewer IDs, internal notes, evidence checks and history snapshots remain admin-only.

Approval requires:

- Current KYC clearance, read afresh while holding the applicant user lock shared with the KYC flow.
- A recorded content-rights check and nonblank internal review notes.
- For businesses, separate business-identity and representative-authority checks with separate nonblank evidence notes for each.

Individual approval atomically adds the existing configured `creator` role if it is absent. The role definition must already exist; the review does not create a new permission definition implicitly. A business approval records a review scoped to the application and its business/representative evidence. It does not grant the global individual creator role, create a company wallet, or implement entity-aware financial authorization. Existing legacy roles are preserved.

Requesting changes requires applicant-visible feedback and does not require clear KYC. A resubmission clears current review fields while preserving previous review events. Decisions apply only to the exact submitted version. A stale or duplicate decision returns a conflict without adding another decision or grant.

Review approval and active action eligibility remain separate facts. The existing wallet/KYC/action guards continue to apply after admission; an approved application does not bypass later KYC changes. Publication, automated offering checks and entity-scoped publishing/actions remain subsequent application work.

## API Boundaries

All paths below are under `/api`.

| Method | Path | Access and behavior |
| --- | --- | --- |
| GET | `/creator-application` | Owner's application or null. |
| POST | `/creator-application` | Create one owned application. |
| PATCH | `/creator-application` | Edit an eligible draft/version. |
| POST | `/creator-application/submit` | Validate saved fields and record a submission snapshot. |
| GET | `/admin/creator-applications` | Admin-only paginated queue, filtered by review status. |
| GET | `/admin/creator-applications/{id}` | Admin-only submitted/reviewed details and history. |
| POST | `/admin/creator-applications/{id}/review` | Version-bound approval or request for changes. |

Applicant identity, status, review fields and version increments are server-controlled. Extra and protected input fields are rejected. Responses use `Cache-Control: no-store`, including error responses at these routes. Owner projections omit internal review evidence rather than relying on frontend hiding.

## Transaction And Audit Behavior

Applicant writes lock the user and application. Review writes lock applicant and reviewer users in deterministic order, then lock and recheck the reviewer's durable admin role row, and lock the submitted application. Verification is read afresh under the applicant user lock. This coordinates with current KYC start/webhook writes and prevents stale role or KYC reads from authorizing a review.

The application decision, history event, individual role grant when applicable, and general audit event commit together. There is no history-edit endpoint. Review events preserve their evidence snapshot and actor/version/time. Direct database administration still needs to preserve application invariants; these records are not a claim of cryptographic or database-trigger immutability.

## Implementation And Verification

Schema revision `7d3f0b8a2c91` follows offering drafts revision `6c2e91a47b80`. No production migration, deployment, live verification session or real applicant approval was performed during implementation. The earlier offering-specific migration test now explicitly targets its own revision so later migrations do not invalidate that test's expected schema.

Backend coverage is in `test_creator_applications.py` and the opt-in `test_creator_applications_postgres.py`. The latter generates its own disposable local PostgreSQL database URL, runs actual migration round trips and route checks, and observes blocked database locks during KYC/admin-role revocation races. Authentication is replaced with trusted test user IDs in that route integration fixture; it is not a new real-provider/JWT verification result.

Browser component harnesses are `frontend/tests/creator-application.html` and `admin/tests/creator-review.html`. They exercise actual components with mocked transport. Existing offering-draft and admin-auth harnesses are regression checks. Current execution results are recorded in the local task board, with durable verified findings in project memory.

Related design: [access and review](discovery/09-access-and-review.md), [creator entities](discovery/11-participants-and-creator-entities.md), [private offering drafts](offering-drafts.md).
