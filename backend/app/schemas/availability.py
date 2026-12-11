import datetime as dt
from typing import Literal

from app.schemas.resource import CamelModel


class Slot(CamelModel):
    start: dt.datetime
    end: dt.datetime
    status: Literal["liber", "deschis", "ocupat", "mentenanta"]
    # doar pentru intervalele rezervate (deschis / ocupat)
    reservation_id: int | None = None
    organizer_name: str | None = None
    # capacity = locuri totale (organizator + coechipieri), filled = locuri ocupate
    capacity: int | None = None
    filled: int | None = None
    spots_remaining: int | None = None
    # utilizatorul autentificat e organizatorul sau coechipier (false fara token)
    is_current_user_joined: bool | None = None
    waitlist_count: int | None = None


class OpenLobby(CamelModel):
    """O rezervare care cauta coechipieri, pentru lista "Meciuri deschise"."""

    reservation_id: int
    resource_id: int
    resource_name: str
    sport: str | None
    start: dt.datetime
    end: dt.datetime
    organizer_name: str | None
    capacity: int | None
    filled: int
    spots_remaining: int
    is_current_user_joined: bool


class Availability(CamelModel):
    resource_id: int
    date: dt.date
    slots: list[Slot]
