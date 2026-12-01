"""
app/email_service.py

Sends the password reset e-mail.

With SMTP_HOST set it sends a real e-mail. Without it (normal in development)
the reset link is written to the server log, so the whole flow can be tried
without an e-mail account.
"""

import logging
import smtplib
from email.message import EmailMessage

from app.config import settings

logger = logging.getLogger("datalens.email")


def _build_message(to_email, name, link, minutes):
    message = EmailMessage()
    message["Subject"] = "Reset your DataLens password"
    message["From"] = settings.smtp_from
    message["To"] = to_email
    message.set_content(
        f"Hi {name},\n\n"
        "We received a request to reset your DataLens password.\n"
        f"Open this link within {minutes} minutes to choose a new one:\n\n"
        f"{link}\n\n"
        "If you did not ask for this, you can ignore this e-mail. "
        "Your password will not change.\n"
    )
    return message


def send_password_reset_email(to_email, name, link):
    """Never raises. A failure is logged and the user can simply try again."""
    if not settings.smtp_host:
        logger.warning("DEV MODE (no SMTP_HOST). Password reset link for %s: %s", to_email, link)
        return

    try:
        message = _build_message(to_email, name, link, settings.reset_token_minutes)
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            if settings.smtp_starttls:
                server.starttls()
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(message)
    except Exception:
        logger.exception("Could not send the password reset e-mail to %s", to_email)
