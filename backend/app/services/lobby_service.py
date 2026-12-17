"""Rezervari deschise ("caut coechipieri"): detalii, alaturare si plecare."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import as_utc, now
from app.models.lobby import BookingParticipant
from app.models.reservation import ACTIVE_STATUSES, Reservation, ReservationStatus
from app.models.user import User
from app.services import availability_service, user_service, waitlist_service
from app.services.reservation_service import (
    InvalidInterval,
    NotAllowed,
    NotFound,
    SlotTaken,
    lock_reservation,
)

_short_name = availability_service.short_name


def _active(reservation: Reservation | None, reservation_id: int) -> Reservation:
    if reservation is None or reservation.status not in ACTIVE_STATUSES:
        raise NotFound(f"Rezervarea {reservation_id} nu exista")
    return reservation


def lobby_view(db: Session, user: User, reservation: Reservation) -> dict:
    organizer = db.get(User, reservation.user_id)
    resource = reservation.resource
    return {
        "reservation_id": reservation.id,
        "resource_id": resource.id,
        "resource_name": resource.name,
        "sport": resource.sport_type.label if resource.sport_type else None,
        "start": as_utc(reservation.start_time),
        "end": as_utc(reservation.end_time),
        "is_open_lobby": reservation.status == ReservationStatus.OPEN_LOBBY,
        "capacity": reservation.capacity,
        "filled": reservation.filled,
        "organizer": {
            "user_id": reservation.user_id,
            "name": _short_name(organizer) if organizer else "",
        },
        "participants": [
            {"user_id": p.user_id, "name": _short_name(p.user), "joined_at": as_utc(p.joined_at)}
            for p in reservation.participants
        ],
        "is_organizer": reservation.user_id == user.id,
        "is_participant": any(p.user_id == user.id for p in reservation.participants),
    }


def get_lobby(db: Session, user: User, reservation_id: int) -> dict:
    """Detaliile unui interval ocupat, vizibile oricarui utilizator autentificat."""
    reservation = _active(db.get(Reservation, reservation_id), reservation_id)
    return lobby_view(db, user, reservation)


def join(db: Session, user: User, reservation_id: int) -> dict:
    # randul rezervarii ramane blocat pana la commit: doi studenti nu pot lua ultimul loc
    reservation = _active(lock_reservation(db, reservation_id), reservation_id)
    if reservation.status != ReservationStatus.OPEN_LOBBY:
        raise SlotTaken("Echipa este deja completa")
    if as_utc(reservation.start_time) <= now():
        raise InvalidInterval("Intervalul a inceput deja")
    if waitlist_service.is_member(reservation, user.id):
        raise SlotTaken("Faci deja parte din aceasta echipa")
    if user_service.is_blocked(user):
        raise NotAllowed("Contul este blocat din cauza neprezentarilor")
    if reservation.max_participants is not None and reservation.filled >= (
        reservation.max_participants
    ):
        raise SlotTaken("Echipa este deja completa")

    reservation.participants.append(BookingParticipant(user_id=user.id, joined_at=now()))
    _update_status(reservation)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise SlotTaken("Faci deja parte din aceasta echipa") from None
    db.refresh(reservation)
    return lobby_view(db, user, reservation)


def leave(db: Session, user: User, reservation_id: int) -> dict:
    reservation = _active(lock_reservation(db, reservation_id), reservation_id)
    participant = next((p for p in reservation.participants if p.user_id == user.id), None)
    if participant is None:
        raise NotFound("Nu faci parte din aceasta echipa")
    if as_utc(reservation.start_time) <= now():
        raise InvalidInterval("Intervalul a inceput deja")

    reservation.participants.remove(participant)
    db.flush()
    was_full = reservation.status == ReservationStatus.CONFIRMED
    _update_status(reservation)
    if was_full:
        # locul eliberat intr-o echipa completa merge primului din lista de asteptare
        waitlist_service.promote_into_lobby(db, reservation)
        _update_status(reservation)
    db.commit()
    db.refresh(reservation)
    return lobby_view(db, user, reservation)


def _update_status(reservation: Reservation) -> None:
    """OPEN_LOBBY <-> CONFIRMED dupa cate locuri sunt ocupate."""
    if not reservation.is_open or reservation.max_participants is None:
        return
    full = reservation.filled >= reservation.max_participants
    reservation.status = ReservationStatus.CONFIRMED if full else ReservationStatus.OPEN_LOBBY


def list_open_lobbies(db: Session, user: User | None, resource_id: int | None = None) -> list:
    """Meciurile viitoare care inca cauta coechipieri, cele mai apropiate primele."""
    query = (
        select(Reservation)
        .where(
            Reservation.status == ReservationStatus.OPEN_LOBBY,
            Reservation.start_time > now(),
        )
        .order_by(Reservation.start_time)
    )
    if resource_id is not None:
        query = query.where(Reservation.resource_id == resource_id)
    user_id = user.id if user else None
    return [
        {
            **availability_service.reserved_slot_info(db, r, user_id),
            "resource_id": r.resource_id,
            "resource_name": r.resource.name,
            "sport": r.resource.sport_type.label if r.resource.sport_type else None,
            "start": as_utc(r.start_time),
            "end": as_utc(r.end_time),
        }
        for r in db.scalars(query)
    ]
