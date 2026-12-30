"""Sends password links. The demo catches them in Mailpit, so nothing leaves the machine."""

import logging
import smtplib
import ssl
from email.message import EmailMessage
from typing import Literal

from prior_auth.config import Settings

log = logging.getLogger(__name__)

WORDS = {
    "invite": (
        "Set up your Prior Authorization account",
        "Your clinic created a Prior Authorization account for you.",
        "24 hours",
    ),
    "reset": (
        "Reset your Prior Authorization password",
        "We received a request to reset your Prior Authorization password.",
        "30 minutes",
    ),
}


def send_password_link(
    settings: Settings, email: str, purpose: Literal["invite", "reset"], token: str
) -> bool:
    """False when the mail service did not take it."""
    subject, reason, lasts = WORDS[purpose]
    message = EmailMessage()
    message["Subject"], message["From"], message["To"] = subject, settings.mail_from, email
    # After the # so the token never reaches a server log.
    link = f"{settings.site_url}/set-password#{token}"
    message.set_content(
        f"{reason}\n\nOpen this link to choose a password. It works once, for {lasts}:\n{link}\n\n"
        "If you did not expect this, ignore this email and tell your administrator.\n"
    )
    try:
        with smtplib.SMTP(settings.mail_host, settings.mail_port, timeout=10) as server:
            if settings.mail_tls:
                server.starttls(context=ssl.create_default_context())
            server.send_message(message)
    except (OSError, smtplib.SMTPException) as error:
        # The full error can quote the person's email address.
        log.error("Password link could not be sent: %s", type(error).__name__)
        return False
    return True
