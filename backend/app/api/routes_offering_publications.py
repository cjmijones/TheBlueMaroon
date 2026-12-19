from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes_creator_applications import lock_users
from app.auth.admin import get_admin_user
from app.auth.deps import get_current_user
from app.db.session import get_db
from app.models.auditEvent import AuditEvent
from app.models.creator_application import CreatorApplication
from app.models.offering_draft import OfferingDraft
from app.models.offering_publication import OfferingPolicy, OfferingPolicyState, OfferingPublication
from app.models.role import Role
from app.models.user import User
from app.models.userRole import UserRole
from app.models.verification import UserVerification
from app.models.wallet import Wallet
from app.schemas.offering_publication import PolicyCreate, PolicyOut, PolicyResponse, PolicyRules, PublicDetail, PublicList, PublishRequest
from app.services.offering_publications import public_terms, summary, terms_hash, validate_terms


router = APIRouter(tags=["offering publication"])


async def locked_role(db, user_id, slug):
    return (await db.execute(select(UserRole.user_id).join(Role, Role.id == UserRole.role_id)
        .where(UserRole.user_id == user_id, Role.slug == slug).with_for_update(of=UserRole))).scalar_one_or_none() is not None


async def active_policy(db):
    state = await db.get(OfferingPolicyState, 1)
    if not state or not state.active_policy_id:
        return None
    return await db.get(OfferingPolicy, state.active_policy_id)


@router.get("/admin/offering-policy", response_model=PolicyResponse)
async def get_admin_policy(db: AsyncSession = Depends(get_db), admin: User = Depends(get_admin_user)):
    return {"active_policy": await active_policy(db)}


