import asyncio
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models.journal import Account, Asset, Journal, JournalEntry, MAX_UNITS
from app.services.journal import JournalConflictError, JournalIsolationError, canonical_hash, post_journal
from test_kyc_concurrency import postgres_url


pytestmark = pytest.mark.skipif(
    os.environ.get("BLUEMAROON_JOURNAL_POSTGRES_TEST") != "1",
    reason="Opt-in disposable Docker Postgres verification",
)


@pytest.fixture(scope="module")
def journal_database(postgres_url):
    url = make_url(postgres_url)
    assert url.host == "127.0.0.1" and url.port is not None
    sync_url = url.set(drivername="postgresql").render_as_string(hide_password=False)

    def migrate(*arguments, expected_success=True):
        env = os.environ.copy()
        env["MIGRATION_DATABASE_URL"] = sync_url
        env["PYTHON_DOTENV_DISABLED"] = "1"
        result = subprocess.run([sys.executable, "-m", "alembic", *arguments], cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True)
        if (result.returncode == 0) != expected_success:
            output = (result.stdout + "\n" + result.stderr).replace(sync_url, "[test database]")
            if url.password:
                output = output.replace(url.password, "[redacted]")
            raise AssertionError(f"Unexpected Alembic result: {output[-6000:]}")
        return result

    migrate("upgrade", "9f5b2d0c4e13")
    migrate("downgrade", "8e4a1c9b3d02")
    migrate("upgrade", "9f5b2d0c4e13")

    async def seed():
        engine = create_async_engine(postgres_url)
        try:
            async with engine.begin() as connection:
                assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one() == "9f5b2d0c4e13"
                await connection.execute(text("INSERT INTO journal_assets (id, decimals) VALUES ('asset-a', 6), ('asset-b', 18)"))
                await connection.execute(text("INSERT INTO journal_accounts (id, asset_id) VALUES ('a1','asset-a'), ('a2','asset-a'), ('a3','asset-a'), ('b1','asset-b'), ('b2','asset-b')"))
                await connection.execute(text("INSERT INTO journal_accounts (id, asset_id) VALUES (:upper,'asset-a'), (:lower,'asset-a'), (:accent,'asset-a')"), {"upper": "A-case", "lower": "a-case", "accent": "\u00e9-case"})
        finally:
            await engine.dispose()

    asyncio.run(seed())
    yield postgres_url, migrate


async def journal_count(db, key):
    return (await db.execute(select(func.count()).select_from(Journal).where(Journal.event_key == key))).scalar_one()


