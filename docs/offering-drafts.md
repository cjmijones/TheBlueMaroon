# Private Offering Drafts

The application has a private creator workspace at `/offerings/drafts`, linked as My offerings in the authenticated navigation. It prepares offerings for a single planned content item independently of the existing NFT/vault flow.

## Scope And Access

Any signed-in account can prepare its own private drafts before creator admission. Drafting does not grant creator approval, wallet verification, KYC clearance, business authority, publication or transaction permission. Draft reads remain private. The separate [publication feature](offering-publication.md) checks eligibility and configured terms before creating an immutable public snapshot; funding remains closed.

Ownership comes from the authenticated server account, never a request body. Lists and individual reads/updates are owner-scoped. Requests for another account's draft receive the same not-found response as an unknown draft. Draft API responses use `Cache-Control: no-store`.

## Draft Terms

A title is required. Description, a content reference URL, proposed profit-share basis points, duration in months, funding target/maximum, a proposed payment-asset label, a timezone-aware deadline and proposed expense categories/caps can be saved as work in progress. Economic fields may remain unset. Saving does not mean an offering meets publication policy.

The payment-asset text is a proposed label, not an enabled token or network. Duration in months is the editor's draft representation, not a finalized on-chain term calculation. The expense-policy text captures proposed categories and caps; it does not implement expense evidence or servicing rules.

Funding amounts are transmitted as exact decimal strings and stored as `Numeric(36,18)`. Input validation prevents silent truncation and nonfinite values. These technical storage limits are not business funding limits. Profit share uses integer basis points; the UI accepts percentages with up to two decimal places. Target must not exceed maximum when both are supplied. The publication feature adds explicit policy bounds; buyer accepted-term evidence and financial activation remain separate work.

## API

All paths below are under `/api/offerings/drafts` and require authentication.

| Method | Path | Behavior |
| --- | --- | --- |
| GET | Empty suffix | Bounded, paginated owner list with `items` and `total`. |
| POST | Empty suffix | Create an owned private draft; return its ID, version and saved terms. |
| GET | `/{id}` | Return an owned private draft. |
| PATCH | `/{id}` | Apply supplied changes if `expected_version` matches the current owned draft. |

Owner lists and reads include published items, which are read-only. PATCH distinguishes omitted values from explicit null for nullable fields. Ownership, status and server revision cannot be assigned by the caller. Database checks enforce structural draft invariants. New fields and protected-field injection are rejected.

An update atomically checks owner, draft status and expected version and increments the version. A competing or stale update returns 409. This draft version prevents lost edits; it is not an immutable accepted-terms record or the first-buyer commitment lock.

## Client Behavior

The workspace lists, creates, reopens and edits server-persisted drafts. A conflict keeps the user's unsaved form and offers an explicit reload/discard action. Background refresh does not silently replace the current editor. Requests are bound to the initiating session at the transport boundary, aborted on unmount, and query/editor state is scoped to account identity.

## Development And Rollout

The schema is introduced by Alembic revision `6c2e91a47b80`, following the existing pending chain-recovery revision. Production migration and deployment are separate from this implementation. Check the actual environment and existing migration chain before rollout; do not run migrations against an inferred environment URL.

Focused verification lives in `backend/tests/test_offering_drafts.py`, `backend/tests/test_offering_drafts_postgres.py`, and the browser component harness under `frontend/tests/offering-drafts*`. The opt-in database checks use a randomly named disposable local PostgreSQL container and its generated connection URL. Fixtures are test evidence for the actual implementation, not a separate product trial.

Implementation and current verification results are tracked in the local task board. See the [architecture review](discovery/14-architecture-review.md) and [internal rulebook](discovery/12-internal-rules.md) for the broader application and remaining work.
