"""Orarul unei resurse pe o zi: intervale de cate o ora.

Statusuri: liber, deschis (rezervare care cauta coechipieri), ocupat, mentenanta.
"""

from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import as_utc, local_datetime
from app.models.maintenance_block import MaintenanceBlock
from app.models.reservation import Reservation, ReservationStatus
from app.models.resource import Resource
from app.models.user import User

SLOT = timedelta(hours=1)


def overlapping_reservations(
    db: Session, resource_id: int, start: datetime, end: datetime
) -> list[Reservation]:
    """Rezervarile neanulate care se suprapun cu [start, end)."""
    return list(
        db.scalars(
            select(Reservation).where(
                Reservation.resource_id == resource_id,
                Reservation.status != ReservationStatus.CANCELLED,
                Reservation.start_time < end,
                Reservation.end_time > start,
            )
        )
    )


def overlapping_blocks(
    db: Session, resource_id: int, start: datetime, end: datetime
) -> list[MaintenanceBlock]:
    return list(
        db.scalars(
            select(MaintenanceBlock).where(
                MaintenanceBlock.resource_id == resource_id,
                MaintenanceBlock.start_time < end,
                MaintenanceBlock.end_time > start,
            )
        )
    )


def opening_hours(resource: Resource, day: date) -> tuple[datetime, datetime] | None:
    """Ora de deschidere si de inchidere pentru ziua respectiva, in UTC (None daca e inchis)."""
    schedule = resource.schedule_for(day.weekday())
    if schedule is None:
        return None
    return local_datetime(day, schedule.open_time), local_datetime(day, schedule.close_time)


def day_slots(db: Session, resource: Resource, day: date, user_id: int | None = None) -> list[dict]:
    """Intervalele zilei. user_id (optional) completeaza is_current_user_joined."""
    hours = opening_hours(resource, day) if resource.is_active else None
    if hours is None:
        return []
    opens, closes = hours

    # import aici: waitlist_service depinde (indirect) de modulul asta
    from app.services.waitlist_service import waiting_counts

    reservations = overlapping_reservations(db, resource.id, opens, closes)
    blocks = overlapping_blocks(db, resource.id, opens, closes)
    waiting = waiting_counts(db, resource.id, opens, closes)

    slots = []
    start = opens
    while start + SLOT <= closes:
        end = start + SLOT
        slot: dict = {"start": start, "end": end}
        reservation = next(
            (r for r in reservations if as_utc(r.start_time) < end and as_utc(r.end_time) > start),
            None,
        )
        if _overlaps(blocks, start, end):
            slot["status"] = "mentenanta"
        elif reservation is not None:
            slot["status"] = (
                "deschis" if reservation.status == ReservationStatus.OPEN_LOBBY else "ocupat"
            )
            slot.update(reserved_slot_info(db, reservation, user_id))
            slot["waitlist_count"] = waiting.get(as_utc(reservation.start_time), 0)
        else:
            slot["status"] = "liber"
        slots.append(slot)
        start = end
    return slots


def short_name(user: User) -> str:
    # celorlalti studenti le aratam doar prenumele si initiala, nu numele complet / emailul
    return f"{user.first_name} {user.last_name[:1]}.".strip()


def reserved_slot_info(db: Session, reservation: Reservation, user_id: int | None) -> dict:
    """Ce vede orice student despre un interval rezervat: organizator, locuri, daca e in echipa."""
    organizer = db.get(User, reservation.user_id)
    capacity = reservation.capacity
    return {
        "reservation_id": reservation.id,
        "organizer_name": short_name(organizer) if organizer else None,
        "capacity": capacity,
        "filled": reservation.filled,
        "spots_remaining": max(0, capacity - reservation.filled) if capacity else 0,
        "is_current_user_joined": user_id is not None
        and (
            reservation.user_id == user_id
            or any(p.user_id == user_id for p in reservation.participants)
        ),
    }


def _overlaps(items: list, start: datetime, end: datetime) -> bool:
    return any(as_utc(i.start_time) < end and as_utc(i.end_time) > start for i in items)
