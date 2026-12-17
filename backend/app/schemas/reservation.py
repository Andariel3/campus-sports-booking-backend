"""Rezervarile in forma din Swagger.

In baza de date statusul e Confirmed / Cancelled / NoShow si plata e is_paid.
In API (Swagger) statusul e ACTIVA / ANULATA / FINALIZATA / NEPREZENTARE si plata ACHITATA /
NEACHITATA. FINALIZATA nu e in baza: e o rezervare Confirmed al carei interval s-a terminat.
"""

from datetime import datetime
from enum import StrEnum

from pydantic import Field, model_validator

from app.core.clock import LOCAL_TZ, as_utc, now
from app.models.reservation import Reservation, ReservationStatus
from app.schemas.resource import CamelModel, ResourceRead

MAX_PLAYERS_NEEDED = 21


class ApiStatus(StrEnum):
    ACTIVA = "ACTIVA"
    ANULATA = "ANULATA"
    FINALIZATA = "FINALIZATA"
    NEPREZENTARE = "NEPREZENTARE"


class PaymentStatus(StrEnum):
    ACHITATA = "ACHITATA"
    NEACHITATA = "NEACHITATA"


def api_status(reservation: Reservation) -> ApiStatus:
    if reservation.status == ReservationStatus.CANCELLED:
        return ApiStatus.ANULATA
    if reservation.status == ReservationStatus.NO_SHOW:
        return ApiStatus.NEPREZENTARE
    if as_utc(reservation.end_time) <= now():
        return ApiStatus.FINALIZATA
    return ApiStatus.ACTIVA


def to_utc(value: datetime) -> datetime:
    """O ora fara fus orar (ca in exemplul din Swagger) e ora Romaniei."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=LOCAL_TZ)
    return as_utc(value)


class ReservationCreate(CamelModel):
    resource_id: int
    start: datetime
    end: datetime
    # "Deschis altor studenti (caut coechipieri)": cati jucatori mai lipsesc
    open_lobby: bool = False
    players_needed: int | None = Field(default=None, ge=1, le=MAX_PLAYERS_NEEDED)

    @model_validator(mode="after")
    def _players_needed_for_lobby(self):
        if self.open_lobby and self.players_needed is None:
            raise ValueError("playersNeeded este obligatoriu pentru o rezervare deschisa")
        if not self.open_lobby:
            self.players_needed = None
        return self


class PaymentUpdate(CamelModel):
    payment_status: PaymentStatus


class ReservationRead(CamelModel):
    id: int
    user_id: int
    resource: ResourceRead
    start: datetime
    end: datetime
    status: ApiStatus
    payment_status: PaymentStatus
    amount: float
    paid_at: datetime | None
    created_at: datetime | None
    # rezervare deschisa: capacitatea (organizator + coechipieri) si cate locuri sunt ocupate
    is_open_lobby: bool = False
    capacity: int | None = None
    participants_count: int = 1
    # rezervare dintr-o serie saptamanala (IP-70)
    series_id: str | None = None


class RecurringReservationCreate(CamelModel):
    """Acelasi interval, saptamanal, timp de `weeks` saptamani (prima aparitie e start-end)."""

    resource_id: int
    start: datetime
    end: datetime
    weeks: int = Field(ge=2, le=8)


class RecurringSeriesRead(CamelModel):
    series_id: str
    reservations: list[ReservationRead]


def reservation_view(reservation: Reservation) -> dict:
    return {
        "id": reservation.id,
        "user_id": reservation.user_id,
        "resource": ResourceRead.model_validate(reservation.resource),
        "start": as_utc(reservation.start_time),
        "end": as_utc(reservation.end_time),
        "status": api_status(reservation),
        "payment_status": PaymentStatus.ACHITATA
        if reservation.is_paid
        else PaymentStatus.NEACHITATA,
        "amount": float(reservation.amount),
        "paid_at": as_utc(reservation.paid_at) if reservation.paid_at else None,
        "created_at": as_utc(reservation.created_at) if reservation.created_at else None,
        "is_open_lobby": reservation.status == ReservationStatus.OPEN_LOBBY,
        "capacity": reservation.capacity,
        "participants_count": reservation.filled,
        "series_id": reservation.series_id,
    }
