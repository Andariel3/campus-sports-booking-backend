import csv
import io
from datetime import UTC, datetime, time
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy.orm import Session

from app.core.clock import LOCAL_TZ
from app.models import Reservation, ReservationStatus, Resource, ResourceSchedule, UserRole
from app.models.resource import SportType

FINANCIAL = "/api/v1/reports/financial"
OCCUPANCY = "/api/v1/reports/occupancy"


def local(day: int, hour: int, month: int = 11) -> datetime:
    return datetime(2026, month, day, hour, tzinfo=LOCAL_TZ).astimezone(UTC)


@pytest.fixture
def admin(make_user) -> dict[str, str]:
    return make_user(UserRole.ADMINISTRATOR)[1]


@pytest.fixture
def football(db: Session) -> Resource:
    """Deschis zilnic doar 10:00 - 12:00, 100 lei pe ora."""
    resource = Resource(
        name="Teren fotbal", sport_type=SportType(label="Fotbal"), price_per_hour=Decimal("100")
    )
    resource.schedules = [
        ResourceSchedule(day_of_week=day, open_time=time(10), close_time=time(12))
        for day in range(7)
    ]
    db.add(resource)
    db.commit()
    return resource


@pytest.fixture
def november(db: Session, make_user, court, football) -> None:
    student, _ = make_user(UserRole.STUDENT)

    def book(resource, start, end, amount, paid=False, status=ReservationStatus.CONFIRMED):
        db.add(
            Reservation(
                user_id=student.id,
                resource_id=resource.id,
                start_time=start,
                end_time=end,
                amount=Decimal(amount),
                is_paid=paid,
                status=status,
            )
        )

    book(court, local(3, 10), local(3, 12), "80", paid=True)
    book(court, local(4, 10), local(4, 11), "40")
    book(court, local(5, 10), local(5, 11), "40", paid=True, status=ReservationStatus.NO_SHOW)
    book(court, local(6, 10), local(6, 11), "40", paid=True, status=ReservationStatus.CANCELLED)
    book(football, local(9, 10), local(9, 11), "100", paid=True)
    # 1 decembrie 00:00 ora Romaniei e inca 30 noiembrie in UTC, dar tine de decembrie
    book(court, local(1, 0, month=12), local(1, 1, month=12), "40", paid=True)
    db.commit()


def test_reports_are_only_for_admins(client: TestClient, make_user) -> None:
    _, student = make_user(UserRole.STUDENT)

    assert client.get(FINANCIAL).status_code == 401
    assert client.get(FINANCIAL, headers=student).status_code == 403
    assert client.get(OCCUPANCY, headers=student).status_code == 403


def test_financial_report(client: TestClient, admin, november) -> None:
    response = client.get(FINANCIAL, params={"month": "2026-11"}, headers=admin)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["month"] == "2026-11"
    assert body["totalRevenue"] == 220
    assert body["paidCount"] == 3
    assert body["unpaidCount"] == 1
    assert body["breakdownBySport"] == [
        {"sport": "Fotbal", "revenue": 100, "count": 1, "paidCount": 1},
        {"sport": "tenis", "revenue": 120, "count": 3, "paidCount": 2},
    ]


def test_month_is_in_romanian_time(client: TestClient, admin, november) -> None:
    body = client.get(FINANCIAL, params={"month": "2026-12"}, headers=admin).json()

    assert body["paidCount"] == 1
    assert body["totalRevenue"] == 40


def test_occupancy_report(client: TestClient, admin, november) -> None:
    response = client.get(OCCUPANCY, params={"month": "2026-11"}, headers=admin)

    assert response.status_code == 200, response.text
    body = response.json()
    # noiembrie are 30 de zile: tenis 30 x 14 ore, fotbal 30 x 2 ore
    assert body["slotsBySport"] == [
        {"sport": "Fotbal", "totalSlots": 60, "bookedSlots": 1, "rate": 1.7},
        {"sport": "tenis", "totalSlots": 420, "bookedSlots": 4, "rate": 1.0},
    ]
    assert body["overallRate"] == 1.0


def test_empty_month(client: TestClient, admin, court) -> None:
    body = client.get(FINANCIAL, params={"month": "2027-02"}, headers=admin).json()

    assert body == {
        "month": "2027-02",
        "totalRevenue": 0,
        "paidCount": 0,
        "unpaidCount": 0,
        "breakdownBySport": [],
    }


@pytest.mark.parametrize("month", ["2026-13", "2026-1", "noiembrie"])
def test_invalid_month(client: TestClient, admin, month) -> None:
    assert client.get(FINANCIAL, params={"month": month}, headers=admin).status_code == 422


def test_financial_csv(client: TestClient, admin, november) -> None:
    response = client.get(FINANCIAL, params={"month": "2026-11", "format": "csv"}, headers=admin)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert 'filename="raport_financiar_2026-11.csv"' in response.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert rows[0] == ["Sport", "Rezervari", "Achitate", "Neachitate", "Venit incasat (lei)"]
    assert rows[-1] == ["Total", "4", "3", "1", "220.0"]


def test_occupancy_xlsx(client: TestClient, admin, november) -> None:
    response = client.get(OCCUPANCY, params={"month": "2026-11", "format": "xlsx"}, headers=admin)

    assert response.status_code == 200
    sheet = load_workbook(io.BytesIO(response.content)).active
    assert sheet["A1"].value == "Grad de ocupare 2026-11"
    assert [cell.value for cell in sheet[3]] == [
        "Sport",
        "Ore in program",
        "Ore rezervate",
        "Grad de ocupare (%)",
    ]
    assert [cell.value for cell in sheet[sheet.max_row]] == ["Total", 480, 5, 1.0]


def test_financial_pdf(client: TestClient, admin, november) -> None:
    response = client.get(FINANCIAL, params={"month": "2026-11", "format": "pdf"}, headers=admin)

    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")
