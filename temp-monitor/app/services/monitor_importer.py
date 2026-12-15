"""平台监测数据导入解析：把导出的 .xls/.xlsx/.csv 解析为统一行字典。

仅提取联动关注字段：房间名称、室内温度、供暖状态、采集时间。
数据仅作人工测温的参考/佐证，不写入考核与结算链路。

与现有 importer.py（人工测温模板）的区别：
- 本模块面向平台原生导出文件，表头固定且列多（样本 26 列），按别名定位关注列；
- 温度在平台文件中是文本型数字，需显式转 Decimal 并保留两位小数；
- 采集时间精确到秒，解析为 datetime。
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO, StringIO
from pathlib import Path

# 平台导出关注列（内部字段名）
FIELDS = ["room_name", "temp_value", "heat_status", "collect_time"]

# 表头别名（平台列名为准，兼容常见变体）
HEADER_ALIASES = {
    "room_name": ["房间名称", "room_name", "房间"],
    "temp_value": ["室内温度", "温度", "室温℃", "室温", "temp_value", "室内温度(℃)"],
    "heat_status": ["供暖状态", "heat_status", "供热状态"],
    "collect_time": ["采集时间", "collect_time", "采集日期", "数据时间", "测温时间"],
}
REQUIRED = {"room_name", "temp_value", "collect_time"}


def _normalize_headers(raw: list) -> dict[int, str]:
    """把表头映射到标准字段名，返回 {列索引: 标准字段名}。"""
    mapping: dict[int, str] = {}
    for idx, cell in enumerate(raw):
        text = str(cell).strip() if cell is not None else ""
        for std, aliases in HEADER_ALIASES.items():
            if text in aliases:
                mapping[idx] = std
                break
    return mapping


def parse_rows(filename: str, content: bytes) -> tuple[list[dict], list[str]]:
    """解析平台导出文件，返回 (原始行字典列表, 错误列表)。

    行字典仅含关注字段的原始值（未做数值/时间转换），转换由服务层负责，
    以便错误行能按行号精确反馈。
    """
    suffix = Path(filename or "").suffix.lower()
    if suffix == ".csv":
        rows = _read_csv(content)
    elif suffix == ".xls":
        rows = _read_xls(content)
    elif suffix in (".xlsx", ".xlsm"):
        rows = _read_xlsx(content)
    else:
        raise ValueError("不支持的文件格式，请上传 .xls / .xlsx 或 .csv")
    if not rows:
        return [], ["文件为空"]
    return _apply_mapping(rows[1:], _normalize_headers(rows[0]))


def _read_csv(content: bytes) -> list[list]:
    text = content.decode("utf-8-sig", errors="replace")
    rows = [list(r) for r in __import__("csv").reader(StringIO(text))]
    return [r for r in rows if any(c and str(c).strip() for c in r)]


def _read_xls(content: bytes) -> list[list]:
    import xlrd

    wb = xlrd.open_workbook(file_contents=content)
    sh = wb.sheet_by_index(0)
    rows = [sh.row_values(r) for r in range(sh.nrows)]
    return [r for r in rows if any(c is not None and str(c).strip() for c in r)]


def _read_xlsx(content: bytes) -> list[list]:
    from openpyxl import load_workbook

    wb = load_workbook(BytesIO(content), data_only=True, read_only=True)
    ws = wb.active
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    return [r for r in rows if any(c is not None and str(c).strip() for c in r)]


def _apply_mapping(rows_raw: list[list], mapping: dict[int, str]) -> tuple[list[dict], list[str]]:
    missing = REQUIRED - set(mapping.values())
    if missing:
        return [], [f"缺少必填列：{', '.join(sorted(missing))}"]
    result = []
    for row in rows_raw:
        item = {std: row[i] if i < len(row) else None for i, std in mapping.items()}
        result.append(item)
    return result, []


def coerce_temp(value) -> Decimal:
    """室内温度文本转 Decimal，保留两位小数。"""
    if value is None or str(value).strip() == "":
        raise ValueError("室内温度为空")
    try:
        return Decimal(str(value).strip()).quantize(Decimal("0.01"))
    except InvalidOperation as e:
        raise ValueError(f"室内温度不是有效数字：{value}") from e


def coerce_collect_time(value) -> datetime:
    """采集时间转 datetime：支持 datetime 对象与 yyyy-MM-dd HH:mm:ss 文本。"""
    if value is None or str(value).strip() == "":
        raise ValueError("采集时间为空")
    if isinstance(value, datetime):
        return value.replace(microsecond=0)
    if hasattr(value, "isoformat"):  # date 对象
        return datetime.fromisoformat(value.isoformat())
    text = str(value).strip().replace("T", " ")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M:%S"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    raise ValueError(f"采集时间格式无法识别：{value}")
