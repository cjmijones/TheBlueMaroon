import asyncio
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import httpx
import pytest
from fastapi import Header, HTTPException
from sqlalchemy import delete, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.auth.deps import get_current_user
from app.db.session import get_db
from app.main import app, settings
from app.models import OfferingDraft, User
from test_kyc_concurrency import postgres_url


pytestmark = pytest.mark.skipif(
    os.environ.get("BLUEMAROON_OFFERING_POSTGRES_TEST") != "1",
    reason="Opt-in disposable Docker Postgres verification",
)


def test_owner_scoping_persistence_validation_and_concurrent_patches(postgres_url, monkeypatch):
    monkeypatch.setattr(settings, "allowed_hosts", ["testserver"])
    url = make_url(postgres_url)
    assert url.host == "127.0.0.1" and url.port is not None
    sync_url = str(url.set(drivername="postgresql").render_as_string(hide_password=False))

    def migrate(*arguments):
        env = os.environ.copy()
        env["MIGRATION_DATABASE_URL"] = sync_url
        env["PYTHON_DOTENV_DISABLED"] = "1"
        result = subprocess.run(
            [sys.executable, "-m", "alembic", *arguments],
            cwd=Path(__file__).resolve().parents[1], env=env,
            capture_output=True, text=True,
        )
        if result.returncode:
            output = (result.stdout + "\n" + result.stderr).replace(sync_url, "[test database]")
            if url.password:
                output = output.replace(url.password, "[redacted]")
            raise AssertionError(f"Alembic {' '.join(arguments)} failed: {output[-6000:]}")

    async def run():
        migrate("upgrade", "6c2e91a47b80")
        engine = create_async_engine(postgres_url)
        async with engine.connect() as connection:
            assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one() == "6c2e91a47b80"
            assert (await connection.execute(text("SELECT to_regclass('public.offering_drafts')"))).scalar_one() == "offering_drafts"
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with sessions() as session:
            session.add_all([User(id="creator-a"), User(id="creator-b")])
            await session.commit()

        async def override_db():
            async with sessions() as session:
                yield session

        async def override_user(x_test_user: str | None = Header(default=None)):
            if x_test_user is None:
                raise HTTPException(status_code=401, detail="Unauthenticated")
            return SimpleNamespace(id=x_test_user)

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_current_user] = override_user
        try:
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
                path = "/api/offerings/drafts"
                unauth = await client.get(path)
                assert unauth.status_code == 401
                assert unauth.headers["cache-control"] == "no-store"
                headers = {"X-Test-User": "creator-a"}
                created = await client.post(path, headers=headers, json={
                    "title": "First video", "funding_target": "10", "funding_maximum": "20",
                    "funding_deadline": "2026-11-01T00:00:00Z",
                })
                assert created.status_code == 201, created.text
                assert created.headers["cache-control"] == "no-store"
                draft = created.json()
                assert draft["creator_id"] == "creator-a"
                assert draft["status"] == "draft" and draft["version"] == 1
                assert isinstance(draft["funding_target"], str)
                detail_path = f"{path}/{draft['id']}"
                other = {"X-Test-User": "creator-b"}
                assert (await client.get(detail_path, headers=other)).status_code == 404
                assert (await client.patch(detail_path, headers=other, json={"expected_version": 1, "title": "stolen"})).status_code == 404
                assert (await client.get(path, headers=other)).json() == {"items": [], "total": 0}
                assert (await client.get(path, headers=headers)).json()["total"] == 1
                invalid = await client.patch(detail_path, headers=headers, json={"expected_version": 1, "funding_target": "21"})
                assert invalid.status_code == 422, invalid.text
                assert invalid.headers["cache-control"] == "no-store"
                first, second = await asyncio.gather(
                    client.patch(detail_path, headers=headers, json={"expected_version": 1, "title": "First edit"}),
                    client.patch(detail_path, headers=headers, json={"expected_version": 1, "title": "Second edit"}),
                )
                assert sorted([first.status_code, second.status_code]) == [200, 409]
                winner = first if first.status_code == 200 else second
                winner_title = "First edit" if winner is first else "Second edit"
                assert winner.json()["version"] == 2
                assert winner.json()["title"] == winner_title
                updated = (await client.get(detail_path, headers=headers)).json()
                assert updated["version"] == 2
                assert updated["title"] == winner_title
                assert (await client.get(path, headers=headers, params={"limit": 101})).status_code == 422
            with pytest.raises(AssertionError, match="Cannot downgrade while offering drafts exist"):
                migrate("downgrade", "4bde78f1c203")
            async with sessions() as session:
                await session.execute(delete(OfferingDraft).where(OfferingDraft.creator_id.in_(["creator-a", "creator-b"])))
                await session.execute(delete(User).where(User.id.in_(["creator-a", "creator-b"])))
                await session.commit()
            await engine.dispose()
            migrate("downgrade", "4bde78f1c203")
            async with engine.connect() as connection:
                assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one() == "4bde78f1c203"
                assert (await connection.execute(text("SELECT to_regclass('public.offering_drafts')"))).scalar_one() is None
            await engine.dispose()
            migrate("upgrade", "6c2e91a47b80")
            async with engine.connect() as connection:
                assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one() == "6c2e91a47b80"
                assert (await connection.execute(text("SELECT to_regclass('public.offering_drafts')"))).scalar_one() == "offering_drafts"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(run())
