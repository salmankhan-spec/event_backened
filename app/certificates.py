from __future__ import annotations

import io
import logging
import re
import urllib.request
from datetime import datetime, timezone

from PIL import Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import cm, inch
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from app.models import Attendee, CertificateTemplate, Event


logger = logging.getLogger(__name__)


def _safe_date(dt: datetime | None) -> str:
    if not dt:
        return datetime.now(timezone.utc).date().isoformat()
    return dt.date().isoformat()


def _wrap_text(text: str, *, font_name: str, font_size: int, max_width: float) -> list[str]:
    words = (text or "").split()
    if not words:
        return []

    lines: list[str] = []
    current: list[str] = []

    for word in words:
        candidate = (" ".join(current + [word])).strip()
        if stringWidth(candidate, font_name, font_size) <= max_width or not current:
            current.append(word)
            continue
        lines.append(" ".join(current))
        current = [word]

    if current:
        lines.append(" ".join(current))
    return lines


_DATA_URL_RE = re.compile(r"^data:(?P<mime>image/[a-zA-Z0-9.+-]+);base64,(?P<data>[A-Za-z0-9+/=\n\r]+)$")


def _to_png_reader(raw_bytes: bytes) -> ImageReader | None:
    try:
        img = Image.open(io.BytesIO(raw_bytes))
        img.load()
        img = img.convert("RGBA")
        # Lightly constrain size to keep PDFs small.
        max_side = 1200
        if max(img.size) > max_side:
            img.thumbnail((max_side, max_side))
        out = io.BytesIO()
        img.save(out, format="PNG", optimize=True)
        out.seek(0)
        return ImageReader(out)
    except Exception as e:
        logger.info("Certificate image decode failed: %s", e)
        return None


def _try_load_image(url: str | None) -> ImageReader | None:
    if not url:
        return None
    url = url.strip()

    data_match = _DATA_URL_RE.match(url)
    if data_match:
        try:
            import base64

            raw = base64.b64decode(data_match.group("data"))
            return _to_png_reader(raw)
        except Exception as e:
            logger.info("Certificate data: URL decode failed: %s", e)
            return None

    if not url.startswith(("http://", "https://")):
        return None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "event-platform/1.0"})
        with urllib.request.urlopen(req, timeout=3) as resp:
            data = resp.read(3_000_000)  # cap 3MB
        return _to_png_reader(data)
    except Exception as e:
        logger.info("Certificate image download failed for %s: %s", url, e)
        return None


def render_certificate_pdf(*, attendee: Attendee, event: Event, template: CertificateTemplate) -> bytes:
    buf = io.BytesIO()
    page_size = landscape(A4)
    c = canvas.Canvas(buf, pagesize=page_size)
    width, height = page_size

    bg = template.background_hex or "#FFFFFF"
    c.setFillColor(bg)
    c.rect(0, 0, width, height, fill=1, stroke=0)

    # Frame (professional double border)
    outer_pad = 0.8 * cm
    inner_pad = 1.4 * cm
    c.setStrokeColor(colors.HexColor("#0b1220"))
    c.setLineWidth(2)
    c.rect(outer_pad, outer_pad, width - 2 * outer_pad, height - 2 * outer_pad, fill=0, stroke=1)
    c.setStrokeColor(colors.HexColor("#caa24d"))
    c.setLineWidth(1)
    c.rect(inner_pad, inner_pad, width - 2 * inner_pad, height - 2 * inner_pad, fill=0, stroke=1)

    # Header band
    c.setFillColor(colors.HexColor("#0b1220"))
    c.rect(inner_pad, height - inner_pad - 1.6 * cm, width - 2 * inner_pad, 1.6 * cm, fill=1, stroke=0)

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 22)
    c.drawCentredString(width / 2, height - inner_pad - 1.05 * cm, (template.title or "").strip() or "Certificate")

    # Optional logo
    logo = _try_load_image(template.logo_url)
    if logo:
        try:
            c.drawImage(
                logo,
                inner_pad + 0.2 * cm,
                height - inner_pad - 1.45 * cm,
                width=2.1 * cm,
                height=1.1 * cm,
                preserveAspectRatio=True,
                mask="auto",
            )
        except Exception:
            pass

    c.setStrokeColor(colors.HexColor("#caa24d"))
    c.setLineWidth(1)
    c.line(
        inner_pad + 1.0 * cm,
        height - inner_pad - 2.3 * cm,
        width - inner_pad - 1.0 * cm,
        height - inner_pad - 2.3 * cm,
    )

    # Recipient name
    c.setFillColor(colors.HexColor("#0b1220"))
    c.setFont("Helvetica-Bold", 30)
    c.drawCentredString(width / 2, height / 2 + 1.0 * cm, attendee.name)

    c.setFont("Helvetica-Oblique", 15)
    c.setFillColor(colors.HexColor("#1f2937"))
    c.drawCentredString(width / 2, height / 2 + 0.2 * cm, "is hereby recognized for participation in")

    body = (template.body or "").strip().format(
        name=attendee.name,
        email=attendee.email,
        event_title=event.title,
        date=_safe_date(event.ends_at or event.starts_at),
        organization=attendee.organization or "",
    )
    max_body_width = width - 2 * (inner_pad + 1.2 * cm)
    c.setFont("Helvetica", 13)
    c.setFillColor(colors.HexColor("#0f172a"))
    lines: list[str] = []
    for paragraph in body.splitlines():
        paragraph = paragraph.strip()
        if not paragraph:
            lines.append("")
            continue
        lines.extend(_wrap_text(paragraph, font_name="Helvetica", font_size=13, max_width=max_body_width))
    if not lines:
        lines = _wrap_text(body, font_name="Helvetica", font_size=13, max_width=max_body_width)

    start_y = height / 2 - 1.0 * cm
    leading = 18
    for i, line in enumerate(lines[:8]):
        y = start_y - i * leading
        c.drawCentredString(width / 2, y, line)

    # Footer
    footer_y = inner_pad + 2.2 * cm
    c.setStrokeColor(colors.HexColor("#e2e8f0"))
    c.setLineWidth(1)
    c.line(inner_pad + 1.0 * cm, footer_y + 1.2 * cm, width - inner_pad - 1.0 * cm, footer_y + 1.2 * cm)

    issued_by = (template.issuer_name or "").strip() or "Organizer"
    issued_on = _safe_date(event.ends_at or event.starts_at)

    c.setFillColor(colors.HexColor("#334155"))
    c.setFont("Helvetica", 11)
    c.drawString(inner_pad + 1.0 * cm, footer_y + 0.6 * cm, f"Issued by: {issued_by}")
    c.drawRightString(width - inner_pad - 1.0 * cm, footer_y + 0.6 * cm, f"Date: {issued_on}")

    sig = _try_load_image(template.signature_url)
    if sig:
        try:
            c.drawImage(
                sig,
                width - inner_pad - 6.0 * cm,
                footer_y - 0.2 * cm,
                width=5.0 * cm,
                height=1.5 * cm,
                preserveAspectRatio=True,
                mask="auto",
            )
            c.setFont("Helvetica", 9)
            c.setFillColor(colors.HexColor("#64748b"))
            c.drawRightString(width - inner_pad - 1.0 * cm, footer_y - 0.4 * cm, "Signature")
        except Exception:
            pass

    c.showPage()
    c.save()
    return buf.getvalue()
