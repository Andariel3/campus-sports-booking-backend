"""Rezervari deschise ("caut coechipieri").

SELECT ... FOR UPDATE nu are efect in SQLite; blocarea la concurenta se verifica pe postgres.
"""

from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.clock import LOCAL_TZ, now
from app.jobs.lobby_reminders import notify_underfilled_lobbies
from app.models import (
    Notification,
    NotificationType,
    Reservation,
    ReservationStatus,
    Resource,
    UserRole,
)
from tests.conftest import local_slot

URL = "/api/v1/reservations"


def create_lobby(client: TestClient, headers, court: Resource, needed: int = 2, slot=None):
    start, end = slot or local_slot(2, 10)
    response = client.post(
        URL,
        json={
            "resourceId": court.id,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "openLobby": True,
            "playersNeeded": needed,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def slot_at(client: TestClient, court: Resource, start: datetime) -> dict:
    day = start.astimezone(LOCAL_TZ).date().isoformat()
    slots = client.get(f"/api/v1/resources/{court.id}/availability?date={day}").json()["slots"]
    return next(s for s in slots if datetime.fromisoformat(s["start"]) == start)


@pytest.fixture
def team(make_user):
    return [make_user(UserRole.STUDENT) for _ in range(4)]


def test_open_lobby_shows_as_deschis(client, court, team):
    _, organizer = team[0]
    reservation = create_lobby(client, organizer, court, needed=2)
    assert reservation["isOpenLobby"] is True
    assert reservation["capacity"] == 3
    assert reservation["participantsCount"] == 1
    assert reservation["status"] == "ACTIVA"

    slot = slot_at(client, court, local_slot(2, 10)[0])
    assert slot["status"] == "deschis"
    assert slot["reservationId"] == reservation["id"]
    assert (slot["filled"], slot["capacity"]) == (1, 3)


def test_players_needed_required_for_lobby(client, court, team):
    start, end = local_slot(2, 10)
    response = client.post(
        URL,
        json={
            "resourceId": court.id,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "openLobby": True,
        },
        headers=team[0][1],
    )
    assert response.status_code == 422


def test_join_fills_lobby_and_leave_reopens_it(client, court, team):
    reservation = create_lobby(client, team[0][1], court, needed=2)
    rid = reservation["id"]

    joined = client.post(f"{URL}/{rid}/participants", headers=team[1][1])
    assert joined.status_code == 200, joined.text
    assert joined.json()["filled"] == 2
    assert joined.json()["isParticipant"] is True
    assert joined.json()["organizer"]["name"].endswith(".")

    full = client.post(f"{URL}/{rid}/participants", headers=team[2][1]).json()
    assert full["filled"] == 3
    assert full["isOpenLobby"] is False
    assert slot_at(client, court, local_slot(2, 10)[0])["status"] == "ocupat"

    # echipa completa: al patrulea nu mai intra
    assert client.post(f"{URL}/{rid}/participants", headers=team[3][1]).status_code == 409

    left = client.delete(f"{URL}/{rid}/participants", headers=team[2][1]).json()
    assert left["isOpenLobby"] is True
    assert left["filled"] == 2
    assert slot_at(client, court, local_slot(2, 10)[0])["status"] == "deschis"


def test_cannot_join_twice_or_own_lobby(client, court, team):
    rid = create_lobby(client, team[0][1], court, needed=3)["id"]
    assert client.post(f"{URL}/{rid}/participants", headers=team[0][1]).status_code == 409
    assert client.post(f"{URL}/{rid}/participants", headers=team[1][1]).status_code == 200
    assert client.post(f"{URL}/{rid}/participants", headers=team[1][1]).status_code == 409


def test_cannot_join_a_regular_reservation(client, court, team):
    start, end = local_slot(2, 10)
    rid = client.post(
        URL,
        json={"resourceId": court.id, "start": start.isoformat(), "end": end.isoformat()},
        headers=team[0][1],
    ).json()["id"]
    assert client.post(f"{URL}/{rid}/participants", headers=team[1][1]).status_code == 409


def test_join_does_not_count_toward_monthly_limit(client, db: Session, court, team):
    student, headers = team[1]
    # studentul are deja 3 rezervari in luna
    for hour in (12, 13, 14):
        start, end = local_slot(2, hour)
        db.add(
            Reservation(
                user_id=student.id,
                resource_id=court.id,
                start_time=start,
                end_time=end,
                amount=Decimal("40"),
            )
        )
    db.commit()
    rid = create_lobby(client, team[0][1], court)["id"]
    assert client.post(f"{URL}/{rid}/participants", headers=headers).status_code == 200


def test_blocked_user_cannot_join(client, db: Session, court, team):
    student, headers = team[1]
    student.blocked_until = now() + timedelta(days=5)
    db.commit()
    rid = create_lobby(client, team[0][1], court)["id"]
    assert client.post(f"{URL}/{rid}/participants", headers=headers).status_code == 403


def test_lobby_details_visible_to_others(client, court, team):
    rid = create_lobby(client, team[0][1], court)["id"]
    response = client.get(f"{URL}/{rid}/lobby", headers=team[3][1])
    assert response.status_code == 200
    body = response.json()
    assert body["sport"] == "tenis"
    assert body["isOrganizer"] is False
    assert client.get(f"{URL}/{rid}/lobby").status_code == 401


def test_cancelled_lobby_notifies_participants(client, db: Session, court, team):
    rid = create_lobby(client, team[0][1], court)["id"]
    client.post(f"{URL}/{rid}/participants", headers=team[1][1])
    assert client.delete(f"{URL}/{rid}", headers=team[0][1]).status_code == 200
    notes = db.query(Notification).filter_by(user_id=team[1][0].id).all()
    assert [n.type for n in notes] == [NotificationType.BOOKING_CANCELLATION]


def test_underfilled_lobby_can_be_cancelled_close_to_start(client, db: Session, court, team):
    organizer, headers = team[0]
    start = now().replace(minute=0, second=0, microsecond=0) + timedelta(hours=2)
    lobby = Reservation(
        user_id=organizer.id,
        resource_id=court.id,
        start_time=start,
        end_time=start + timedelta(hours=1),
        amount=Decimal("40"),
        is_open=True,
        max_participants=4,
        status=ReservationStatus.OPEN_LOBBY,
    )
    db.add(lobby)
    db.commit()

    assert notify_underfilled_lobbies(db) == 1
    assert notify_underfilled_lobbies(db) == 0  # o singura notificare per rezervare
    # sub 2 ore pana la start, dar echipa nu s-a umplut: organizatorul poate anula
    assert client.delete(f"{URL}/{lobby.id}", headers=headers).status_code == 200


def test_open_lobby_visible_to_other_students(client, court, team):
    """Organizatorul, locurile libere si "esti deja in echipa" apar in orar si in lista."""
    rid = create_lobby(client, team[0][1], court, needed=2)["id"]
    client.post(f"{URL}/{rid}/participants", headers=team[1][1])
    start = local_slot(2, 10)[0]
    day = start.astimezone(LOCAL_TZ).date().isoformat()
    availability = f"/api/v1/resources/{court.id}/availability?date={day}"

    def slot(headers=None) -> dict:
        slots = client.get(availability, headers=headers).json()["slots"]
        return next(s for s in slots if datetime.fromisoformat(s["start"]) == start)

    anonymous = slot()
    assert anonymous["status"] == "deschis"
    assert anonymous["organizerName"] == "Test S."
    assert anonymous["spotsRemaining"] == 1
    assert anonymous["isCurrentUserJoined"] is False
    assert slot(team[1][1])["isCurrentUserJoined"] is True
    assert slot(team[2][1])["isCurrentUserJoined"] is False

    feed = client.get("/api/v1/lobbies", headers=team[2][1]).json()
    assert [(f["reservationId"], f["spotsRemaining"], f["isCurrentUserJoined"]) for f in feed] == [
        (rid, 1, False)
    ]
    # cand echipa se completeaza dispare din lista de meciuri deschise
    client.post(f"{URL}/{rid}/participants", headers=team[2][1])
    assert client.get("/api/v1/lobbies").json() == []
    assert slot()["status"] == "ocupat"
