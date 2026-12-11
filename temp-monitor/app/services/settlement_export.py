"""结算单 Excel 导出：与页面详情、PDF 保持同一套实质业务字段。"""
from __future__ import annotations

from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.page import PageMargins

XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

_INK = "FF292524"
_MUTED = "FF57534E"
_PAPER = "FFFFFFFF"
_LABEL_BG = "FFF7F6F3"
_AMOUNT_BG = "FFFAF9F7"
_LINE = "FFD6D3D1"
_THIN = Side(style="thin", color=_LINE)
_CELL_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


def _number(value: Any) -> int | float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _text(value: Any) -> str:
    return "—" if value is None or value == "" else str(value)


def _service_period(task: dict[str, Any]) -> str:
    start = task.get("service_start")
    end = task.get("service_end")
    return f"{start} 至 {end}" if start and end else "—"


def _append_title(ws, title: str, data: dict[str, Any]) -> None:
    ws.merge_cells("A1:B1")
    ws["A1"] = f"项目名称：{_text(data.get('project_name'))}"
    ws["A1"].font = Font(name="微软雅黑", size=10, color=_MUTED)
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 22

    ws.merge_cells("A2:B2")
    ws["A2"] = f"服务单位：{_text(data.get('service_unit'))}"
    ws["A2"].font = Font(name="微软雅黑", size=10, color=_MUTED)
    ws["A2"].alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[2].height = 22

    ws.merge_cells("A3:B3")
    ws["A3"] = title
    ws["A3"].font = Font(name="微软雅黑", size=22, bold=True, color=_INK)
    ws["A3"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[3].height = 38

    ws.merge_cells("A4:B4")
    ws["A4"] = f"{_text(data.get('month'))} · 单据编号 {_text(data.get('id'))}"
    ws["A4"].font = Font(name="微软雅黑", size=10, color=_MUTED)
    ws["A4"].alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[4].height = 22


def _append_section(ws, row: int, title: str) -> int:
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=2)
    cell = ws.cell(row=row, column=1, value=title)
    cell.font = Font(name="微软雅黑", size=11, bold=True, color=_INK)
    cell.fill = PatternFill(fill_type=None)
    cell.border = Border(bottom=Side(style="medium", color=_INK))
    cell.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[row].height = 25
    return row + 1


def _append_detail(
    ws,
    row: int,
    label: str,
    value: Any,
    *,
    number_format: str | None = None,
    emphasis: bool = False,
) -> int:
    label_cell = ws.cell(row=row, column=1, value=label)
    value_cell = ws.cell(row=row, column=2, value=value)
    for cell in (label_cell, value_cell):
        cell.border = _CELL_BORDER
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        cell.font = Font(name="微软雅黑", size=10, color=_INK, bold=emphasis)
    label_cell.fill = PatternFill("solid", fgColor=_LABEL_BG)
    label_cell.font = Font(name="微软雅黑", size=10, color=_MUTED)
    label_cell.alignment = Alignment(vertical="center", wrap_text=True, indent=1)
    if isinstance(value, (int, float)):
        value_cell.alignment = Alignment(horizontal="right", vertical="center", indent=1)
    else:
        value_cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1)
    if number_format:
        value_cell.number_format = number_format
    if emphasis:
        label_cell.fill = PatternFill("solid", fgColor=_AMOUNT_BG)
        value_cell.fill = PatternFill("solid", fgColor=_AMOUNT_BG)
        value_cell.font = Font(name="微软雅黑", size=12, bold=True, color=_INK)
    ws.row_dimensions[row].height = 25 if len(str(value)) < 50 else 38
    return row + 1


def _append_signatures(ws, row: int) -> int:
    row += 1
    for label in ("甲方经办人：", "乙方确认人：", "日期："):
        ws.cell(row=row, column=1, value=label)
        ws.cell(row=row, column=1).font = Font(name="微软雅黑", size=10, color=_MUTED)
        ws.cell(row=row, column=1).alignment = Alignment(vertical="bottom")
        ws.cell(row=row, column=2).border = Border(bottom=_THIN)
        ws.row_dimensions[row].height = 30
        row += 1
    return row


