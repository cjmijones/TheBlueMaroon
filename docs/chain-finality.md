# Chain Finality And Transaction Recovery

## Confirmation Policy

New mint and fractional-vault confirmations on Ethereum Mainnet and Sepolia require the configured RPC's `finalized` head to cover the receipt's height. The backend checks the RPC chain ID, requested transaction hash, receipt status and block identity, canonical block at that height, and membership of the transaction in that block. A receipt from a different canonical block stays pending. There is no fallback to one inclusion or a fixed number of confirmations if finalized-block support is unavailable.

Each RPC verification has an eight-second overall bound. Missing receipts and ordinary pre-finality reorganization are pending. Malformed responses, unsupported finalized queries, chain mismatches, or provider failures return retryable HTTP 503 and cannot confirm the asset.

Mint verification derives the token ID from exactly one matching ERC-721 mint event, then verifies contract, creator wallet, calldata metadata URI, and receipt. A supplied token ID must match the server-derived value. Vault success still requires the matching configured factory event and a linked creator wallet.

A definitive reverted-mint result also requires matching transaction target, sender, selector, and metadata URI. A reverted vault must match the factory call's NFT/token/shares and linked caller; the factory's `predictVault` call at the finalized receipt block must predict the requested vault. An unrelated reverted hash cannot authorize clearing recovery state.

## Operator Incident Controls

The backend supports two independent, global configuration flags, both defaulting to `false`:

| Setting | When `true` |
| --- | --- |
| `CHAIN_SUBMISSIONS_PAUSED` | Rejects new metadata and vault-draft requests. The frontend also checks the uncached status immediately before mint, NFT approval, and vault deployment wallet prompts. |
| `CHAIN_CONFIRMATIONS_PAUSED` | Rejects new mint and vault confirmation attempts with retryable HTTP 503. Previously confirmed same-hash requests remain idempotent, and transaction-history recording stays available. |

`GET /api/chain-actions/status` returns the availability of both operations with `Cache-Control: no-store`. The frontend blocks a new wallet prompt if that status is paused, malformed, or unavailable. A saved approval or transaction remains available for recovery; the pause is not treated as a confirmed revert. Pausing submissions alone permits confirmation-only retries. Pausing confirmations alone does not stop new wallet submissions, so set both flags for an incident that requires stopping both.

These settings are read at backend startup and cached per process. They are not a live shared switch: coordinate ingress and restart every serving worker with the same settings, then verify the status endpoint and affected API behavior for every serving instance before restoring traffic. During a suspected finalized-chain rollback, stop affected traffic first, enable both flags, preserve evidence, and follow the operator procedure below. Resume only after the incident has been resolved and every worker has the intended settings.

This control applies to this application's routes and cooperating frontend. It cannot close a wallet prompt already open, prevent transactions sent directly to contracts, revoke a broadcast transaction, automatically detect an incident, or reverse an existing confirmation. Transactions already submitted may still finalize on-chain while application confirmation is paused. A fresh status check cannot remove the brief race between the check and a wallet request.

## API Behavior

| Request | Pending response | Confirmed response |
| --- | --- | --- |
| `PATCH /api/nfts/assets/{id}/minted` with `status=minted` | HTTP 202, `status=mint_submitted`, saved mint hash, `retry_after=15` | HTTP 200, `status=minted`, authoritative token ID |
| `PATCH /api/fractional/{vault}` | HTTP 202, `status=pending`, saved hash; database listing remains draft | HTTP 200, `status=active` |

Pending responses include `Retry-After: 15`. Retrying the same previously confirmed hash returns the confirmed result, allowing recovery when a successful response was lost. A conflicting hash cannot overwrite confirmed state. Repeating an identical fractional draft request returns its existing draft; mismatched economics remain a conflict. Draft creation serializes on the parent user, and finalization locks the draft row.

No schema migration or contract/ABI change was required. Existing status and hash fields retain their roles. Transaction-history bookkeeping remains separate from the server's asset/vault proof.

## Browser Recovery

The frontend keeps one pending action per user, connected wallet, chain, and action kind. Before each wallet request it strictly writes and reads back a full blocking recovery record, then holds a Web Lock through that action. The browser must support Web Locks and writable local storage to start a new action.

Known hashes replace that reservation as soon as the wallet returns them. A post-signing storage failure retains the hash in memory and leaves the durable unresolved reservation in place, so another tab cannot silently submit again. Keep that page open to reconcile. If the wallet outcome or returned hash is uncertain, the UI blocks a new submission and offers hash repair from wallet history. Only an explicit wallet rejection or a verified finalized revert clears/restores the appropriate intent automatically.

Mint and deployed-vault retries only call confirmation APIs; they do not upload another mint or request another vault deployment. Approval-stage recovery checks the saved approval transaction's target, sender, calldata, canonical receipt, and replacement hash before continuing. Approval timeout remains resumable. A valid approval can still lead to the one intended deployment wallet prompt, labeled Resume vault creation.

