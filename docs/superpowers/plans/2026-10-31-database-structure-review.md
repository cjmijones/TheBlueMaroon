# Database Structure Review

## Scope And Evidence

Read-only inventory of the application's configured Neon `production` branch and `neondb`, compared with the backend models, routes, and Alembic head. Counts are a point-in-time snapshot, not a deletion list. The database and local Alembic head both reported `2f4b7e9c1d2a`.

- `public` contained 16 application tables plus `alembic_version`; `neon_auth` contained nine provider-managed tables. Supabase Auth is the active application identity provider. Neon Auth is enabled on the branch, but its managed tables are not evidence of duplicate application users. Do not edit or drop them directly.
- `users` had 21 rows: 16 subjects with the `auth0|` prefix and seven rows without email. One legacy-subject user has a linked wallet and one has fractional listings. Prefixes and missing email alone do not prove the records are disposable or that the two counts refer to different users.
- `fractional_listings` contained seven expired drafts without vaults. They must be checked against chain history and ownership before any archival or cleanup.
- `nfts`, `user_nfts`, `listings`, and `orders` were empty. Empty at inspection does not prove a table is unused by every client, historical process, or planned feature.
- `app_assets`, `transactions`, `addresses`, `social_links`, and `notifications` were empty at inspection; each has a different intended purpose and should not be dropped solely for being empty.

## Ownership Boundaries

| Area | Current source or intended responsibility | Recommendation |
| --- | --- | --- |
| Identity | Supabase Auth authenticates; `users` stores an application profile keyed by the subject | Keep the profile separate from provider-managed identity. Reconcile old subjects and their references before deciding how to archive them. |
| Permissions | `roles` and `user_roles` | Keep durable app roles server-side. Wallet and verification state remain capabilities, not equivalent roles. |
| Wallets | `wallets` records a user's proof-linked address; portfolio balances come from chain providers | Keep wallet linkage separate from a physical `addresses` record. Define how a wallet used on several chains is represented. |
| Creator assets | `app_assets` tracks metadata preparation and mint lifecycle | Keep drafts independent of on-chain identities until mint confirmation. |
| On-chain NFTs | `nfts` and `user_nfts` are legacy-shaped tables; current creator and portfolio routes use `app_assets`, fractional listings, and provider data | Decide whether a durable indexed chain-asset catalog and ownership snapshots are needed. Do not treat snapshots as the chain's source of truth. |
| Fractionalization | `fractional_listings` records a vault creation/listing lifecycle and repeats underlying NFT identifiers | Model the vault separately from its underlying asset and future offering/order book when requirements are settled. Repeated identifying fields are not automatically duplicate entities. |
| Marketplace | `listings` and `orders` model older marketplace concepts and have no NFT foreign key | Do not build the new fractional order book on these tables without an explicit market, order, execution, and settlement design. Preserve until dependencies and retention needs are resolved. |
| Verification | `user_verification` stores current app KYC state; `neon_auth.verification` is provider-managed auth state | Keep these concepts separate. Secure the Didit webhook and define history and retention before relying on KYC in production. |

## Specific Risks

1. `nfts.token_id` is the primary key and `user_nfts` references it alone. ERC-721 token IDs are only unique within a contract and chain, so two distinct NFTs can collide. A future canonical asset identity should include chain, normalized contract address, and token ID, with a compatible type for the full uint256 range.
2. `fractional_listings.token_id` is a signed `bigint`, and `shares` is a signed `integer`; both have smaller ranges than common on-chain uint256 values. Determine supported bounds and API serialization before changing types.
3. `fractional_listings.vault_salt` is populated with the predicted vault address, not the CREATE2 salt. Introduce a correctly named field via expand/backfill/verify/contract; do not rename in place while old clients or pending drafts exist.
4. `fractional_listings.vault` is globally unique by address rather than scoped by chain, while Ethereum addresses may occur on multiple networks. Decide the intended cross-chain invariant before changing the constraint.
5. `app_assets` has an index, but not a uniqueness constraint, on chain, contract, and token. Drafts can legitimately lack or repeat on-chain identity; any eventual uniqueness rule must account for lifecycle and validate existing data first.
6. `listings` lacks an asset reference, and `orders` does not represent an exchange order book or fill history. Decide regulatory, market, settlement, cancellation, and audit requirements before redesigning them.
7. The old Auth0-style user records can retain wallet and fractionalization references. Automatic cleanup or linking by email alone can transfer ownership or remove historical evidence.

## Phased Plan

1. Run `backend/scripts/db_audit.ps1` against the intended environment and retain aggregate results. Confirm backup and restore procedures; do not export user or KYC data into planning documents.
2. Make an explicit disposition decision for each legacy subject and expired draft. Validate references and chain state, then propose reviewed archival or reconciliation operations. Do not infer deletion eligibility from the counts above.
3. Specify the asset catalog, mint drafts, vaults, ownership snapshots, and future market records, including chain-scoped identities, lifecycle states, constraints, retention, and authoritative sources. Include ERC-721/1155 and full-width integer decisions where applicable.
4. Implement one backwards-compatible Alembic migration at a time, using expand/backfill/verify/contract. Test on an isolated Neon branch; check API, UI, migrations, downgrade/restore, and real chain-event behavior. Get approval before applying production migrations or deleting data.
5. Remove legacy models and tables only after code and external consumers have been inventoried, data disposition approved, and a recovery path tested. Keep `neon_auth` under Neon management unless its service is deliberately decommissioned through Neon.

## Open Decisions

- Whether legacy identities and their linked wallet/history should be preserved, reconciled through a verified ownership flow, archived, or removed after approval.
- Whether to retain any off-chain ownership cache, and its refresh, reorganization, and provenance policy.
- Whether a vault/listing represents an asset, an offering, a market, or separate records for each.
- How the future marketplace handles regulated securities, eligibility, settlement, and audit retention; current tables do not establish those controls.
