"""Rapoartele lunare pentru admin, in forma din Swagger (FinancialReport, OccupancyReport)."""

from enum import StrEnum

from app.schemas.resource import CamelModel


class ReportFormat(StrEnum):
    JSON = "json"
    CSV = "csv"
    XLSX = "xlsx"
    PDF = "pdf"


class SportRevenue(CamelModel):
    sport: str
    revenue: float
    count: int
    # nu e in Swagger, dar e util in export (cate din count sunt platite)
    paid_count: int


class FinancialReport(CamelModel):
    month: str
    total_revenue: float
    paid_count: int
    unpaid_count: int
    breakdown_by_sport: list[SportRevenue]


class SportOccupancy(CamelModel):
    sport: str
    total_slots: int
    booked_slots: int
    rate: float


class OccupancyReport(CamelModel):
    month: str
    overall_rate: float
    slots_by_sport: list[SportOccupancy]
