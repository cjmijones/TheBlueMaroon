# Stack And System Design

Status: working design for discussion, source checked November 12, 2026. Existing repository wiring, recommended direction, and open choices are distinguished below. This document does not establish a deployed topology or production readiness. Product rules are in the [internal rulebook](12-internal-rules.md).

The [architecture review](14-architecture-review.md) evaluates this structure and recommends additions, simplifications and replacements, including durable jobs, financial records, object storage, a supported Node build baseline and replacement of the end-of-life Promtail collector. It is the recommendation layer for this source inventory.

## What The System Must Do

The first standalone system needs to let an approved creator offer rights in one planned content item; let eligible buyers fund and hold fixed portions of those rights; and support monthly profit reporting and creator-funded distributions. The system must also handle missed targets, overpayments, uncertain transaction outcomes, and held payouts. Resale is a later, independently gated capability.

The technology should make those flows understandable, testable, recoverable, and maintainable. A technology appearing in the repository is evidence of its present use, not proof that it is the right permanent choice or that a feature is complete.

## Plain-Language Stack Map

```mermaid
flowchart LR
    subgraph Device["User device"]
        Browser["Browser: React app"]
        Wallet["User-controlled wallet"]
    end
    subgraph Platform["TheBlueMaroon application boundary"]
        Admin["Operator interface"]
        API["FastAPI: permissions and business workflows"]
        DB["PostgreSQL: application records"]
        Cache["Redis: short-lived coordination"]
        Files["File storage: evidence and media"]
        Ops["Operational monitoring"]
    end
    subgraph External["External systems"]
        Auth["Supabase Auth: login and sessions"]
        KYC["Didit: identity verification"]
        RPC["RPC provider: chain access"]
        Chain["Blockchain: contracts and transactions"]
    end
    Browser -->|"Sign in and refresh session"| Auth
    Browser -->|"API requests with session"| API
    Browser -->|"Request signatures and transactions"| Wallet
    Wallet -->|"Submit signed transaction"| Chain
    Admin -->|"Authorized operator requests"| API
    API -->|"Validate identity tokens"| Auth
    API -->|"Verification sessions and decisions"| KYC
    KYC -->|"Signed callback"| API
    API -->|"Read and write durable records"| DB
    API -->|"Wallet-link nonce"| Cache
    API -->|"Store or retrieve files"| Files
    API -->|"Read chain evidence"| RPC
    RPC -->|"Query chain"| Chain
    API -->|"Metrics and operational signals"| Ops
```

This is a responsibility map, not a statement that each box is a separate container, that all planned product functions exist, or that the external systems are hosted by Docker. Existing media is written to local application files; durable private evidence storage is a target design. The map omits some browser-side chain reads and ordinary responses.

## Why Each Piece Is Here

