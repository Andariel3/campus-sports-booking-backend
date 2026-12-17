"""Exportul rapoartelor lunare in CSV, Excel (openpyxl) si PDF (ReportLab).

Toate trei pornesc de la acelasi tabel (titlu, cap de tabel, randuri), ca sa arate la fel.
"""

import csv
import io
import unicodedata

from fastapi import Response
from openpyxl import Workbook
from openpyxl.styles import Font
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.core.clock import LOCAL_TZ, now
from app.schemas.report import FinancialReport, OccupancyReport, ReportFormat

Row = list[str | int | float]

MEDIA_TYPES = {
    ReportFormat.CSV: "text/csv; charset=utf-8",
    ReportFormat.XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ReportFormat.PDF: "application/pdf",
}


def financial_table(report: FinancialReport) -> tuple[str, Row, list[Row]]:
    header: Row = ["Sport", "Rezervari", "Achitate", "Neachitate", "Venit incasat (lei)"]
    rows: list[Row] = [
        [item.sport, item.count, item.paid_count, item.count - item.paid_count, item.revenue]
        for item in report.breakdown_by_sport
    ]
    rows.append(
        [
            "Total",
            report.paid_count + report.unpaid_count,
            report.paid_count,
            report.unpaid_count,
            report.total_revenue,
        ]
    )
    return f"Raport financiar {report.month}", header, rows


def occupancy_table(report: OccupancyReport) -> tuple[str, Row, list[Row]]:
    header: Row = ["Sport", "Ore in program", "Ore rezervate", "Grad de ocupare (%)"]
    rows: list[Row] = [
        [item.sport, item.total_slots, item.booked_slots, item.rate]
        for item in report.slots_by_sport
    ]
    rows.append(
        [
            "Total",
            sum(item.total_slots for item in report.slots_by_sport),
            sum(item.booked_slots for item in report.slots_by_sport),
            report.overall_rate,
        ]
    )
    return f"Grad de ocupare {report.month}", header, rows


def to_csv(header: Row, rows: list[Row]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerows(rows)
    # cu BOM Excel deschide corect diacriticele din numele sporturilor
    return buffer.getvalue().encode("utf-8-sig")


def to_xlsx(title: str, header: Row, rows: list[Row]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Raport"
    sheet.append([title])
    sheet["A1"].font = Font(bold=True, size=13)
    sheet.append([])
    sheet.append(header)
    for cell in sheet[3]:
        cell.font = Font(bold=True)
    for row in rows:
        sheet.append(row)
    for cell in sheet[sheet.max_row]:
        cell.font = Font(bold=True)  # randul de total
    for column in sheet.columns:
        width = max(len(str(cell.value or "")) for cell in column[2:])
        sheet.column_dimensions[column[0].column_letter].width = width + 4
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def _plain(value: object) -> str:
    """Fonturile standard din PDF nu au s si t cu virgula, asa ca scoatem diacriticele."""
    text = unicodedata.normalize("NFKD", str(value))
    return "".join(char for char in text if not unicodedata.combining(char))


def to_pdf(title: str, header: Row, rows: list[Row]) -> bytes:
    buffer = io.BytesIO()
    styles = getSampleStyleSheet()
    generated = now().astimezone(LOCAL_TZ).strftime("%d.%m.%Y %H:%M")
    table = Table([[_plain(value) for value in row] for row in [header, *rows]])
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e3a5f")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    document = SimpleDocTemplate(buffer, pagesize=A4, title=_plain(title))
    document.build(
        [
            Paragraph(_plain(title), styles["Title"]),
            Paragraph(f"Campus Sports Booking USV - generat la {generated}", styles["Normal"]),
            Spacer(1, 16),
            table,
        ]
    )
    return buffer.getvalue()


def file_response(
    name: str, title: str, header: Row, rows: list[Row], fmt: ReportFormat, month: str
) -> Response:
    if fmt == ReportFormat.CSV:
        content = to_csv(header, rows)
    elif fmt == ReportFormat.XLSX:
        content = to_xlsx(title, header, rows)
    elif fmt == ReportFormat.PDF:
        content = to_pdf(title, header, rows)
    else:
        raise ValueError(f"format necunoscut: {fmt}")
    filename = f"raport_{name}_{month}.{fmt.value}"
    return Response(
        content,
        media_type=MEDIA_TYPES[fmt],
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
