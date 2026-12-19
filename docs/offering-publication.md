# Offering Publication

The existing application now connects private offering drafts to public catalogue and detail pages. Approved creators can publish a saved draft after automated eligibility and configured-term checks. This is the information-publication step; all published offerings have `funding_status: "not_open"`.

## Member And Public Experience

My offerings at `/offerings/drafts` contains private drafts and previously published items. The publisher shows the saved description, content reference, proposed profit rights, deadline, and expense disclosure before making them public. Unsaved edits must be saved first. The creator selects a wallet already linked to the account and supplies a public creator name. A business must use the business name in its approved application; the server stores that reviewed name. Individual creators can supply a public alias.

Successful publication creates one immutable snapshot per draft, increments the source draft version, and makes that draft read-only. The owner can reopen it and follow its public link. A stale save or repeated publication returns a conflict without replacing the snapshot. A future change needs a separate draft/offering; there is no public amendment or buyer commitment workflow in this implementation.

Visitors can browse `/explore` and open `/offerings/{id}` without waiting for sign-in restoration. Public requests omit account credentials and use a separate query cache. Private draft IDs and unknown, unpublished, or currently ineligible offering IDs all receive a public not-found response.

The public catalogue includes title, a description excerpt, public creator name and type, proposed profit share, duration, target, maximum, payment label, publication time, and closed-funding status. Detail additionally includes the full description, content reference, proposed deadline, expense text, policy version, and snapshot hash. Explicit server response schemas exclude account IDs, wallet addresses, review notes, evidence, internal application IDs, and audit records.

## Explicit Platform Policy

The admin app includes Offering publication policy controls. No numerical business policy is seeded. With no active policy, publication returns 503 and the publisher explains that configuration is required. Each activation records a new immutable version; the interface starts blank for the first version and can carry forward an existing version's explicit values for editing.

Every policy requires:

| Rule | Meaning |
| --- | --- |
| Minimum/maximum share | Integer basis points, structurally between 1 and 10,000. |
| Minimum/maximum duration | Positive whole months. Calendar-term calculations remain separate. |
| Minimum target/maximum raise | Exact positive decimal strings within the existing amount storage limits. |
| Minimum/maximum deadline distance | Positive whole hours from the publication check's UTC time. |
| Allowed proposed payment labels | Explicit nonblank unique labels; no accepted coin or network is implied. |
| Amount basis | `proposed_asset_units`: each monetary bound applies in units of the selected label. |

There is no currency conversion, price feed, stablecoin peg assumption, or enabled payment-token inference. Policies must explicitly choose compatible labels and bounds. Limits in test fixtures are synthetic test inputs, not adopted platform settings.

Activation carries the expected active policy ID, including explicit null for the first activation. The server locks and compares the singleton pointer before inserting a version, activating it, and recording an audit event in one transaction. Competing administrators receive 409. The UI preserves edits and requires a fresh read before retrying a conflict. Current durable admin membership is rechecked and locked for the write.

## Publication Transaction

Publication checks the current server state, independently of the editor's cached display:

1. The draft belongs to the authenticated account.
2. An active policy exists and is locked for this transaction.
3. The account has an approved creator application.
4. Identity verification is current: ID verified and AML clear.
5. The selected wallet is still linked to this account.
6. An individual retains the creator role; a business retains reviewed content-rights, business identity, and representative evidence for its exact approved application/version.
7. Draft status/version match, terms are complete, and all configured bounds pass.

The account lock is shared with KYC changes. Publication also locks the selected wallet and individual creator-role row so unlinking and role deletion serialize with the decision. The policy pointer and draft row are locked. Eligibility, snapshot creation, draft transition, and audit commit together.

The snapshot binds the reviewed application/version, policy version and rules, selected wallet, publication timestamp, and public terms in private persistence. The public terms hash is `0x` plus SHA-256 over UTF-8 JSON with sorted keys, compact separators, and ASCII escaping, excluding the hash field itself. It identifies these stored publication terms; it is not a wallet signature or buyer acceptance record.

## Current Visibility

Public reads check current KYC, the bound wallet link, approved application ID/version/type, and the individual role or business evidence. A revoked condition removes the item from catalogue results and makes detail return 404. This hides information from subsequent reads without deleting its stored history or changing financial obligations.

API reads and handled errors use `Cache-Control: no-store`. Public page mounts wait for a fresh read before displaying cached results and hide content after a failed refresh. Already displayed or copied public content cannot be recalled; visibility is re-evaluated on requests rather than pushed instantly to every open page.

## API

All paths are under `/api`.

| Method | Path | Access and result |
| --- | --- | --- |
| GET | `/admin/offering-policy` | Admin; current safe policy projection or null. |
| POST | `/admin/offering-policy` | Admin; create and activate a new version with compare-and-swap. |
| GET | `/offerings/publication-policy` | Signed-in member; safe policy projection or null. |
| POST | `/offerings/drafts/{id}/publish` | Owner; expected draft version, linked wallet, and public name; returns public detail. |
| GET | `/public/offerings` | Anonymous; bounded pagination and optional title/creator search. |
| GET | `/public/offerings/{id}` | Anonymous; eligible public detail or 404. |

The owner list/detail APIs include published records; PATCH remains limited to editable drafts. Policy/publication writes record audit events. Authentication and wallet proof use the existing providers and linking flow.

## Remaining Financial Work

This step accepts no payments and issues no tokens. Purchase eligibility, buyer acceptance, sale formats, fixed fraction units, price/fee/rounding rules, chain and token selection, custody, journal/reconciliation, funding close/refunds, app-restricted transfers, and monthly reports/distributions remain separate work. Expense text is a proposed disclosure; structured caps and actual expense evidence still need implementation. Business creator publication is account/application-scoped and does not implement a general organization or signatory permission system.

## Schema And Verification

Alembic revision `8e4a1c9b3d02` follows `7d3f0b8a2c91`. It adds immutable policy/publication records, the active-policy singleton without business defaults, and the published draft state. Downgrade refuses while publication or policy history exists. Production migration and deployment have not been performed by this work.

Focused backend tests are `backend/tests/test_offering_publications.py` and `backend/tests/test_offering_publications_postgres.py`. The database test is opt-in with `BLUEMAROON_PUBLICATION_POSTGRES_TEST=1`; it runs migrations and concurrency checks only in its randomly named disposable local PostgreSQL container. Existing draft and creator migration tests are pinned to their own introduced revisions.

Browser component harnesses are `frontend/tests/public-offerings.html`, `frontend/tests/public-offerings.publisher.html`, and `admin/tests/offering-policy.html`. They run the real components against controlled mocked transport. Verification results and the next implementation priorities are recorded in the local task board.

See [private drafts](offering-drafts.md), [creator admission](creator-applications.md), and the [internal rules](discovery/12-internal-rules.md).
