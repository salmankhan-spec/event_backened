from __future__ import annotations

from datetime import datetime, timedelta, timezone
import secrets

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.deps import Actor, require_organizer, require_super_admin
from app.emailing import send_email, smtp_enabled
from app.models import LoginOtp, User
from app.security import create_access_token, hash_otp, hash_password, verify_password
from app.settings import settings

router = APIRouter()


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    role: str
    first_login: bool = False


class SuperAdminLoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1)


@router.post("/auth/superadmin/login", response_model=TokenResponse)
async def super_admin_login(payload: SuperAdminLoginRequest, session: AsyncSession = Depends(get_session)) -> TokenResponse:
    email = str(payload.email).lower()
    user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if not user or not user.is_active or user.role != "super_admin" or not user.password_hash:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    expires_in = 60 * 60 * 12
    token = create_access_token(payload={"sub": str(user.id), "role": user.role}, expires_in_seconds=expires_in)
    return TokenResponse(access_token=token, expires_in=expires_in, role=user.role, first_login=bool(user.first_login))


class ChangePasswordRequest(BaseModel):
    old_password: str = Field(min_length=1)
    new_password: str = Field(min_length=8, max_length=128)


@router.post("/auth/superadmin/change-password", response_model=dict)
async def super_admin_change_password(
    payload: ChangePasswordRequest,
    actor: Actor = Depends(require_super_admin),
    session: AsyncSession = Depends(get_session),
) -> dict[str, str]:
    user = actor.user
    if not user.password_hash or not verify_password(payload.old_password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    user.password_hash = hash_password(payload.new_password)
    user.first_login = False
    await session.commit()
    return {"status": "ok"}


class OrganizerRequestOtp(BaseModel):
    email: EmailStr


class OrganizerRequestOtpResponse(BaseModel):
    status: str
    otp_sent: bool
    dev_otp: str | None = None
    reason: str | None = None
    smtp_enabled: bool | None = None


@router.post("/auth/organizer/request-otp", response_model=OrganizerRequestOtpResponse)
async def organizer_request_otp(
    payload: OrganizerRequestOtp, background: BackgroundTasks, session: AsyncSession = Depends(get_session)
) -> OrganizerRequestOtpResponse:
    email = str(payload.email).lower()
    user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if not user or user.role != "organizer":
        # In prod, avoid leaking which emails exist. In dev, help testers.
        if settings.environment == "dev":
            return OrganizerRequestOtpResponse(status="not_registered", otp_sent=False, reason="Organizer not registered")
        return OrganizerRequestOtpResponse(status="ok", otp_sent=True)

    if not user.is_active:
        if settings.environment == "dev":
            return OrganizerRequestOtpResponse(status="inactive", otp_sent=False, reason="Organizer is deactivated")
        return OrganizerRequestOtpResponse(status="ok", otp_sent=True)

    otp_code = f"{secrets.randbelow(1_000_000):06d}"
    otp_subject = f"{settings.app_name}: Login OTP"
    otp_text = f"Your OTP is: {otp_code}\n\nThis code expires in 10 minutes."
    otp_html = f"""
<!doctype html>
<html>
  <body style="margin:0;background:#f6f7fb;font-family:system-ui,-apple-system,Segoe UI,Roboto,Arial,sans-serif;color:#111827;">
    <div style="max-width:560px;margin:0 auto;padding:24px;">
      <div style="background:#ffffff;border:1px solid #e5e7eb;border-radius:14px;overflow:hidden;">
        <div style="padding:18px 20px;background:linear-gradient(135deg,#111827,#1f2937);color:#ffffff;">
          <div style="font-size:14px;opacity:.9;">{settings.app_name}</div>
          <div style="font-size:18px;font-weight:700;margin-top:2px;">Organizer Login</div>
        </div>
        <div style="padding:20px;">
          <div style="font-size:14px;color:#374151;line-height:1.5;">
            Use this one-time password (OTP) to sign in:
          </div>
          <div style="margin:16px 0;padding:14px 16px;border:1px dashed #c7d2fe;background:#eef2ff;border-radius:12px;text-align:center;">
            <div style="letter-spacing:6px;font-size:28px;font-weight:800;color:#111827;">{otp_code}</div>
          </div>
          <div style="font-size:13px;color:#6b7280;line-height:1.5;">
            This OTP expires in <b>10 minutes</b>. If you did not request this, you can safely ignore this email.
          </div>
          <div style="margin-top:18px;font-size:12px;color:#9ca3af;">
            Do not share your OTP with anyone.
          </div>
        </div>
      </div>
      <div style="text-align:center;font-size:12px;color:#9ca3af;margin-top:14px;">
        Sent by {settings.app_name}
      </div>
    </div>
  </body>
</html>
""".strip()
    otp = LoginOtp(
        user_id=user.id,
        otp_hash=hash_otp(otp_code=otp_code, user_id=str(user.id)),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
        consumed_at=None,
    )
    session.add(otp)
    await session.commit()

    if smtp_enabled():
        if settings.environment == "dev":
            # In dev, send inline so we can surface SMTP errors to the caller.
            try:
                send_email(
                    to_email=user.email,
                    subject=otp_subject,
                    body_text=otp_text,
                    body_html=otp_html,
                )
            except Exception as e:
                return OrganizerRequestOtpResponse(
                    status="smtp_error",
                    otp_sent=False,
                    reason=f"SMTP send failed: {type(e).__name__}",
                    smtp_enabled=True,
                )
            return OrganizerRequestOtpResponse(status="ok", otp_sent=True, smtp_enabled=True)

        background.add_task(
            send_email,
            to_email=user.email,
            subject=otp_subject,
            body_text=otp_text,
            body_html=otp_html,
        )
        return OrganizerRequestOtpResponse(status="ok", otp_sent=True, smtp_enabled=True)

    # Local/dev fallback so teams can test without SMTP.
    dev_otp = otp_code if settings.environment == "dev" else None
    return OrganizerRequestOtpResponse(status="ok", otp_sent=True, dev_otp=dev_otp, smtp_enabled=False)


class OrganizerVerifyOtp(BaseModel):
    email: EmailStr
    otp: str = Field(min_length=4, max_length=12)


@router.post("/auth/organizer/verify-otp", response_model=TokenResponse)
async def organizer_verify_otp(payload: OrganizerVerifyOtp, session: AsyncSession = Depends(get_session)) -> TokenResponse:
    email = str(payload.email).lower()
    user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if not user or not user.is_active or user.role != "organizer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid OTP")

    rows = await session.execute(
        select(LoginOtp)
        .where(LoginOtp.user_id == user.id, LoginOtp.consumed_at.is_(None))
        .order_by(LoginOtp.created_at.desc())
        .limit(1)
    )
    otp = rows.scalar_one_or_none()
    if not otp:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid OTP")

    now = datetime.now(timezone.utc)
    if otp.expires_at <= now:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="OTP expired")

    expected = hash_otp(otp_code=payload.otp.strip(), user_id=str(user.id))
    if expected != otp.otp_hash:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid OTP")

    otp.consumed_at = now
    await session.commit()

    expires_in = 60 * 60 * 12
    token = create_access_token(payload={"sub": str(user.id), "role": user.role}, expires_in_seconds=expires_in)
    return TokenResponse(access_token=token, expires_in=expires_in, role=user.role, first_login=bool(user.first_login))