| Layer | Current evidence | What it contributes | Recommendation and tradeoff |
| --- | --- | --- | --- |
| Browser application | React, TypeScript, Vite, routing and UI libraries in [frontend/package.json](../../frontend/package.json). | Screens, forms, client-side navigation, and a responsive creator/buyer experience. TypeScript helps check data shapes during development. | Continue for the first build. Simplify overlapping UI/chart libraries when work in those areas makes it useful; a library list alone does not require a rewrite. Browser checks improve experience but cannot authorize money movement. |
| Admin interface | Separate React/Vite app in [admin](../../admin/). | A focused interface for operators using authenticated API requests. | Retain a separate interface while defining actual reviewer permissions and audit trails. Existing screens do not establish complete creator review or payment operations. |
| Application API | FastAPI and Uvicorn; routes assembled in [main.py](../../backend/app/main.py). | Central place for account permissions, business rules, integration calls, and recording application state. | Continue as a modular application initially. Extract services only if load, team boundaries, or operational evidence justify the added network and deployment complexity. |
| Database | PostgreSQL, SQLAlchemy and Alembic; local Compose PostgreSQL plus an existing Neon-backed environment. See [database session](../../backend/app/db/session.py) and [Compose](../../backend/ops/docker-compose.yml). | Durable relational records, constraints, transactions, and versioned schema changes. PostgreSQL is suited to linked offerings, participants, entitlements and financial evidence. | Continue PostgreSQL; use a managed instance where appropriate for nonlocal environments. Database transactions cannot atomically commit a blockchain or provider action: record intent, evidence, and reconciliation separately. A backup and restore plan is still required. |
| Identity | Supabase Auth client and backend JWT validation in [auth dependencies](../../backend/app/auth/deps.py). | Signs a person in and gives the application a verifiable session identity. | Reuse current integration and complete real-provider testing. Authentication alone does not prove wallet ownership, KYC eligibility, creator approval, or business authority. |
| Identity verification | Didit integration in [KYC routes](../../backend/app/api/routes_kyc.py). | Collects and evaluates verification evidence through a specialist provider; the app records and applies its own decision state. | Continue the existing integration for now. Session creation is disabled in the documented setup; workflow, callback and end-to-end readiness still need completion. Keep sensitive identity details out of chain data and general logs. |
| Wallet interaction | RainbowKit, wagmi and viem in the [wallet provider](../../frontend/src/providers/WalletProvider.tsx); SIWE in [wallet routes](../../backend/app/api/routes_wallets.py). | Wallet connection, user signatures, and transaction initiation; signed nonces prove control when linking a wallet. | Retain the separate account, wallet-proof and verification checks. The existing application chain maps currently cover Ethereum mainnet and Sepolia; the eventual production chain is open. |
| Blockchain and contracts | Solidity, Hardhat, NFT, factory and vault in [contracts](../../contracts/). | Public contract state and transaction evidence; programmable token movement. Hardhat builds and tests contracts and exports interfaces used by clients. | Reuse tooling selectively, not the present vault as a finished revenue-rights product. Its ERC-20 shares currently transfer freely, and it does not implement the agreed funding, profit rights or distributions. The app-only movement rule needs enforcement at the contract/authorization boundary. |
| Chain RPC | Backend chain verification in [chain finality](../chain-finality.md). | Gives software access to transactions, receipts, blocks and contract state. | Use as an evidence source with defined finality and recovery rules. A provider response is not proof of off-chain revenue, expense or creator obligations; provider availability and reorganization handling matter. |
| Redis | Compose service and wallet-link nonce use in [wallet routes](../../backend/app/api/routes_wallets.py). | Short-lived, shared nonce storage so wallet proofs can be consumed once across app processes. | Keep where its shared atomic operations are needed. Define failure behavior and avoid treating it as the authoritative ledger for obligations or payments. |
| Files | Existing NFT image/metadata files are written and served by the application; see [NFT routes](../../backend/app/api/routes_nfts.py). | Stores content media and, in the target design, supporting documents and expense evidence. | Design durable object storage and access controls before relying on private evidence or multiple app instances. File location, retention, backup, scanning, and access rules remain open. |
| Observability | Compose includes Prometheus, Grafana, Loki and Promtail; see [Compose](../../backend/ops/docker-compose.yml). | Metrics, dashboards and logs help diagnose failures and reconcile operations. | Keep useful instrumentation, but choose the operating setup deliberately. Existing service definitions do not by themselves prove dashboards, alerts, or application log collection are working. |
| Packaging | Root [Dockerfile](../../Dockerfile) and [Compose](../../backend/ops/docker-compose.yml). | Packages application environments and coordinates a local multi-service environment; current installs and mutable image tags do not guarantee reproducible builds. | Keep Docker for consistent local/integration testing and as a deployment packaging option. Add controlled dependency locks and image updates. The eventual host and production orchestration are separate decisions. |

## Docker: What It Actually Does Here

