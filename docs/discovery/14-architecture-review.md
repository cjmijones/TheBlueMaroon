# Architecture Review And Recommendations

Reviewed November 12, 2026. This is an engineering recommendation for the product defined in [the internal rulebook](12-internal-rules.md), based on current source and selected official documentation. Recommendations are proposals; they do not add owner decisions, select vendors, change application behavior, or establish deployment readiness. The [stack inventory](13-stack-system-design.md) describes existing wiring.

## Assessment

The React/TypeScript, FastAPI, PostgreSQL, managed authentication, hosted verification, wallet and Solidity foundation remains suitable for an initial creator-financing application. Keep it and build around clearer responsibilities. The main gap is the workflow and financial architecture needed for offerings, deadlines, funds, entitlements and monthly servicing.

Recommended shape: one modular backend codebase with an API process, a worker process and a scheduling mechanism. Use one authoritative application database, durable object storage, existing external identity/verification providers, and a deliberately designed blockchain settlement boundary. Hosting separate processes does not require splitting the business into independently versioned microservices.

Do not force the new product through the existing NFT-vault lifecycle. One content offering must represent specified rights and obligations; an NFT may be useful as an identifier, but an NFT custody vault is not yet justified as a required step for every planned video.

## Systems Review

| System | Recommendation | Reason and practical consequence |
| --- | --- | --- |
| Member web app | Keep React, TypeScript, Vite and the existing router. Build public offering routes and anonymous published-only API responses. | Existing UI/provider work remains useful. Current Explore and asset detail routes require sign-in and their pages do not establish a functioning public offering catalog. API response schemas must protect private application and identity records. |
| Public discovery and sharing | Decide requirements for search results and social link previews early. Add targeted prerendering or server-rendered public pages if needed. | Creators will share offering URLs with their audiences. A generic client-rendered shell does not provide offering-specific initial HTML today. A full framework migration is not a prerequisite to building private app workflows. |
| UI and charts | Standardize new forms, tables and dialogs on shared components, initially using the existing MUI base where suitable; use a consistent visual token set. Select one chart library for new reporting screens after checking current uses. | MUI, Tailwind, Radix and multiple chart libraries currently overlap. Gradual consolidation lowers maintenance cost without a large screen rewrite. Validate accessibility and actual bundles before removing dependencies. |
| Operator app | Keep the separate admin interface and shared backend; build narrowly scoped reviewer and recovery workflows. | Separate UI supports focused operations. Server authorization, audit history and step-up authentication for sensitive actions provide the actual control. Decide independent admin hosting when deployment requirements justify it. |
| Backend | Keep FastAPI as a modular application. Put economics and lifecycle transitions in domain services used by both API and worker. | Routes should coordinate validated requests rather than become the only place business rules live. Reusing one implementation prevents API, scheduled jobs and operator tools from calculating different outcomes. |
| API contracts | Define explicit public/private response models and generate or validate TypeScript types from the API schema. | Public disclosures, creator records and operator evidence have different access needs. Shared contract checks reduce frontend/backend drift. Keep durable financial mutations behind authorized API/domain paths. |
| Application database | Keep PostgreSQL, SQLAlchemy and Alembic; keep the existing managed database arrangement provisionally. | Offerings, accepted terms, review, financial obligations and evidence fit a relational model. Use constraints and transactions for consistency, and controlled migrations for schema evolution. Size connection pools across API plus workers, and verify local/test/production targets explicitly. |
| Financial records | Add a financial journal with balanced entries, stable identifiers, asset/precision fields, and explicit links to domain events and external proof. | Separate accepted principal, excess returns, creator payable, platform fees, holder entitlement, held amounts and settlement. A journal provides traceability and reconciliation; it cannot prove that external funds exist. The detailed account model and financial treatment still need design. |
| Background work and scheduler | Add a durable job/outbox mechanism and worker process; use a single scheduling authority or deduplicated schedules. | Deadline closure, chain reconciliation, reporting reminders, snapshots and payout preparation must survive browser closure and process restarts. Scheduling a job does not authorize a transfer or prove it occurred. See the worker design below. |
| Redis | Keep existing shared nonce storage; use it for measured short-lived caching or rate limits when needed. | It already has a specific coordination job. Never let cache loss erase a contribution, payout obligation or transaction outcome. A queue product may be selected later if the durable worker design needs it. |
| Authentication | Keep Supabase Auth. Keep the application's stable user identity and provider-subject mapping. | Supabase sessions and the separate application PostgreSQL database perform different jobs. Moving to Neon Auth would be an identity migration with user/session consequences; there is no demonstrated need to do that now. Complete real OAuth/session/account-switch testing. |
| Eligibility and creator entities | Add explicit person, creator entity, representative authority, creator approval and action-capability models. | A valid login, connected wallet, KYC result and business signatory authority are distinct facts. One-time creator review and later automated offering checks need recorded decisions and revocation paths. |
| Verification | Retain Didit behind a small provider boundary; complete the selected workflow and signed callback integration. | Existing integration work can be reused. Store necessary application decisions and references; avoid copying raw identity documents into general application records. Support suspension and reconciliation without assuming a provider result grants every capability. |
| Wallets | Keep RainbowKit, wagmi and viem for their distinct connection UI, React hooks and chain primitives. | Reuse SIWE wallet proof and existing recovery ideas. Review whether frontend ethers is actually needed before removal; preserve contract tooling dependencies separately. Do not require a new wallet architecture simply because several complementary libraries are installed. |
| Rights and token contracts | Design the revenue-rights contract boundary from the agreed product rules; retain Hardhat and established contract libraries. Treat current NFT/factory/vault contracts as a partial foundation. | Current shares transfer freely and do not implement funding, profit entitlement or distributions. Every relevant token movement must enforce platform authorization and eligibility, including direct contract calls. An address allowlist alone is insufficient for app-mediated actions. |
| Funding and custody | Design one explicit, controlled settlement arrangement before real payment integration. Compare escrow contracts and an appropriately operated custodian arrangement. | Accepted principal must remain available for failed-target refunds, excess returns and eventual creator release. A wallet sending directly to the creator does not by itself satisfy those obligations. Funds segregation, signing authority, emergency powers and reconciliation must be defined. This review does not select custody or a contract protocol. |
| Network and stablecoin | Start with one explicitly approved chain/asset pair when integration begins; keep the current shortlist open. | One pair limits combinations of finality, precision, gas, refund and provider behavior. Avoid cross-chain funding or bridges in the first standalone milestone. Actual deployment addresses and token behavior require verification. |
| Chain evidence | Add a durable, idempotent event/receipt reconciliation process using the existing finalized-proof work as a starting point. | It must catch up after downtime, deduplicate evidence, handle canonical-chain changes and reconcile token/fund state to application obligations. A transaction hash, UI confirmation or cached balance is insufficient proof. |
| Media and evidence | Add managed object storage with public media and private evidence access separated. Keep references and checksums/version information in PostgreSQL. | Container-local files are unsuitable as the only durable copy across replacement or multiple instances. Define upload limits, access rules, scanning, retention, deletion and restore behavior. The content can remain on its publishing platform; serving full videos is not an established first-release requirement. |
| Reporting and distributions | Build monthly reporting, evidenced expenses, fixed-right entitlements, finalized month-end snapshots, funding and payout obligations as first-class workflows. | Reports, calculations, creator funding and actual settlement are distinct states. Keep held entitlements for suspended holders, use the agreed no-loss-carryforward rule, and preserve historical calculations and corrections. Exact cutoff, partial-period, fee and rounding choices remain open. |
| Notifications | Add an in-app notification record and one transactional email integration when the workflows need receipts, deadlines and report reminders. | Persist notification intent and delivery status so retries do not become duplicate financial actions. Authentication email and product notifications have different responsibilities. Email is a notification channel, not proof of settlement. |
| Observability | Keep useful metrics, add structured application logs and error reporting, and use managed telemetry initially unless operating it ourselves is justified. Replace Promtail. | The current stack does not establish complete log ingestion, dashboards or alerts. Monitor domain failures as well as HTTP errors: stale chain checkpoints, unfunded obligations, failed refunds, job backlog and missing reports. Promtail is already past EOL; see verified maintenance items. |
| Docker and deployment | Keep Docker packaging and Compose for local/integration work. Prefer a managed container host for API and worker, near the managed database, with external object storage and managed supporting services where useful. | This reduces the initial server-maintenance workload. Keep the current combined frontend/API image until independent releases or public rendering justify a split. Choose host, region, cost limits and scaling behavior through a concrete deployment comparison. Kubernetes is not justified by current requirements. |
| Releases and migrations | Add a checked-in CI/release pipeline, locked dependencies, tested images, isolated migration checks, and a single controlled migration step per release. | No root GitHub workflow directory was found in this source review; existing local checks are useful but do not establish CI. Promote tested artifacts and record configuration/schema compatibility. A code rollback does not reverse paid transactions or automatically restore a database. |
| Security, keys and audit | Define server capabilities, protected secrets, transaction/policy signing authority, operator MFA, and durable actor/action audit records. | UI separation and Docker do not supply these controls. Keep browser configuration public, bind financial authorization to concrete actions, restrict key use, and record privileged changes. Actual money/key custody remains a separate design decision. |
| Backup and recovery | Define database and object recovery objectives and regularly prove restores in isolation. Retain explicit evidence-driven recovery tools. | Local volumes and provider history are not a complete recovery procedure. A database restore must be reconciled against irreversible chain activity, outstanding obligations and external identity state. |
| Resale and future exchange | Keep behind its agreed later gate. Begin with database search/filtering and ordinary API status refresh. | Order matching, settlement, market data, high-frequency streaming, specialized search and distributed infrastructure should follow demonstrated requirements. Current marketplace placeholders are not a trading engine. |
| AI and analytics | Keep optional AI experiments outside accounting, eligibility and payment authorization; start with relational reporting. | No current core flow requires an LLM, vector database, separate warehouse or automated AI financial decision. Add such tools only for a defined, evaluated user or operator task. |

