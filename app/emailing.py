from __future__ import annotations

import smtplib
from email.message import EmailMessage

from app.settings import settings


def _smtp_configured() -> bool:
    return bool(settings.smtp_host and settings.smtp_from)


def smtp_enabled() -> bool:
    return _smtp_configured()


def send_email(
    *,
    to_email: str,
    subject: str,
    body_text: str,
    attachments: list[tuple[str, bytes, str]] | None = None,
) -> None:
    if not _smtp_configured():
        return

    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to_email
    msg["Subject"] = subject
    msg.set_content(body_text)

    for filename, data, mime in (attachments or []):
        maintype, subtype = mime.split("/", 1)
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)

    if settings.smtp_use_tls:
        server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
        server.starttls()
    else:
        server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)

    try:
        if settings.smtp_username and settings.smtp_password:
            server.login(settings.smtp_username, settings.smtp_password)
        server.send_message(msg)
    finally:
        server.quit()
