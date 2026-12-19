import asyncio
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

pytestmark = pytest.mark.ops


def module():
    path = Path(__file__).resolve().parents[1] / "scripts" / "didit_readiness.py"
    spec = importlib.util.spec_from_file_location("didit_readiness", path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


@pytest.mark.parametrize("value", [None, "http://example.test", "https://localhost", "https://127.0.0.1", "https://[::1]", "https://[invalid", "https://user:secret@example.test", "https://example.test/api", "https://example.test?token=x"])
def test_nonpublic_or_credentialed_webhook_origins_are_rejected(value):
    assert module().webhook_url(value) is None


def test_latest_published_linear_workflow_must_include_document_id_and_aml():
    checker = module()
    rows = [{"workflow_id": "selected", "status": "published", "version": 1, "is_archived": False, "is_simple_workflow": True, "features": "OCR + AML"}]
    assert checker.workflow_summary(rows, "selected")["workflow_checks_present"]
    rows.append({**rows[0], "version": 2, "features": "OCR"})
    assert not checker.workflow_summary(rows, "selected")["workflow_checks_present"]
    rows[1]["status"] = "draft"
    assert checker.workflow_summary(rows, "selected")["workflow_checks_present"]
    rows[0]["is_simple_workflow"] = False
    assert not checker.workflow_summary(rows, "selected")["workflow_checks_present"]


@pytest.mark.parametrize("changed_detail,duplicate", [(False, False), (True, False), (False, True)])
def test_provider_readiness_is_scoped_and_redacts_secrets(changed_detail, duplicate):
    checker = module()
    workflow = "11111111-1111-4111-8111-111111111111"
    destination = "22222222-2222-4222-8222-222222222222"
    secret = "synthetic-webhook-secret"
    settings = SimpleNamespace(didit_environment="live", didit_session_creation_enabled=False,
        public_base_url="https://example.test", didit_webhook_secret=secret, didit_workflow_id=workflow,
        didit_api_key="synthetic-api-key", didit_verify_base_url=checker.BASE_URL)
    dest = {"uuid": destination, "url": "https://example.test/api/kyc/webhook", "enabled": True,
            "environment": "live", "webhook_version": "v3", "subscribed_events": ["status.updated", "data.updated"]}
    calls = []

    def respond(request):
        calls.append(request.url.path)
        assert request.url.host == "verification.didit.me"
        assert request.headers["x-api-key"] == settings.didit_api_key
        if request.url.path == "/v3/workflows/":
            data = {"next": None, "results": [{"workflow_id": workflow, "status": "published", "version": 1, "is_archived": False, "is_simple_workflow": True, "features": "OCR + AML"}]}
        elif request.url.path == "/v3/webhook/destinations/":
            data = [dest, dest] if duplicate else [dest]
        else:
            data = {**dest, "secret_shared_key": secret, "enabled": not changed_detail}
        return httpx.Response(200, json=data)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            return await checker.check_readiness(settings, client)

    result = asyncio.run(run())
    assert result["ready_for_delivery_test"] is (not changed_detail and not duplicate)
    assert result["provider_delivery_verified"] is False
    assert secret not in json.dumps(result) and settings.didit_api_key not in json.dumps(result)
    assert all("/session/" not in path for path in calls)


def test_missing_provider_settings_do_not_issue_requests():
    checker = module()
    settings = SimpleNamespace(didit_environment="live", didit_session_creation_enabled=False,
        public_base_url="http://localhost:8000", didit_webhook_secret="", didit_workflow_id=None)
    result = asyncio.run(checker.check_readiness(settings, None))
    assert result["error"] == "workflow_not_configured"
