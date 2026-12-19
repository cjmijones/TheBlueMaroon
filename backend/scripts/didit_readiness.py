import asyncio
import hmac
import ipaddress
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import httpx

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

BASE_URL = "https://verification.didit.me"


def webhook_url(public_base_url):
    if not isinstance(public_base_url, str):
        return None
    try:
        parsed = urlsplit(public_base_url)
        valid_port = parsed.port in (None, 443)
    except ValueError:
        return None
    host = parsed.hostname
    if (parsed.scheme != "https" or not host or not valid_port or parsed.username or parsed.password
            or parsed.query or parsed.fragment or parsed.path not in ("", "/")
            or host == "localhost" or host.endswith((".localhost", ".local", ".internal"))):
        return None
    try:
        if not ipaddress.ip_address(host).is_global:
            return None
    except ValueError:
        pass
    return f"https://{'[' + host + ']' if ':' in host else host}/api/kyc/webhook"


def workflow_summary(rows, workflow_id):
    selected = [row for row in rows if isinstance(row, dict) and row.get("workflow_id") == workflow_id]
    published = [row for row in selected if row.get("status") == "published" and row.get("is_archived") is False
                 and isinstance(row.get("version"), int) and not isinstance(row["version"], bool) and row["version"] > 0]
    latest = max(published, key=lambda row: row.get("version", -1)) if published else None
    features = set(latest.get("features", "").split(" + ")) if latest and isinstance(latest.get("features"), str) else set()
    return {
        "configured_workflow_found": bool(selected),
        "published_version": latest.get("version") if latest else None,
        "document_id_present": "OCR" in features,
        "aml_present": "AML" in features,
        "linear_workflow": bool(latest and latest.get("is_simple_workflow") is True),
        "workflow_checks_present": bool(latest and latest.get("is_simple_workflow") is True and {"OCR", "AML"} <= features),
    }


def destination_summary(rows, expected_url, environment):
    matched = [row for row in rows if isinstance(row, dict) and expected_url and row.get("url") == expected_url]
    compatible = [row for row in matched if row.get("enabled") is True and row.get("environment") == environment
                  and row.get("webhook_version") == "v3" and isinstance(row.get("subscribed_events"), list)
                  and {"status.updated", "data.updated"} <= set(row["subscribed_events"])]
    return {"destination_count": len(rows), "matching_destination_count": len(matched),
            "compatible_destination_count": len(compatible)}, compatible


async def check_readiness(settings, client):
    result = {"environment": settings.didit_environment, "session_creation_enabled": settings.didit_session_creation_enabled,
              "public_webhook_origin_configured": webhook_url(settings.public_base_url) is not None,
              "webhook_secret_configured": bool(settings.didit_webhook_secret), "secret_matches_destination": False,
              "provider_delivery_verified": False}
    try:
        workflow_id = str(UUID(settings.didit_workflow_id))
    except (ValueError, TypeError, AttributeError):
        return {**result, "error": "workflow_not_configured"}
    if settings.didit_environment not in ("live", "sandbox") or not settings.didit_api_key:
        return {**result, "error": "provider_not_configured"}
    if settings.didit_verify_base_url.rstrip("/") != BASE_URL:
        return {**result, "error": "unsupported_provider_origin"}
    headers = {"x-api-key": settings.didit_api_key}

    async def get(path, params=None):
        response = await client.get(BASE_URL + path, headers=headers, params=params)
        response.raise_for_status()
        return response.json()

    workflows = []
    for _ in range(10):
        page = await get("/v3/workflows/", {"limit": 100, "offset": len(workflows)})
        if not isinstance(page, dict) or not isinstance(page.get("results"), list):
            return {**result, "error": "invalid_workflow_catalog"}
        workflows.extend(page["results"])
        if not page.get("next"):
            break
        if not page["results"]:
            return {**result, "error": "incomplete_workflow_catalog"}
    else:
        return {**result, "error": "workflow_catalog_limit"}
    result.update(workflow_summary(workflows, workflow_id))
    destinations = await get("/v3/webhook/destinations/")
    if not isinstance(destinations, list):
        return {**result, "error": "invalid_destination_catalog"}
    summary, compatible = destination_summary(destinations, webhook_url(settings.public_base_url), settings.didit_environment)
    result.update(summary)
    if len(compatible) == 1 and settings.didit_webhook_secret:
        destination_id = str(UUID(compatible[0]["uuid"]))
        detail = await get(f"/v3/webhook/destinations/{destination_id}/")
        secret = detail.get("secret_shared_key") if isinstance(detail, dict) else None
        _, confirmed = destination_summary([detail], webhook_url(settings.public_base_url), settings.didit_environment)
        result["secret_matches_destination"] = bool(confirmed and detail.get("uuid") == destination_id
            and isinstance(secret, str) and hmac.compare_digest(secret, settings.didit_webhook_secret))
    result["ready_for_delivery_test"] = bool(result["workflow_checks_present"] and result["compatible_destination_count"] == 1 and result["secret_matches_destination"])
    return result


async def main():
    from app.core.config import get_settings

    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
            result = await check_readiness(get_settings(), client)
    except Exception as exc:
        result = {"error": "provider_readiness_check_failed", "error_class": type(exc).__name__}
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("ready_for_delivery_test") else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
