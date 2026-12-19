import asyncio
import os
import secrets
import subprocess
import time
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import routes_kyc
from app.models import Base, Role, User, UserRole, UserVerification
from test_kyc_state import provider_decision, webhook_request


pytestmark = pytest.mark.skipif(
    os.environ.get("BLUEMAROON_KYC_POSTGRES_TEST") != "1",
    reason="Opt-in disposable Docker Postgres verification",
)


@pytest.fixture(scope="module")
def postgres_url():
    name = "bluemaroon-kyc-test-" + secrets.token_hex(6)
    password = secrets.token_hex(24)
    subprocess.run(
        [
            "docker", "run", "--detach", "--rm", "--pull=never", "--name", name,
            "--publish", "127.0.0.1::5432", "--env", "POSTGRES_PASSWORD=" + password,
            "postgres:16-alpine",
        ],
        check=True, capture_output=True, text=True,
    )
    try:
        deadline = time.monotonic() + 30
        while True:
            ready = subprocess.run(
                ["docker", "exec", name, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"],
                capture_output=True,
            )
            if ready.returncode == 0:
                break
            if time.monotonic() >= deadline:
                raise RuntimeError("Disposable Postgres failed to become ready")
            time.sleep(0.1)
        address = subprocess.run(
            ["docker", "port", name, "5432"],
            check=True, capture_output=True, text=True,
        ).stdout.strip()
        port = address.rsplit(":", 1)[1]
        yield f"postgresql+asyncpg://postgres:{password}@127.0.0.1:{port}/postgres"
    finally:
        subprocess.run(["docker", "rm", "--force", "--volumes", name], check=True, capture_output=True)


@asynccontextmanager
async def database_sessions(postgres_url):
    engine = create_async_engine(postgres_url)
    tables = [User.__table__, Role.__table__, UserRole.__table__, UserVerification.__table__]
    try:
        async with engine.begin() as connection:
            await connection.run_sync(lambda conn: Base.metadata.drop_all(conn, tables=tables))
            await connection.run_sync(lambda conn: Base.metadata.create_all(conn, tables=tables))
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as db:
            db.add(User(id="user-123", email="creator@example.com"))
            db.add(Role(id=1, slug="member"))
            await db.commit()
        yield factory
    finally:
        await engine.dispose()


async def concurrent_starts(sessions, monkeypatch):
    entered = asyncio.Event()
    release = asyncio.Event()
    calls = []

    async def create(user_id, email):
        calls.append(user_id)
        number = len(calls)
        if number == 1:
            entered.set()
            await release.wait()
        return {"session_id": f"session-{number}", "url": "https://verify.example/session"}

    monkeypatch.setattr(routes_kyc, "create_verification_session", create)
    user = SimpleNamespace(id="user-123", email="creator@example.com")
    async with sessions() as first, sessions() as second:
        first_task = asyncio.create_task(routes_kyc.start_kyc(first, user))
        await asyncio.wait_for(entered.wait(), 3)
        second_task = asyncio.create_task(routes_kyc.start_kyc(second, user))
        try:
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(asyncio.shield(second_task), 0.15)
            assert calls == ["user-123"]
        finally:
            release.set()
            await asyncio.wait_for(asyncio.gather(first_task, second_task), 5)
    async with sessions() as db:
        rows = (await db.execute(select(UserVerification))).scalars().all()
        assert len(rows) == 1
        assert rows[0].didit_session_id == "session-2"
        assert rows[0].aml_status == "pending"


async def replacement_with_waiting_webhook(sessions, monkeypatch):
    async with sessions() as db:
        db.add(UserVerification(user_id="user-123", didit_session_id="aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"))
        await db.commit()
    entered = asyncio.Event()
    release = asyncio.Event()

    async def create(user_id, email):
        entered.set()
        await release.wait()
        return {"session_id": "replacement", "url": "https://verify.example/session"}

    monkeypatch.setattr(routes_kyc, "create_verification_session", create)
    async with sessions() as starter, sessions() as receiver:
        cached = await receiver.get(UserVerification, "user-123")
        await receiver.get(User, "user-123")
        request = webhook_request(monkeypatch)
        start_task = asyncio.create_task(routes_kyc.start_kyc(
            starter, SimpleNamespace(id="user-123", email="creator@example.com")
        ))
        await asyncio.wait_for(entered.wait(), 3)
        webhook_task = asyncio.create_task(routes_kyc.didit_webhook(request, receiver))
        try:
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(asyncio.shield(webhook_task), 0.15)
        finally:
            release.set()
            await asyncio.wait_for(start_task, 5)
        with pytest.raises(HTTPException) as exc:
            await asyncio.wait_for(webhook_task, 5)
        assert exc.value.status_code == 409
        assert cached.didit_session_id == "replacement"


async def duplicate_callbacks_and_provider_outage(sessions, monkeypatch):
    async with sessions() as db:
        db.add(UserVerification(user_id="user-123", didit_session_id="aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"))
        await db.commit()

    async def decision(session_id):
        return provider_decision(session_id)

    monkeypatch.setattr(routes_kyc, "get_decision", decision)
    async with sessions() as first, sessions() as second:
        await asyncio.wait_for(asyncio.gather(
            routes_kyc.didit_webhook(webhook_request(monkeypatch), first),
            routes_kyc.didit_webhook(webhook_request(monkeypatch), second),
        ), 5)
    async with sessions() as db:
        roles = (await db.execute(select(UserRole))).scalars().all()
        assert len(roles) == 1
        assert roles[0].user_id == "user-123"
        assert (await db.get(UserVerification, "user-123")).aml_status == "clear"

    async def unavailable(session_id):
        raise TimeoutError()

    monkeypatch.setattr(routes_kyc, "get_decision", unavailable)
    async with sessions() as db:
        with pytest.raises(HTTPException) as exc:
            await routes_kyc.didit_webhook(webhook_request(monkeypatch), db)
        assert exc.value.status_code == 503
    async with sessions() as db:
        assert (await db.execute(select(UserRole))).scalars().all() == []
        verification = await db.get(UserVerification, "user-123")
        assert verification.aml_status == "pending"
        assert verification.id_verified_at is None


def run_scenario(postgres_url, monkeypatch, scenario):
    async def run():
        async with database_sessions(postgres_url) as sessions:
            await scenario(sessions, monkeypatch)

    asyncio.run(run())


def test_concurrent_starts_store_one_active_session_without_duplicate_rows(postgres_url, monkeypatch):
    run_scenario(postgres_url, monkeypatch, concurrent_starts)


def test_replacement_refreshes_waiting_webhook_and_rejects_old_session(postgres_url, monkeypatch):
    run_scenario(postgres_url, monkeypatch, replacement_with_waiting_webhook)


def test_duplicate_callbacks_and_provider_outage_update_roles_atomically(postgres_url, monkeypatch):
    run_scenario(postgres_url, monkeypatch, duplicate_callbacks_and_provider_outage)
