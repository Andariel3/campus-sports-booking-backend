"""Rezervarile si regulile din regulamentul USV."""

from datetime import date, time, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import LOCAL_TZ, as_utc, local_datetime, month_bounds, now
from app.models.lobby import Notification, NotificationType
from app.models.reservation import ACTIVE_STATUSES, Reservation, ReservationStatus
from app.models.resource import Resource
from app.models.user import User, UserRole
from app.schemas.reservation import ApiStatus, PaymentStatus, ReservationCreate, to_utc
from app.services import availability_service, user_service, waitlist_service

# cerintele beneficiarului: cadrele didactice rezerva cu pana la 14 zile inainte,
# studentii cu 7; un student are cel mult 3 rezervari active (viitoare, neanulate)
MAX_DAYS_AHEAD_STUDENT = 7
MAX_DAYS_AHEAD_STAFF = 14
MAX_ACTIVE_FOR_STUDENTS = 3


def max_days_ahead(user: User) -> int:
    return MAX_DAYS_AHEAD_STUDENT if user.role == UserRole.STUDENT else MAX_DAYS_AHEAD_STAFF


class ReservationError(Exception):
    """O regula incalcata. status_code e codul HTTP din Swagger."""

    status_code = 400

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class InvalidInterval(ReservationError):
    status_code = 400


class NotAllowed(ReservationError):
    status_code = 403


class SlotTaken(ReservationError):
    status_code = 409


class NotFound(ReservationError):
    status_code = 404


def create_reservation(db: Session, user: User, data: ReservationCreate) -> Reservation:
    start, end = to_utc(data.start), to_utc(data.end)

    resource = db.get(Resource, data.resource_id)
    if resource is None:
        raise NotFound(f"Resursa {data.resource_id} nu exista")
    if not resource.is_active:
        raise InvalidInterval("Resursa nu se mai poate rezerva")

    _check_interval(resource, start, end, max_days=max_days_ahead(user))

    # blocam randul utilizatorului pana la commit, ca doua cereri simultane ale aceluiasi
    # student sa nu treaca amandoua de limita de 3 (pe postgres; sqlite ignora)
    db.scalar(select(User).where(User.id == user.id).with_for_update())
    _check_user_can_book(db, user, start)

    if availability_service.overlapping_blocks(db, resource.id, start, end):
        raise SlotTaken("Intervalul este blocat pentru mentenanta")
    if availability_service.overlapping_reservations(db, resource.id, start, end):
        raise SlotTaken("Intervalul este deja ocupat")

    hours = Decimal((end - start).total_seconds()) / Decimal(3600)
    reservation = Reservation(
        user_id=user.id,
        resource_id=resource.id,
        start_time=start,
        end_time=end,
        amount=(resource.price_per_hour * hours).quantize(Decimal("0.01")),
    )
    if data.open_lobby:
        # organizatorul ocupa un loc, restul sunt coechipierii cautati
        reservation.is_open = True
        reservation.max_participants = (data.players_needed or 1) + 1
        reservation.status = ReservationStatus.OPEN_LOBBY
    db.add(reservation)
    try:
        db.flush()
        db.add(
            Notification(
                user_id=user.id,
                booking_id=reservation.id,
                type=NotificationType.BOOKING_CONFIRMATION,
            )
        )
        db.commit()
    except IntegrityError:
        # constrangerea prevent_overlapping_bookings din postgres: cineva a rezervat
        # acelasi interval intre verificarea de mai sus si commit
        db.rollback()
        raise SlotTaken("Intervalul este deja ocupat") from None
    db.refresh(reservation)
    return reservation


def _check_interval(
    resource: Resource, start, end, *, max_days: int | None = MAX_DAYS_AHEAD_STAFF
) -> None:
    if start >= end:
        raise InvalidInterval("Ora de sfarsit trebuie sa fie dupa ora de inceput")
    if start.minute or start.second or end.minute or end.second:
        raise InvalidInterval("Rezervarile se fac pe ore fixe (de ex. 18:00 - 19:00)")
    if start < now():
        raise InvalidInterval("Nu se poate rezerva in trecut")
    if max_days is not None and start > now() + timedelta(days=max_days):
        raise InvalidInterval(f"Se poate rezerva cu maxim {max_days} zile inainte")

    day = start.astimezone(LOCAL_TZ).date()
    hours = availability_service.opening_hours(resource, day)
    if hours is None or start < hours[0] or end > hours[1]:
        raise InvalidInterval("Intervalul este in afara programului resursei")


