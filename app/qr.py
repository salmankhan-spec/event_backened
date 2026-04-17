from __future__ import annotations

import io
import re
import uuid

import qrcode


def build_qr_payload(event_id: uuid.UUID, token: str) -> str:
    return f"ev:{event_id};tok:{token}"


_PAYLOAD_RE = re.compile(r"ev:(?P<event>[0-9a-fA-F-]{36});tok:(?P<tok>[A-Za-z0-9_-]{16,64})")


def parse_qr_payload(payload: str) -> tuple[uuid.UUID | None, str | None]:
    payload = (payload or "").strip()
    match = _PAYLOAD_RE.search(payload)
    if not match:
        return None, None
    try:
        return uuid.UUID(match.group("event")), match.group("tok")
    except ValueError:
        return None, None


def make_qr_png_bytes(payload: str) -> bytes:
    qr = qrcode.QRCode(border=2, box_size=8)
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