Account, wallet, or network changes and unmount invalidate captured async continuations. Every wallet write passes its intended account and chain explicitly. The recovery notice links to the saved transaction, distinguishes waiting for finality from failure, and permits replacing a missing/repriced hash. Server proof checks still decide whether that hash belongs to the action.

## Verification

The browser harness is `/tests/chain-recovery.html` on the Vite development server. It checks confirmation-only PATCH retries, unresolved reservations, quota-failure recovery, pre-signing persistence failure, parallel Web Locks, identity/chain scoping, invalidated async scope, and the actual pending UI. Its wallet/API data is synthetic; it sends no blockchain transaction.

Run isolated database and backend checks from the repo root:

```powershell
$env:BLUEMAROON_CHAIN_POSTGRES_TEST='1'
$env:BLUEMAROON_KYC_POSTGRES_TEST='1'
.\backend\scripts\verify_quiet.ps1
.\frontend\scripts\verify_quiet.ps1
```

The opt-in tests require Docker with the cached `postgres:16-alpine` image. They create a disposable loopback database, verify pending-state persistence and same-hash/idempotent recovery across independent sessions, then remove their containers and volumes. They never use configured application database URLs.

Read-only checks confirmed that both configured RPCs return the expected chain ID and a finalized block. Backend port 8000 and the Vite `/api` proxy on port 5173 returned healthy responses. No live transaction, production migration, deployment, or ABI regeneration was performed.

Final November 1 local results: 266 backend tests passed (34 warnings), including two chain-confirmation and three KYC disposable Postgres scenarios. The recovery browser harness passed all eight checks and strict typechecking. Frontend build and lint passed with zero errors and three existing warnings. Independent staged review found no remaining blocking issue after fixing async wallet scope, pre-signing persistence, and reverted-call/predicted-vault binding.

The subsequent incident-control verification passed 273 backend tests with one skip, including disposable Postgres scenarios; four additional pause-setting combinations then passed in the focused control suite. The updated browser harness passed nine checks and strict typechecking. Frontend build and lint passed with zero errors and three existing warnings. The controls have not been deployed or exercised with a real wallet.

## Remaining Boundaries

This gate protects new confirmations. It does not retroactively validate older minted/active records, repair pre-existing incomplete records automatically, run a chain indexer, or reverse a catastrophic finalized-chain rollback. Those require reviewed reconciliation and recovery procedures.

Legacy recovery is scoped to the browser's stored intent. The server-reservation protocol below adds cross-device recovery for newly tracked actions once enabled and deployed. A wallet request that fails ambiguously before returning a hash remains blocked until its outcome can be reconciled; the app does not assume it was never broadcast. Real-wallet replacement/cancellation and funded end-to-end transactions remain untested.

## Reconciliation Inventory

Run `backend/scripts/db_audit.ps1` against the intended configured database. The reconciliation checks report aggregate counts for minted assets, submitted mints, active vaults, drafts with and without saved transaction hashes, expired drafts without vaults that have saved hashes, and missing stored confirmation fields. They do not return wallet addresses, transaction hashes, or individual records. Missing tables or columns cause dependent checks to be skipped rather than counted as zero. The audit requires a read-only transaction and restores that setting after a query failure.

These checks only test whether fields are nonblank or non-null; they do not validate hash or address format, prove that any field belongs to its record, or verify chain finality. Categories overlap. A missing saved hash does not prove a transaction was not broadcast, and a nonblank vault marker is not proof that an older row contains the predicted vault address. Draft expiration is not proof that a draft is safe to remove.

On November 1, a read-only aggregate audit of the configured Neon production database reported a current schema, zero minted assets and submitted mints, zero active vaults, and seven drafts with no saved hash. All seven matched the existing expired-draft-without-vault check. No draft had a saved hash. Counts are a point-in-time snapshot, not a disposition decision; browser-only intents and external wallet transactions are outside this inventory.

A subsequent aggregate-only database check found all seven were on Sepolia, all seven had an empty vault marker, and none had a wallet currently linked to the recorded creator. All seven had address-shaped NFT fields, nonnegative token IDs, and positive share counts; this checks only field shape, not NFT existence or ownership. Under the current finalize route, an empty marker prevents the draft lookup from matching a requested vault, and an unlinked event creator cannot pass the linked-wallet check. A current wallet link would not by itself prove historical ownership. No individual wallet, creator, NFT identifier, or transaction was exported in this aggregate database check.

No on-chain comparison was completed for those records: automatic approval review rejected sending database-derived NFT identifiers to the configured external RPC provider without specific authorization. The user subsequently authorized an application data reset, and the seven drafts were deleted in a guarded transaction. Their on-chain history was not established; clearing application records does not undo any transaction or remove on-chain assets. See `docs/superpowers/reviews/2026-11-01-neon-restore-incident.md` for the reset and the preceding branch incident.

## Proposed Operator Procedure

