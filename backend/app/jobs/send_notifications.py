"""Trimite pe email notificarile netrimise din tabela notifications (IP-18).

Tabela e un "outbox": serviciile doar adauga randuri, iar jobul de aici le trimite si le
marcheaza is_sent. Daca SMTP-ul pica, notificarea ramane netrimisa si se reincearca la
rularea urmatoare. Rulare manuala: python -m app.jobs.send_notifications
"""

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import as_utc, now
from app.core.config import get_settings
from app.models.lobby import Notification
from app.models.reservation import Reservation
from app.models.user import User
from app.services.email_service import send_email
from app.services.notification_templates import render

log = logging.getLogger("campus.notifications")
BATCH_SIZE = 50


def send_pending(db: Session, batch_size: int = BATCH_SIZE) -> int:
    settings = get_settings()
    pending = db.scalars(
        select(Notification)
        .where(Notification.is_sent.is_(False))
        .order_by(Notification.id)
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    ).all()
    sent = 0
    for notification in pending:
        user = db.get(User, notification.user_id)
        reservation = (
            db.get(Reservation, notification.booking_id) if notification.booking_id else None
        )
        if reservation is not None and as_utc(reservation.end_time) <= now():
            # rezervarea s-a terminat: emailul nu mai e util (ex. scheduler oprit o perioada)
            notification.is_sent = True
            continue
        subject, body = render(notification, user, reservation, settings.app_url)
        try:
            send_email(user.email, subject, body, settings)
        except Exception:  # noqa: BLE001 - orice eroare SMTP: reincercam la urmatoarea rulare
            log.exception("Emailul pentru notificarea %s nu s-a trimis", notification.id)
            continue
        notification.is_sent = True
        notification.sent_at = now()
        sent += 1
    db.commit()
    return sent


if __name__ == "__main__":
    from app.db.session import SessionLocal

    with SessionLocal() as session:
        print(f"Emailuri trimise: {send_pending(session)}")
