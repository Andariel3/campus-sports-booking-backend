"""IP-88: day_of_week din resource_schedules e 0 = duminica ... 6 = sambata (ca in seed)."""

from datetime import date, time
from decimal import Decimal

from fastapi.testclient import TestClient

from app.models.resource import Resource, ResourceSchedule, SportType

MONDAY, SATURDAY, SUNDAY = date(2026, 12, 21), date(2026, 12, 19), date(2026, 12, 20)


def make_resource(db) -> Resource:
    """Program ca in 02_seed.sql: luni-vineri 08-22, sambata 09-18, duminica inchis."""
    resource = Resource(
        name="Teren fotbal", sport_type=SportType(label="fotbal"), price_per_hour=Decimal("100")
    )
    resource.schedules = [
        ResourceSchedule(day_of_week=day, open_time=time(8), close_time=time(22))
        for day in range(1, 6)
    ] + [ResourceSchedule(day_of_week=6, open_time=time(9), close_time=time(18))]
    db.add(resource)
    db.commit()
    return resource


def test_schedule_for_uses_sunday_zero_convention(db) -> None:
    resource = make_resource(db)

    assert resource.schedule_for(MONDAY).day_of_week == 1
    assert resource.schedule_for(SATURDAY).open_time == time(9)
    assert resource.schedule_for(SUNDAY) is None


def test_availability_on_monday_saturday_and_sunday(client: TestClient, db) -> None:
    resource = make_resource(db)

    def slots(day: date) -> int:
        url = f"/api/v1/resources/{resource.id}/availability"
        return len(client.get(url, params={"date": day.isoformat()}).json()["slots"])

    assert slots(MONDAY) == 14
    assert slots(SATURDAY) == 9
    assert slots(SUNDAY) == 0