1. Preserve the original record and gather the minimum required evidence through a restricted operator process: verified creator ownership, chain and contract, wallet history, transaction hash if available, relevant event and receipt, and canonical finalized block. Record where each fact came from. Missing or conflicting evidence remains unresolved; do not infer non-broadcast from an absent hash.
2. Compare the transaction and receipt against the intended mint or vault action using the same binding and finality requirements as current confirmations. A reverted transaction, replacement, expired draft, or historical state requires its own evidence; never assign a new owner or clear an intent based on age or a matching email.
3. Prepare a specific, reversible repair proposal with before/after state and independent review. Apply no production update, deletion, or resubmission until the authorized operator approves the proposal and a tested recovery path exists. Record the decision and outcome without placing private identity data or wallet history in project memory.

For a chain investigation, establish the factory address and deployment range actually applicable to each historical draft; current configuration alone does not establish that history. Verify the chain ID and pin a finalized block, record the coverage and failures of bounded event scans, and independently validate any candidate receipt and its canonical finality. An NFT `ownerOf` result is a current custody snapshot, not proof of historical identity. Unavailable RPC history, unknown factory, missing creator evidence, or an incomplete scan leaves the record unresolved; an absent event within a partial or unverified scan cannot establish non-broadcast.

For a suspected finalized-chain rollback, use the application controls above to stop new submissions and confirmations, preserve prior proofs and block identities, and compare the canonical finalized chain using independently operated trusted providers. Escalate conflicting results and trace downstream dependencies before preparing a reviewed incident-specific repair. Automatic monitoring, on-chain contract pausing, rollback handling, and automatic repair are not implemented.

## Server Reservations And Cross-Device Recovery

The implementation adds authenticated `chain-reservations` APIs and Alembic revision `4bde78f1c203`. The feature defaults off through `CHAIN_RECOVERY_ENABLED=false`. It has been tested in an isolated database; production migration, enablement, and funded wallet verification have not been performed.

A partial unique index permits only one unresolved reservation per normalized wallet and chain across both mint and vault actions. The record belongs to its authenticated creator and stores immutable intent, a server-read pending nonce, phase, hashes, and resolution. Fresh creation is authorized against the currently linked wallet and creator/KYC policy. A repeated or conflicting reservation request returns HTTP 409 and never grants another wallet prompt, including when a previous response was lost. Lookup is owner-scoped and does not grant signing permission.

The frontend writes recovery state before requesting a wallet signature and explicitly supplies the server-reserved nonce. Another device can load the unresolved action, supply its missing hash, and ask the server to verify it. Browser-only legacy records are not silently imported as signing grants. Legacy approval records require reconciliation before another deployment prompt.

Vault approval and deployment share one reservation. The server verifies the approval's sender, target, calldata, predicted vault, nonce, and finalized canonical receipt. Deployment requires the matching owned draft and an atomic transition that records a fresh nonce. Only the fresh HTTP 201 transition permits one deployment prompt; a replay or lost transition response leaves recovery blocked. Mint and deployment resolution require the matching finalized transaction and intent. Downgrade takes an exclusive lock and refuses to drop the reservation table while unresolved rows remain.

Unknown wallet outcomes, rejected prompts without verifiable transaction evidence, lost responses, provider errors, and timeouts retain the reservation. There is no automatic expiration or client reset endpoint. Once a non-null hash is recorded it cannot be replaced through this API: verifying a replacement transaction family safely remains an operator task. Approval/deployment hashes and nonces are retained separately. User deletion is restricted while reservation evidence references that profile.

Before production rollout, reconcile legacy browser intents, review the migration and retained evidence policy, apply the migration to the intended target, and deploy matching backend/frontend versions. Enable recovery only after verifying the new routes and active records. With recovery enabled, the legacy confirmation routes reject new transitions and new vault drafts must be bound to a reservation; mint metadata requires the current protocol header. The new frontend blocks signing when recovery is disabled or unavailable. Rollout must retire older application clients; public contract calls and actions outside the application remain outside these controls. Disabling the feature does not remove its unresolved records or establish that a wallet request was never broadcast.

Local verification covered proof/authorization behavior, lost responses, cross-account lookups, same-wallet concurrency across action types, immutable hashes, deployment transition contention, migration upgrade/downgrade, and browser recovery. A schema-only Neon test branch with synthetic data was used when Docker's local engine was unavailable. It was configured to expire automatically; no production records were copied to it.

Final local results for this workstream: 324 backend tests passed with seven opt-in tests skipped. The recovery migration/concurrency test passed separately on the isolated schema-only branch, including upgrade, guarded downgrade, cross-kind contention and the deployment transition. Twelve browser harness checks, strict harness typechecking, frontend build, and lint passed; lint reported three existing warnings. Independent source review found no remaining blocking issue after the nonce, immutable-hash, focus-lock, and downgrade-lock fixes. These checks use synthetic data and do not establish funded real-wallet behavior.

Sources: [Ethereum finalized block parameters](https://ethereum.github.io/execution-apis/api/methods/eth_getBlockByNumber/) and [receipt schema](https://ethereum.github.io/execution-apis/api/methods/eth_getTransactionReceipt/).
