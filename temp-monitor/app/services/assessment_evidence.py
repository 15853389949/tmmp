"""考核依据附件：16×3 测温矩阵与扣减依据的 Excel 导出。"""
from __future__ import annotations

from decimal import Decimal
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.page import PageMargins
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.rules import DEFAULT_PROJECT_NAME, DEFAULT_SERVICE_UNIT
from app.models import Assessment, AssessmentItem, Attachment, Point, Reading
from app.services.assessment import list_deductions

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_INK = "FF292524"
_MUTED = "FF57534E"
_LINE = "FFD6D3D1"
_LABEL_BG = "FFF7F6F3"
_THIN = Side(style="thin", color=_LINE)
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def _fmt_number(value: Decimal | None) -> str:
    if value is None:
        return "—"
    text = format(value.normalize(), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _status(reading: Reading | None) -> str:
    if reading is None:
        return "未测温"
    if not reading.in_business_hour:
        return "未参与判定"
    return "达标" if reading.is_qualified else "不达标"


def build_evidence_data(
    db: Session,
    task: Assessment,
    project_name: str = DEFAULT_PROJECT_NAME,
    service_unit: str = DEFAULT_SERVICE_UNIT,
) -> dict[str, Any]:
    points = {
        point.id: point
        for point in db.scalars(
            select(Point).where(Point.is_deleted.is_(False)).order_by(Point.point_no)
        ).all()
    }
    items = db.scalars(
        select(AssessmentItem)
        .where(AssessmentItem.assess_id == task.id, AssessmentItem.is_deleted.is_(False))
        .order_by(AssessmentItem.id)
    ).all()
    readings = db.scalars(
        select(Reading)
        .where(Reading.assess_id == task.id, Reading.is_deleted.is_(False))
    ).all()
    reading_map = {
        (reading.point_id, reading.measure_seq): reading
        for reading in readings
    }
    dates = task.measure_dates if isinstance(task.measure_dates, list) else []
    cells: list[dict[str, Any]] = []
    valid_count = 0
    qualified_count = 0
    abnormal_count = 0
    out_of_hours = 0

    point_ids = sorted(
        {item.point_id for item in items},
        key=lambda pid: points[pid].point_no if pid in points else "",
    )
    for point_id in point_ids:
        point = points.get(point_id)
        if point is None:
            continue
        values = []
        qualified_in_row = 0
        for seq in (1, 2, 3):
            reading = reading_map.get((point.id, seq))
            if reading is not None:
                valid_count += 1
                if reading.is_qualified:
                    qualified_count += 1
                    qualified_in_row += 1
                if reading.compliance == "异常":
                    abnormal_count += 1
                if not reading.in_business_hour:
                    out_of_hours += 1
            raw = (
                _fmt_number(reading.temp_value)
                if point.point_type == "spatial" and reading is not None
                else (reading.compliance or "—") if reading is not None else "—"
            )
            values.append({
                "measure_seq": seq,
                "date": dates[seq - 1] if len(dates) >= seq else "—",
                "value": raw,
                "status": _status(reading),
            })
        cells.append({
            "point_no": point.point_no,
            "location": f"{point.floor} {point.location}".strip(),
            "qualified_in_row": qualified_in_row,
            "values": values,
        })

    deductions = []
    for row in list_deductions(db, task.id):
        attachment = db.get(Attachment, row.attachment_id) if row.attachment_id else None
        deductions.append({
            "item_no": row.item_no,
            "subject": row.subject,
            "amount": str(row.amount),
            "note": row.note,
            "attachment_name": attachment.file_name if attachment else None,
        })

    return {
        "project_name": project_name,
        "service_unit": service_unit,
        "task_id": task.id,
        "month": task.month,
        "season": "供热季" if task.season == "heating" else "供冷季",
        "service_start": task.service_start.isoformat() if task.service_start else "—",
        "service_end": task.service_end.isoformat() if task.service_end else "—",
        "measure_dates": dates,
        "cells": cells,
        "expected_count": 48,
        "valid_count": valid_count,
        "qualified_count": qualified_count,
        "abnormal_count": abnormal_count,
        "out_of_hours_count": out_of_hours,
        "pass_rate": str(task.pass_rate),
        "deduction_total": str(sum((Decimal(row["amount"]) for row in deductions), Decimal("0"))),
        "deductions": deductions,
    }


def _style_title(ws, row: int, text: str, size: int = 11, bold: bool = False) -> None:
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=6)
    cell = ws.cell(row=row, column=1, value=text)
    cell.font = Font(name="微软雅黑", size=size, bold=bold, color=_INK)
    cell.alignment = Alignment(horizontal="center" if size >= 16 else "left", vertical="center")
    ws.row_dimensions[row].height = 26 if size < 16 else 34


