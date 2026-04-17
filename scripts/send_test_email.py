from __future__ import annotations

import argparse
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description="Send a test email using backend SMTP settings (.env).")
    parser.add_argument("--to", required=True, help="Recipient email address")
    parser.add_argument("--subject", default="Test Email", help="Email subject")
    parser.add_argument("--body", default="Hello from Event Platform backend.", help="Plain-text body")
    args = parser.parse_args()

    # Allow running from repo root: `python3 backened/scripts/send_test_email.py ...`
    sys.path.insert(0, "backened")

    from app.emailing import send_email, smtp_enabled  # noqa: PLC0415
    from app.settings import settings  # noqa: PLC0415

    if not smtp_enabled():
        print("SMTP is not enabled. Set SMTP_HOST + SMTP_FROM/EMAIL_FROM in backened/.env")
        print(f"Loaded SMTP_HOST={settings.smtp_host!r} SMTP_FROM={settings.smtp_from!r}")
        return 2
    if settings.smtp_username and not settings.smtp_password:
        print("SMTP username is set but SMTP_PASSWORD is empty. Add your provider password/API key in backened/.env")
        return 2

    send_email(to_email=args.to, subject=args.subject, body_text=args.body)
    print(f"Sent email to {args.to} via {settings.smtp_host}:{settings.smtp_port} from {settings.smtp_from}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