@router.get("/offerings/publication-policy", response_model=PolicyResponse)
async def get_publication_policy(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    return {"active_policy": await active_policy(db)}


@router.post("/admin/offering-policy", response_model=PolicyOut, status_code=status.HTTP_201_CREATED)
async def set_policy(body: PolicyCreate, db: AsyncSession = Depends(get_db), admin: User = Depends(get_admin_user)):
    await lock_users(db, [admin.id])
    if not await locked_role(db, admin.id, "admin"):
        raise HTTPException(status_code=403, detail="Admin role is required")
    state = await db.get(OfferingPolicyState, 1, with_for_update=True, populate_existing=True)
    if state is None:
        raise HTTPException(status_code=503, detail="Policy state is unavailable")
    expected = str(body.expected_policy_id) if body.expected_policy_id else None
    if state.active_policy_id != expected:
        raise HTTPException(status_code=409, detail="Policy changed; reload before updating")
    policy = OfferingPolicy(version=body.version, rules=body.rules.model_dump(mode="json"), created_by=admin.id)
    db.add(policy)
    try:
        await db.flush()
        await db.refresh(policy)
        state.active_policy_id = policy.id
        db.add(AuditEvent(user_id=admin.id, action="offering_policy.activated", audit_event_metadata={"policy_id": policy.id, "version": policy.version}))
        await db.flush()
        output = PolicyOut.model_validate(policy)
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Policy version already exists") from None
    return output


def approved_business(application):
    return bool(application.content_rights_checked and application.business_identity_checked and application.representative_authority_checked
        and application.review_notes.strip() and application.business_identity_notes.strip() and application.representative_authority_notes.strip())


@router.post("/offerings/drafts/{draft_id}/publish", response_model=PublicDetail, status_code=status.HTTP_201_CREATED)
async def publish(draft_id: UUID, body: PublishRequest, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    draft_id = str(draft_id)
    owned = (await db.execute(select(OfferingDraft.id).where(OfferingDraft.id == draft_id, OfferingDraft.creator_id == user.id))).scalar_one_or_none()
    if owned is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    await lock_users(db, [user.id])
    state = await db.get(OfferingPolicyState, 1, with_for_update=True, populate_existing=True)
    if state is None or state.active_policy_id is None:
        raise HTTPException(status_code=503, detail="Offering policy is not configured")
    policy = await db.get(OfferingPolicy, state.active_policy_id, populate_existing=True)
    if policy is None:
        raise HTTPException(status_code=503, detail="Offering policy is unavailable")
    application = (await db.execute(select(CreatorApplication).where(CreatorApplication.applicant_id == user.id).with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()
    if application is None or application.status != "approved":
        raise HTTPException(status_code=403, detail="Approved creator application is required")
    if application.applicant_type == "business":
        if not approved_business(application) or not (application.business_name or "").strip():
            raise HTTPException(status_code=403, detail="Business creator approval is incomplete")
        if body.public_creator_name.strip() != application.business_name.strip():
            raise HTTPException(status_code=422, detail="Public creator name must match the business name in the approved creator application")
    verification = await db.get(UserVerification, user.id, populate_existing=True)
    if not verification or verification.aml_status != "clear" or not verification.id_verified_at:
        raise HTTPException(status_code=403, detail="Current identity verification is required")
    wallet = (await db.execute(select(Wallet.address).where(Wallet.user_id == user.id, func.lower(Wallet.address) == body.wallet_address).with_for_update())).scalars().first()
    if wallet is None:
        raise HTTPException(status_code=403, detail="Wallet is not linked to this account")
    if application.applicant_type == "individual" and not await locked_role(db, user.id, "creator"):
        raise HTTPException(status_code=403, detail="Creator role is required")
    draft = (await db.execute(select(OfferingDraft).where(OfferingDraft.id == draft_id, OfferingDraft.creator_id == user.id).with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()
    if draft is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    if draft.status != "draft" or draft.version != body.expected_version:
        raise HTTPException(status_code=409, detail="Draft changed or is already published")
    rules = PolicyRules.model_validate(policy.rules)
    now = datetime.now(timezone.utc)
    validate_terms(draft, rules, now)
    creator_name = application.business_name.strip() if application.applicant_type == "business" else body.public_creator_name
    terms = public_terms(draft, application, policy, creator_name, now)
    digest = terms_hash(terms)
    publication = OfferingPublication(id=draft.id, creator_id=user.id, application_id=application.id,
        approved_application_version=application.version, wallet_address=body.wallet_address, policy_id=policy.id,
        creator_type=application.applicant_type, rules_snapshot=rules.model_dump(mode="json"), terms=terms,
        terms_hash=digest, publication_status="published", published_at=now)
    draft.status = "published"
    draft.version += 1
    draft.updated_at = now
    db.add(publication)
    db.add(AuditEvent(user_id=user.id, action="offering.published", audit_event_metadata={"offering_id": draft.id, "policy_id": policy.id, "application_id": application.id, "application_version": application.version, "terms_hash": digest}))
    await db.flush()
    output = PublicDetail.model_validate({**terms, "terms_hash": digest})
    await db.commit()
    return output


def visibility_conditions():
    publication = OfferingPublication
    identity = exists(select(UserVerification.user_id).where(UserVerification.user_id == publication.creator_id, UserVerification.aml_status == "clear", UserVerification.id_verified_at.is_not(None)))
    wallet = exists(select(Wallet.address).where(Wallet.user_id == publication.creator_id, func.lower(Wallet.address) == publication.wallet_address))
    creator_role = exists(select(UserRole.user_id).join(Role, Role.id == UserRole.role_id).where(UserRole.user_id == CreatorApplication.applicant_id, Role.slug == "creator").correlate(CreatorApplication))
    business_checks = and_(CreatorApplication.content_rights_checked.is_(True), CreatorApplication.business_identity_checked.is_(True), CreatorApplication.representative_authority_checked.is_(True),
        func.length(func.trim(CreatorApplication.review_notes)) > 0, func.length(func.trim(CreatorApplication.business_identity_notes)) > 0, func.length(func.trim(CreatorApplication.representative_authority_notes)) > 0)
    application = exists(select(CreatorApplication.id).where(CreatorApplication.id == publication.application_id, CreatorApplication.applicant_id == publication.creator_id,
        CreatorApplication.status == "approved", CreatorApplication.applicant_type == publication.creator_type, CreatorApplication.version == publication.approved_application_version,
        or_(and_(CreatorApplication.applicant_type == "individual", creator_role), and_(CreatorApplication.applicant_type == "business", business_checks))))
    return (publication.publication_status == "published", identity, wallet, application)


@router.get("/public/offerings", response_model=PublicList)
async def public_offerings(limit: int = Query(default=12, ge=1, le=100), offset: int = Query(default=0, ge=0, le=2147483647), q: str | None = Query(default=None, max_length=120), db: AsyncSession = Depends(get_db)):
    criteria = list(visibility_conditions())
    if q and q.strip():
        term = q.strip()
        criteria.append(or_(OfferingPublication.terms["title"].as_string().icontains(term, autoescape=True), OfferingPublication.terms["public_creator_name"].as_string().icontains(term, autoescape=True)))
    total = (await db.execute(select(func.count()).select_from(OfferingPublication).where(*criteria))).scalar_one()
    rows = (await db.execute(select(OfferingPublication).where(*criteria).order_by(OfferingPublication.published_at.desc(), OfferingPublication.id.desc()).limit(limit).offset(offset))).scalars().all()
    return {"items": [summary(row.terms) for row in rows], "total": total}


@router.get("/public/offerings/{offering_id}", response_model=PublicDetail)
async def public_offering(offering_id: str, db: AsyncSession = Depends(get_db)):
    try:
        normalized_id = str(UUID(offering_id))
    except ValueError:
        raise HTTPException(status_code=404, detail="Offering not found") from None
    publication = (await db.execute(select(OfferingPublication).where(OfferingPublication.id == normalized_id, *visibility_conditions()))).scalar_one_or_none()
    if publication is None:
        raise HTTPException(status_code=404, detail="Offering not found")
    return {**publication.terms, "terms_hash": publication.terms_hash}
