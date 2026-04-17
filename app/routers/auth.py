from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.security import create_access_token
from app.settings import settings

router = APIRouter()


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


@router.post("/auth/login", response_model=LoginResponse)
async def login(payload: LoginRequest) -> LoginResponse:
    if payload.username != settings.organizer_username or payload.password != settings.organizer_password:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    expires_in = 60 * 60 * 12
    token = create_access_token(subject=payload.username, expires_in_seconds=expires_in)
    return LoginResponse(access_token=token, expires_in=expires_in)

