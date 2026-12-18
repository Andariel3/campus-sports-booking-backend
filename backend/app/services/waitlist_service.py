"""Lista de asteptare pentru intervalele ocupate (IP-16, IP-65).

Coada e per interval (resursa + start + end), nu per rezervare: daca rezervarea se anuleaza
si se creeaza alta pe acelasi interval, coada ramane. In API intervalul e identificat prin
rezervarea care il ocupa acum. Pozitia nu se salveaza, e ordinea dupa created_at (FIFO),
deci iesirea cuiva din coada "renumeroteaza" automat pe ceilalti.
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import as_utc, now
from app.models.lobby import (
    BookingParticipant,
    Notification,
    NotificationType,
    WaitlistEntry,
    WaitlistStatus,
)
from app.models.reservation import Reservation, ReservationStatus
from app.models.resource import Resource
from app.models.user import User

# reservation_service importa si el modulul asta (pentru promovare la anulare), asa ca
# erorile se iau prin modul, la apel, nu cu "from ... import" la incarcare
from app.services import reservation_service as rs
from app.services import user_service


def _slot_reservation(db: Session, reservation_id: int, lock: bool = False) -> Reservation:
    if lock:
        reservation = rs.lock_reservation(db, reservation_id)
    else:
        reservation = db.get(Reservation, reservation_id)
    if reservation is None or reservation.status == ReservationStatus.CANCELLED:
        raise rs.NotFound(f"Rezervarea {reservation_id} nu exista")
    return reservation


def _waiting_query(resource_id: int, start: datetime):
    return (
        select(WaitlistEntry)
        .where(
            WaitlistEntry.resource_id == resource_id,
            WaitlistEntry.start_time == start,
            WaitlistEntry.status == WaitlistStatus.WAITING,
        )
        .order_by(WaitlistEntry.created_at, WaitlistEntry.id)
    )


def is_member(reservation: Reservation, user_id: int) -> bool:
    return reservation.user_id == user_id or any(
        p.user_id == user_id for p in reservation.participants
    )


def join(db: Session, user: User, reservation_id: int) -> dict:
    reservation = _slot_reservation(db, reservation_id, lock=True)
    if reservation.status != ReservationStatus.CONFIRMED:
        raise rs.InvalidInterval("Lista de asteptare e doar pentru intervalele ocupate complet")
    if as_utc(reservation.start_time) <= now():
        raise rs.InvalidInterval("Intervalul a inceput deja")
    if is_member(reservation, user.id):
        raise rs.SlotTaken("Faci deja parte din aceasta rezervare")
    if user_service.is_blocked(user):
        raise rs.NotAllowed("Contul este blocat din cauza neprezentarilor")

    db.add(
        WaitlistEntry(
            user_id=user.id,
            resource_id=reservation.resource_id,
            start_time=reservation.start_time,
            end_time=reservation.end_time,
            created_at=now(),
        )
    )
    try:
        db.commit()
    except IntegrityError:
        # indexul unic uq_waitlist_waiting: e deja in coada pentru intervalul asta
        db.rollback()
        raise rs.SlotTaken("Esti deja pe lista de asteptare") from None
    return info(db, user, reservation_id)


def leave(db: Session, user: User, reservation_id: int) -> dict:
    reservation = _slot_reservation(db, reservation_id)
    entry = db.scalar(
        _waiting_query(reservation.resource_id, reservation.start_time).where(
            WaitlistEntry.user_id == user.id
        )
    )
    if entry is None:
        raise rs.NotFound("Nu esti pe lista de asteptare pentru acest interval")
    db.delete(entry)
    db.commit()
    return info(db, user, reservation_id)


def info(db: Session, user: User, reservation_id: int) -> dict:
    reservation = _slot_reservation(db, reservation_id)
    entries = list(db.scalars(_waiting_query(reservation.resource_id, reservation.start_time)))
    position = next((i + 1 for i, e in enumerate(entries) if e.user_id == user.id), None)
    return {
        "reservation_id": reservation.id,
        "count": len(entries),
        "my_position": position,
    }


def waiting_counts(db: Session, resource_id: int, start: datetime, end: datetime) -> dict:
    """Cati asteapta pe fiecare interval al resursei din [start, end), dupa ora de start (UTC)."""
    rows = db.execute(
        select(WaitlistEntry.start_time, func.count(WaitlistEntry.id))
        .where(
            WaitlistEntry.resource_id == resource_id,
            WaitlistEntry.status == WaitlistStatus.WAITING,
            WaitlistEntry.start_time >= start,
            WaitlistEntry.start_time < end,
        )
        .group_by(WaitlistEntry.start_time)
    )
    return {as_utc(start_time): count for start_time, count in rows}


def _locked_queue(db: Session, resource_id: int, start: datetime) -> list[WaitlistEntry]:
    # FOR UPDATE: doua anulari/plecari simultane nu pot promova acelasi student de doua ori
    return list(db.scalars(_waiting_query(resource_id, start).with_for_update()))


def promote_next(
    db: Session, resource_id: int, start: datetime, end: datetime
) -> Reservation | None:
    """IP-65: intervalul s-a eliberat, primul student eligibil din coada primeste rezervarea.

    Cei care nu mai pot rezerva (cont blocat sau limita de rezervari active atinsa) trec in Expired.
    Nu face commit: ruleaza in tranzactia anularii.
    """
    resource = db.get(Resource, resource_id)
    if resource is None:
        return None
    for entry in _locked_queue(db, resource_id, start):
        candidate = db.get(User, entry.user_id)
        if candidate is None or not rs.can_book(db, candidate, start):
            entry.status = WaitlistStatus.EXPIRED
            continue
        hours = Decimal((as_utc(end) - as_utc(start)).total_seconds()) / Decimal(3600)
        reservation = Reservation(
            user_id=candidate.id,
            resource_id=resource_id,
            start_time=start,
            end_time=end,
            amount=(resource.price_per_hour * hours).quantize(Decimal("0.01")),
            status=ReservationStatus.CONFIRMED,
        )
        db.add(reservation)
        entry.status = WaitlistStatus.NOTIFIED
        db.flush()
        _notify(db, candidate.id, reservation.id)
        return reservation
    return None


def promote_into_lobby(db: Session, reservation: Reservation) -> BookingParticipant | None:
    """Un coechipier a plecat dintr-o echipa completa: primul din coada ii ia locul.

    Intrarea in echipa nu consuma din limita lunara, deci e sarit doar cine are contul blocat.
    Nu face commit.
    """
    for entry in _locked_queue(db, reservation.resource_id, reservation.start_time):
        candidate = db.get(User, entry.user_id)
        if candidate is None or user_service.is_blocked(candidate):
            entry.status = WaitlistStatus.EXPIRED
            continue
        if is_member(reservation, candidate.id):
            entry.status = WaitlistStatus.EXPIRED
            continue
        participant = BookingParticipant(user_id=candidate.id, joined_at=now())
        reservation.participants.append(participant)
        entry.status = WaitlistStatus.NOTIFIED
        db.flush()
        _notify(db, candidate.id, reservation.id)
        return participant
    return None


def _notify(db: Session, user_id: int, booking_id: int) -> None:
    db.add(
        Notification(
            user_id=user_id, booking_id=booking_id, type=NotificationType.WAITLIST_SLOT_FREE
        )
    )