Think of an **image** as a packaged recipe for running software, a **container** as a running instance of that image, and **Compose** as a local recipe that starts several cooperating containers. Containers can communicate over a network and can use persistent volumes for data that should survive container replacement. Docker describes these concepts in its [networking overview](https://docs.docker.com/engine/network/) and [Compose quickstart](https://docs.docker.com/compose/gettingstarted/).

The checked-in Dockerfile first uses Node to build the React site, then copies the resulting static files into a Python image containing FastAPI. The app container serves the built site and API on port 8000. Browser-visible `VITE_` values are build-time configuration; backend settings are supplied separately at runtime. Browser build values must not be treated as secrets.

The checked-in Compose recipe adds separate local Postgres, Redis, admin, migration and monitoring containers. The app waits for healthy local Postgres and Redis and for the migration job to complete. The migration job explicitly targets the Compose Postgres service; the app database endpoint still depends on its runtime database settings. Neon is an external managed database, not another name for the local Postgres container.

```mermaid
flowchart TD
    Source["Source code and configuration"]
    Build["Docker build: React build then Python app image"]
    Compose["Local Compose recipe"]
    Migration["One-shot Alembic migration"]
    App["App container: FastAPI and built React site"]
    Admin["Admin container: Vite development server"]
    DB["Local PostgreSQL container"]
    Redis["Local Redis container"]
    Observe["Monitoring containers"]
    Volumes["Named volumes: local service data"]
    External["External auth, KYC, RPC and blockchain when configured"]
    Source -->|"Build inputs"| Build
    Build -->|"App image"| Compose
    Compose -->|"Starts and coordinates"| Migration
    Compose -->|"Starts after dependency checks"| App
    Compose -->|"Starts"| Admin
    Compose -->|"Starts"| DB
    Compose -->|"Starts"| Redis
    Compose -->|"Starts"| Observe
    Migration -->|"Migrate local schema"| DB
    App -->|"Database URL selects endpoint"| DB
    App -->|"Short-lived nonces"| Redis
    Admin -->|"API requests"| App
    DB -->|"Persist local database files"| Volumes
    Redis -->|"Persist configured local data"| Volumes
    App -->|"Network calls"| External
```

The database arrow depicts the intended local configuration, not a guarantee that every env file points there. The current local admin container runs a development server. The current Compose file does not mount a durable volume for application media; named database volumes are not a backup, and volume deletion can remove their data. Docker does not itself supply a cloud host, backups, disaster recovery, access policy, payment processing, automatic scaling, or correct application behavior. Docker notes that dependency startup order is distinct from service readiness; this recipe uses health checks and completion conditions for selected dependencies. [Docker startup documentation](https://docs.docker.com/compose/how-tos/startup-order/).

For actual hosting, one possible direction is to run the same application image on a managed container host and use managed PostgreSQL, Redis and object storage outside it. That is a proposal, not a selected vendor or deployment. It trades less infrastructure maintenance for provider costs and dependency. A simple VM running containers is another option with more operator responsibility. Neither option requires running a local Postgres container alongside a managed production database.

## How The Main Flows Cross The Stack

### Account, wallet, and verification

1. The browser obtains a session from Supabase Auth and presents its token to the API. The API validates the token and maps it to an application account.
2. A connected wallet signs a one-time challenge; the API verifies and consumes the nonce before linking the address. Connecting a wallet alone is not proof of ownership.
3. The API starts an enabled Didit session; the browser visits the hosted verification flow. A signed callback and provider decision are reconciled into application state.
4. The API evaluates the requested capability using account, role, wallet and verification state. Future business creator actions also need an entity and authorized-representative model.

Each is a different fact. Loss of one capability can restrict an action even when the others remain valid. Operator authorization, recovery and revocation need their own evidence and interfaces.

### Funding and monthly payouts: target, not implemented

```mermaid
flowchart TD
    Terms["Creator: approved offering and disclosed terms"]
    Eligibility["API: verify buyer, wallet and current permissions"]
    Intent["Record purchase intent and accepted terms"]
    Payment["Wallet and settlement: submit payment"]
    Evidence["Verify payment and finalized chain evidence"]
    Allocation["Record accepted amount, excess due and locked token allocation"]
    Close["At deadline: verify outcome, refund or release proceeds"]
    Report["Creator: monthly revenue and evidenced expenses"]
    Snapshot["Platform: verified month-end holdings snapshot"]
    Calculate["Platform: calculate gross rights, fees and amounts owed"]
    Fund["Creator: fund distribution"]
    Payout["Settle eligible payouts; retain held obligations"]
    Terms -->|"Buyer chooses offering"| Eligibility
    Eligibility -->|"Allowed"| Intent
    Intent -->|"User authorizes"| Payment
    Payment -->|"Transaction may be pending"| Evidence
    Evidence -->|"Accepted payment verified"| Allocation
    Allocation -->|"Fundraising window ends"| Close
    Allocation -->|"Month-end holdings evidence"| Snapshot
    Terms -->|"Creator reports for the period"| Report
    Report -->|"Reported profit for the period"| Calculate
    Snapshot -->|"Determine holder shares"| Calculate
    Calculate -->|"Distribution amount known"| Fund
    Fund -->|"Funding verified"| Payout
```

The diagram summarizes responsibilities, not a final transaction protocol. In particular, rights start when the target is first reached, which can happen before deadline or release. It does not imply reports are forbidden during an open funding window. Payment custody, token issuance, settlement, refund and distribution mechanisms remain open. The database records the application's obligations and proof references; the chain supplies token/transaction evidence; creator reports and supporting documents supply revenue and expense evidence. None replaces the others.

## Data Ownership And Trust

| Information | Primary source or evidence | Required design boundary |
| --- | --- | --- |
| Login identity | Identity provider; application maps provider subject to its user. | Provider authentication is separate from app permissions. |
| Wallet control | Signed challenge and linked-wallet record. | Wallet connection alone is insufficient; proof expires or must be revoked under defined rules. |
| Verification | Provider decision plus application reconciliation and capability state. | Store only necessary information, protect access, and keep personal identity evidence off-chain. |
| Terms and obligations | Versioned accepted application terms and financial records, with supporting evidence. | Define exactly what is immutable and how later corrections preserve history. |
| Transactions and holdings | Canonical chain state and receipts, reconciled to app records. | A submitted hash is not a finalized payment; chain snapshots and cutoff rules still need specification. |
| Creator revenue and expenses | Creator reports and supporting source documents, subject to the offering's rules. | The chain does not know actual off-chain revenue or costs; review, corrections and missing reports need workflows. |
| Files and operational logs | File storage and operational systems. | Protect private documents separately from public media; log enough for diagnosis without logging secrets or identity documents. |

For financial flows, the proposed API/DB design should separate an intent, an obligation, a submitted transaction, and verified settlement. Stable identifiers, idempotent retries, careful concurrency control, and reconciliation help prevent duplicate allocations or payouts. If the wallet outcome has no reliable hash, the agreed recovery rule keeps it blocked until verified. A database transaction cannot make an external wallet or chain action atomic with a database write.

## Environments And Operating Model

| Environment | Purpose | Data and dependencies |
| --- | --- | --- |
| Local development | Fast iteration on application changes. | Local services or explicitly selected test services; synthetic data. Compose is one supported path, not a requirement for the browser or a user's wallet. |
| Isolated integration testing | Exercise API, database, wallet simulations and migrations together. | Disposable database and test credentials where required; use synthetic data and isolated resources. The existing Compose smoke is one prior local check, not a new result from this design review. |
| Staging, proposed | Check a production-like release and provider integrations. | Separately configured test resources, representative fake data, nonproduction chain and identity-provider setup where available. Topology and coverage remain to be decided. |
| Production, future design | Serve real users and maintain actual records. | Hosting, external managed services, backups/restores, secret management, alerts, access controls, operational ownership and release procedures require explicit design and verification. This document does not claim the current local Compose file supplies them. |

The current Compose metrics service is configured to scrape the API, but Grafana dashboard/data-source provisioning is not established in the recipe. Promtail is configured to read host log files, not the app container's stdout; application log ingestion is therefore not established. The API health route returns a basic status, not a complete dependency-health assessment. See [Prometheus configuration](../../backend/prometheus.yml), [Promtail configuration](../../backend/promtail-config.yaml), and [health route](../../backend/app/api/routes_health.py).

## Decisions And Delivery Order

| Timing | Decision or work | Why it matters |
| --- | --- | --- |
| Start now | Retain the existing React/FastAPI/Postgres foundation provisionally; build offering drafts and rules using synthetic data. | The user journey can be tested without committing to final custody, coin/network, hosting or live payments. |
| Before publishing offerings | Define creator review, business authority, public/private data boundaries, terms versioning, automated checks and internal policy limits. | A published offering must have an authorized creator and unambiguous disclosures. |
| Before real settlement design is finalized | Select chain and stablecoin, custody and settlement model, contract authorization, funding/refund flow, and evidence/finality rules. | These choices determine who can move funds and how the app and chain recover from uncertain outcomes. A wallet allowlist alone does not prove an action was mediated by the app. |
| Before monthly payout implementation is finalized | Define snapshot cutoff and evidence, partial-period and expense treatment, rounding, fee formulas, funding, payout authorization and recovery. | Accurate holder obligations require agreed accounting rules and evidence across systems. |
| Before operating deployment | Choose hosting, storage, managed-service ownership, environments, monitoring, backup/restore, secrets and release practices. | Packaging software is only one part of running it reliably. |
| Later | Define resale matching, settlement, transfer authorization, and operational controls behind a separate gate. | The standalone primary and servicing system must work independently first. |

Key alternatives remain open: hosted versus self-operated infrastructure; a managed identity/verification provider versus alternatives; direct wallet interaction versus an appropriately designed settlement service; one contract suite versus other constrained-token designs; and object-storage provider. Selection should be based on the product's verified needs, operational capacity, cost and failure modes rather than adding services in advance.

## Evidence And Scope

Source checks: root Dockerfile; Compose and operations configuration; frontend and admin manifests/providers; backend API/auth/KYC/wallet/session and chain-verification sources; and contract source. These are source observations, not live provider checks. Prior verification and rollout caveats are recorded in [chain finality](../chain-finality.md), [Didit setup](../didit-v3.md), and the local task board. The architecture and operating recommendations above are proposals, not new owner decisions.
