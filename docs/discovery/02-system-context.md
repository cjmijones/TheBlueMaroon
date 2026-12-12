# Existing System Foundation And Revenue-Product Gaps

Status: initial source check on November 2, 2026. This map describes responsibilities wired in the repository. It does not assert that all dependencies are configured, deployed, available, or verified end to end.

## Existing Foundation

```mermaid
flowchart LR
    subgraph Device["User device"]
        UI["React application"]
        Wallet["User wallet"]
    end
    subgraph Application["TheBlueMaroon application"]
        API["FastAPI API and application permissions"]
        DB["Application database"]
        Nonces["Redis wallet-link nonces"]
        Media["Application-hosted NFT images and metadata"]
    end
    subgraph External["External systems"]
        Auth["Supabase Auth"]
        KYC["Didit hosted verification and decisions"]
        RPC["Chain RPC access"]
        Chain["Blockchain with NFT and fractional-vault contracts"]
    end

    UI -->|"Sign-in and session lifecycle"| Auth
    UI -->|"Bearer-authenticated requests"| API
    UI -->|"Request signatures and transactions"| Wallet
    UI -->|"Hosted verification when enabled"| KYC
    Wallet -->|"Submit signed transactions"| Chain
    API -->|"Fetch signing keys to validate tokens"| Auth
    API -->|"Start sessions and read current decisions"| KYC
    KYC -->|"Signed decision callbacks"| API
    API -->|"Read and write application records"| DB
    API -->|"Issue and consume wallet-link nonces"| Nonces
    API -->|"Write NFT image and metadata files"| Media
    API -->|"Read transactions, receipts, and chain state"| RPC
    RPC -->|"Chain queries"| Chain
```

Arrows name primary interactions; ordinary responses and every browser-side chain read are omitted. External boxes show system boundaries rather than hosting topology. Wallet network providers are abstracted in the wallet-to-chain edge. Didit session enablement and public webhook configuration are separate rollout gates. Contracts are shown as a source-defined dependency, not as proof of any particular deployed version. Administration and observability will receive their own focused views.

## Source-Checked Responsibilities

| Area | Observation | Source |
| --- | --- | --- |
| Application composition | React composes auth/API/wallet providers; FastAPI mounts auth, wallets, KYC, NFT, fractional, recovery, portfolio, transactions, and admin routers. | [Frontend providers](../../frontend/src/main.tsx), [frontend routes](../../frontend/src/App.tsx), [API composition](../../backend/app/main.py). |
| Identity | Backend validates bearer JWTs and can obtain provider signing keys from Supabase. | [Auth dependency](../../backend/app/auth/deps.py). |
| Wallet ownership | Wallet-link routes issue and consume Redis nonces and verify SIWE messages before linking. | [Wallet routes](../../backend/app/api/routes_wallets.py). |
| Creator capability | Creator actions require the creator role, clear KYC, and a wallet linked to that account. | [Creator guard](../../backend/app/auth/creator_actions.py). |
| KYC integration | Session start and signed webhook processing are implemented; application verification and role state are distinct from provider identity. | [KYC routes](../../backend/app/api/routes_kyc.py), [provider configuration](../didit-v3.md). |
| NFT metadata | Upload creates application records and writes image/JSON files served under the application's media URL. | [NFT routes](../../backend/app/api/routes_nfts.py). |
| NFT and shares | The NFT contract mints ERC-721 tokens. The factory clones a vault; initialization transfers an NFT into the vault and mints ERC-20 shares to its owner. | [NFT](../../contracts/BluemaroonNFT.sol), [factory](../../contracts/VaultFactory.sol), [vault](../../contracts/FractionalVault.sol). |
| Market surfaces | The order-book and open-orders hooks explicitly report unavailable; recent listings returns an empty collection. These hooks do not establish an operating market. | [Order book](../../frontend/src/hooks/useOrderBook.tsx), [open orders](../../frontend/src/hooks/useOpenOrders.tsx), [recent listings](../../frontend/src/hooks/useRecentListings.tsx). |
| Chain evidence and recovery | Finalized proof and reservation-based recovery have implementation and prior test evidence. Production migration, enablement, and funded wallet checks remain separate gates. | [Finality and recovery evidence](../chain-finality.md). |

No new runtime or provider integration checks were run during this source-mapping pass.

The later [access review](09-access-and-review.md) checked the current route guards and role synchronization: Explore/asset detail still require sign-in in source, KYC synchronization grants member status, and creator actions separately require a creator role. Public offering routes and complete manual review remain target work rather than capabilities established by these source checks.

## What The Revenue Product Still Needs To Define

Discovery now establishes revenue rights, broad source coverage, creator-first receipt, creator-set share/term within platform limits, profit after agreed expenses, and creator-funded distribution through TheBlueMaroon. The [revenue flow](03-revenue-flow.md) shows these choices and the proposed reporting, expense review, reconciliation, and payment responsibilities. It is a target design discussion, not an existing integration.

Planned content and stablecoin purchases are selected. This source map does not establish purchase settlement, target-based creator funding, refunds, or a resale gate. The [release gates](04-release-gates.md) separate the standalone primary system from later resale. D-023/D-024 require all revenue-token transfers through the app, replacing D-020. The current unrestricted ERC-20 contract does not enforce that target policy. D-025 also requires retained amounts owed and held payouts during suspension. See [eligibility and transfers](06-eligibility-and-transfers.md).

The current NFT, factory, and vault files do not define content revenue sources, royalty collection, holder distribution, or terms binding a token to a creator's off-chain obligations. The vault inherits ordinary ERC-20 transfer behavior without a declared eligibility allowlist or policy hook. The application creator guard governs API actions; its existence does not establish equivalent restrictions on direct contract use or token transfers.

Discovery must determine which of the following responsibilities are required and which organization or system owns them. These are candidate responsibilities, not approved services or database tables.

| Responsibility | Design question |
| --- | --- |
| Content and rights evidence | How is covered content identified, who has authority to offer its revenue, and what evidence is retained? |
| Offering terms and holder entitlement | Which terms are accepted, how are they versioned, and what binds holdings to those terms? |
| Participant eligibility | Who can issue, acquire, hold, or transfer interests, and where are those rules enforced? |
| Funding and settlement | How are buyer payment, issuance/allocation, creator proceeds, fees, and failure/refund states coordinated? |
| Revenue attribution | Which sources report revenue, what periods and deductions apply, and how are corrections reconciled? |
| Collection and distributions | Who receives money, calculates amounts owed, authorizes payments, and proves they occurred? |
| Servicing and recourse | Who handles non-payment, content removal, disputed reports, ownership changes, transfer, and expiry? |
| Operating evidence | Which records and controls support reconciliation, user statements, review, incident response, and recovery? |

The next target-system diagram should follow a concrete example offering through these responsibilities. The technology and ownership for each box follow from the discovery decisions.
