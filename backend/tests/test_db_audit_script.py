import importlib.util
import asyncio
import os
import sqlite3
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.ops
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from test_kyc_concurrency import postgres_url


def load_db_audit_module():
    module_path = Path(__file__).resolve().parents[1] / "scripts" / "db_audit.py"
    spec = importlib.util.spec_from_file_location("db_audit", module_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_database_target_masks_credentials():
    db_audit = load_db_audit_module()

    target = db_audit.database_target(
        "postgresql+asyncpg://app_user:secret-password@example.neon.tech:5432/neondb?sslmode=require",
        env_type="dev",
    )

    assert target["env_type"] == "dev"
    assert target["driver"] == "postgresql+asyncpg"
    assert target["host"] == "example.neon.tech"
    assert target["database"] == "neondb"
    assert target["uses_neon"] is True
    assert "secret-password" not in str(target)
    assert "app_user" not in str(target)


def test_schema_status_detects_drift_and_clean_state():
    db_audit = load_db_audit_module()

    assert db_audit.schema_status("abc", "abc") == "current"
    assert db_audit.schema_status("old", "new") == "drift"
    assert db_audit.schema_status(None, "new") == "missing_alembic_version"
    assert db_audit.schema_status("old", None) == "unknown_local_head"


def test_audit_columns_include_quality_check_dependencies():
    db_audit = load_db_audit_module()

    assert "email" in db_audit.audit_columns_for("users")
    assert "user_id" in db_audit.audit_columns_for("wallets")
    assert "mint_tx_hash" in db_audit.audit_columns_for("app_assets")


def test_audit_includes_legacy_tables_and_dependency_checks():
    db_audit = load_db_audit_module()

    assert {"nfts", "user_nfts", "addresses", "social_links", "notifications", "audit_events"} <= set(db_audit.TABLES)
    checks = {check["name"]: check for check in db_audit.QUALITY_CHECKS}
    assert checks["legacy_auth0_users_with_wallets"]["warn_if_positive"]
    assert checks["legacy_auth0_users_with_fractional_listings"]["warn_if_positive"]
    assert "status" in checks["fractional_listings_expired_drafts"]["requires"]["fractional_listings"]


def test_audit_result_exit_code_respects_fail_on_drift():
    db_audit = load_db_audit_module()

    clean = {"schema": {"status": "current"}, "checks": []}
    drift = {"schema": {"status": "drift"}, "checks": []}
    failed_check = {"schema": {"status": "current"}, "checks": [{"status": "fail"}]}

    assert db_audit.exit_code_for(clean, fail_on_drift=True) == 0
    assert db_audit.exit_code_for(drift, fail_on_drift=False) == 0
    assert db_audit.exit_code_for(drift, fail_on_drift=True) == 1
    assert db_audit.exit_code_for(failed_check, fail_on_drift=False) == 1


def test_reconciliation_counts_distinguish_saved_and_missing_evidence():
    db_audit = load_db_audit_module()
    checks = {check["name"]: check for check in db_audit.QUALITY_CHECKS}
    conn = sqlite3.connect(":memory:")
    conn.execute("create table app_assets (status text, mint_tx_hash text, chain_id integer, nft_contract text, owner_wallet_address text, metadata_uri text, token_id text)")
    conn.executemany("insert into app_assets values (?, ?, ?, ?, ?, ?, ?)", [
        ("minted", "hash", 1, "nft", "wallet", "uri", "0"),
        ("minted", " ", 1, "nft", "wallet", "uri", "1"),
        ("mint_submitted", "hash", 1, "nft", "wallet", "uri", None),
        ("mint_submitted", None, None, "nft", "wallet", "uri", None),
        ("metadata_ready", None, None, None, None, "uri", None),
    ])
    conn.execute("create table fractional_listings (status text, tx_hash text, vault text, vault_salt text, chain_id integer, nft_contract text, token_id integer, shares integer, expires_at text)")
    conn.executemany("insert into fractional_listings values (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
        ("active", "hash", "vault", "marker", 1, "nft", 0, 10, "2000-01-01"),
        ("active", None, "vault", "marker", 1, "nft", 1, 10, "2000-01-01"),
        ("draft", "hash", None, "marker", 1, "nft", 2, 10, "2000-01-01"),
        ("draft", "hash", None, " ", 1, "nft", 3, 10, "2999-01-01"),
        ("draft", None, None, "marker", 1, "nft", 4, 10, "2000-01-01"),
        ("draft", "hash", "vault", "marker", 1, "nft", 5, 10, "2000-01-01"),
    ])
    expected = {
        "minted_assets_total": 2,
        "minted_assets_missing_evidence": 1,
        "mint_submitted_with_hash": 1,
        "mint_submitted_without_hash": 1,
        "mint_submitted_missing_context": 1,
        "fractional_active_total": 2,
        "fractional_active_missing_evidence": 1,
        "fractional_drafts_with_hash": 3,
        "fractional_drafts_without_hash": 1,
        "fractional_expired_drafts_with_hash": 1,
        "fractional_drafts_with_hash_missing_vault_marker": 1,
    }
    for name, count in expected.items():
        assert conn.execute(checks[name]["sql"]).fetchone()[0] == count, name
    conn.close()


