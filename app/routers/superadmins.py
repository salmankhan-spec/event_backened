from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import Actor, require_super_admin
from app.models import User
from app.security import hash_password

router = APIRouter()


class SuperAdminCreate(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    name: str | None = Field(default=None, max_length=200)
    temp_password: str = Field(min_length=8, max_length=128)


class SuperAdminOut(BaseModel):
    id: str
    email: str
    name: str | None
    is_active: bool
    first_login: bool
    created_by_id: str | None
    created_at: str


def _to_out(u: User) -> SuperAdminOut:
    return SuperAdminOut(
        id=str(u.id),
        email=u.email,
        name=u.name,
        is_active=bool(u.is_active),
        first_login=bool(u.first_login),
        created_by_id=str(u.created_by_id) if u.created_by_id else None,
        created_at=u.created_at.isoformat(),
    )


@router.post("/admin/superadmins", response_model=SuperAdminOut)
async def create_super_admin(
    payload: SuperAdminCreate,
    actor: Actor = Depends(require_super_admin),
    session: AsyncSession = Depends(get_session),
) -> SuperAdminOut:
    u = User(
        role="super_admin",
        email=payload.email.strip().lower(),
        name=payload.name,
        password_hash=hash_password(payload.temp_password),
        first_login=True,
        is_active=True,
        created_by_id=actor.id,
    )
    session.add(u)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User already exists")
    await session.refresh(u)
    return _to_out(u)


@router.get("/admin/superadmins", response_model=list[SuperAdminOut])
async def list_super_admins(
    _: Actor = Depends(require_super_admin),
    session: AsyncSession = Depends(get_session),
) -> list[SuperAdminOut]:
    rows = await session.execute(select(User).where(User.role == "super_admin").order_by(User.created_at.desc()))
    return [_to_out(u) for u in rows.scalars().all()]

