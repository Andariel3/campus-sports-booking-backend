from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import AdminUser
from app.db.session import get_db
from app.schemas.report import FinancialReport, OccupancyReport, ReportFormat
from app.services import report_export, report_service

router = APIRouter(prefix="/reports", tags=["reports"])

DbSession = Annotated[Session, Depends(get_db)]
Month = Annotated[
    str | None,
    Query(
        pattern=r"^\d{4}-(0[1-9]|1[0-2])$",
        description="Luna raportului, AAAA-LL (ex. 2026-11). Implicit luna curenta.",
        examples=["2026-11"],
    ),
]
Format = Annotated[ReportFormat, Query(alias="format", description="json sau fisier de descarcat")]

FILE_RESPONSES = {
    200: {
        "content": {
            "text/csv": {},
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": {},
            "application/pdf": {},
        }
    }
}


@router.get(
    "/financial",
    response_model=FinancialReport,
    responses=FILE_RESPONSES,
    summary="Raport financiar pe o luna (doar admin)",
    description="Venitul incasat si rezervarile platite / neplatite, pe sporturi. "
    "Rezervarile anulate nu sunt incluse.",
)
def financial(_: AdminUser, db: DbSession, month: Month = None, fmt: Format = ReportFormat.JSON):
    report = report_service.financial(db, month)
    if fmt == ReportFormat.JSON:
        return report
    title, header, rows = report_export.financial_table(report)
    return report_export.file_response("financiar", title, header, rows, fmt, report.month)


@router.get(
    "/occupancy",
    response_model=OccupancyReport,
    responses=FILE_RESPONSES,
    summary="Grad de ocupare pe o luna (doar admin)",
    description="Orele rezervate raportate la orele de program, pe sporturi.",
)
def occupancy(_: AdminUser, db: DbSession, month: Month = None, fmt: Format = ReportFormat.JSON):
    report = report_service.occupancy(db, month)
    if fmt == ReportFormat.JSON:
        return report
    title, header, rows = report_export.occupancy_table(report)
    return report_export.file_response("ocupare", title, header, rows, fmt, report.month)
