from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.certificates import render_certificate_pdf
from app.db import get_session
from app.deps import Actor, require_organizer, require_organizer_or_super_admin
from app.emailing import send_email, smtp_enabled
from app.models import Attendee, CertificateTemplate, Event
from app.schemas import EventCreate, EventOut

router = APIRouter()


@router.post("/admin/events", response_model=EventOut)
async def create_event(
    payload: EventCreate,
    actor: Actor = Depends(require_organizer),
    session: AsyncSession = Depends(get_session),
) -> Event:
    event = Event(
        organizer_id=actor.id,
        title=payload.title,
        description=payload.description,
        location=payload.location,
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
        is_closed=False,
    )
    session.add(event)
    await session.commit()
    await session.refresh(event)
    return event


@router.get("/admin/events", response_model=list[EventOut])
async def list_events(
    actor: Actor = Depends(require_organizer_or_super_admin),
    session: AsyncSession = Depends(get_session),
) -> list[Event]:
    q = select(Event).order_by(Event.created_at.desc())
    if actor.is_organizer:
        q = q.where(Event.organizer_id == actor.id)
    rows = await session.execute(q)
    return list(rows.scalars().all())


@router.get("/events/{event_id}", response_model=EventOut)
async def get_event(event_id: uuid.UUID, session: AsyncSession = Depends(get_session)) -> Event:
    event = await session.get(Event, event_id)
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    return event


@router.post("/admin/events/{event_id}/close")
async def close_event(
    event_id: uuid.UUID,
    background: BackgroundTasks,
    actor: Actor = Depends(require_organizer_or_super_admin),
    session: AsyncSession = Depends(get_session),
) -> dict[str, int | str]:
    event = await session.get(Event, event_id)
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    if actor.is_organizer and event.organizer_id != actor.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    if event.is_closed:
        return {"status": "already_closed", "queued": 0}

    event.is_closed = True
    await session.commit()

    template = (
        await session.execute(select(CertificateTemplate).where(CertificateTemplate.event_id == event_id))
    ).scalar_one_or_none()
    if not template:
        template = CertificateTemplate(event_id=event_id)
        session.add(template)
        await session.commit()
        await session.refresh(template)

    attendees = (
        await session.execute(
            select(Attendee).where(Attendee.event_id == event_id, Attendee.checked_in_at.is_not(None))
        )
    ).scalars().all()

    queued = 0
    for attendee in attendees:
        if attendee.certificate_sent_at:
            continue

        pdf_bytes = render_certificate_pdf(attendee=attendee, event=event, template=template)
        if smtp_enabled():
            background.add_task(
                send_email,
                to_email=attendee.email,
                subject=f"Your certificate for {event.title}",
                body_text="Attached is your participation certificate.",
                attachments=[("certificate.pdf", pdf_bytes, "application/pdf")],
            )
            attendee.certificate_sent_at = datetime.now(timezone.utc)
            queued += 1

    await session.commit()
    return {"status": "closed", "queued": queued}
