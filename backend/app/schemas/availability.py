import datetime as dt
from typing import Literal

from app.schemas.resource import CamelModel


class Slot(CamelModel):
    start: dt.datetime
    end: dt.datetime
    status: Literal["liber", "deschis", "ocupat", "mentenanta"]
    # doar pentru intervalele rezervate (deschis / ocupat)
    reservation_id: int | None = None
    capacity: int | None = None
    filled: int | None = None
    waitlist_count: int | None = None


class Availability(CamelModel):
    resource_id: int
    date: dt.date
    slots: list[Slot]
