"""Anunta organizatorii ale caror rezervari deschise nu s-au umplut cu 3 ore inainte.

Organizatorul poate atunci anula rezervarea pana la start (regula LOBBY_DEADLINE din
reservation_service). Se ruleaza periodic, de ex. din cron la fiecare 15 minute:

    python -m app.jobs.lobby_reminders
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import now
from app.models.lobby import Notification, NotificationType
from app.models.reservation import Reservation, ReservationStatus
from app.services.reservation_service import LOBBY_DEADLINE


def notify_underfilled_lobbies(db: Session) -> int:
    """Creeaza cate o notificare LobbyUnderfilled (o singura data per rezervare)."""
    current = now()
    already_notified = select(Notification.booking_id).where(
        Notification.type == NotificationType.LOBBY_UNDERFILLED,
        Notification.booking_id.is_not(None),
    )
    lobbies = db.scalars(
        select(Reservation).where(
            Reservation.status == ReservationStatus.OPEN_LOBBY,
            Reservation.start_time > current,
            Reservation.start_time <= current + LOBBY_DEADLINE,
            Reservation.id.not_in(already_notified),
        )
    ).all()
    for reservation in lobbies:
        db.add(
            Notification(
                user_id=reservation.user_id,
                booking_id=reservation.id,
                type=NotificationType.LOBBY_UNDERFILLED,
            )
        )
    db.commit()
    return len(lobbies)


if __name__ == "__main__":
    from app.db.session import SessionLocal

    with SessionLocal() as session:
        print(f"Notificari trimise: {notify_underfilled_lobbies(session)}")
