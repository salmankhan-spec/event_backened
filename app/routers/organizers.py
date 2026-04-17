from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import Actor, require_super_admin
from app.models import User

router = APIRouter()


class OrganizerCreate(BaseModel):
    email: EmailStr
    name: str | None = Field(default=None, max_length=200)


class OrganizerOut(BaseModel):
    id: str
    email: EmailStr
    name: str | None
    is_active: bool
    created_by_id: str | None
    created_at: str


def _to_out(u: User) -> OrganizerOut:
    return OrganizerOut(
        id=str(u.id),
        email=u.email,
        name=u.name,
        is_active=bool(u.is_active),
        created_by_id=str(u.created_by_id) if u.created_by_id else None,
        created_at=u.created_at.isoformat(),
    )


@router.post("/admin/organizers", response_model=OrganizerOut)
async def create_organizer(
    payload: OrganizerCreate,
    actor: Actor = Depends(require_super_admin),
    session: AsyncSession = Depends(get_session),
) -> OrganizerOut:
    user = User(
        role="organizer",
        email=str(payload.email).lower(),
        name=payload.name,
        password_hash=None,
        first_login=False,
        is_active=True,
        created_by_id=actor.id,
    )
    session.add(user)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Organizer already exists")
    await session.refresh(user)
    return _to_out(user)


@router.get("/admin/organizers", response_model=list[OrganizerOut])
async def list_organizers(
    _: Actor = Depends(require_super_admin),
    session: AsyncSession = Depends(get_session),
) -> list[OrganizerOut]:
    rows = await session.execute(select(User).where(User.role == "organizer").order_by(User.created_at.desc()))
    return [_to_out(u) for u in rows.scalars().all()]


class OrganizerUpdate(BaseModel):
    is_active: bool


@router.patch("/admin/organizers/{organizer_id}", response_model=OrganizerOut)
async def update_organizer(
    organizer_id: uuid.UUID,
    payload: OrganizerUpdate,
    _: Actor = Depends(require_super_admin),
    session: AsyncSession = Depends(get_session),
) -> OrganizerOut:
    user = await session.get(User, organizer_id)
    if not user or user.role != "organizer":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organizer not found")
    user.is_active = bool(payload.is_active)
    await session.commit()
    await session.refresh(user)
    return _to_out(user)
