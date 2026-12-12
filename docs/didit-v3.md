# Didit V3 Integration

## Configuration

The backend uses `x-api-key` with `POST /v3/session/` and `GET /v3/session/{id}/decision/`. OAuth token acquisition and the legacy `/v1/session/` API are removed.

Set these backend environment variables without placing secret values in source control:

```text
DIDIT_API_KEY=
DIDIT_WEBHOOK_SECRET=
DIDIT_WORKFLOW_ID=
DIDIT_ENVIRONMENT=
DIDIT_SESSION_CREATION_ENABLED=false
DIDIT_VERIFY_BASE_URL=https://verification.didit.me
```

`DIDIT_WORKFLOW_ID` is the stable published workflow UUID, not a version UUID. `DIDIT_ENVIRONMENT` is explicitly `live` or `sandbox`, matching the application's key. There is no default environment. Session creation defaults to disabled and fails with HTTP 503 until `DIDIT_SESSION_CREATION_ENABLED=true` and configuration is valid. Enable it only after provider setup and environment verification. This switch stops new upstream session requests; it does not disable reconciliation of existing callbacks. Other backend routes can still start.

Session creation sends the workflow and the authenticated local user ID as `vendor_data`. Repeated requests can resume the same unfinished provider session. Any successful start puts local KYC back into pending state and removes KYC-derived membership. Failed starts preserve the preceding local verification state.

Use a workflow that includes ID Verification and AML Screening. The adapter currently supports document ID Verification through `id_verifications[]`; workflows using only reusable biometrics, digital wallets, NFC, age verification, or standalone AML are not substitutes for this configured policy.

## Webhook Setup And Boundaries

Configure a V3 destination at the application's public HTTPS `/api/kyc/webhook` URL for `status.updated` and `data.updated`. `callback` in session creation means the browser's return URL, not the server webhook URL; the code leaves that optional browser redirect to the workflow's configuration.

The receiver authenticates the fresh timestamp inside the signed payload using V2 canonical JSON or the raw-body signature. It accepts regular KYC events only, then checks the session ID, user `vendor_data`, workflow UUID, and environment. Legacy nested `session` callbacks are no longer accepted. The fetched decision must additionally identify `session_kind` as `user`.

Session creation and callbacks share a parent-user row lock and refresh cached verification state after taking it. The receiver fetches the provider's current decision under that lock; callback delivery timestamps and embedded decision data do not order updates. This preserves revocation when a re-signed old callback arrives late. Unchanged normalized decisions avoid duplicate role changes.

The ordinary create response need not contain an environment field; the canonical create schema omits it. If supplied, it must match configuration. Before returning a hosted URL, creation fetches that newly created/resumed session and checks its environment and bindings. Both the callback and the fetched decision must also contain the configured environment before approval can be applied. A mismatch can be detected only after an upstream session exists, which is why new creation remains disabled while key configuration is uncertain.

## Approval Policy

Clearance requires all of these:

- A live session with overall `Approved` status (case-insensitive).
- Nonempty `id_verifications[]`, with every included ID result approved.
- Nonempty `aml_screenings[]`, with every included screening approved and a finite score in 0..100.
- The maximum screening score, rounded upward to fit the existing integer storage, is below 60.

The upward rounding is conservative: 59.01 stores as 60 and blocks clearance. Scores from all AML nodes are considered. Missing, malformed, uncomputed, or unsupported results cannot grant approval. The old singular `aml.risk_score` field is not read from V3 responses.

Progress, review, resubmission, awaiting-user, and simulated sandbox approval remain locally pending. Decline, abandonment, expiry, and high AML scores become rejected. Every non-clear result removes membership and approval. A failed or invalid current-decision lookup suspends an existing approval and commits revocation before returning retryable HTTP 503. A later valid callback can reconcile the current decision again.

Sandbox decisions never become persistently clear, even on a development server. The existing table does not retain environment provenance, so allowing simulated clearance could otherwise survive a later change to live configuration.

## Verification And Remaining Setup

The test fixtures are synthetic examples based on the official V3 contract, not captured personal records. Tests cover API-key transport, missing configuration, identity/workflow/environment mismatches, score normalization, incomplete reports, nonterminal states, sandbox refusal, session replacement, retries, and concurrency on disposable Postgres.

A read-only call with the configured key successfully listed three published workflows. One is a KYC workflow; its listed features are OCR, liveness, face match, and IP analysis, without AML. No workflow was modified. Successfully reading the sandbox catalog did not prove a sandbox key.

The initial intended environment was Sandbox. One generated test session was created without personal data; its own decision response identified the actual key environment as `live`, with status `Not Started`. Testing stopped before simulation or completion. No existing person's verification record was retrieved.

The user subsequently authorized Live. The local `DIDIT_ENVIRONMENT` is now `live`, matching the verified key environment; no key replacement is required for that choice. A fresh read-only workflow lookup still showed OCR, liveness, face match, and IP analysis without AML. New session creation remains disabled until the workflow satisfies the app's ID-plus-AML policy and webhook setup is verified. Accepting Live does not waive the AML requirement or authorize automatic verification of real people. No additional session or provider workflow change was made for this configuration update.

References: [create session](https://docs.didit.me/sessions-api/create-session), [retrieve decision](https://docs.didit.me/sessions-api/retrieve-session), [V3 webhooks](https://docs.didit.me/integration/webhooks), [AML data model](https://docs.didit.me/reference/data-models), and [sandbox environments](https://docs.didit.me/integration/sandbox-testing).
