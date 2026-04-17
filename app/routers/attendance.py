from __future__ import annotations

from datetime import datetime, timezone
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.certificates import render_certificate_pdf
from app.db import get_session
from app.emailing import send_email, smtp_enabled
from app.models import Attendee, CertificateTemplate, Event
from app.schemas import AttendanceRequest, AttendanceResponse, AttendeeOut

router = APIRouter()


def _to_attendee_out(a: Attendee) -> AttendeeOut:
    return AttendeeOut(
        id=a.id,
        event_id=a.event_id,
        name=a.name,
        email=a.email,
        phone=a.phone,
        organization=a.organization,
        checked_in_at=a.checked_in_at,
        checked_out_at=a.checked_out_at,
        certificate_sent_at=a.certificate_sent_at,
        created_at=a.created_at,
    )


@router.post("/attendance", response_model=AttendanceResponse)
async def mark_attendance(
    payload: AttendanceRequest,
    background: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
) -> AttendanceResponse:
    event = await session.get(Event, payload.event_id)
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")

    email = str(payload.email).lower()
    attendee = (
        await session.execute(select(Attendee).where(Attendee.event_id == payload.event_id, Attendee.email == email))
    ).scalar_one_or_none()

    now = datetime.now(timezone.utc)

    if payload.action == "checkin":
        if event.is_closed:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Event is closed")

        if attendee and attendee.checked_in_at:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Already checked in")

        if not attendee:
            if not payload.name:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Name is required")
            attendee = Attendee(
                event_id=payload.event_id,
                name=payload.name,
                email=email,
                phone=payload.phone,
                organization=payload.organization,
                token=uuid.uuid4().hex,
            )
            session.add(attendee)
            try:
                await session.commit()
            except IntegrityError:
                await session.rollback()
                attendee = (
                    await session.execute(
                        select(Attendee).where(Attendee.event_id == payload.event_id, Attendee.email == email)
                    )
                ).scalar_one()
            await session.refresh(attendee)

        attendee.checked_in_at = now
        if payload.name:
            attendee.name = payload.name
        if payload.phone is not None:
            attendee.phone = payload.phone
        if payload.organization is not None:
            attendee.organization = payload.organization
        await session.commit()
        await session.refresh(attendee)

        return AttendanceResponse(attendee=_to_attendee_out(attendee), status="checked_in", token=attendee.token)

    # checkout
    if not attendee:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Registration not found for this email")
    if not attendee.checked_in_at:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot check out before check-in")
    if attendee.checked_out_at:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Already checked out")

    attendee.checked_out_at = now
    await session.commit()
    await session.refresh(attendee)

    template = (
        await session.execute(select(CertificateTemplate).where(CertificateTemplate.event_id == payload.event_id))
    ).scalar_one_or_none()
    if not template:
        template = CertificateTemplate(event_id=payload.event_id)
        session.add(template)
        await session.commit()
        await session.refresh(template)

    if smtp_enabled() and not attendee.certificate_sent_at:
        pdf_bytes = render_certificate_pdf(attendee=attendee, event=event, template=template)
        background.add_task(
            send_email,
            to_email=attendee.email,
            subject=f"Your certificate for {event.title}",
            body_text="Attached is your participation certificate.",
            attachments=[("certificate.pdf", pdf_bytes, "application/pdf")],
        )
        attendee.certificate_sent_at = now
        await session.commit()

    return AttendanceResponse(attendee=_to_attendee_out(attendee), status="checked_out", token=attendee.token)