def build_settlement_xlsx(data: dict[str, Any], kind: str) -> bytes:
    """生成结算单工作簿；不输出状态、操作人、附件和审计信息。"""
    if kind not in {"service", "power"}:
        raise ValueError("不支持的结算单类型")

    title = "服务费结算单" if kind == "service" else "转供电费结算单"
    task = data.get("task") or {}
    wb = Workbook()
    ws = wb.active
    ws.title = "结算单"
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 78
    wb.properties.creator = "温度监测管理平台"
    wb.properties.title = f"{data.get('month', '')}{title}"

    _append_title(ws, title, data)
    row = 6
    row = _append_section(ws, row, "一、单据信息")
    row = _append_detail(ws, row, "结算月份", _text(data.get("month")))
    row = _append_detail(ws, row, "单据编号", data.get("id"))
    row = _append_detail(ws, row, "服务期间", _service_period(task))
    row = _append_detail(ws, row, "供能季", _text(task.get("season")))

    if kind == "service":
        row += 1
        row = _append_section(ws, row, "二、考核依据")
        related_task = f"#{task.get('id')} · {task.get('month')}" if task.get("id") else "—"
        qualified = f"{task.get('qualified_count', 0)} / {task.get('total_count', 0)}" if task else "—"
        row = _append_detail(ws, row, "关联考核任务", related_task)
        row = _append_detail(ws, row, "达标次数", qualified)
        row = _append_detail(ws, row, "达标率", _number(data.get("pass_rate")), number_format="0.00%", emphasis=True)

        row += 1
        row = _append_section(ws, row, "三、服务费明细")
        row = _append_detail(ws, row, "服务费基准（元）", _number(data.get("base_amount")), number_format='¥ #,##0.00" 元"')
        row = _append_detail(ws, row, "扣费率", _number(data.get("deduct_rate")), number_format="0.00%")
        row = _append_detail(ws, row, "考核扣减金额（元）", _number(data.get("deduct_amount")), number_format='¥ #,##0.00" 元"')
        row = _append_detail(ws, row, "其他扣减金额（元）", _number(data.get("other_deduct_amount")), number_format='¥ #,##0.00" 元"')
        row = _append_detail(ws, row, "其他扣减说明", _text(data.get("other_deduct_note")) if data.get("other_deduct_note") else "无")
    else:
        row += 1
        row = _append_section(ws, row, "二、转供电费明细")
        row = _append_detail(ws, row, "甲方电价（元/kWh）", _number(data.get("party_a_price")), number_format="0.0000")
        row = _append_detail(ws, row, "乙方电价（含损耗，元/kWh）", _number(data.get("party_b_price")), number_format="0.000000")
        row = _append_detail(ws, row, "损耗率", _number(data.get("loss_rate")), number_format="0.00%")
        row = _append_detail(ws, row, "起码", _number(data.get("start_reading")), number_format="#,##0.00")
        row = _append_detail(ws, row, "止码", _number(data.get("end_reading")), number_format="#,##0.00")
        row = _append_detail(ws, row, "倍率", _number(data.get("multiplier")), number_format="0.####")
        row = _append_detail(ws, row, "用电量（kWh）", _number(data.get("power_usage")), number_format="#,##0.00")
        row = _append_detail(ws, row, "账单号", _text(data.get("bill_no")))

    row += 1
    row = _append_detail(ws, row, "应付金额（人民币）", _number(data.get("payable_amount")), number_format='¥ #,##0.00" 元"', emphasis=True)
    row = _append_detail(ws, row, "大写金额（人民币）", _text(data.get("payable_chinese")))
    row = _append_signatures(ws, row)
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=2)
    ws.cell(row=row, column=1, value="本单据由系统根据考核与结算数据生成。")
    ws.cell(row=row, column=1).font = Font(name="微软雅黑", size=9, color=_MUTED)
    ws.cell(row=row, column=1).alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[row].height = 22

    ws.freeze_panes = "A7"
    ws.print_area = f"A1:B{row}"
    ws.print_options.horizontalCentered = True
    ws.page_setup.orientation = "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins = PageMargins(left=0.35, right=0.35, top=0.45, bottom=0.45, header=0.2, footer=0.2)
    ws.oddFooter.center.text = "第 &P 页 / 共 &N 页"
    ws.oddFooter.center.size = 9
    ws.oddFooter.center.color = "57534E"

    buffer = BytesIO()
    wb.save(buffer)
    return buffer.getvalue()
