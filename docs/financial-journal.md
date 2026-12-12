# Financial Journal Foundation

The backend has a PostgreSQL journal primitive for recording economic events in the same transaction as future funding, refund, fee and distribution state changes. It is separate from the existing wallet transaction tracker. It has no public posting endpoint and is not yet connected to a payment or auction workflow.

```mermaid
flowchart LR
    E["Future domain adapter: verify source event and authority"]
    T["One caller-owned database transaction"]
    D["Domain state change"]
    J["Journal: exact entries, retry key, seal"]
    C["Commit checks: sealed and balanced per asset"]
    R["Both changes persist, or both roll back"]
    E --> T
    T --> D
    T --> J
    D --> C
    J --> C
    C --> R
```

## Records And Amounts

- An asset has an explicit internal key and immutable decimal precision. No asset or network is seeded. Production configuration must give each chain/token denomination a distinct identity; a ticker such as USDC alone is insufficient.
- An account belongs to exactly one asset. Account identity and denomination are immutable. Ownership, account classes and business posting templates still need to be defined by the relevant funding or servicing workflow.
- A journal records a globally unique event key, event type, source reference, canonical request hash, posting timestamp and sealed state.
- Each entry contains one account and a nonzero signed integer amount in that asset's smallest declared unit. There are 2 to 1,000 distinct account entries per journal.

Positive and negative entries must sum to zero independently for every asset represented in the event. A journal may contain multiple independently balanced assets; opposing amounts in different assets never balance each other. No exchange rate, fiat equivalence or stablecoin peg is assumed.

The technical amount bound is an absolute value of at most `10**78 - 1`. It is a storage/validation bound, not an offering limit or an assertion about any token supply. Decimal precision is explicitly configured from 0 to 255. The service accepts Python integers and rejects floats, booleans, fractional and zero units. PostgreSQL uses unconstrained numeric with integer and magnitude checks so direct fractional writes are rejected before any scale rounding can hide them.

## Posting And Retry Contract

`app.services.journal.post_journal` accepts an existing async database session and named event fields plus `(account_id, units)` entries. All accounts and assets must already exist, and the source reference must be nonblank. The service requires PostgreSQL READ COMMITTED isolation and rejects other isolation modes before posting. It validates the payload, obtains a transaction-scoped advisory lock for the event key, resolves immutable denominations, and computes the request hash internally.

The hash covers event type, source reference, sorted account identifiers, asset identifiers, declared precision and signed integer amounts. Input entry order does not change the event. The hash is SHA-256 over sorted-key, compact, ASCII-escaped UTF-8 JSON. The event key identifies the retry family and is separately unique in the database.

An exact retry returns the same sealed journal. Replay reconstructs the persisted entries and denomination metadata, checks their digest against the stored hash, and compares the actual event to the requested payload. A changed payload or inconsistent stored hash under the same key raises `JournalConflictError`. The unique database constraint remains a final guard. Advisory-lock hash collisions can serialize unrelated events but cannot cause them to share an event key or stored journal.

READ COMMITTED lets a statement after a lock wait see the winning transaction's committed event. A pre-existing REPEATABLE READ snapshot cannot provide that guarantee. Callers must not retry inside a stale transaction; they must start a new caller transaction under the supported isolation level.

The service flushes the header, entries and seal without committing or rolling back the caller's transaction. The caller must commit the domain update and journal together, and roll back on failure. Returning from `post_journal` alone does not prove persistence. Domain adapters must supply a durable, appropriately namespaced source-event key and independently verify the payment or economic evidence; this primitive does not establish those facts.

## Database Enforcement

During construction, a header is unsealed. Entry insertion locks the header and rejects a sealed event. The only permitted header update changes its seal from false to true while keeping all other fields unchanged. Entries cannot be updated or deleted. Assets and accounts cannot be updated or deleted, and journal tables reject truncation.

Deferred constraint triggers inspect the final transaction state and reject an unsealed, incomplete or unbalanced journal at commit. Corrections require new balanced events; this foundation does not select reversal policies or silently rewrite prior records. A failed transaction can be rolled back without leaving a partial event.

These checks protect ordinary writes while the schema and triggers are installed. A privileged database owner can alter schema, disable triggers or bypass operational controls; deployment must separate runtime and migration privileges. `Base.metadata.create_all` is not a substitute for the migration's trigger installation.

## Scope Before Funding Integration

A balanced event is not proof of received money, solvency, sufficient available funds, authorization or valid buyer acceptance. There is no overdraft check or spendable balance API here. Future domain code must define account ownership and classes, posting templates, source proof uniqueness, holds, reversals, reconciliation and authorized reads.

Auctions are included in the first funding flow under D-051, with bids for a quantity of fractions at a price per fraction under D-052. Bid funding, allocation and winner-price rules remain separate. The journal supports recording their eventual economic outcomes without choosing those rules. Token/network selection, custody and configured fee formulas also remain open. Published offerings continue to report funding not open.

## Migration And Verification

Revision `9f5b2d0c4e13` follows public offerings revision `8e4a1c9b3d02`. No production migration is performed by this implementation. Downgrade locks all four tables before checking and refuses while journal history or asset/account configuration exists; an empty schema can be round-tripped in disposable tests.

Focused tests are `backend/tests/test_journal.py` and `backend/tests/test_journal_postgres.py`. The PostgreSQL suite is enabled with `BLUEMAROON_JOURNAL_POSTGRES_TEST=1` and uses a randomly named disposable local container with synthetic data. It exercises actual triggers, commit validation, transaction rollback and competing sessions. Current results are in the local task board.

The implementation follows PostgreSQL's documented [deferred constraint triggers](https://www.postgresql.org/docs/current/sql-createtrigger.html) and [transaction-scoped advisory locks](https://www.postgresql.org/docs/current/explicit-locking.html#ADVISORY-LOCKS). Those mechanisms enforce the defined consistency checks; business and provider correctness require additional evidence.

See [publication](offering-publication.md), [internal rules](discovery/12-internal-rules.md), and [fees and settlement](discovery/10-fees-and-settlement.md).
