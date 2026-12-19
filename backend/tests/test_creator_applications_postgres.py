import asyncio
from datetime import datetime
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import httpx
import pytest
from fastapi import Header, HTTPException
from sqlalchemy import delete, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.auth.admin import get_admin_user
from app.auth.deps import get_current_user
from app.db.session import get_db
from app.main import app, settings
from app.models import AuditEvent, CreatorApplication, CreatorApplicationEvent, Role, User, UserRole, UserVerification
from test_kyc_concurrency import postgres_url


pytestmark = pytest.mark.skipif(
    os.environ.get("BLUEMAROON_CREATOR_POSTGRES_TEST") != "1",
    reason="Opt-in disposable Docker Postgres verification",
)


def test_creator_application_review_workflow_and_migration(postgres_url, monkeypatch):
    monkeypatch.setattr(settings, "allowed_hosts", ["testserver"])
    url = make_url(postgres_url)
    assert url.host == "127.0.0.1" and url.port is not None
    sync_url = url.set(drivername="postgresql").render_as_string(hide_password=False)

    def migrate(*arguments):
        env = os.environ.copy()
        env["MIGRATION_DATABASE_URL"] = sync_url
        env["PYTHON_DOTENV_DISABLED"] = "1"
        result = subprocess.run([sys.executable, "-m", "alembic", *arguments], cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True)
        if result.returncode:
            output = (result.stdout + "\n" + result.stderr).replace(sync_url, "[test database]")
            if url.password:
                output = output.replace(url.password, "[redacted]")
            raise AssertionError(f"Alembic {' '.join(arguments)} failed: {output[-6000:]}")

    async def run():
        migrate("upgrade", "7d3f0b8a2c91")
        engine = create_async_engine(postgres_url)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with engine.connect() as connection:
            assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one() == "7d3f0b8a2c91"
        async with sessions() as db:
            db.add_all([User(id=user) for user in ["individual", "business", "admin-a", "admin-b", "admin-c", "unprivileged", "kyc-race", "revocation-race", "role-unset", "legacy-business"]])
            db.add_all([Role(id=10, slug="admin"), Role(id=11, slug="creator")])
            await db.flush()
            db.add_all([UserRole(user_id="admin-a", role_id=10), UserRole(user_id="admin-b", role_id=10), UserRole(user_id="admin-c", role_id=10)])
            db.add(UserVerification(user_id="business", aml_status="clear", id_verified_at=datetime(2026, 1, 1)))
            await db.commit()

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
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
                path = "/api/creator-application"
                admin_path = "/api/admin/creator-applications"
                owner = {"X-Test-User": "individual"}
                business = {"X-Test-User": "business"}
                admin_a = {"X-Test-User": "admin-a"}
                admin_b = {"X-Test-User": "admin-b"}
                unprivileged = {"X-Test-User": "unprivileged"}
                anonymous = await client.get(path)
                assert anonymous.status_code == 401 and anonymous.headers["cache-control"] == "no-store"
                assert (await client.get(path, headers=owner)).json() == {"application": None}
                created = await client.post(path, headers=owner, json={"applicant_type": "individual", "display_name": "Creator"})
                assert created.status_code == 201, created.text
                individual = created.json()
                assert individual["applicant_id"] == "individual" and individual["version"] == 1
                assert not {"review_notes", "business_identity_notes", "representative_authority_notes", "reviewer_id", "events", "content_rights_checked"} & individual.keys()
                assert (await client.post(path, headers=owner, json={"applicant_type": "individual", "display_name": "Duplicate"})).status_code == 409
                assert (await client.get(admin_path, headers=unprivileged)).status_code == 403
                assert (await client.get(admin_path + "/" + individual["id"], headers=admin_a)).status_code == 404
                assert (await client.get(admin_path, headers=admin_a, params={"status": "draft"})).status_code == 422
                assert (await client.post(path + "/submit", headers=owner, json={"expected_version": 1})).status_code == 422
                complete = {"creator_summary": "Creator details", "audience_summary": "Audience", "sample_content_title": "Planned video", "sample_content_summary": "Planned content", "rights_statement": "Rights described"}
                patched = await client.patch(path, headers=owner, json={"expected_version": 1, **complete})
                assert patched.status_code == 200 and patched.json()["version"] == 2
                assert (await client.patch(path, headers=owner, json={"expected_version": 1, "display_name": "stale"})).status_code == 409
                submitted = await client.post(path + "/submit", headers=owner, json={"expected_version": 2})
                assert submitted.status_code == 200 and submitted.json()["status"] == "submitted"
                assert (await client.patch(path, headers=owner, json={"expected_version": 3, "display_name": "locked"})).status_code == 409
                review_path = admin_path + "/" + individual["id"] + "/review"
                approve = {"expected_version": 3, "decision": "approved", "review_notes": "Checked rights", "content_rights_checked": True}
                blocked = await client.post(review_path, headers=admin_a, json=approve)
                assert blocked.status_code == 409, blocked.text
                async with sessions() as db:
                    assert (await db.execute(select(func.count()).select_from(AuditEvent))).scalar_one() == 0
                    assert await db.get(UserRole, {"user_id": "individual", "role_id": 11}) is None
                changes = await client.post(review_path, headers=admin_a, json={"expected_version": 3, "decision": "changes_requested", "feedback": "Please clarify", "review_notes": "Private note"})
                assert changes.status_code == 200, changes.text
                assert changes.json()["review_notes"] == "Private note"
                owner_view = (await client.get(path, headers=owner)).json()["application"]
                assert owner_view["feedback"] == "Please clarify"
                assert not {"review_notes", "business_identity_notes", "representative_authority_notes", "reviewer_id", "events", "content_rights_checked"} & owner_view.keys()
                assert (await client.patch(path, headers=owner, json={"expected_version": 4, "rights_statement": "Clarified"})).status_code == 200
                assert (await client.post(path + "/submit", headers=owner, json={"expected_version": 5})).status_code == 200
                async with sessions() as db:
                    db.add(UserVerification(user_id="individual", aml_status="clear", id_verified_at=datetime(2026, 1, 1)))
                    await db.commit()
                approve["expected_version"] = 6
                first, second = await asyncio.gather(client.post(review_path, headers=admin_a, json=approve), client.post(review_path, headers=admin_b, json=approve))
                assert sorted([first.status_code, second.status_code]) == [200, 409], (first.text, second.text)
                winner = first if first.status_code == 200 else second
                assert winner.json()["version"] == 7 and winner.json()["status"] == "approved"
                assert [e["event_type"] for e in winner.json()["events"]] == ["submitted", "changes_requested", "submitted", "approved"]
                async with sessions() as db:
                    assert await db.get(UserRole, {"user_id": "individual", "role_id": 11}) is not None
                    assert (await db.execute(select(func.count()).select_from(AuditEvent))).scalar_one() == 2
                company = await client.post(path, headers=business, json={"applicant_type": "business", "display_name": "Studio", "business_name": "Studio LLC", "representative_role": "Owner", **complete})
                assert company.status_code == 201, company.text
                company_id = company.json()["id"]
                assert (await client.post(path + "/submit", headers=business, json={"expected_version": 1})).status_code == 200
                company_review = admin_path + "/" + company_id + "/review"
                incomplete_checks = {"expected_version": 2, "decision": "approved", "review_notes": "Evidence reviewed", "content_rights_checked": True}
                assert (await client.post(company_review, headers=admin_a, json=incomplete_checks)).status_code == 422
                with_flags = {**incomplete_checks, "business_identity_checked": True, "representative_authority_checked": True}
                assert (await client.post(company_review, headers=admin_a, json=with_flags)).status_code == 422
                complete_checks = {**with_flags, "business_identity_notes": "Entity registration checked", "representative_authority_notes": "Owner authority checked"}
                reviewed_company = await client.post(company_review, headers=admin_a, json=complete_checks)
                assert reviewed_company.status_code == 200, reviewed_company.text
                assert reviewed_company.json()["business_identity_notes"] == "Entity registration checked"
                assert reviewed_company.json()["events"][-1]["snapshot"]["representative_authority_notes"] == "Owner authority checked"
                business_owner = (await client.get(path, headers=business)).json()["application"]
                assert not {"business_identity_notes", "representative_authority_notes"} & business_owner.keys()
                async with sessions() as db:
                    assert await db.get(UserRole, {"user_id": "business", "role_id": 11}) is None
                self_create = await client.post(path, headers=admin_a, json={"applicant_type": "individual", "display_name": "Admin", **complete})
                assert self_create.status_code == 201
                assert (await client.post(path + "/submit", headers=admin_a, json={"expected_version": 1})).status_code == 200
                self_review = admin_path + "/" + self_create.json()["id"] + "/review"
                assert (await client.post(self_review, headers=admin_a, json={"expected_version": 2, "decision": "changes_requested", "feedback": "Self"})).status_code == 403
                async with sessions() as db:
                    await db.execute(delete(UserRole).where(UserRole.user_id == "admin-b", UserRole.role_id == 10))
                    await db.commit()

                async def stale_admin():
                    return SimpleNamespace(id="admin-b")

                app.dependency_overrides[get_admin_user] = stale_admin
                revoked = await client.post(self_review, headers=admin_b, json={"expected_version": 2, "decision": "changes_requested", "feedback": "test"})
                assert revoked.status_code == 403
                app.dependency_overrides.pop(get_admin_user)

                async def create_submitted(user_id, applicant_type="individual"):
                    user_headers = {"X-Test-User": user_id}
                    payload = {"applicant_type": applicant_type, "display_name": user_id, **complete}
                    if applicant_type == "business":
                        payload.update(business_name="Business LLC", representative_role="Owner")
                    response = await client.post(path, headers=user_headers, json=payload)
                    assert response.status_code == 201, response.text
                    app_id = response.json()["id"]
                    response = await client.post(path + "/submit", headers=user_headers, json={"expected_version": 1})
                    assert response.status_code == 200, response.text
                    return admin_path + "/" + app_id + "/review", app_id

                async def wait_for_lock(query_fragment, pending):
                    for _ in range(100):
                        assert not pending.done(), "review completed before its expected database lock"
                        async with sessions() as observer:
                            waiting = (await observer.execute(text(
                                "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                                "AND pid <> pg_backend_pid() AND wait_event_type = 'Lock' AND query LIKE :pattern"
                            ), {"pattern": "%" + query_fragment + "%"})).scalar_one()
                        if waiting:
                            return
                        await asyncio.sleep(0.05)
                    pytest.fail("review did not reach the expected database lock")

                race_review, race_id = await create_submitted("kyc-race")
                async with sessions() as db:
                    db.add(UserVerification(user_id="kyc-race", aml_status="clear", id_verified_at=datetime(2026, 1, 1)))
                    await db.commit()
                approval_body = {"expected_version": 2, "decision": "approved", "review_notes": "Reviewed rights", "content_rights_checked": True}
                async with sessions() as blocker:
                    await blocker.execute(select(User.id).where(User.id == "kyc-race").with_for_update())
                    verification = await blocker.get(UserVerification, "kyc-race")
                    verification.aml_status = "reject"
                    await blocker.flush()
                    pending = asyncio.create_task(client.post(race_review, headers=admin_a, json=approval_body))
                    await wait_for_lock("FROM users", pending)
                    await blocker.commit()
                    blocked_review = await asyncio.wait_for(pending, timeout=5)
                assert blocked_review.status_code == 409, blocked_review.text
                async with sessions() as db:
                    assert (await db.get(CreatorApplication, race_id)).status == "submitted"
                    assert await db.get(UserRole, {"user_id": "kyc-race", "role_id": 11}) is None
                    assert (await db.execute(select(func.count()).select_from(CreatorApplicationEvent).where(CreatorApplicationEvent.application_id == race_id))).scalar_one() == 1
                    assert (await db.execute(select(func.count()).select_from(AuditEvent).where(AuditEvent.audit_event_metadata["application_id"].as_string() == race_id))).scalar_one() == 0

                revoke_review, revoke_id = await create_submitted("revocation-race")
                async with sessions() as blocker:
                    await blocker.execute(delete(UserRole).where(UserRole.user_id == "admin-c", UserRole.role_id == 10))
                    pending = asyncio.create_task(client.post(revoke_review, headers={"X-Test-User": "admin-c"}, json={"expected_version": 2, "decision": "changes_requested", "feedback": "Update"}))
                    await wait_for_lock("FROM user_roles", pending)
                    await blocker.commit()
                    denied_review = await asyncio.wait_for(pending, timeout=5)
                assert denied_review.status_code == 403, denied_review.text
                async with sessions() as db:
                    assert (await db.get(CreatorApplication, revoke_id)).status == "submitted"
                    assert (await db.execute(select(func.count()).select_from(CreatorApplicationEvent).where(CreatorApplicationEvent.application_id == revoke_id))).scalar_one() == 1
                    assert (await db.execute(select(func.count()).select_from(AuditEvent).where(AuditEvent.audit_event_metadata["application_id"].as_string() == revoke_id))).scalar_one() == 0

                unset_review, unset_id = await create_submitted("role-unset")
                async with sessions() as db:
                    db.add(UserVerification(user_id="role-unset", aml_status="clear", id_verified_at=datetime(2026, 1, 1)))
                    await db.execute(delete(UserRole).where(UserRole.role_id == 11))
                    await db.execute(delete(Role).where(Role.id == 11))
                    await db.commit()
                missing_role = await client.post(unset_review, headers=admin_a, json=approval_body)
                assert missing_role.status_code == 503, missing_role.text
                async with sessions() as db:
                    application = await db.get(CreatorApplication, unset_id)
                    assert application.status == "submitted" and application.version == 2
                    assert (await db.execute(select(func.count()).select_from(CreatorApplicationEvent).where(CreatorApplicationEvent.application_id == unset_id))).scalar_one() == 1
                    assert (await db.execute(select(func.count()).select_from(AuditEvent).where(AuditEvent.audit_event_metadata["application_id"].as_string() == unset_id))).scalar_one() == 0
                    db.add(Role(id=11, slug="creator"))
                    await db.flush()
                    db.add(UserRole(user_id="legacy-business", role_id=11))
                    db.add(UserVerification(user_id="legacy-business", aml_status="clear", id_verified_at=datetime(2026, 1, 1)))
                    await db.commit()
                legacy_review, legacy_id = await create_submitted("legacy-business", applicant_type="business")
                legacy_approval = await client.post(legacy_review, headers=admin_a, json=complete_checks)
                assert legacy_approval.status_code == 200, legacy_approval.text
                async with sessions() as db:
                    assert await db.get(UserRole, {"user_id": "legacy-business", "role_id": 11}) is not None
                    assert (await db.execute(select(func.count()).select_from(UserRole).where(UserRole.user_id == "legacy-business", UserRole.role_id == 11))).scalar_one() == 1
            with pytest.raises(AssertionError, match="Cannot downgrade while creator application history exists"):
                migrate("downgrade", "6c2e91a47b80")
            async with sessions() as db:
                await db.execute(delete(CreatorApplicationEvent))
                await db.execute(delete(CreatorApplication))
                await db.commit()
            await engine.dispose()
            migrate("downgrade", "6c2e91a47b80")
            async with engine.connect() as connection:
                assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one() == "6c2e91a47b80"
                assert (await connection.execute(text("SELECT to_regclass('public.creator_applications')"))).scalar_one() is None
            await engine.dispose()
            migrate("upgrade", "7d3f0b8a2c91")
            async with engine.connect() as connection:
                assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one() == "7d3f0b8a2c91"
                assert (await connection.execute(text("SELECT to_regclass('public.creator_application_events')"))).scalar_one() == "creator_application_events"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(run())