## Recommended Backend Boundaries

Use modules within one codebase for these responsibilities, with explicit interfaces and tests:

- Identity and access: session mapping, linked wallets, capabilities and revocation.
- Participants and review: individual/business creators, representative authority, review decisions and evidence.
- Offerings: content identity, versioned terms, publication policy and recorded acceptance.
- Funding: payment intent, verified acceptance, caps, term start, deadline outcome, creator payable and refunds.
- Financial records: immutable economic events, journal entries, obligations, fees and reconciliation.
- Servicing: monthly reports, expense evidence, snapshots, entitlement and corrections.
- Settlement: contract/provider adapters, action authorization, submission evidence and finalized proof.
- Operations: schedules, jobs, notifications, audit, incident controls and operator exceptions.

These modules describe responsibilities, not a final set of database tables or new deployable services. Domain records may evolve; accepted terms and financial history must remain reconstructable. A wholesale event-sourcing rewrite is unnecessary.

```mermaid
flowchart LR
    Web["Member and operator web apps"]
    API["FastAPI process"]
    Domain["Shared domain modules"]
    DB["PostgreSQL: records, journal, outbox and jobs"]
    Scheduler["Scheduling authority"]
    Worker["Worker process"]
    Files["Object storage"]
    Providers["Auth, verification and notification providers"]
    RPC["Chain RPC and contract evidence"]
    Signing["Authorized signing or custody boundary: to design"]
    Wallet["User wallet"]
    Chain["Blockchain contracts: to redesign for target rules"]
    Web -->|"Authorized API requests"| API
    API -->|"Apply business rules"| Domain
    Worker -->|"Apply the same rules"| Domain
    Domain -->|"Atomic application changes and work intent"| DB
    Scheduler -->|"Create deduplicated due work"| DB
    DB -->|"Durable leased work"| Worker
    Worker -->|"Evidence and reconciliation"| RPC
    API -->|"External integration"| Providers
    Worker -->|"Retryable integration"| Providers
    Domain -->|"Evidence references and controlled file access"| Files
    Web -->|"User approves transaction"| Wallet
    Wallet -->|"Signed transaction"| Chain
    Domain -->|"Action-specific authorization under selected protocol"| Signing
    Signing -->|"Possible protocol path; submission actor undecided"| Chain
    RPC -->|"Query canonical state"| Chain
```

