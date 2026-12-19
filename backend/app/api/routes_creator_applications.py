from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.admin import get_admin_user
from app.auth.deps import get_current_user
from app.db.session import get_db
from app.models.auditEvent import AuditEvent
from app.models.creator_application import CreatorApplication, CreatorApplicationEvent
from app.models.role import Role
from app.models.user import User
from app.models.userRole import UserRole
from app.models.verification import UserVerification
from app.schemas.creator_application import (
    AdminList, AdminOut, ApplicantOut, ApplicantResponse, ApplicationCreate,
    ApplicationFields, ApplicationPatch, ApplicationReview, ApplicationSubmit,
)


router = APIRouter(tags=["creator applications"])


def values_for_storage(body):
    values = body.model_dump(exclude_unset=True, exclude={"expected_version"})
    if values.get("content_reference") is not None:
        values["content_reference"] = str(values["content_reference"])
    return values


async def lock_users(db, user_ids):
    ids = sorted(set(user_ids))
    result = await db.execute(select(User.id).where(User.id.in_(ids)).order_by(User.id).with_for_update())
    if result.scalars().all() != ids:
        raise HTTPException(status_code=404, detail="User not found")


async def applicant_application(db, user_id, *, lock=False):
    statement = select(CreatorApplication).where(CreatorApplication.applicant_id == user_id).execution_options(populate_existing=True)
    if lock:
        statement = statement.with_for_update()
    return (await db.execute(statement)).scalar_one_or_none()


def require_editable(application, expected_version):
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    if application.version != expected_version or application.status not in ("draft", "changes_requested"):
        raise HTTPException(status_code=409, detail="Application changed or is locked")


def require_complete(application):
    fields = ["creator_summary", "audience_summary", "sample_content_title", "sample_content_summary", "rights_statement"]
    if application.applicant_type == "business":
        fields += ["business_name", "representative_role"]
    missing = [field for field in fields if not (getattr(application, field) or "").strip()]
    if missing:
        raise HTTPException(status_code=422, detail={"message": "Complete the required application fields", "fields": missing})


def snapshot(application):
    return {
        "application_id": application.id,
        "version": application.version,
        "status": application.status,
        "terms": ApplicationFields.model_validate(application).model_dump(mode="json"),
    }


def kyc_clear(verification):
    return bool(verification and verification.aml_status == "clear" and verification.id_verified_at)


async def admin_payloads(db, applications):
    if not applications:
        return []
    ids = [application.id for application in applications]
    user_ids = [application.applicant_id for application in applications]
    verifications = (await db.execute(select(UserVerification).where(UserVerification.user_id.in_(user_ids)).execution_options(populate_existing=True))).scalars().all()
    events = (await db.execute(select(CreatorApplicationEvent).where(CreatorApplicationEvent.application_id.in_(ids)).order_by(CreatorApplicationEvent.version))).scalars().all()
    verification_by_user = {row.user_id: row for row in verifications}
    events_by_application = {application_id: [] for application_id in ids}
    for event in events:
        events_by_application[event.application_id].append(event)
    output = []
    for application in applications:
        data = ApplicantOut.model_validate(application).model_dump()
        data.update(
            kyc_clear=kyc_clear(verification_by_user.get(application.applicant_id)),
            reviewer_id=application.reviewer_id,
            review_notes=application.review_notes,
            business_identity_notes=application.business_identity_notes,
            representative_authority_notes=application.representative_authority_notes,
            content_rights_checked=application.content_rights_checked,
            business_identity_checked=application.business_identity_checked,
            representative_authority_checked=application.representative_authority_checked,
            events=events_by_application[application.id],
        )
        output.append(AdminOut.model_validate(data))
    return output


