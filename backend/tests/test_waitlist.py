"""Lista de asteptare (IP-16) si promovarea automata la anulare (IP-65).

SELECT ... FOR UPDATE nu are efect in SQLite; blocarea la concurenta se verifica pe postgres.
"""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.clock import LOCAL_TZ
from app.models import (
    Notification,
    NotificationType,
    Reservation,
    ReservationStatus,
    Resource,
    UserRole,
    WaitlistEntry,
    WaitlistStatus,
)
from tests.conftest import local_slot

URL = "/api/v1/reservations"
WAITLIST = "/api/v1/waitlist"


def book(client: TestClient, headers, court: Resource, hour: int = 10, **extra) -> int:
    start, end = local_slot(2, hour)
    response = client.post(
        URL,
        json={"resourceId": court.id, "start": start.isoformat(), "end": end.isoformat(), **extra},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def join(client: TestClient, headers, rid: int):
    return client.post(f"{WAITLIST}/join", json={"reservationId": rid}, headers=headers)


@pytest.fixture
def people(make_user):
    return [make_user(UserRole.STUDENT) for _ in range(5)]


def test_join_waitlist_and_positions(client, court, people):
    rid = book(client, people[0][1], court)
    first = join(client, people[1][1], rid)
    assert first.status_code == 201, first.text
    assert first.json() == {"reservationId": rid, "count": 1, "myPosition": 1}
    assert join(client, people[2][1], rid).json()["myPosition"] == 2

    # disponibilitatea arata cati asteapta
    day = local_slot(2, 10)[0]
    slots = client.get(
        f"/api/v1/resources/{court.id}/availability?date={day.astimezone(LOCAL_TZ).date()}"
    ).json()["slots"]
    assert any(s.get("waitlistCount") == 2 for s in slots)

    # primul pleaca, al doilea devine primul
    left = client.delete(f"{WAITLIST}/leave?reservationId={rid}", headers=people[1][1])
    assert left.status_code == 200
    assert left.json()["myPosition"] is None
    info = client.get(f"{WAITLIST}/{rid}", headers=people[2][1]).json()
    assert info == {"reservationId": rid, "count": 1, "myPosition": 1}


def test_cannot_join_waitlist_twice(client, court, people):
    rid = book(client, people[0][1], court)
    assert join(client, people[1][1], rid).status_code == 201
    assert join(client, people[1][1], rid).status_code == 409


def test_owner_cannot_join_own_waitlist(client, court, people):
    rid = book(client, people[0][1], court)
    assert join(client, people[0][1], rid).status_code == 409


def test_open_lobby_has_no_waitlist(client, court, people):
    rid = book(client, people[0][1], court, openLobby=True, playersNeeded=2)
    assert join(client, people[1][1], rid).status_code == 400


def test_leave_when_not_waiting(client, court, people):
    rid = book(client, people[0][1], court)
    response = client.delete(f"{WAITLIST}/leave?reservationId={rid}", headers=people[1][1])
    assert response.status_code == 404


def test_cancel_promotes_first_eligible(client, db: Session, court, people):
    rid = book(client, people[0][1], court)
    at_limit, at_limit_headers = people[1]
    next_user, next_headers = people[2]
    join(client, at_limit_headers, rid)
    join(client, next_headers, rid)
    join(client, people[3][1], rid)

    # primul din coada a atins intre timp limita de 3 rezervari pe luna
    for hour in (12, 13, 14):
        start, end = local_slot(2, hour)
        db.add(
            Reservation(
                user_id=at_limit.id,
                resource_id=court.id,
                start_time=start,
                end_time=end,
                amount=Decimal("40"),
            )
        )
    db.commit()

    assert client.delete(f"{URL}/{rid}", headers=people[0][1]).status_code == 200

    db.expire_all()
    promoted = (
        db.query(Reservation)
        .filter(
            Reservation.status == ReservationStatus.CONFIRMED,
            Reservation.user_id == next_user.id,
        )
        .one()
    )
    assert promoted.amount == Decimal("40.00")
    statuses = {
        e.user_id: e.status for e in db.query(WaitlistEntry).filter_by(resource_id=court.id)
    }
    assert statuses[at_limit.id] == WaitlistStatus.EXPIRED
    assert statuses[next_user.id] == WaitlistStatus.NOTIFIED
    assert statuses[people[3][0].id] == WaitlistStatus.WAITING
    note = db.query(Notification).filter_by(user_id=next_user.id).one()
    assert note.type == NotificationType.WAITLIST_SLOT_FREE
    assert note.booking_id == promoted.id

    # cel ramas e acum primul in coada noii rezervari
    info = client.get(f"{WAITLIST}/{promoted.id}", headers=people[3][1]).json()
    assert info["myPosition"] == 1


def test_leaving_full_lobby_promotes_waitlister_into_team(client, court, people):
    rid = book(client, people[0][1], court, openLobby=True, playersNeeded=1)
    assert client.post(f"{URL}/{rid}/participants", headers=people[1][1]).status_code == 200
    # echipa e completa: al treilea intra in asteptare
    assert join(client, people[2][1], rid).status_code == 201

    left = client.delete(f"{URL}/{rid}/participants", headers=people[1][1]).json()
    assert left["isOpenLobby"] is False  # locul a fost luat imediat din coada
    assert [p["userId"] for p in left["participants"]] == [people[2][0].id]
