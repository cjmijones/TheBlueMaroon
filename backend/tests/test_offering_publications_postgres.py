import asyncio
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import httpx
import pytest
from fastapi import Header, HTTPException
from sqlalchemy import delete, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api import routes_offering_publications as publication_routes
from app.auth.deps import get_current_user
from app.db.session import get_db
from app.main import app, settings
from app.models import CreatorApplication, OfferingDraft, OfferingPolicy, OfferingPolicyState, OfferingPublication, Role, User, UserRole, UserVerification, Wallet
from test_kyc_concurrency import postgres_url
from test_offering_publications import rules_data


pytestmark = pytest.mark.skipif(
    os.environ.get("BLUEMAROON_PUBLICATION_POSTGRES_TEST") != "1",
    reason="Opt-in disposable Docker Postgres verification",
)


def test_policy_publication_eligibility_and_migration(postgres_url, monkeypatch):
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
        migrate("upgrade", "8e4a1c9b3d02")
        engine = create_async_engine(postgres_url)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        creator_wallet = "0x" + "a" * 40
        business_wallet = "0x" + "b" * 40
        second_wallet = "0x" + "c" * 40
        reviewed_business_name = "Studio " + "x" * 130
        async with sessions() as db:
            db.add_all([User(id=name) for name in ["creator-secret", "creator-two", "business-secret", "admin-a", "admin-b", "nonadmin"]])
            db.add_all([Role(id=10, slug="admin"), Role(id=11, slug="creator")])
            await db.flush()
            db.add_all([UserRole(user_id="admin-a", role_id=10), UserRole(user_id="admin-b", role_id=10), UserRole(user_id="creator-secret", role_id=11), UserRole(user_id="creator-two", role_id=11)])
            db.add_all([UserVerification(user_id=user_id, aml_status="clear", id_verified_at=datetime(2026, 1, 1)) for user_id in ["creator-secret", "creator-two", "business-secret"]])
            db.add_all([Wallet(address=creator_wallet, user_id="creator-secret", chain_id=11155111), Wallet(address=business_wallet, user_id="business-secret", chain_id=11155111), Wallet(address=second_wallet, user_id="creator-two", chain_id=11155111)])
            db.add_all([
                CreatorApplication(applicant_id="creator-secret", applicant_type="individual", display_name="Individual", status="approved", version=4),
                CreatorApplication(applicant_id="creator-two", applicant_type="individual", display_name="Individual two", status="approved", version=2),
                CreatorApplication(applicant_id="business-secret", applicant_type="business", display_name="Business", business_name=reviewed_business_name, status="approved", version=5,
                    content_rights_checked=True, business_identity_checked=True, representative_authority_checked=True,
                    review_notes="Content checked", business_identity_notes="Business checked", representative_authority_notes="Authority checked"),
            ])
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
                policy_path = "/api/admin/offering-policy"
                draft_path = "/api/offerings/drafts"
                public_path = "/api/public/offerings"
                creator = {"X-Test-User": "creator-secret"}
                business = {"X-Test-User": "business-secret"}
                admin_a = {"X-Test-User": "admin-a"}
                admin_b = {"X-Test-User": "admin-b"}
                assert (await client.get(policy_path, headers=creator)).status_code == 403
                assert (await client.get(policy_path, headers=admin_a)).json() == {"active_policy": None}
                assert (await client.get("/api/offerings/publication-policy", headers=creator)).json() == {"active_policy": None}
                assert (await client.get(public_path)).json() == {"items": [], "total": 0}
                payload = {"title": "Example offering", "description": "A public description", "revenue_share_bps": 100,
                    "duration_months": 1, "funding_target": "100.01", "funding_maximum": "10000.99",
                    "proposed_payment_asset": "Example stablecoin", "funding_deadline": (datetime.now(timezone.utc) + timedelta(hours=5)).isoformat(),
                    "expense_policy": "Production cost caps"}
                created = await client.post(draft_path, headers=creator, json=payload)
                assert created.status_code == 201, created.text
                draft_id = created.json()["id"]
                publish_path = draft_path + "/" + draft_id + "/publish"
                publish_body = {"expected_version": 1, "wallet_address": creator_wallet, "public_creator_name": "Display Creator"}
                assert (await client.post(publish_path, headers=creator, json=publish_body)).status_code == 503
                assert (await client.post(publish_path, headers=business, json=publish_body)).status_code == 404
                invalid_rules = rules_data()
                invalid_rules.pop("amount_basis")
                assert (await client.post(policy_path, headers=admin_a, json={"expected_policy_id": None, "version": "v1", "rules": invalid_rules})).status_code == 422
                initial = await client.post(policy_path, headers=admin_a, json={"expected_policy_id": None, "version": "v1", "rules": rules_data()})
                assert initial.status_code == 201, initial.text
                assert initial.headers["cache-control"] == "no-store"
                first_policy = initial.json()
                assert "created_by" not in first_policy
                assert (await client.post(policy_path, headers=admin_a, json={"expected_policy_id": None, "version": "stale", "rules": rules_data()})).status_code == 409
                policy_race = lambda version: {"expected_policy_id": first_policy["id"], "version": version, "rules": rules_data()}
                one, two = await asyncio.gather(client.post(policy_path, headers=admin_a, json=policy_race("v2-a")), client.post(policy_path, headers=admin_b, json=policy_race("v2-b")))
                assert sorted([one.status_code, two.status_code]) == [201, 409], (one.text, two.text)
                async with sessions() as db:
                    previous = await db.get(OfferingPolicy, first_policy["id"])
                    assert previous.version == "v1" and previous.rules == rules_data()

                async def set_approval(**values):
                    async with sessions() as db:
                        await db.execute(update(CreatorApplication).where(CreatorApplication.applicant_id == "creator-secret").values(**values))
                        await db.commit()

                await set_approval(status="changes_requested")
                assert (await client.post(publish_path, headers=creator, json=publish_body)).status_code == 403
                await set_approval(status="approved")
                async with sessions() as db:
                    await db.execute(update(UserVerification).where(UserVerification.user_id == "creator-secret").values(aml_status="reject"))
                    await db.commit()
                assert (await client.post(publish_path, headers=creator, json=publish_body)).status_code == 403
                async with sessions() as db:
                    await db.execute(update(UserVerification).where(UserVerification.user_id == "creator-secret").values(aml_status="clear"))
                    await db.execute(delete(UserRole).where(UserRole.user_id == "creator-secret", UserRole.role_id == 11))
                    await db.commit()
                assert (await client.post(publish_path, headers=creator, json=publish_body)).status_code == 403
                async with sessions() as db:
                    db.add(UserRole(user_id="creator-secret", role_id=11))
                    await db.execute(update(Wallet).where(Wallet.address == creator_wallet).values(user_id="nonadmin"))
                    await db.commit()
                assert (await client.post(publish_path, headers=creator, json=publish_body)).status_code == 403
                async with sessions() as db:
                    await db.execute(update(Wallet).where(Wallet.address == creator_wallet).values(user_id="creator-secret"))
                    await db.commit()
                invalid_draft = await client.post(draft_path, headers=creator, json={**payload, "funding_target": "100.00"})
                invalid_path = draft_path + "/" + invalid_draft.json()["id"] + "/publish"
                assert (await client.post(invalid_path, headers=creator, json=publish_body)).status_code == 422
                expired = await client.post(draft_path, headers=creator, json={**payload, "funding_deadline": (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()})
                expired_path = draft_path + "/" + expired.json()["id"] + "/publish"
                assert (await client.post(expired_path, headers=creator, json=publish_body)).status_code == 422
                published = await client.post(publish_path, headers=creator, json=publish_body)
                assert published.status_code == 201, published.text
                public = published.json()
                assert public["id"] == draft_id and public["funding_status"] == "not_open"
                assert set(public) == {"id", "title", "description", "content_reference", "public_creator_name", "creator_type", "revenue_share_bps", "duration_months", "funding_target", "funding_maximum", "proposed_payment_asset", "funding_deadline", "expense_policy", "published_at", "policy_version", "terms_hash", "funding_status"}
                assert len(public["terms_hash"]) == 66
                assert (await client.post(publish_path, headers=creator, json=publish_body)).status_code == 409
                assert (await client.patch(draft_path + "/" + draft_id, headers=creator, json={"expected_version": 2, "title": "changed"})).status_code == 409
                assert (await client.get(draft_path + "/" + draft_id, headers=creator)).json()["status"] == "published"
                assert any(item["id"] == draft_id for item in (await client.get(draft_path, headers=creator)).json()["items"])
                detail = await client.get(public_path + "/" + draft_id)
                assert detail.status_code == 200, detail.text
                assert detail.headers["cache-control"] == "no-store"
                assert "creator-secret" not in detail.text and creator_wallet not in detail.text
                assert (await client.get(public_path, params={"q": "Display Creator"})).json()["total"] == 1
                second = {"X-Test-User": "creator-two"}
                second_draft = await client.post(draft_path, headers=second, json={**payload, "title": "Second individual"})
                second_id = second_draft.json()["id"]
                second_publish = await client.post(draft_path + "/" + second_id + "/publish", headers=second, json={"expected_version": 1, "wallet_address": second_wallet, "public_creator_name": "Other creator"})
                assert second_publish.status_code == 201, second_publish.text
                async with sessions() as db:
                    record = await db.get(OfferingPublication, draft_id)
                    assert record.approved_application_version == 4
                    assert record.rules_snapshot["amount_basis"] == "proposed_asset_units"
                    await db.execute(update(UserVerification).where(UserVerification.user_id == "creator-secret").values(aml_status="reject"))
                    await db.commit()
                assert (await client.get(public_path + "/" + draft_id)).status_code == 404
                assert (await client.get(public_path)).json()["total"] == 1
                async with sessions() as db:
                    await db.execute(update(UserVerification).where(UserVerification.user_id == "creator-secret").values(aml_status="clear"))
                    await db.execute(update(Wallet).where(Wallet.address == creator_wallet).values(user_id="nonadmin"))
                    await db.commit()
                assert (await client.get(public_path + "/" + draft_id)).status_code == 404
                assert (await client.get(public_path + "/" + second_id)).status_code == 200
                async with sessions() as db:
                    await db.execute(update(Wallet).where(Wallet.address == creator_wallet).values(user_id="creator-secret"))
                    await db.execute(delete(UserRole).where(UserRole.user_id == "creator-secret", UserRole.role_id == 11))
                    await db.commit()
                assert (await client.get(public_path + "/" + draft_id)).status_code == 404
                assert (await client.get(public_path + "/" + second_id)).status_code == 200
                async with sessions() as db:
                    db.add(UserRole(user_id="creator-secret", role_id=11))
                    await db.execute(update(CreatorApplication).where(CreatorApplication.applicant_id == "creator-secret").values(status="changes_requested"))
                    await db.commit()
                assert (await client.get(public_path + "/" + draft_id)).status_code == 404
                await set_approval(status="approved")
                assert (await client.get(public_path + "/" + draft_id)).status_code == 200
                await set_approval(version=5)
                assert (await client.get(public_path + "/" + draft_id)).status_code == 404
                assert (await client.get(public_path)).json()["total"] == 1
                await set_approval(version=4)
                assert (await client.get(public_path + "/" + draft_id)).status_code == 200
                business_draft = await client.post(draft_path, headers=business, json={**payload, "title": "Business offering"})
                business_id = business_draft.json()["id"]
                business_body = {"expected_version": 1, "wallet_address": business_wallet, "public_creator_name": "Unreviewed alias"}
                mismatch = await client.post(draft_path + "/" + business_id + "/publish", headers=business, json=business_body)
                assert mismatch.status_code == 422
                assert "must match" in mismatch.json()["detail"]
                business_body["public_creator_name"] = " " + reviewed_business_name + " "
                business_published = await client.post(draft_path + "/" + business_id + "/publish", headers=business, json=business_body)
                assert business_published.status_code == 201, business_published.text
                assert business_published.json()["creator_type"] == "business"
                assert business_published.json()["public_creator_name"] == reviewed_business_name
                async with sessions() as db:
                    assert await db.get(UserRole, {"user_id": "business-secret", "role_id": 11}) is None
                    await db.execute(update(CreatorApplication).where(CreatorApplication.applicant_id == "business-secret").values(business_identity_notes=""))
                    await db.commit()
                assert (await client.get(public_path + "/" + business_id)).status_code == 404
                race_draft = await client.post(draft_path, headers=creator, json={**payload, "title": "Race offering"})
                race_id = race_draft.json()["id"]
                patch, publish_race = await asyncio.gather(
                    client.patch(draft_path + "/" + race_id, headers=creator, json={"expected_version": 1, "title": "Edited"}),
                    client.post(draft_path + "/" + race_id + "/publish", headers=creator, json=publish_body),
                )
                assert sorted([patch.status_code, publish_race.status_code]) in ([200, 409], [201, 409]), (patch.text, publish_race.text)
                active = (await client.get(policy_path, headers=admin_a)).json()["active_policy"]
                async with sessions() as blocker:
                    await blocker.execute(delete(UserRole).where(UserRole.user_id == "admin-b", UserRole.role_id == 10))
                    pending = asyncio.create_task(client.post(policy_path, headers=admin_b, json={"expected_policy_id": active["id"], "version": "revoked", "rules": rules_data()}))
                    for _ in range(100):
                        assert not pending.done(), "policy update completed before the expected role lock"
                        async with sessions() as observer:
                            waiting = (await observer.execute(text("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid() AND wait_event_type = 'Lock' AND query LIKE '%FROM user_roles%'"))).scalar_one()
                        if waiting:
                            break
                        await asyncio.sleep(0.05)
                    else:
                        pytest.fail("policy update did not reach the expected role lock")
                    await blocker.commit()
                    denied = await asyncio.wait_for(pending, timeout=5)
                assert denied.status_code == 403, denied.text
                assert (await client.get(policy_path, headers=admin_a)).json()["active_policy"]["id"] == active["id"]

                async def race_fixture(label, serial):
                    user_id = "race-" + label
                    wallet_address = "0x" + format(serial, "040x")
                    async with sessions() as db:
                        db.add(User(id=user_id))
                        await db.flush()
                        db.add(UserRole(user_id=user_id, role_id=11))
                        db.add(UserVerification(user_id=user_id, aml_status="clear", id_verified_at=datetime(2026, 1, 1)))
                        db.add(Wallet(address=wallet_address, user_id=user_id, chain_id=11155111))
                        db.add(CreatorApplication(applicant_id=user_id, applicant_type="individual", display_name=label, status="approved", version=2))
                        await db.commit()
                    headers = {"X-Test-User": user_id}
                    result = await client.post(draft_path, headers=headers, json={**payload, "title": label})
                    assert result.status_code == 201, result.text
                    offering_id = result.json()["id"]
                    body = {"expected_version": 1, "wallet_address": wallet_address, "public_creator_name": "Alias " + label}
                    return user_id, wallet_address, headers, offering_id, body

                async def wait_for_lock(fragment, pending):
                    for _ in range(100):
                        assert not pending.done(), "operation completed before the expected row lock"
                        async with sessions() as observer:
                            waiting = (await observer.execute(text(
                                "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                                "AND pid <> pg_backend_pid() AND wait_event_type = 'Lock' AND query LIKE :pattern"
                            ), {"pattern": "%" + fragment + "%"})).scalar_one()
                        if waiting:
                            return
                        await asyncio.sleep(0.05)
                    pytest.fail("operation did not reach the expected row lock")

                for number, kind in enumerate(("wallet", "role", "kyc", "policy"), start=1):
                    user_id, address, headers, offering_id, body = await race_fixture(kind + "-first", 100 + number)
                    restrictive_policy_id = None
                    if kind == "policy":
                        async with sessions() as db:
                            restrictive = OfferingPolicy(version="race-restrictive", rules={**rules_data(), "min_funding_target": "200"}, created_by="admin-a")
                            db.add(restrictive)
                            await db.flush()
                            restrictive_policy_id = restrictive.id
                            await db.commit()
                    async with sessions() as blocker:
                        if kind == "wallet":
                            await blocker.execute(delete(Wallet).where(Wallet.address == address))
                            fragment = "FROM wallets"
                        elif kind == "role":
                            await blocker.execute(delete(UserRole).where(UserRole.user_id == user_id, UserRole.role_id == 11))
                            fragment = "FROM user_roles"
                        elif kind == "kyc":
                            await blocker.execute(select(User.id).where(User.id == user_id).with_for_update())
                            await blocker.execute(update(UserVerification).where(UserVerification.user_id == user_id).values(aml_status="reject"))
                            fragment = "FROM users"
                        else:
                            await blocker.execute(select(OfferingPolicyState).where(OfferingPolicyState.id == 1).with_for_update())
                            await blocker.execute(update(OfferingPolicyState).where(OfferingPolicyState.id == 1).values(active_policy_id=restrictive_policy_id))
                            fragment = "FROM offering_policy_state"
                        pending = asyncio.create_task(client.post(draft_path + "/" + offering_id + "/publish", headers=headers, json=body))
                        await wait_for_lock(fragment, pending)
                        await blocker.commit()
                        denied = await asyncio.wait_for(pending, timeout=5)
                    assert denied.status_code == (422 if kind == "policy" else 403), (kind, denied.text)
                    assert (await client.get(public_path + "/" + offering_id)).status_code == 404
                    if kind == "policy":
                        reset = await client.post(policy_path, headers=admin_a, json={"expected_policy_id": restrictive_policy_id, "version": "race-baseline", "rules": rules_data()})
                        assert reset.status_code == 201, reset.text

                    user_id, address, headers, offering_id, body = await race_fixture("publish-before-" + kind, 200 + number)
                    original_locked_role = publication_routes.locked_role
                    acquired = asyncio.Event()
                    release = asyncio.Event()

                    async def hold_after_creator_lock(db, observed_user_id, slug):
                        result = await original_locked_role(db, observed_user_id, slug)
                        if observed_user_id == user_id and slug == "creator":
                            acquired.set()
                            await asyncio.wait_for(release.wait(), timeout=10)
                        return result

                    monkeypatch.setattr(publication_routes, "locked_role", hold_after_creator_lock)
                    publishing = asyncio.create_task(client.post(draft_path + "/" + offering_id + "/publish", headers=headers, json=body))
                    await asyncio.wait_for(acquired.wait(), timeout=5)

                    async def change_after_publication():
                        if kind == "policy":
                            current_policy = (await client.get(policy_path, headers=admin_a)).json()["active_policy"]
                            return await client.post(policy_path, headers=admin_a, json={"expected_policy_id": current_policy["id"], "version": "race-publish-first-policy", "rules": {**rules_data(), "min_funding_target": "200"}})
                        async with sessions() as db:
                            if kind == "wallet":
                                await db.execute(delete(Wallet).where(Wallet.address == address))
                            elif kind == "role":
                                await db.execute(delete(UserRole).where(UserRole.user_id == user_id, UserRole.role_id == 11))
                            else:
                                await db.execute(select(User.id).where(User.id == user_id).with_for_update())
                                await db.execute(update(UserVerification).where(UserVerification.user_id == user_id).values(aml_status="reject"))
                            await db.commit()
                            return None

                    changing = asyncio.create_task(change_after_publication())
                    fragment = {"wallet": "FROM wallets", "role": "FROM user_roles", "kyc": "FROM users", "policy": "FROM offering_policy_state"}[kind]
                    await wait_for_lock(fragment, changing)
                    release.set()
                    published_first = await asyncio.wait_for(publishing, timeout=5)
                    changed = await asyncio.wait_for(changing, timeout=5)
                    monkeypatch.setattr(publication_routes, "locked_role", original_locked_role)
                    assert published_first.status_code == 201, (kind, published_first.text)
                    if kind == "policy":
                        assert changed.status_code == 201, changed.text
                        assert (await client.get(public_path + "/" + offering_id)).status_code == 200
                    else:
                        assert (await client.get(public_path + "/" + offering_id)).status_code == 404
            with pytest.raises(AssertionError, match="Cannot downgrade while offering publications or policy records exist"):
                migrate("downgrade", "7d3f0b8a2c91")
            async with sessions() as db:
                await db.execute(delete(OfferingPublication))
                await db.execute(update(OfferingDraft).where(OfferingDraft.status == "published").values(status="draft"))
                await db.execute(update(OfferingPolicyState).where(OfferingPolicyState.id == 1).values(active_policy_id=None))
                await db.execute(delete(OfferingPolicy))
                await db.commit()
            await engine.dispose()
            migrate("downgrade", "7d3f0b8a2c91")
            async with engine.connect() as connection:
                assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one() == "7d3f0b8a2c91"
                assert (await connection.execute(text("SELECT to_regclass('public.offering_publications')"))).scalar_one() is None
            await engine.dispose()
            migrate("upgrade", "8e4a1c9b3d02")
            async with engine.connect() as connection:
                assert (await connection.execute(text("SELECT version_num FROM alembic_version"))).scalar_one() == "8e4a1c9b3d02"
                assert (await connection.execute(text("SELECT to_regclass('public.offering_publications')"))).scalar_one() == "offering_publications"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(run())
