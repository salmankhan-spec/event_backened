from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.certificates import render_certificate_pdf
from app.db import get_session
from app.deps import Actor, require_organizer_or_super_admin
from app.emailing import send_email, smtp_enabled
from app.models import Attendee, CertificateTemplate, Event
from app.qr import build_qr_payload, make_qr_png_bytes, parse_qr_payload
from app.schemas import (
    AttendeeOut,
    AttendeeRegister,
    RegisterResponse,
    ScanRequest,
    ScanResponse,
)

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


async def _get_event_for_admin(event_id: uuid.UUID, actor: Actor, session: AsyncSession) -> Event:
    event = await session.get(Event, event_id)
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    if actor.is_organizer and event.organizer_id != actor.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    return event


@router.post("/events/{event_id}/register", response_model=RegisterResponse)
async def register(
    event_id: uuid.UUID,
    payload: AttendeeRegister,
    background: BackgroundTasks,
    session: AsyncSession = Depends(get_session),
) -> RegisterResponse:
    event = await session.get(Event, event_id)
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Event not found")
    if event.is_closed:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Event is closed")

    token = uuid.uuid4().hex
    attendee = Attendee(
        event_id=event_id,
        name=payload.name,
        email=str(payload.email).lower(),
        phone=payload.phone,
        organization=payload.organization,
        token=token,
    )
    session.add(attendee)
    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered for this event")
    await session.refresh(attendee)

    qr_payload = build_qr_payload(event_id, token)
    qr_png = make_qr_png_bytes(qr_payload)
    if smtp_enabled():
        background.add_task(
            send_email,
            to_email=attendee.email,
            subject=f"Registration confirmed: {event.title}",
            body_text="Thanks for registering. Your QR code is attached. Please show it at check-in.",
            attachments=[("qr.png", qr_png, "image/png")],
        )

    return RegisterResponse(attendee=_to_attendee_out(attendee), qr_payload=qr_payload)


@router.get("/admin/events/{event_id}/attendees", response_model=list[AttendeeOut])
async def list_attendees(
    event_id: uuid.UUID,
    actor: Actor = Depends(require_organizer_or_super_admin),
    session: AsyncSession = Depends(get_session),
) -> list[AttendeeOut]:
    await _get_event_for_admin(event_id, actor, session)
    rows = await session.execute(select(Attendee).where(Attendee.event_id == event_id).order_by(Attendee.created_at))
    return [_to_attendee_out(a) for a in rows.scalars().all()]


@router.post("/admin/events/{event_id}/scan", response_model=ScanResponse)
async def scan_qr(
    event_id: uuid.UUID,
    payload: ScanRequest,
    background: BackgroundTasks,
    actor: Actor = Depends(require_organizer_or_super_admin),
    session: AsyncSession = Depends(get_session),
) -> ScanResponse:
    await _get_event_for_admin(event_id, actor, session)
    embedded_event_id, token = parse_qr_payload(payload.payload)
    if not token:
        token = payload.payload.strip()
        embedded_event_id = None

    if embedded_event_id and embedded_event_id != event_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="QR code does not belong to this event")

    attendee = (
        await session.execute(select(Attendee).where(Attendee.event_id == event_id, Attendee.token == token))
    ).scalar_one_or_none()
    if not attendee:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid QR code / attendee not found")

    now = datetime.now(timezone.utc)
    if payload.action == "checkin":
        if attendee.checked_in_at:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Already checked in")
        attendee.checked_in_at = now
        await session.commit()
        await session.refresh(attendee)
        return ScanResponse(attendee=_to_attendee_out(attendee), status="checked_in")

    if not attendee.checked_in_at:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Cannot check out before check-in")
    if attendee.checked_out_at:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Already checked out")

    attendee.checked_out_at = now
    await session.commit()
    await session.refresh(attendee)

    event = await session.get(Event, event_id)
    template = (
        await session.execute(select(CertificateTemplate).where(CertificateTemplate.event_id == event_id))
    ).scalar_one_or_none()
    if not template:
        template = CertificateTemplate(event_id=event_id)
        session.add(template)
        await session.commit()
        await session.refresh(template)

    if not attendee.certificate_sent_at:
        pdf_bytes = render_certificate_pdf(attendee=attendee, event=event, template=template)
        if smtp_enabled():
            background.add_task(
                send_email,
                to_email=attendee.email,
                subject=f"Your certificate for {event.title}",
                body_text="Attached is your participation certificate.",
                attachments=[("certificate.pdf", pdf_bytes, "application/pdf")],
            )
            attendee.certificate_sent_at = now
            await session.commit()

    return ScanResponse(attendee=_to_attendee_out(attendee), status="checked_out")


