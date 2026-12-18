"""Trimiterea emailurilor (IP-18).

Cu SMTP_HOST setat se trimite prin SMTP (in Docker: Mailpit, in productie serverul USV).
Fara SMTP_HOST emailul doar se scrie in log, ca aplicatia sa mearga si local fara server.
"""

import logging
import smtplib
from email.message import EmailMessage

from app.core.config import Settings, get_settings

log = logging.getLogger("campus.email")


def send_email(to: str, subject: str, body: str, settings: Settings | None = None) -> None:
    """Trimite un email text. Ridica exceptia SMTP daca trimiterea esueaza."""
    settings = settings or get_settings()
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)

    if not settings.smtp_host:
        log.info("Email (fara SMTP) catre %s: %s\n%s", to, subject, body)
        return
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as smtp:
        if settings.smtp_starttls:
            smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(message)
