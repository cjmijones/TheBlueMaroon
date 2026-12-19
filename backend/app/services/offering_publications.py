from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json

from fastapi import HTTPException


def validate_terms(draft, rules, now):
    required = ("revenue_share_bps", "duration_months", "funding_target", "funding_maximum", "proposed_payment_asset", "funding_deadline")
    missing = [field for field in required if getattr(draft, field) is None]
    missing += [field for field in ("description", "expense_policy") if not (getattr(draft, field) or "").strip()]
    if missing:
        raise HTTPException(status_code=422, detail={"message": "Complete the offering terms", "fields": missing})
    deadline = draft.funding_deadline
    if deadline.tzinfo is None or deadline.utcoffset() is None:
        raise HTTPException(status_code=422, detail="Funding deadline must include a timezone")
    if not (rules.min_share_bps <= draft.revenue_share_bps <= rules.max_share_bps):
        raise HTTPException(status_code=422, detail="Revenue share is outside the active policy")
    if not (rules.min_duration_months <= draft.duration_months <= rules.max_duration_months):
        raise HTTPException(status_code=422, detail="Duration is outside the active policy")
    if not (Decimal(rules.min_funding_target) <= draft.funding_target <= draft.funding_maximum <= Decimal(rules.max_funding_maximum)):
        raise HTTPException(status_code=422, detail="Funding bounds are outside the active policy")
    if draft.proposed_payment_asset not in rules.allowed_payment_labels:
        raise HTTPException(status_code=422, detail="Proposed payment label is outside the active policy")
    seconds = (deadline - now).total_seconds()
    if not (rules.min_deadline_hours * 3600 <= seconds <= rules.max_deadline_hours * 3600):
        raise HTTPException(status_code=422, detail="Deadline is outside the active policy")


def public_terms(draft, application, policy, creator_name, now):
    return {
        "id": draft.id,
        "title": draft.title,
        "description": draft.description,
        "content_reference": draft.content_reference,
        "public_creator_name": creator_name,
        "creator_type": application.applicant_type,
        "revenue_share_bps": draft.revenue_share_bps,
        "duration_months": draft.duration_months,
        "funding_target": format(draft.funding_target, "f"),
        "funding_maximum": format(draft.funding_maximum, "f"),
        "proposed_payment_asset": draft.proposed_payment_asset,
        "funding_deadline": draft.funding_deadline.astimezone(timezone.utc).isoformat(),
        "expense_policy": draft.expense_policy,
        "published_at": now.astimezone(timezone.utc).isoformat(),
        "policy_version": policy.version,
        "funding_status": "not_open",
    }


def terms_hash(terms):
    encoded = json.dumps(terms, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return "0x" + hashlib.sha256(encoded).hexdigest()


def summary(terms):
    fields = ("id", "title", "public_creator_name", "creator_type", "revenue_share_bps", "duration_months", "funding_target", "funding_maximum", "proposed_payment_asset", "published_at", "funding_status")
    return {**{field: terms[field] for field in fields}, "summary": terms["description"][:240]}
