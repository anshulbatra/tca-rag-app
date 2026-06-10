"""
Email delivery for TCA reports.

Mock by default (EMAIL_MOCK=true): renders a preview instead of sending — safe for
demos, no credentials needed. Set EMAIL_MOCK=false with SMTP_* env vars to send for
real via SMTP (STARTTLS).
"""

from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage
from typing import Any

EMAIL_MOCK = os.getenv("EMAIL_MOCK", "true").lower() == "true"


def send_email(recipient: str, subject: str, body: str) -> dict[str, Any]:
    """Send (or mock) an email. Returns a status dict describing what happened."""
    if not recipient or "@" not in recipient:
        return {"status": "error", "detail": f"Invalid recipient: {recipient!r}"}

    if EMAIL_MOCK:
        preview = body if len(body) <= 1500 else body[:1500] + "\n…(truncated preview)"
        return {
            "status": "mocked",
            "detail": "EMAIL_MOCK=true — not sent. Set EMAIL_MOCK=false to send.",
            "recipient": recipient,
            "subject": subject,
            "preview": preview,
        }

    msg = EmailMessage()
    msg["From"] = os.getenv("EMAIL_FROM", os.getenv("SMTP_USER", "tca-bot@example.com"))
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.set_content(body)

    host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    port = int(os.getenv("SMTP_PORT", "587"))
    user = os.getenv("SMTP_USER")
    password = os.getenv("SMTP_PASSWORD")
    try:
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.starttls()
            if user and password:
                server.login(user, password)
            server.send_message(msg)
        return {"status": "sent", "recipient": recipient, "subject": subject}
    except Exception as exc:  # surface as data, not an exception, for the tool layer
        return {"status": "error", "detail": f"{type(exc).__name__}: {exc}"}
