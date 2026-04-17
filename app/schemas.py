from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


class EventCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    location: str | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None


class EventOut(BaseModel):
    id: uuid.UUID
    title: str
    description: str | None
    location: str | None
    starts_at: datetime | None
    ends_at: datetime | None
    is_closed: bool


class AttendeeRegister(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    phone: str | None = None
    organization: str | None = None


class AttendeeOut(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    name: str
    email: EmailStr
    phone: str | None
    organization: str | None
    checked_in_at: datetime | None
    checked_out_at: datetime | None
    certificate_sent_at: datetime | None
    created_at: datetime


class RegisterResponse(BaseModel):
    attendee: AttendeeOut
    qr_payload: str


class ScanRequest(BaseModel):
    payload: str
    action: str = Field(pattern="^(checkin|checkout)$")


class ScanResponse(BaseModel):
    attendee: AttendeeOut
    status: str


class AttendanceRequest(BaseModel):
    event_id: uuid.UUID
    action: str = Field(pattern="^(checkin|checkout)$")
    name: str | None = None
    email: EmailStr
    phone: str | None = None
    organization: str | None = None


class AttendanceResponse(BaseModel):
    attendee: AttendeeOut
    status: str
    token: str


class TemplateUpsert(BaseModel):
    title: str | None = None
    body: str | None = None
    issuer_name: str | None = None
    background_hex: str | None = Field(default=None, pattern="^#[0-9A-Fa-f]{6}$")
    logo_url: str | None = None
    signature_url: str | None = None


class TemplateOut(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    title: str
    body: str
    issuer_name: str | None
    background_hex: str
    logo_url: str | None
    signature_url: str | None
    updated_at: datetime
