"""Rapoartele lunare (IP-33): financiar si grad de ocupare.

Luna se ia pe ora Romaniei, la fel ca limita de 3 rezervari pe luna (app/core/clock.py).
Rezervarile anulate nu intra in rapoarte. Neprezentarile intra: terenul a fost tinut ocupat
si rezervarea se plateste oricum.
"""

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.clock import LOCAL_TZ, as_utc, local_datetime, now
from app.models.reservation import Reservation, ReservationStatus
from app.models.resource import Resource, SportType
from app.schemas.report import (
    FinancialReport,
    OccupancyReport,
    SportOccupancy,
    SportRevenue,
)
from app.services.availability_service import opening_hours

NO_SPORT = "Nespecificat"


def month_range(month: str | None) -> tuple[str, date, date]:
    """'2026-11' -> ('2026-11', 1 noiembrie, 1 decembrie). Fara luna se ia luna curenta."""
    if month is None:
        first = now().astimezone(LOCAL_TZ).date().replace(day=1)
    else:
        year, mon = (int(part) for part in month.split("-"))
        first = date(year, mon, 1)
    if first.month == 12:
        next_first = date(first.year + 1, 1, 1)
    else:
        next_first = date(first.year, first.month + 1, 1)
    return first.strftime("%Y-%m"), first, next_first


def _utc_bounds(first: date, next_first: date) -> tuple[datetime, datetime]:
    return local_datetime(first, time()), local_datetime(next_first, time())


def financial(db: Session, month: str | None) -> FinancialReport:
    label, first, next_first = month_range(month)
    start, end = _utc_bounds(first, next_first)

    paid = Reservation.is_paid.is_(True)
    rows = db.execute(
        select(
            SportType.label,
            func.count(Reservation.id),
            func.coalesce(func.sum(case((paid, 1), else_=0)), 0),
            func.coalesce(func.sum(case((paid, Reservation.amount), else_=0)), 0),
        )
        .join(Resource, Reservation.resource_id == Resource.id)
        .outerjoin(SportType, Resource.sport_type_id == SportType.id)
        .where(
            Reservation.start_time >= start,
            Reservation.start_time < end,
            Reservation.status != ReservationStatus.CANCELLED,
        )
        .group_by(SportType.label)
        .order_by(SportType.label)
    ).all()

    breakdown = [
        SportRevenue(
            sport=sport or NO_SPORT,
            count=count,
            paid_count=paid_count,
            revenue=float(round(Decimal(revenue), 2)),
        )
        for sport, count, paid_count, revenue in rows
    ]
    paid_total = sum(item.paid_count for item in breakdown)
    return FinancialReport(
        month=label,
        total_revenue=round(sum(item.revenue for item in breakdown), 2),
        paid_count=paid_total,
        unpaid_count=sum(item.count for item in breakdown) - paid_total,
        breakdown_by_sport=breakdown,
    )


def _open_hours_in_month(resource: Resource, first: date, next_first: date) -> int:
    hours = 0
    day = first
    while day < next_first:
        interval = opening_hours(resource, day)
        if interval is not None:
            opens, closes = interval
            hours += int((closes - opens).total_seconds() // 3600)
        day += timedelta(days=1)
    return hours


def occupancy(db: Session, month: str | None) -> OccupancyReport:
    """Ore rezervate / ore de program, pe sport. Un interval din orar = o ora."""
    label, first, next_first = month_range(month)
    start, end = _utc_bounds(first, next_first)

    resources = db.scalars(select(Resource).where(Resource.is_active.is_(True))).unique().all()
    sport_of = {resource.id: resource.sport or NO_SPORT for resource in resources}

    total: dict[str, int] = defaultdict(int)
    for resource in resources:
        total[sport_of[resource.id]] += _open_hours_in_month(resource, first, next_first)

    booked: dict[str, int] = defaultdict(int)
    reservations = db.execute(
        select(Reservation.resource_id, Reservation.start_time, Reservation.end_time).where(
            Reservation.start_time < end,
            Reservation.end_time > start,
            Reservation.status != ReservationStatus.CANCELLED,
        )
    ).all()
    for resource_id, res_start, res_end in reservations:
        if resource_id not in sport_of:
            continue  # resursa a fost dezactivata, nu mai are ore de program in raport
        overlap = min(as_utc(res_end), end) - max(as_utc(res_start), start)
        booked[sport_of[resource_id]] += int(overlap.total_seconds() // 3600)

    by_sport = [
        SportOccupancy(
            sport=sport,
            total_slots=total[sport],
            booked_slots=booked[sport],
            rate=_rate(booked[sport], total[sport]),
        )
        for sport in sorted(total.keys() | booked.keys())
    ]
    return OccupancyReport(
        month=label,
        overall_rate=_rate(sum(booked.values()), sum(total.values())),
        slots_by_sport=by_sport,
    )


def _rate(booked: int, total: int) -> float:
    return round(booked * 100 / total, 1) if total else 0.0