def test_expired_draft_recovery_gaps_count_rows_not_wallets():
    db_audit = load_db_audit_module()
    checks = {check["name"]: check for check in db_audit.QUALITY_CHECKS}
    conn = sqlite3.connect(":memory:")
    conn.execute("create table fractional_listings (status text, vault text, expires_at text, vault_salt text, creator_id text)")
    conn.execute("create table wallets (user_id text)")
    conn.executemany("insert into wallets values (?)", [("linked",), ("linked",)])
    conn.executemany("insert into fractional_listings values (?, ?, ?, ?, ?)", [
        ("draft", None, "2000-01-01", None, "unlinked"),
        ("draft", None, "2000-01-01", " ", "linked"),
        ("draft", None, "2000-01-01", "marker", "linked"),
        ("draft", None, "2999-01-01", None, "unlinked"),
        ("draft", "vault", "2000-01-01", None, "unlinked"),
        ("active", None, "2000-01-01", None, "unlinked"),
    ])
    marker = checks["fractional_expired_drafts_missing_vault_marker"]
    wallet = checks["fractional_expired_drafts_without_linked_creator_wallet"]
    assert conn.execute(marker["sql"]).fetchone()[0] == 2
    assert conn.execute(wallet["sql"]).fetchone()[0] == 1
    assert not db_audit.requirements_met({"fractional_listings": {"present": True, "columns": {}}}, wallet["requires"])
    conn.close()


def test_read_only_is_restored_after_a_query_error():
    db_audit = load_db_audit_module()

    class Connection:
        def __init__(self, reject_read_only=False):
            self.calls = []
            self.reject_read_only = reject_read_only

        async def execute(self, statement, *args):
            self.calls.append(str(statement))
            if str(statement) == "bad query" or self.reject_read_only:
                raise SQLAlchemyError()

        async def rollback(self):
            self.calls.append("rollback")

    async def run():
        conn = Connection()
        assert await db_audit.safe_scalar(conn, "bad query") == (None, "SQLAlchemyError")
        assert conn.calls == ["bad query", "rollback", "set transaction read only"]
        conn = Connection(reject_read_only=True)
        with pytest.raises(SQLAlchemyError):
            await db_audit.safe_scalar(conn, "bad query")
        assert conn.calls == ["bad query", "rollback", "set transaction read only"]

    asyncio.run(run())


@pytest.mark.skipif(os.environ.get("BLUEMAROON_AUDIT_POSTGRES_TEST") != "1", reason="Opt-in disposable Postgres audit check")
def test_postgres_remains_read_only_after_query_failure(postgres_url):
    db_audit = load_db_audit_module()

    async def run():
        engine = create_async_engine(postgres_url)
        try:
            async with engine.begin() as conn:
                await conn.execute(text("create table audit_guard_test (value integer)"))
            async with engine.connect() as conn:
                await conn.execute(text("set transaction read only"))
                assert await db_audit.scalar(conn, "show transaction_read_only") == "on"
                assert (await db_audit.safe_scalar(conn, "select 1 / 0"))[1] is not None
                assert await db_audit.scalar(conn, "show transaction_read_only") == "on"
                assert (await db_audit.safe_scalar(conn, "insert into audit_guard_test values (1)"))[1] is not None
                assert await db_audit.scalar(conn, "select count(*) from audit_guard_test") == 0
        finally:
            await engine.dispose()

    asyncio.run(run())
