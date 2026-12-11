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


def day_slots(db: Session, resource: Resource, day: date) -> list[dict]:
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
            slot["reservation_id"] = reservation.id
            slot["capacity"] = reservation.capacity
            slot["filled"] = reservation.filled
            slot["waitlist_count"] = waiting.get(as_utc(reservation.start_time), 0)
        else:
            slot["status"] = "liber"
        slots.append(slot)
        start = end
    return slots


def _overlaps(items: list, start: datetime, end: datetime) -> bool:
    return any(as_utc(i.start_time) < end and as_utc(i.end_time) > start for i in items)
