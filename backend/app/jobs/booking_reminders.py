"""Reminder cu 2 ore inainte de fiecare rezervare activa (IP-62).

Creeaza o notificare BookingReminder o singura data per rezervare; emailul il trimite
app.jobs.send_notifications. Rulare manuala: python -m app.jobs.booking_reminders
"""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import now
from app.models.lobby import Notification, NotificationType
from app.models.reservation import ACTIVE_STATUSES, Reservation

REMINDER_BEFORE = timedelta(hours=2)


def create_reminders(db: Session) -> int:
    current = now()
    already_reminded = select(Notification.booking_id).where(
        Notification.type == NotificationType.BOOKING_REMINDER,
        Notification.booking_id.is_not(None),
    )
    reservations = db.scalars(
        select(Reservation).where(
            Reservation.status.in_(ACTIVE_STATUSES),
            Reservation.start_time > current,
            Reservation.start_time <= current + REMINDER_BEFORE,
            Reservation.id.not_in(already_reminded),
        )
    ).all()
    for reservation in reservations:
        db.add(
            Notification(
                user_id=reservation.user_id,
                booking_id=reservation.id,
                type=NotificationType.BOOKING_REMINDER,
            )
        )
    db.commit()
    return len(reservations)


if __name__ == "__main__":
    from app.db.session import SessionLocal

    with SessionLocal() as session:
        print(f"Remindere create: {create_reminders(session)}")
