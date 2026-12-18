"""IP-79: blocarea intervalelor pentru mentenanta (TC-FUNC-22, Testiny #22 / #100)."""

from datetime import datetime

from fastapi.testclient import TestClient

from app.core.clock import LOCAL_TZ
from app.models import (
    MaintenanceBlock,
    Notification,
    NotificationType,
    Reservation,
    ReservationStatus,
    UserRole,
)
from tests.conftest import local_slot

URL = "/api/v1/maintenance-blocks"


def body(resource_id: int, start: datetime, end: datetime, reason: str = "Refacere gazon") -> dict:
    return {
        "resourceId": resource_id,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "reason": reason,
    }


def test_admin_blocks_interval(client: TestClient, make_user, court, db) -> None:
    admin, headers = make_user(UserRole.ADMINISTRATOR)
    start, end = local_slot(3, 10, hours=2)

    response = client.post(URL, json=body(court.id, start, end), headers=headers)

    assert response.status_code == 201, response.text
    created = response.json()
    assert created["resourceId"] == court.id
    assert created["resourceName"] == "Teren tenis 1"
    assert created["reason"] == "Refacere gazon"
    assert datetime.fromisoformat(created["start"]) == start
    assert db.get(MaintenanceBlock, created["id"]).admin_id == admin.id


def test_blocked_interval_cannot_be_reserved(client: TestClient, make_user, court) -> None:
    _, admin = make_user(UserRole.ADMINISTRATOR)
    _, student = make_user(UserRole.STUDENT)
    start, end = local_slot(3, 10, hours=2)
    client.post(URL, json=body(court.id, start, end), headers=admin)

    slot_start, slot_end = local_slot(3, 11)
    response = client.post(
        "/api/v1/reservations",
        json={"resourceId": court.id, "start": slot_start.isoformat(), "end": slot_end.isoformat()},
        headers=student,
    )

    assert response.status_code == 409
    assert "mentenanta" in response.json()["detail"]


def test_blocked_slots_show_in_availability(client: TestClient, make_user, court) -> None:
    _, admin = make_user(UserRole.ADMINISTRATOR)
    start, end = local_slot(3, 10, hours=2)
    client.post(URL, json=body(court.id, start, end), headers=admin)

    day = start.astimezone(LOCAL_TZ).date().isoformat()
    response = client.get(f"/api/v1/resources/{court.id}/availability", params={"date": day})

    statuses = [slot["status"] for slot in response.json()["slots"]]
    assert statuses.count("mentenanta") == 2


def test_student_cannot_block(client: TestClient, make_user, court) -> None:
    _, headers = make_user(UserRole.STUDENT)
    start, end = local_slot(3, 10)

    assert client.post(URL, json=body(court.id, start, end), headers=headers).status_code == 403


def test_overlapping_block_is_rejected(client: TestClient, make_user, court) -> None:
    _, headers = make_user(UserRole.ADMINISTRATOR)
    start, end = local_slot(3, 10, hours=2)
    client.post(URL, json=body(court.id, start, end), headers=headers)

    other_start, other_end = local_slot(3, 11, hours=2)
    response = client.post(URL, json=body(court.id, other_start, other_end), headers=headers)

    assert response.status_code == 409


def test_block_cancels_reservations_and_notifies(client: TestClient, make_user, court, db) -> None:
    _, admin = make_user(UserRole.ADMINISTRATOR)
    student, student_headers = make_user(UserRole.STUDENT)
    start, end = local_slot(3, 18)
    other_start, other_end = local_slot(3, 20)
    for slot_start, slot_end in ((start, end), (other_start, other_end)):
        client.post(
            "/api/v1/reservations",
            json={
                "resourceId": court.id,
                "start": slot_start.isoformat(),
                "end": slot_end.isoformat(),
            },
            headers=student_headers,
        )

    response = client.post(URL, json=body(court.id, start, end), headers=admin)

    assert response.status_code == 201
    assert response.json()["cancelledReservations"] == 1
    statuses = {r.start_time.hour: r.status for r in db.query(Reservation).all()}
    assert sorted(statuses.values()) == [ReservationStatus.CANCELLED, ReservationStatus.CONFIRMED]
    notified = db.query(Notification).filter_by(
        user_id=student.id, type=NotificationType.MAINTENANCE_CANCELLATION
    )
    assert notified.count() == 1


def test_invalid_intervals(client: TestClient, make_user, court) -> None:
    _, headers = make_user(UserRole.ADMINISTRATOR)
    start, end = local_slot(3, 10)
    past_start, past_end = local_slot(-2, 10)

    assert client.post(URL, json=body(court.id, end, start), headers=headers).status_code == 422
    assert client.post(URL, json=body(999, start, end), headers=headers).status_code == 404
    assert (
        client.post(URL, json=body(court.id, past_start, past_end), headers=headers).status_code
        == 400
    )


def test_list_and_delete(client: TestClient, make_user, court) -> None:
    _, headers = make_user(UserRole.ADMINISTRATOR)
    start, end = local_slot(3, 10)
    block_id = client.post(URL, json=body(court.id, start, end), headers=headers).json()["id"]

    listed = client.get(URL, params={"resourceId": court.id}).json()
    assert [block["id"] for block in listed] == [block_id]

    assert client.delete(f"{URL}/{block_id}", headers=headers).status_code == 204
    assert client.get(URL).json() == []
    assert client.delete(f"{URL}/{block_id}", headers=headers).status_code == 404