def _style_row(ws, row: int, values: list[Any], *, bold: bool = False, fill: bool = False) -> None:
    for col, value in enumerate(values, start=1):
        cell = ws.cell(row=row, column=col, value=value)
        cell.border = _BORDER
        cell.font = Font(name="微软雅黑", size=9, bold=bold, color=_INK)
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        if fill:
            cell.fill = PatternFill("solid", fgColor=_LABEL_BG)


def build_evidence_xlsx(data: dict[str, Any]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "考核依据"
    ws.sheet_view.showGridLines = False
    for col, width in {"A": 11, "B": 24, "C": 20, "D": 20, "E": 20, "F": 12}.items():
        ws.column_dimensions[col].width = width

    _style_title(ws, 1, f"项目名称：{data['project_name']}")
    _style_title(ws, 2, f"服务单位：{data['service_unit']}")
    _style_title(ws, 3, "考核依据附件", size=20, bold=True)
    ws.merge_cells("A4:F4")
    ws["A4"] = (
        f"任务编号 #{data['task_id']} · 考核月份 {data['month']} · {data['season']} · "
        f"服务期间 {data['service_start']} 至 {data['service_end']}"
    )
    ws["A4"].font = Font(name="微软雅黑", size=10, color=_MUTED)
    ws["A4"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[4].height = 22

    dates = data.get("measure_dates") or []
    date_text = " / ".join(dates) if dates else "—"
    ws.merge_cells("A5:F5")
    ws["A5"] = (
        f"三次测温日期：{date_text}    应测 {data['expected_count']} 次 · 有效 {data['valid_count']} 次 · "
        f"达标 {data['qualified_count']} 次 · 异常 {data['abnormal_count']} 次 · "
        f"非营业时段 {data['out_of_hours_count']} 次 · 达标率 {float(data['pass_rate']) * 100:.2f}%"
    )
    ws["A5"].font = Font(name="微软雅黑", size=9, color=_INK)
    ws["A5"].alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[5].height = 24

    header_row = 7
    _style_row(ws, header_row, [
        "测点", "位置", f"第1次\n{dates[0] if len(dates) > 0 else ''}",
        f"第2次\n{dates[1] if len(dates) > 1 else ''}",
        f"第3次\n{dates[2] if len(dates) > 2 else ''}", "达标次数",
    ], bold=True, fill=True)
    ws.row_dimensions[header_row].height = 30

    row = header_row + 1
    for cell_data in data["cells"]:
        values = [
            cell_data["point_no"],
            cell_data["location"],
            *[f"{item['value']}｜{item['status']}" for item in cell_data["values"]],
            cell_data["qualified_in_row"],
        ]
        _style_row(ws, row, values)
        ws.row_dimensions[row].height = 20
        row += 1

    row += 1
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=6)
    ws.cell(row=row, column=1, value="其他扣减依据")
    ws.cell(row=row, column=1).font = Font(name="微软雅黑", size=11, bold=True, color=_INK)
    ws.cell(row=row, column=1).border = Border(bottom=Side(style="medium", color=_INK))
    row += 1

    deductions = data.get("deductions") or []
    if deductions:
        _style_row(ws, row, ["序号", "扣减事项", "金额（元）", "扣减说明", "凭据", ""], bold=True, fill=True)
        ws.merge_cells(start_row=row, start_column=5, end_row=row, end_column=6)
        row += 1
        for item in deductions:
            _style_row(ws, row, [
                item["item_no"], item["subject"], float(item["amount"]),
                item["note"], item.get("attachment_name") or "已归档", "",
            ])
            ws.merge_cells(start_row=row, start_column=5, end_row=row, end_column=6)
            ws.cell(row=row, column=3).number_format = '¥ #,##0.00" 元"'
            ws.row_dimensions[row].height = 30
            row += 1
        _style_row(ws, row, ["合计", "", float(data["deduction_total"]), "", "", ""], bold=True)
        ws.merge_cells(start_row=row, start_column=2, end_row=row, end_column=6)
        ws.cell(row=row, column=3).number_format = '¥ #,##0.00" 元"'
        row += 1
    else:
        _style_row(ws, row, ["其他扣减", "无", "", "", "", ""])
        ws.merge_cells(start_row=row, start_column=2, end_row=row, end_column=6)
        row += 1

    row += 1
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=6)
    ws.cell(row=row, column=1, value="说明：仅营业时段内数据参与达标判定；完整附件凭据保留在系统中。")
    ws.cell(row=row, column=1).font = Font(name="微软雅黑", size=9, color=_MUTED)

    ws.freeze_panes = f"A{header_row + 1}"
    ws.print_area = f"A1:F{row}"
    ws.print_options.horizontalCentered = True
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1 if len(deductions) <= 3 else 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins = PageMargins(left=0.25, right=0.25, top=0.3, bottom=0.3, header=0.1, footer=0.1)
    ws.oddFooter.center.text = "第 &P 页 / 共 &N 页"
    ws.oddFooter.center.size = 8
    ws.oddFooter.center.color = "57534E"

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
