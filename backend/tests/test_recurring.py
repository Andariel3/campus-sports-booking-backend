"""IP-70: rezervari recurente saptamanale."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient

from app.core.clock import LOCAL_TZ
from app.models import Reservation, UserRole
from app.services.recurring_service import occurrences
from tests.conftest import local_slot

URL = "/api/v1/reservations/recurring"


def body(resource_id: int, start: datetime, end: datetime, weeks: int) -> dict:
    return {
        "resourceId": resource_id,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "weeks": weeks,
    }


def test_professor_books_four_weeks(client: TestClient, make_user, court, db) -> None:
    _, headers = make_user(UserRole.PROFESSOR, email="prof@usm.ro")
    start, end = local_slot(2, 18)

    response = client.post(URL, json=body(court.id, start, end, 4), headers=headers)

    assert response.status_code == 201, response.text
    series = response.json()
    starts = [datetime.fromisoformat(r["start"]) for r in series["reservations"]]
    assert len(starts) == 4
    # aceeasi ora locala, din 7 in 7 zile; ultimele aparitii trec de limita de 14 zile
    assert {s.astimezone(LOCAL_TZ).hour for s in starts} == {18}
    assert [(b - a).days for a, b in zip(starts, starts[1:], strict=False)] == [7, 7, 7]
    assert {r["seriesId"] for r in series["reservations"]} == {series["seriesId"]}
    assert db.query(Reservation).filter_by(series_id=series["seriesId"]).count() == 4


def test_first_occurrence_must_respect_14_days(client: TestClient, make_user, court) -> None:
    _, headers = make_user(UserRole.PROFESSOR, email="prof@usm.ro")
    start, end = local_slot(20, 18)

    response = client.post(URL, json=body(court.id, start, end, 2), headers=headers)

    assert response.status_code == 400
    assert "14 zile" in response.json()["detail"]


def test_conflict_in_one_week_creates_nothing(client: TestClient, make_user, court, db) -> None:
    other, other_headers = make_user(UserRole.PROFESSOR, email="alt.prof@usm.ro")
    _, headers = make_user(UserRole.PROFESSOR, email="prof@usm.ro")
    start, end = local_slot(2, 18)
    taken_start, taken_end = local_slot(9, 18)
    client.post(
        "/api/v1/reservations",
        json={
            "resourceId": court.id,
            "start": taken_start.isoformat(),
            "end": taken_end.isoformat(),
        },
        headers=other_headers,
    )

    response = client.post(URL, json=body(court.id, start, end, 3), headers=headers)

    assert response.status_code == 409
    assert taken_start.astimezone(LOCAL_TZ).strftime("%d.%m") in response.json()["detail"]
    assert db.query(Reservation).count() == 1


def test_student_active_limit_counts_every_occurrence(
    client: TestClient, make_user, court, db
) -> None:
    student, headers = make_user(UserRole.STUDENT)
    start, end = local_slot(2, 18)
    # 2 rezervari active deja facute: seria de 2 ar ajunge la 4
    for hour in (9, 10):
        day = start.astimezone(LOCAL_TZ).replace(hour=hour)
        db.add(
            Reservation(
                user_id=student.id,
                resource_id=court.id,
                start_time=day.astimezone(UTC),
                end_time=(day + timedelta(hours=1)).astimezone(UTC),
                amount=Decimal("40"),
            )
        )
    db.commit()

    response = client.post(URL, json=body(court.id, start, end, 2), headers=headers)

    assert response.status_code == 403
    assert "limita" in response.json()["detail"]


def test_weeks_must_be_between_2_and_8(client: TestClient, make_user, court) -> None:
    _, headers = make_user(UserRole.PROFESSOR, email="prof@usm.ro")
    start, end = local_slot(2, 18)

    for weeks in (1, 9):
        response = client.post(URL, json=body(court.id, start, end, weeks), headers=headers)
        assert response.status_code == 422


def test_cancel_series(client: TestClient, make_user, court) -> None:
    _, headers = make_user(UserRole.PROFESSOR, email="prof@usm.ro")
    _, stranger = make_user(UserRole.STUDENT)
    start, end = local_slot(2, 18)
    series_id = client.post(URL, json=body(court.id, start, end, 3), headers=headers).json()[
        "seriesId"
    ]
    cancel_url = f"/api/v1/reservations/series/{series_id}"

    assert client.delete(cancel_url, headers=stranger).status_code == 403
    response = client.delete(cancel_url, headers=headers)

    assert response.status_code == 200
    assert [r["status"] for r in response.json()] == ["ANULATA"] * 3
    assert client.delete(cancel_url, headers=headers).status_code == 400
    assert (
        client.delete("/api/v1/reservations/series/nu-exista", headers=headers).status_code == 404
    )


def test_occurrences_keep_local_hour_across_dst_change() -> None:
    # 28.03.2027: Romania trece la ora de vara (UTC+2 -> UTC+3)
    start = datetime(2027, 3, 21, 10, tzinfo=LOCAL_TZ)

    slots = occurrences(start, start + timedelta(hours=1), 2)

    assert [s.astimezone(LOCAL_TZ).hour for s, _ in slots] == [10, 10]
    assert slots[1][0] - slots[0][0] == timedelta(days=7) - timedelta(hours=1)