def test_service_balances_idempotency_conflicts_and_caller_rollback(journal_database):
    async def run():
        engine = create_async_engine(journal_database[0])
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with sessions() as db:
                journal = await post_journal(db, event_key="balanced", event_type="payment", reference="source-1", entries=[("b2", -13), ("a2", -12), ("a1", 12), ("b1", 13)])
                journal_id = journal.id
                assert journal.sealed and journal.created_at is not None
                assert len(journal.request_hash) == 64
                assert db.in_transaction()
                await db.commit()
            async with sessions() as db:
                retry = await post_journal(db, event_key="balanced", event_type="payment", reference="source-1", entries=[("a1", 12), ("b1", 13), ("a2", -12), ("b2", -13)])
                assert retry.id == journal_id
                assert (await db.execute(select(func.count()).select_from(JournalEntry).where(JournalEntry.journal_id == journal_id))).scalar_one() == 4
                with pytest.raises(JournalConflictError):
                    await post_journal(db, event_key="balanced", event_type="payment", reference="different", entries=[("a1", 12), ("b1", 13), ("a2", -12), ("b2", -13)])
                with pytest.raises(JournalConflictError):
                    await post_journal(db, event_key="balanced", event_type="payment", reference="source-1", entries=[("a1", 12), ("missing", -12)])
                await db.rollback()
            async with sessions() as db:
                with pytest.raises(ValueError):
                    await post_journal(db, event_key="cross-asset", event_type="kind", reference="source", entries=[("a1", 5), ("b1", -5)])
                assert await journal_count(db, "cross-asset") == 0
                with pytest.raises(ValueError):
                    await post_journal(db, event_key="missing-account", event_type="kind", reference="source", entries=[("a1", 5), ("missing", -5)])
                assert await journal_count(db, "missing-account") == 0
                await db.rollback()
            async with sessions() as db:
                await post_journal(db, event_key="rollback", event_type="kind", reference="source", entries=[("a1", MAX_UNITS), ("a2", -MAX_UNITS)])
                await db.rollback()
            async with sessions() as db:
                assert await journal_count(db, "rollback") == 0
                await post_journal(db, event_key="maximum", event_type="kind", reference="source", entries=[("a1", MAX_UNITS), ("a2", -MAX_UNITS)])
                await db.commit()
            async with sessions() as db:
                mixed = await post_journal(db, event_key="mixed-case-unicode", event_type="kind", reference="source", entries=[("\u00e9-case", 2), ("a-case", -1), ("A-case", -1)])
                mixed_id = mixed.id
                await db.commit()
            async with sessions() as db:
                replay = await post_journal(db, event_key="mixed-case-unicode", event_type="kind", reference="source", entries=[("a-case", -1), ("A-case", -1), ("\u00e9-case", 2)])
                assert replay.id == mixed_id
                await db.commit()
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_direct_sql_cannot_commit_unsealed_incomplete_or_unbalanced_journals(journal_database):
    async def run():
        engine = create_async_engine(journal_database[0])

        async def attempt(key, lines, seal):
            journal_id = str(uuid4())
            with pytest.raises(DBAPIError):
                async with engine.begin() as connection:
                    await connection.execute(text("INSERT INTO journals (id,event_key,event_type,reference,request_hash) VALUES (:id,:key,'kind','source','" + "0" * 64 + "')"), {"id": journal_id, "key": key})
                    for account, units in lines:
                        await connection.execute(text("INSERT INTO journal_entries (journal_id, account_id, units) VALUES (:id, :account, CAST(:units AS numeric))"), {"id": journal_id, "account": account, "units": units})
                    if seal:
                        await connection.execute(text("UPDATE journals SET sealed=true WHERE id=:id"), {"id": journal_id})
            async with engine.connect() as connection:
                assert (await connection.execute(text("SELECT count(*) FROM journals WHERE id=:id"), {"id": journal_id})).scalar_one() == 0

        try:
            await attempt("raw-unsealed", [("a1", "1"), ("a2", "-1")], False)
            await attempt("raw-empty", [], True)
            await attempt("raw-one", [("a1", "1")], True)
            await attempt("raw-unbalanced", [("a1", "2"), ("a2", "-1")], True)
            await attempt("raw-cross-asset", [("a1", "1"), ("b1", "-1")], True)
            for index, value in enumerate(["0.5", "NaN", "Infinity", "-Infinity", str(MAX_UNITS + 1), "0"]):
                await attempt("raw-invalid-" + str(index), [("a1", value), ("a2", "-1")], True)
            with pytest.raises(DBAPIError):
                async with engine.begin() as connection:
                    await connection.execute(text("INSERT INTO journals (id,event_key,event_type,reference,request_hash) VALUES (:id,'raw-blank-reference','kind',' ','" + "0" * 64 + "')"), {"id": str(uuid4())})
            async with engine.begin() as connection:
                await connection.execute(text("INSERT INTO journal_accounts (id, asset_id) SELECT 'bulk-' || n, 'asset-a' FROM generate_series(1,1001) n"))
            journal_id = str(uuid4())
            with pytest.raises(DBAPIError):
                async with engine.begin() as connection:
                    await connection.execute(text("INSERT INTO journals (id,event_key,event_type,reference,request_hash) VALUES (:id,'raw-1001','kind','source','" + "0" * 64 + "')"), {"id": journal_id})
                    await connection.execute(text("INSERT INTO journal_entries (journal_id,account_id,units) SELECT :id, 'bulk-' || n, CASE WHEN n % 2 = 0 THEN -1 ELSE 1 END FROM generate_series(1,1001) n"), {"id": journal_id})
                    await connection.execute(text("UPDATE journals SET sealed=true WHERE id=:id"), {"id": journal_id})
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_records_are_immutable_and_new_entries_cannot_be_appended(journal_database):
    async def run():
        engine = create_async_engine(journal_database[0])
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with sessions() as db:
                journal = await post_journal(db, event_key="immutable", event_type="kind", reference="source", entries=[("a1", 1), ("a2", -1)])
                journal_id = journal.id
                await db.commit()
            statements = [
                "UPDATE journal_assets SET decimals=9 WHERE id='asset-a'",
                "DELETE FROM journal_assets WHERE id='asset-a'",
                "UPDATE journal_accounts SET asset_id='asset-b' WHERE id='a1'",
                "DELETE FROM journal_accounts WHERE id='a1'",
                "UPDATE journals SET reference='changed' WHERE id=:id",
                "UPDATE journals SET created_at=now() WHERE id=:id",
                "UPDATE journals SET sealed=false WHERE id=:id",
                "DELETE FROM journals WHERE id=:id",
                "UPDATE journal_entries SET units=2 WHERE journal_id=:id AND account_id='a1'",
                "DELETE FROM journal_entries WHERE journal_id=:id AND account_id='a1'",
                "INSERT INTO journal_entries (journal_id,account_id,units) VALUES (:id,'a3',1)",
                "TRUNCATE journal_assets CASCADE", "TRUNCATE journal_accounts CASCADE",
                "TRUNCATE journals CASCADE", "TRUNCATE journal_entries CASCADE",
            ]
            for statement in statements:
                with pytest.raises(DBAPIError):
                    async with engine.begin() as connection:
                        await connection.execute(text(statement), {"id": journal_id})
        finally:
            await engine.dispose()

    asyncio.run(run())