def _check_user_can_book(db: Session, user: User, start) -> None:
    if user_service.is_blocked(user):
        raise NotAllowed("Contul este blocat din cauza neprezentarilor")
    if active_limit_reached(db, user):
        raise NotAllowed(f"Ai deja {MAX_ACTIVE_FOR_STUDENTS} rezervari active")


def can_book(db: Session, user: User, start) -> bool:
    """Aceleasi reguli ca la creare, fara exceptii (pentru promovarea din lista de asteptare)."""
    return not user_service.is_blocked(user) and not active_limit_reached(db, user)


def active_limit_reached(db: Session, user: User) -> bool:
    if user.role != UserRole.STUDENT:
        # limita de 3 rezervari active e doar pentru studenti
        return False
    return active_count(db, user) >= MAX_ACTIVE_FOR_STUDENTS


def active_count(db: Session, user: User) -> int:
    """Rezervarile proprii care nu s-au terminat inca si nu sunt anulate."""
    return db.scalar(
        select(func.count(Reservation.id)).where(
            Reservation.user_id == user.id,
            Reservation.status.in_(ACTIVE_STATUSES),
            Reservation.end_time > now(),
        )
    )


def monthly_count(db: Session, user: User, start) -> int:
    """Rezervarile neanulate ale utilizatorului in luna (ora Romaniei) in care cade start."""
    month_start, month_end = month_bounds(start)
    return db.scalar(
        select(func.count(Reservation.id)).where(
            Reservation.user_id == user.id,
            Reservation.status != ReservationStatus.CANCELLED,
            Reservation.start_time >= month_start,
            Reservation.start_time < month_end,
        )
    )


CANCEL_DEADLINE = timedelta(hours=2)
# o rezervare deschisa care nu s-a umplut cu 3 ore inainte poate fi anulata pana la start
LOBBY_DEADLINE = timedelta(hours=3)


