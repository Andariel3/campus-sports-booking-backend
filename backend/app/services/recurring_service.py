"""Rezervari recurente saptamanale (IP-70).

Reguli:
- prima aparitie respecta toate regulile unei rezervari simple, inclusiv cele 14 zile;
  aparitiile urmatoare pot depasi cele 14 zile (rostul seriei, de ex. antrenamente);
- fiecare aparitie e verificata separat: ore fixe, programul resursei, mentenanta,
  suprapuneri si limita lunara de 3 rezervari pentru studenti;
- seria se creeaza totul-sau-nimic: daca o aparitie nu trece, nu se creeaza nimic, iar
  mesajul spune ce date au probleme.
"""

import uuid
from collections import Counter
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import LOCAL_TZ, as_utc, month_bounds, now
from app.models.lobby import Notification, NotificationType
from app.models.reservation import ACTIVE_STATUSES, Reservation
from app.models.resource import Resource
from app.models.user import User, UserRole
from app.schemas.reservation import RecurringReservationCreate, to_utc
from app.services import availability_service, reservation_service, user_service
from app.services.reservation_service import (
    CANCEL_DEADLINE,
    MAX_PER_MONTH_FOR_STUDENTS,
    InvalidInterval,
    NotAllowed,
    NotFound,
    SlotTaken,
)


def occurrences(start: datetime, end: datetime, weeks: int) -> list[tuple[datetime, datetime]]:
    """Aceeasi ora locala in fiecare saptamana (corect si la trecerea la ora de vara/iarna)."""
    local_start, local_end = start.astimezone(LOCAL_TZ), end.astimezone(LOCAL_TZ)
    return [
        (
            as_utc(local_start + timedelta(weeks=week)),
            as_utc(local_end + timedelta(weeks=week)),
        )
        for week in range(weeks)
    ]


def _day(moment: datetime) -> str:
    return moment.astimezone(LOCAL_TZ).strftime("%d.%m")


def create_series(db: Session, user: User, data: RecurringReservationCreate) -> list[Reservation]:
    resource = db.get(Resource, data.resource_id)
    if resource is None:
        raise NotFound(f"Resursa {data.resource_id} nu exista")
    if not resource.is_active:
        raise InvalidInterval("Resursa nu se mai poate rezerva")

    slots = occurrences(to_utc(data.start), to_utc(data.end), data.weeks)
    reservation_service._check_interval(resource, *slots[0])

    outside_schedule = []
    for start, end in slots[1:]:
        try:
            reservation_service._check_interval(resource, start, end, check_days_ahead=False)
        except InvalidInterval:
            outside_schedule.append(_day(start))
    if outside_schedule:
        raise InvalidInterval(
            "Intervalul este in afara programului resursei in: " + ", ".join(outside_schedule)
        )

    db.scalar(select(User).where(User.id == user.id).with_for_update())
    if user_service.is_blocked(user):
        raise NotAllowed("Contul este blocat din cauza neprezentarilor")
    _check_monthly_limit(db, user, slots)

    busy = [
        _day(start)
        for start, end in slots
        if availability_service.overlapping_blocks(db, resource.id, start, end)
        or availability_service.overlapping_reservations(db, resource.id, start, end)
    ]
    if busy:
        raise SlotTaken(
            "Intervalul este ocupat sau blocat pentru mentenanta in: " + ", ".join(busy)
        )

    series_id = str(uuid.uuid4())
    hours = Decimal((slots[0][1] - slots[0][0]).total_seconds()) / Decimal(3600)
    amount = (resource.price_per_hour * hours).quantize(Decimal("0.01"))
    reservations = [
        Reservation(
            user_id=user.id,
            resource_id=resource.id,
            start_time=start,
            end_time=end,
            amount=amount,
            series_id=series_id,
        )
        for start, end in slots
    ]
    db.add_all(reservations)
    try:
        db.flush()
        # un singur email de confirmare pentru toata seria (IP-18)
        db.add(
            Notification(
                user_id=user.id,
                booking_id=reservations[0].id,
                type=NotificationType.BOOKING_CONFIRMATION,
            )
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise SlotTaken("Unul dintre intervale a fost rezervat intre timp") from None
    return reservations


def _check_monthly_limit(db: Session, user: User, slots: list[tuple[datetime, datetime]]) -> None:
    if user.role != UserRole.STUDENT:
        return
    new_per_month = Counter(month_bounds(start)[0] for start, _ in slots)
    over = [
        month_start.astimezone(LOCAL_TZ).strftime("%m.%Y")
        for month_start, new in new_per_month.items()
        if reservation_service.monthly_count(db, user, month_start) + new
        > MAX_PER_MONTH_FOR_STUDENTS
    ]
    if over:
        raise NotAllowed(
            f"Seria depaseste limita de {MAX_PER_MONTH_FOR_STUDENTS} rezervari pe luna in: "
            + ", ".join(over)
        )


def cancel_series(db: Session, user: User, series_id: str) -> list[Reservation]:
    """Anuleaza aparitiile viitoare ale seriei care se mai pot anula (minim 2 ore inainte).

    Aparitiile trecute sau prea apropiate raman neschimbate.
    """
    reservations = list(
        db.scalars(
            select(Reservation)
            .where(Reservation.series_id == series_id)
            .order_by(Reservation.start_time)
        )
    )
    if not reservations:
        raise NotFound(f"Seria {series_id} nu exista")
    is_admin = user.role == UserRole.ADMINISTRATOR
    if not is_admin and reservations[0].user_id != user.id:
        raise NotAllowed("Seria nu este a ta")

    deadline = now() + (timedelta(0) if is_admin else CANCEL_DEADLINE)
    cancelled = []
    for reservation in reservations:
        if reservation.status in ACTIVE_STATUSES and as_utc(reservation.start_time) >= deadline:
            cancelled.append(reservation_service.cancel_reservation(db, user, reservation.id))
    if not cancelled:
        raise InvalidInterval("Nicio aparitie a seriei nu mai poate fi anulata")
    return cancelled
