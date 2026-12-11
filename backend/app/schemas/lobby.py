import datetime as dt

from app.schemas.resource import CamelModel


class LobbyMember(CamelModel):
    user_id: int
    name: str


class LobbyParticipant(LobbyMember):
    joined_at: dt.datetime | None


class LobbyRead(CamelModel):
    """Detaliile unui interval rezervat: organizator, sport si echipa."""

    reservation_id: int
    resource_id: int
    resource_name: str
    sport: str | None
    start: dt.datetime
    end: dt.datetime
    is_open_lobby: bool
    capacity: int | None
    filled: int
    organizer: LobbyMember
    participants: list[LobbyParticipant]
    is_organizer: bool
    is_participant: bool


class WaitlistJoin(CamelModel):
    reservation_id: int


class WaitlistRead(CamelModel):
    reservation_id: int
    count: int
    # pozitia utilizatorului curent in coada (1 = urmatorul), null daca nu e in coada
    my_position: int | None