All boxes here are proposed responsibilities. The worker may prepare an obligation, verify a receipt or send a reminder; its presence does not grant power to sign or move funds. The signing/custody protocol remains open, and the diagram does not select a platform hot wallet or administrator transfer powers. Docker can package API and worker using the same code/image with separate commands.

## Worker And Reconciliation Design

Start by specifying durable jobs/outbox records in PostgreSQL and a worker with leased execution, bounded retries, deduplication keys and operator-visible failures. A separate scheduler records due work; the database/domain rules decide whether it is still valid. A maintained job framework or managed delivery service may implement parts of this after comparison. Redis remains useful for its existing nonce role; do not introduce a second broker without need.

The outbox pattern means recording the application's state change and the intent to perform follow-up work in one database transaction. Work may be delivered more than once, so each handler must safely recognize a completed action. A lease permits another worker to recover work after a crash; a timer alone does not provide this.

FastAPI's response-associated background tasks are useful for small work, and its documentation distinguishes larger multi-process task tools. For this product, durable scheduled financial workflows should have persisted intent and recovery rather than relying on an API process remaining alive. This durability requirement is our architecture recommendation. [FastAPI background task documentation](https://fastapi.tiangolo.com/tutorial/background-tasks/).

Require explicit tests for restart after submission, duplicate callback/job delivery, competing deadline jobs, cap oversubscription, stale eligibility and missing hashes. Automatic retries must not create another transfer when the first outcome is unknown. Periodic reconciliation must compare application obligations and proof against actual external state, with an operator exception queue for unresolved differences.

## Money, Tokens And Off-Chain Evidence

There are three independent forms of evidence: application terms/obligations, chain holdings and transfers, and creator revenue/expense records. The system needs to reconcile them rather than nominate one as proof of everything.