def list_reservations(
    db: Session,
    user: User,
    status: ApiStatus | None = None,
    resource_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[Reservation]:
    """Utilizatorul vede doar rezervarile lui, adminul pe toate. Cele mai noi primele."""
    query = select(Reservation).order_by(Reservation.start_time.desc())
    if user.role != UserRole.ADMINISTRATOR:
        query = query.where(Reservation.user_id == user.id)
    if resource_id is not None:
        query = query.where(Reservation.resource_id == resource_id)
    if date_from is not None:
        query = query.where(Reservation.start_time >= local_datetime(date_from, time()))
    if date_to is not None:
        # "to" e inclusiv: pana la sfarsitul zilei
        next_day = date_to + timedelta(days=1)
        query = query.where(Reservation.start_time < local_datetime(next_day, time()))
    if status is not None:
        query = query.where(_status_condition(status))
    return list(db.scalars(query))


def get_reservation(db: Session, user: User, reservation_id: int) -> Reservation:
    reservation = db.get(Reservation, reservation_id)
    # rezervarile altora apar ca inexistente, ca sa nu se poata ghici id-uri
    if reservation is None or (
        user.role != UserRole.ADMINISTRATOR and reservation.user_id != user.id
    ):
        raise NotFound(f"Rezervarea {reservation_id} nu exista")
    return reservation


def lock_reservation(db: Session, reservation_id: int) -> Reservation | None:
    """Citeste rezervarea si blocheaza randul pana la commit (SELECT ... FOR UPDATE pe postgres).

    Asa doi studenti nu pot lua simultan ultimul loc, iar anularea si promovarea din lista
    de asteptare nu se intercaleaza cu un join.
    """
    return db.scalar(
        select(Reservation)
        .where(Reservation.id == reservation_id)
        # OF bookings: resursa vine prin LEFT JOIN (lazy="joined") si postgres nu accepta
        # FOR UPDATE pe partea nullable a unui outer join
        .with_for_update(of=Reservation)
        .execution_options(populate_existing=True)
    )


def cancel_reservation(db: Session, user: User, reservation_id: int) -> Reservation:
    """Rezervarea nu se sterge, trece in Cancelled (ANULATA in API).

    Intervalul eliberat merge, in aceeasi tranzactie, primului student eligibil din lista
    de asteptare.
    """
    reservation = lock_reservation(db, reservation_id)
    if reservation is None:
        raise NotFound(f"Rezervarea {reservation_id} nu exista")
    is_admin = user.role == UserRole.ADMINISTRATOR
    if not is_admin and reservation.user_id != user.id:
        raise NotAllowed("Rezervarea nu este a ta")
    if reservation.status == ReservationStatus.CANCELLED:
        raise InvalidInterval("Rezervarea este deja anulata")
    if reservation.status == ReservationStatus.NO_SHOW:
        raise InvalidInterval("Rezervarea a fost marcata ca neprezentare")
    starts_in = as_utc(reservation.start_time) - now()
    underfilled_lobby = (
        reservation.status == ReservationStatus.OPEN_LOBBY and starts_in > timedelta(0)
    )
    if not is_admin and starts_in < CANCEL_DEADLINE:
        if not (underfilled_lobby and starts_in < LOBBY_DEADLINE):
            raise NotAllowed("Anularea se poate face cu minim 2 ore inainte")

    reservation.status = ReservationStatus.CANCELLED
    reservation.cancelled_at = now()
    reservation.cancelled_by_id = user.id
    if user.id != reservation.user_id:
        # anulata de admin: organizatorul afla pe email (IP-18)
        db.add(
            Notification(
                user_id=reservation.user_id,
                booking_id=reservation.id,
                type=NotificationType.BOOKING_CANCELLATION,
            )
        )
    for participant in reservation.participants:
        db.add(
            Notification(
                user_id=participant.user_id,
                booking_id=reservation.id,
                type=NotificationType.BOOKING_CANCELLATION,
            )
        )
    db.flush()
    if as_utc(reservation.start_time) > now():
        waitlist_service.promote_next(
            db, reservation.resource_id, reservation.start_time, reservation.end_time
        )
    db.commit()
    db.refresh(reservation)
    return reservation


def set_payment(db: Session, reservation_id: int, payment: PaymentStatus) -> Reservation:
    """Adminul marcheaza rezervarea ca ACHITATA sau NEACHITATA (implicit e NEACHITATA)."""
    reservation = db.get(Reservation, reservation_id)
    if reservation is None:
        raise NotFound(f"Rezervarea {reservation_id} nu exista")
    if reservation.status == ReservationStatus.CANCELLED:
        raise InvalidInterval("Rezervarea este anulata")
    paid = payment == PaymentStatus.ACHITATA
    if paid != reservation.is_paid:
        reservation.is_paid = paid
        reservation.paid_at = now() if paid else None
        db.commit()
        db.refresh(reservation)
    return reservation


def mark_no_show(db: Session, reservation_id: int) -> Reservation:
    """Butonul de "Neprezentare" al adminului (PRD). La a doua din luna contul se blocheaza."""
    reservation = db.get(Reservation, reservation_id)
    if reservation is None:
        raise NotFound(f"Rezervarea {reservation_id} nu exista")
    if reservation.status not in ACTIVE_STATUSES:
        raise InvalidInterval("Doar o rezervare activa poate fi marcata ca neprezentare")
    if as_utc(reservation.start_time) > now():
        raise InvalidInterval("Rezervarea nu a inceput inca")

    reservation.status = ReservationStatus.NO_SHOW
    db.add(
        Notification(
            user_id=reservation.user_id,
            booking_id=reservation.id,
            type=NotificationType.NO_SHOW_RECORDED,
        )
    )
    db.flush()
    user_service.block_after_no_shows(db, db.get(User, reservation.user_id))
    db.commit()
    db.refresh(reservation)
    return reservation


def _status_condition(status: ApiStatus):
    if status == ApiStatus.ANULATA:
        return Reservation.status == ReservationStatus.CANCELLED
    if status == ApiStatus.NEPREZENTARE:
        return Reservation.status == ReservationStatus.NO_SHOW
    confirmed = Reservation.status.in_(ACTIVE_STATUSES)
    if status == ApiStatus.FINALIZATA:
        return confirmed & (Reservation.end_time <= now())
    return confirmed & (Reservation.end_time > now())