@router.get("/creator-application", response_model=ApplicantResponse)
async def get_application(db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    return {"application": await applicant_application(db, user.id)}


@router.post("/creator-application", response_model=ApplicantOut, status_code=status.HTTP_201_CREATED)
async def create_application(body: ApplicationCreate, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await lock_users(db, [user.id])
    if await applicant_application(db, user.id, lock=True) is not None:
        raise HTTPException(status_code=409, detail="Application already exists")
    application = CreatorApplication(applicant_id=user.id, **values_for_storage(body))
    db.add(application)
    await db.flush()
    await db.refresh(application)
    output = ApplicantOut.model_validate(application)
    await db.commit()
    return output


@router.patch("/creator-application", response_model=ApplicantOut)
async def patch_application(body: ApplicationPatch, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await lock_users(db, [user.id])
    application = await applicant_application(db, user.id, lock=True)
    require_editable(application, body.expected_version)
    for key, value in values_for_storage(body).items():
        setattr(application, key, value)
    application.version += 1
    application.updated_at = datetime.now(timezone.utc)
    await db.flush()
    output = ApplicantOut.model_validate(application)
    await db.commit()
    return output


@router.post("/creator-application/submit", response_model=ApplicantOut)
async def submit_application(body: ApplicationSubmit, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    await lock_users(db, [user.id])
    application = await applicant_application(db, user.id, lock=True)
    require_editable(application, body.expected_version)
    require_complete(application)
    now = datetime.now(timezone.utc)
    application.status = "submitted"
    application.version += 1
    application.submitted_at = now
    application.reviewed_at = None
    application.feedback = ""
    application.reviewer_id = None
    application.review_notes = ""
    application.business_identity_notes = ""
    application.representative_authority_notes = ""
    application.content_rights_checked = False
    application.business_identity_checked = False
    application.representative_authority_checked = False
    application.updated_at = now
    db.add(CreatorApplicationEvent(application_id=application.id, actor_id=user.id, event_type="submitted", version=application.version, snapshot=snapshot(application)))
    await db.flush()
    output = ApplicantOut.model_validate(application)
    await db.commit()
    return output


@router.get("/admin/creator-applications", response_model=AdminList)
async def list_applications(
    status_filter: Literal["submitted", "changes_requested", "approved"] = Query(default="submitted", alias="status"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=2147483647),
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(get_admin_user),
):
    total = (await db.execute(select(func.count()).select_from(CreatorApplication).where(CreatorApplication.status == status_filter))).scalar_one()
    rows = (await db.execute(select(CreatorApplication).where(CreatorApplication.status == status_filter).order_by(CreatorApplication.created_at.desc(), CreatorApplication.id.desc()).limit(limit).offset(offset))).scalars().all()
    return {"items": await admin_payloads(db, rows), "total": total}


@router.get("/admin/creator-applications/{application_id}", response_model=AdminOut)
async def get_admin_application(application_id: str, db: AsyncSession = Depends(get_db), admin: User = Depends(get_admin_user)):
    application = (await db.execute(select(CreatorApplication).where(CreatorApplication.id == application_id, CreatorApplication.status != "draft"))).scalar_one_or_none()
    if application is None:
        raise HTTPException(status_code=404, detail="Application not found")
    return (await admin_payloads(db, [application]))[0]


@router.post("/admin/creator-applications/{application_id}/review", response_model=AdminOut)
async def review_application(application_id: str, body: ApplicationReview, db: AsyncSession = Depends(get_db), admin: User = Depends(get_admin_user)):
    applicant_id = (await db.execute(select(CreatorApplication.applicant_id).where(CreatorApplication.id == application_id))).scalar_one_or_none()
    if applicant_id is None:
        raise HTTPException(status_code=404, detail="Application not found")
    if applicant_id == admin.id:
        raise HTTPException(status_code=403, detail="Self-review is not permitted")
    await lock_users(db, [admin.id, applicant_id])
    role = (await db.execute(
        select(UserRole.user_id).join(Role, Role.id == UserRole.role_id)
        .where(UserRole.user_id == admin.id, Role.slug == "admin").with_for_update(of=UserRole)
    )).scalar_one_or_none()
    if role is None:
        raise HTTPException(status_code=403, detail="Admin role is required")
    application = (await db.execute(select(CreatorApplication).where(CreatorApplication.id == application_id).with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()
    if application is None or application.status != "submitted" or application.version != body.expected_version:
        raise HTTPException(status_code=409, detail="Application changed or is not submitted")
    verification = await db.get(UserVerification, applicant_id, populate_existing=True)
    is_clear = kyc_clear(verification)
    if body.decision == "approved":
        if not is_clear:
            raise HTTPException(status_code=409, detail="Current identity verification is required")
        if not body.content_rights_checked or not body.review_notes.strip():
            raise HTTPException(status_code=422, detail="Content-rights check and review notes are required")
        if application.applicant_type == "business" and not (body.business_identity_checked and body.representative_authority_checked and body.business_identity_notes.strip() and body.representative_authority_notes.strip()):
            raise HTTPException(status_code=422, detail="Business identity and representative authority checks and evidence notes are required")
        if application.applicant_type == "individual":
            creator_role = (await db.execute(select(Role).where(Role.slug == "creator"))).scalar_one_or_none()
            if creator_role is None:
                raise HTTPException(status_code=503, detail="Creator role is not configured")
            existing = await db.get(UserRole, {"user_id": applicant_id, "role_id": creator_role.id})
            if existing is None:
                db.add(UserRole(user_id=applicant_id, role_id=creator_role.id))
    elif not body.feedback.strip():
        raise HTTPException(status_code=422, detail="Feedback is required when requesting changes")
    now = datetime.now(timezone.utc)
    application.status = body.decision
    application.version += 1
    application.reviewed_at = now
    application.updated_at = now
    application.reviewer_id = admin.id
    application.feedback = body.feedback
    application.review_notes = body.review_notes
    application.business_identity_notes = body.business_identity_notes
    application.representative_authority_notes = body.representative_authority_notes
    application.content_rights_checked = body.content_rights_checked
    application.business_identity_checked = body.business_identity_checked
    application.representative_authority_checked = body.representative_authority_checked
    evidence = snapshot(application)
    evidence.update(reviewer_id=admin.id, kyc_clear=is_clear, feedback=body.feedback, review_notes=body.review_notes, business_identity_notes=body.business_identity_notes, representative_authority_notes=body.representative_authority_notes, content_rights_checked=body.content_rights_checked, business_identity_checked=body.business_identity_checked, representative_authority_checked=body.representative_authority_checked)
    db.add(CreatorApplicationEvent(application_id=application.id, actor_id=admin.id, event_type=body.decision, version=application.version, snapshot=evidence))
    db.add(AuditEvent(user_id=admin.id, action="creator_application." + body.decision, audit_event_metadata={"application_id": application.id, "applicant_id": applicant_id, "version": application.version}))
    await db.flush()
    output = (await admin_payloads(db, [application]))[0]
    await db.commit()
    return output