@router.get("/admin/attendees/{attendee_id}/certificate")
async def admin_certificate(
    attendee_id: uuid.UUID,
    actor: Actor = Depends(require_organizer_or_super_admin),
    session: AsyncSession = Depends(get_session),
):
    attendee = await session.get(Attendee, attendee_id)
    if not attendee:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attendee not found")
    event = await _get_event_for_admin(attendee.event_id, actor, session)
    template = (
        await session.execute(select(CertificateTemplate).where(CertificateTemplate.event_id == attendee.event_id))
    ).scalar_one_or_none()
    if not template:
        template = CertificateTemplate(event_id=attendee.event_id)
        session.add(template)
        await session.commit()
        await session.refresh(template)
    pdf_bytes = render_certificate_pdf(attendee=attendee, event=event, template=template)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'inline; filename="certificate.pdf"',
            "Cache-Control": "no-store, max-age=0",
            "Pragma": "no-cache",
        },
    )


@router.get("/certificates/{token}.pdf")
async def certificate_by_token(token: str, session: AsyncSession = Depends(get_session)):
    token = (token or "").strip()
    if not token:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Missing token")

    attendee = (await session.execute(select(Attendee).where(Attendee.token == token))).scalar_one_or_none()
    if not attendee:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invalid token")
    if not attendee.checked_in_at:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Attendance not marked")

    event = await session.get(Event, attendee.event_id)
    template = (
        await session.execute(select(CertificateTemplate).where(CertificateTemplate.event_id == attendee.event_id))
    ).scalar_one_or_none()
    if not template:
        template = CertificateTemplate(event_id=attendee.event_id)
        session.add(template)
        await session.commit()
        await session.refresh(template)

    pdf_bytes = render_certificate_pdf(attendee=attendee, event=event, template=template)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": 'inline; filename="certificate.pdf"',
            "Cache-Control": "no-store, max-age=0",
            "Pragma": "no-cache",
        },
    )


@router.post("/admin/attendees/{attendee_id}/certificate/dispatch")
async def dispatch_certificate(
    attendee_id: uuid.UUID,
    background: BackgroundTasks,
    actor: Actor = Depends(require_organizer_or_super_admin),
    session: AsyncSession = Depends(get_session),
) -> dict[str, str]:
    attendee = await session.get(Attendee, attendee_id)
    if not attendee:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attendee not found")
    if not attendee.checked_in_at:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Attendance not marked")

    event = await _get_event_for_admin(attendee.event_id, actor, session)
    template = (
        await session.execute(select(CertificateTemplate).where(CertificateTemplate.event_id == attendee.event_id))
    ).scalar_one_or_none()
    if not template:
        template = CertificateTemplate(event_id=attendee.event_id)
        session.add(template)
        await session.commit()
        await session.refresh(template)

    if smtp_enabled():
        pdf_bytes = render_certificate_pdf(attendee=attendee, event=event, template=template)
        background.add_task(
            send_email,
            to_email=attendee.email,
            subject=f"Your certificate for {event.title}",
            body_text="Attached is your participation certificate.",
            attachments=[("certificate.pdf", pdf_bytes, "application/pdf")],
        )

    attendee.certificate_sent_at = datetime.now(timezone.utc)
    await session.commit()
    return {"status": "dispatched" if smtp_enabled() else "generated"}