async def wait_for_advisory_lock(sessions, pending):
    for _ in range(100):
        assert not pending.done(), "retry completed before the expected lock"
        async with sessions() as observer:
            waiting = (await observer.execute(text("SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid() AND wait_event_type='Lock' AND query LIKE '%pg_advisory_xact_lock%'"))).scalar_one()
        if waiting:
            return
        await asyncio.sleep(0.05)
    pytest.fail("retry did not reach the expected advisory lock")


def test_concurrent_same_and_conflicting_retries_are_serialized(journal_database):
    async def run():
        engine = create_async_engine(journal_database[0])
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with sessions() as first, sessions() as second:
                initial = await post_journal(first, event_key="same-concurrent", event_type="kind", reference="source", entries=[("a1", 1), ("a2", -1)])
                pending = asyncio.create_task(post_journal(second, event_key="same-concurrent", event_type="kind", reference="source", entries=[("a2", -1), ("a1", 1)]))
                await wait_for_advisory_lock(sessions, pending)
                await first.commit()
                duplicate = await asyncio.wait_for(pending, timeout=5)
                assert initial.id == duplicate.id
                await second.commit()
            async with sessions() as first, sessions() as second:
                initial = await post_journal(first, event_key="conflict-concurrent", event_type="kind", reference="source", entries=[("a1", 1), ("a2", -1)])
                pending = asyncio.create_task(post_journal(second, event_key="conflict-concurrent", event_type="kind", reference="source", entries=[("a1", 2), ("a2", -2)]))
                await wait_for_advisory_lock(sessions, pending)
                await first.commit()
                with pytest.raises(JournalConflictError):
                    await asyncio.wait_for(pending, timeout=5)
                await second.rollback()
                async with sessions() as check:
                    assert await journal_count(check, "conflict-concurrent") == 1
                    assert (await check.execute(select(func.count()).select_from(JournalEntry).where(JournalEntry.journal_id == initial.id))).scalar_one() == 2
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_concurrent_extra_entry_cannot_race_with_sealing(journal_database):
    async def run():
        engine = create_async_engine(journal_database[0])
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            journal_id = str(uuid4())
            async with sessions() as owner, sessions() as competitor:
                await owner.execute(text("INSERT INTO journals (id,event_key,event_type,reference,request_hash) VALUES (:id,'entry-race','kind','source','" + "0" * 64 + "')"), {"id": journal_id})
                await owner.execute(text("INSERT INTO journal_entries (journal_id,account_id,units) VALUES (:id,'a1',1),(:id,'a2',-1)"), {"id": journal_id})
                pending = asyncio.create_task(competitor.execute(text("INSERT INTO journal_entries (journal_id,account_id,units) VALUES (:id,'a3',1)"), {"id": journal_id}))
                try:
                    await asyncio.wait_for(asyncio.shield(pending), timeout=0.2)
                except (TimeoutError, DBAPIError):
                    pass
                await owner.execute(text("UPDATE journals SET sealed=true WHERE id=:id"), {"id": journal_id})
                await owner.commit()
                with pytest.raises(DBAPIError):
                    await asyncio.wait_for(pending, timeout=5)
                await competitor.rollback()
            async with sessions() as db:
                assert (await db.execute(select(func.count()).select_from(JournalEntry).where(JournalEntry.journal_id == journal_id))).scalar_one() == 2
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_replay_recomputes_stored_lines_and_rejects_forged_hash(journal_database):
    async def run():
        engine = create_async_engine(journal_database[0])
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        try:
            journal_id = str(uuid4())
            requested = [
                {"account_id": "a1", "asset_id": "asset-a", "decimals": 6, "units": "5"},
                {"account_id": "a2", "asset_id": "asset-a", "decimals": 6, "units": "-5"},
            ]
            forged = canonical_hash("kind", "source", requested)
            async with engine.begin() as connection:
                await connection.execute(text("INSERT INTO journals (id,event_key,event_type,reference,request_hash) VALUES (:id,'forged','kind','source',:digest)"), {"id": journal_id, "digest": forged})
                await connection.execute(text("INSERT INTO journal_entries (journal_id,account_id,units) VALUES (:id,'a1',7),(:id,'a2',-7)"), {"id": journal_id})
                await connection.execute(text("UPDATE journals SET sealed=true WHERE id=:id"), {"id": journal_id})
            async with sessions() as db:
                with pytest.raises(JournalConflictError):
                    await post_journal(db, event_key="forged", event_type="kind", reference="source", entries=[("a1", 5), ("a2", -5)])
                await db.rollback()
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_stale_repeatable_read_snapshot_is_rejected_before_write(journal_database):
    async def run():
        engine = create_async_engine(journal_database[0])
        stale_engine = create_async_engine(journal_database[0], isolation_level="REPEATABLE READ")
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        stale_sessions = async_sessionmaker(stale_engine, expire_on_commit=False)
        try:
            async with stale_sessions() as stale, sessions() as writer:
                assert await journal_count(stale, "stale-snapshot") == 0
                await post_journal(writer, event_key="stale-snapshot", event_type="kind", reference="source", entries=[("a1", 1), ("a2", -1)])
                await writer.commit()
                assert await journal_count(stale, "stale-snapshot") == 0
                with pytest.raises(JournalIsolationError):
                    await post_journal(stale, event_key="stale-snapshot", event_type="kind", reference="source", entries=[("a1", 1), ("a2", -1)])
                await stale.rollback()
        finally:
            await engine.dispose()
            await stale_engine.dispose()

    asyncio.run(run())


def test_populated_downgrade_is_refused(journal_database):
    result = journal_database[1]("downgrade", "8e4a1c9b3d02", expected_success=False)
    assert "Cannot downgrade while journal history or asset configuration exists" in (result.stdout + result.stderr)
