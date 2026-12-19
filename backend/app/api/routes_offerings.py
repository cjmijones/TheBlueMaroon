from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_current_user
from app.db.session import get_db
from app.models.offering_draft import OfferingDraft
from app.models.user import User
from app.schemas.offering import OfferingCreate, OfferingFields, OfferingList, OfferingOut, OfferingPatch


router = APIRouter(prefix="/offerings/drafts", tags=["offering drafts"])


def stored_values(data):
    values = data.model_dump(exclude_unset=True, exclude={"expected_version"})
    if values.get("content_reference") is not None:
        values["content_reference"] = str(values["content_reference"])
    return values


async def owned_draft(db, draft_id, user_id):
    result = await db.execute(select(OfferingDraft).where(OfferingDraft.id == draft_id, OfferingDraft.creator_id == user_id))
    draft = result.scalar_one_or_none()
    if draft is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    return draft


@router.get("", response_model=OfferingList)
async def list_drafts(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=2147483647),
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    criteria = (OfferingDraft.creator_id == user.id, OfferingDraft.status.in_(("draft", "published")))
    total = (await db.execute(select(func.count()).select_from(OfferingDraft).where(*criteria))).scalar_one()
    result = await db.execute(select(OfferingDraft).where(*criteria).order_by(OfferingDraft.created_at.desc(), OfferingDraft.id.desc()).limit(limit).offset(offset))
    return {"items": result.scalars().all(), "total": total}


@router.post("", response_model=OfferingOut, status_code=status.HTTP_201_CREATED)
async def create_draft(body: OfferingCreate, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    draft = OfferingDraft(creator_id=user.id, **stored_values(body))
    db.add(draft)
    await db.commit()
    await db.refresh(draft)
    return draft


@router.get("/{draft_id}", response_model=OfferingOut)
async def get_draft(draft_id: str, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    draft = await owned_draft(db, draft_id, user.id)
    if draft.status not in ("draft", "published"):
        raise HTTPException(status_code=404, detail="Draft not found")
    return draft


@router.patch("/{draft_id}", response_model=OfferingOut)
async def patch_draft(draft_id: str, body: OfferingPatch, db: AsyncSession = Depends(get_db), user: User = Depends(get_current_user)):
    draft = await owned_draft(db, draft_id, user.id)
    if draft.status != "draft" or draft.version != body.expected_version:
        raise HTTPException(status_code=409, detail="Draft changed; reload before editing")
    changes = stored_values(body)
    merged = {name: getattr(draft, name) for name in OfferingFields.model_fields}
    merged.update(changes)
    try:
        OfferingFields.model_validate(merged)
    except ValidationError as exc:
        detail = [{"loc": error["loc"], "msg": error["msg"], "type": error["type"]} for error in exc.errors()]
        raise HTTPException(status_code=422, detail=detail) from None
    statement = (
        update(OfferingDraft)
        .where(OfferingDraft.id == draft_id, OfferingDraft.creator_id == user.id, OfferingDraft.status == "draft", OfferingDraft.version == body.expected_version)
        .values(**changes, version=OfferingDraft.version + 1, updated_at=func.now())
        .returning(OfferingDraft)
        .execution_options(synchronize_session=False)
    )
    result = (await db.execute(statement)).scalar_one_or_none()
    if result is None:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Draft changed; reload before editing")
    await db.refresh(result)
    await db.commit()
    return result