Recommend a balanced financial journal in PostgreSQL, using fixed-precision amounts and declared assets, and corrections through new linked entries. Preserve the original report, calculation policy/version, snapshot evidence, gross entitlement, fee and net amount for each period. Balance only within a declared asset; an exchange rate is not a reason to silently combine units. The exact account model is still to design. PostgreSQL transactions make grouped database changes atomic; they do not make blockchain transactions atomic with database writes. [PostgreSQL transaction documentation](https://www.postgresql.org/docs/current/tutorial-transactions.html).

For tokens, define an enforcement protocol that validates specific authorized actions, participants, amounts, offering, nonce and expiry, with clear revocation, replay prevention, mint, burn and recovery behavior. Contract code can verify a platform authorization; it cannot prove which browser interface a person used. This interpretation is needed to enforce the agreed app-mediated movement rule against direct contract calls. Exact signer, relayer, eligibility registry, upgradeability and emergency design remain open.

Compare escrow/custody options using concrete successful funding, failed funding, excess return and monthly payout examples. The settled design must explain who holds each asset at every point, who may authorize movement, where fees are deducted, and how failed or uncertain steps recover. No escrow, custodian, platform signing service or unrestricted recovery authority is adopted by this review.

## Verified Maintenance Items

| Finding | Evidence | Recommended treatment |
| --- | --- | --- |
| Node 20 build stage | Root [Dockerfile](../../Dockerfile) uses `node:20-alpine`; the official [Node release page](https://nodejs.org/en/about/previous-releases) lists Node 20 as EOL. | Move builds to a supported LTS version after validating frontend, admin and Hardhat compatibility. Separate frontend/container upgrades from contract tool upgrades when needed; do not blindly install the newest major. |
| Promtail collector | [Compose](../../backend/ops/docker-compose.yml) specifies Promtail; [Grafana](https://grafana.com/docs/loki/latest/send-data/promtail/) records its EOL as March 2, 2026. | Replace with Alloy or another supported collector and prove collection of actual application logs. |
| Build consistency is incomplete | Dockerfile uses `npm install --legacy-peer-deps`; many Python requirements are unpinned and image tags are mutable. | Use lockfile-based installs with compatible flags, a controlled Python lock and base-image updates; resolve peer conflicts deliberately. Docker provides packaging consistency, not automatic bit-for-bit reproducibility. See [npm ci](https://docs.npmjs.com/cli/v11/commands/npm-ci/) and [Docker build practices](https://docs.docker.com/build/building/best-practices/). |
| Development runtime assumptions | Compose admin uses a Vite development server; the app command has debug logging and the current health response is basic. | Build a production admin artifact, define production logging and liveness/readiness behavior, and make migration/application database targeting explicit before a release. |

Supabase's current changelog was checked as background for this review. No SDK migration is proposed here. Supabase's documentation describes JWT verification independently from application authorization; continue enforcing current business permissions in the backend. [Supabase JWT guide](https://supabase.com/docs/guides/auth/jwts), [changelog](https://supabase.com/changelog.md).

## Order Of Work

1. Establish a supported, locked development/build baseline with existing focused checks. Keep the current foundations usable while designing the product modules.
2. Build offering drafts, creator/entity authority and synthetic funding/reporting/journal examples. Resolve exact policy fields where the slice needs them.
3. Add durable evidence storage, jobs/outbox and operator visibility as real workflows require them; build public published-only offering pages.
4. Select the first sale format, chain/asset and settlement/authorization protocol. Prove target/cap allocation, failed-offering token handling and refunds in isolation before real integration.
5. Implement holdings, monthly report evidence, snapshot rules, entitlements, fees, creator funding, held obligations and distributions.
6. Prove the standalone journey, outage/restart recovery, reconciliation and isolated restores; then prepare a concrete staging/production hosting comparison and release plan. Resale remains behind its separate gate.

Internal rules and synthetic functional development remain the current focus. Detailed regulatory-limit discovery remains deferred under D-038. This review does not reopen already agreed product rules, select numerical policy defaults, or perform provider, database, chain or deployment changes.

## Evidence And Review Limits

Source review covered the stack inventory; frontend routes, providers and manifests; backend composition, auth, wallet, database and chain sources; contract sources; Docker/Compose; requirements; operations configuration; and the discovery policies. Current source is stronger evidence than an installed dependency name. Recommendations about work not yet implemented are architectural proposals, not test results.

Official documentation was checked for current Node and Promtail lifecycle, Docker/npm build behavior, FastAPI background-task behavior, PostgreSQL transaction boundaries, and Supabase JWTs. No runtime, cloud/provider, key, wallet or deployment checks were performed for this review. Documentation verification covers local links, fences, diagram node references and formatting, not Mermaid rendering or executable architecture behavior.
