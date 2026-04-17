from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.certificates import render_certificate_pdf
from app.db import get_session
from app.deps import Actor, require_organizer_or_super_admin
from app.models import Attendee, CertificateTemplate, Event
from app.schemas import TemplateOut, TemplateUpsert

router = APIRouter()


def _to_out(t: CertificateTemplate) -> TemplateOut:
    return TemplateOut(
        id=t.id,
        event_id=t.event_id,
        title=t.title,
        body=t.body,
        issuer_name=t.issuer_name,
        background_hex=t.background_hex,
        logo_url=t.logo_url,
        signature_url=t.signature_url,
        updated_at=t.updated_at,
    )


async def _get_event_for_admin(event_id: uuid.UUID, actor: Actor, session: AsyncSession) -> Event:
    event = await session.get(Event, event_id)
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    if actor.is_organizer and event.organizer_id != actor.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    return event


@router.get("/admin/events/{event_id}/template", response_model=TemplateOut)
async def get_template(
    event_id: uuid.UUID,
    actor: Actor = Depends(require_organizer_or_super_admin),
    session: AsyncSession = Depends(get_session),
) -> TemplateOut:
    await _get_event_for_admin(event_id, actor, session)
    t = (await session.execute(select(CertificateTemplate).where(CertificateTemplate.event_id == event_id))).scalar_one_or_none()
    if not t:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template not found")
    return _to_out(t)


@router.put("/admin/events/{event_id}/template", response_model=TemplateOut)
async def upsert_template(
    event_id: uuid.UUID,
    payload: TemplateUpsert,
    actor: Actor = Depends(require_organizer_or_super_admin),
    session: AsyncSession = Depends(get_session),
) -> TemplateOut:
    await _get_event_for_admin(event_id, actor, session)

    t = (await session.execute(select(CertificateTemplate).where(CertificateTemplate.event_id == event_id))).scalar_one_or_none()
    if not t:
        t = CertificateTemplate(event_id=event_id)
        session.add(t)

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(t, field, value)
    t.updated_at = datetime.now(timezone.utc)

    await session.commit()
    await session.refresh(t)
    return _to_out(t)


@router.get("/admin/events/{event_id}/template/preview.pdf")
async def preview_template_pdf(
    event_id: uuid.UUID,
    actor: Actor = Depends(require_organizer_or_super_admin),
    session: AsyncSession = Depends(get_session),
):
    event = await _get_event_for_admin(event_id, actor, session)

    t = (await session.execute(select(CertificateTemplate).where(CertificateTemplate.event_id == event_id))).scalar_one_or_none()
    if not t:
        t = CertificateTemplate(event_id=event_id)

    preview = Attendee(
        id=uuid.uuid4(),
        event_id=event_id,
        name="Preview Attendee",
        email="preview@example.com",
        phone=None,
        organization="Your Organization",
        token="preview",
    )

    pdf_bytes = render_certificate_pdf(attendee=preview, event=event, template=t)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'inline; filename="certificate-preview.pdf"',
            "Cache-Control": "no-store, max-age=0",
            "Pragma": "no-cache",
        },
    )