class OrganizerSetPasswordRequest(BaseModel):
    new_password: str = Field(min_length=8, max_length=128)


@router.post("/auth/organizer/set-password", response_model=dict)
async def organizer_set_password(
    payload: OrganizerSetPasswordRequest,
    actor: Actor = Depends(require_organizer),
    session: AsyncSession = Depends(get_session),
) -> dict[str, str]:
    user = actor.user
    user.password_hash = hash_password(payload.new_password)
    user.first_login = False
    await session.commit()
    return {"status": "ok"}


class OrganizerPasswordLoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)


@router.post("/auth/organizer/login", response_model=TokenResponse)
async def organizer_password_login(
    payload: OrganizerPasswordLoginRequest, session: AsyncSession = Depends(get_session)
) -> TokenResponse:
    email = str(payload.email).lower()
    user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if not user or not user.is_active or user.role != "organizer" or not user.password_hash:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    expires_in = 60 * 60 * 12
    token = create_access_token(payload={"sub": str(user.id), "role": user.role}, expires_in_seconds=expires_in)
    return TokenResponse(access_token=token, expires_in=expires_in, role=user.role, first_login=False)


# Backwards-compat: older clients used POST /auth/login (username/password).
class LegacyLoginRequest(BaseModel):
    username: str
    password: str


@router.post("/auth/login", response_model=TokenResponse)
async def legacy_login(payload: LegacyLoginRequest, session: AsyncSession = Depends(get_session)) -> TokenResponse:
    # Treat username as email and authenticate only super-admin.
    req = SuperAdminLoginRequest(email=payload.username, password=payload.password)
    return await super_admin_login(req, session=session)
