"""测温数据导入解析：统一解析 Excel(.xlsx) 与 CSV(.csv) 为行字典。

所有数据来自人工录入/导入。列名兼容中英文表头，降低甲方填写门槛。
"""
from __future__ import annotations

from io import StringIO
from pathlib import Path

# 标准列（内部字段名）
COLUMNS = ["point_no", "measure_time", "measure_seq", "temp_value", "compliance"]
# 中英文表头别名
HEADER_ALIASES = {
    "point_no": ["point_no", "测点编号", "测点", "编号"],
    "measure_time": ["measure_time", "测温时间", "时间"],
    "measure_seq": ["measure_seq", "测温次序", "次数", "第几次"],
    "temp_value": ["temp_value", "温度", "温度值"],
    "compliance": ["compliance", "符合性", "是否符合"],
}
REQUIRED = {"point_no", "measure_time", "measure_seq"}


def _normalize_headers(raw: list) -> dict[int, str]:
    """把表头映射到标准列名，返回 {列索引: 标准字段名}。"""
    mapping: dict[int, str] = {}
    for idx, cell in enumerate(raw):
        text = str(cell).strip() if cell is not None else ""
        for std, aliases in HEADER_ALIASES.items():
            if text in aliases:
                mapping[idx] = std
                break
    return mapping


def parse_rows(filename: str, content: bytes) -> tuple[list[dict], list[str]]:
    """解析上传文件内容，返回 (行字典列表, 错误列表)。"""
    suffix = Path(filename or "").suffix.lower()
    if suffix == ".csv":
        return _parse_csv(content)
    if suffix in (".xlsx", ".xlsm"):
        return _parse_xlsx(content)
    raise ValueError("不支持的文件格式，请上传 .xlsx 或 .csv")


def _apply_mapping(rows_raw: list[list], mapping: dict[int, str]) -> tuple[list[dict], list[str]]:
    errors = []
    missing = REQUIRED - set(mapping.values())
    if missing:
        return [], [f"缺少必填列：{', '.join(sorted(missing))}"]
    result = []
    for idx, row in enumerate(rows_raw, start=2):
        item = {}
        for col_idx, std in mapping.items():
            item[std] = row[col_idx] if col_idx < len(row) else None
        result.append(item)
    return result, errors


def _parse_csv(content: bytes) -> tuple[list[dict], list[str]]:
    text = content.decode("utf-8-sig", errors="replace")
    rows = [list(r) for r in __import__("csv").reader(StringIO(text))]
    rows = [r for r in rows if any(c and str(c).strip() for c in r)]
    if not rows:
        return [], ["文件为空"]
    return _apply_mapping(rows[1:], _normalize_headers(rows[0]))


def _parse_xlsx(content: bytes) -> tuple[list[dict], list[str]]:
    from openpyxl import load_workbook

    from io import BytesIO

    wb = load_workbook(BytesIO(content), data_only=True, read_only=True)
    ws = wb.active
    rows = [list(r) for r in ws.iter_rows(values_only=True)]
    rows = [r for r in rows if any(c is not None and str(c).strip() for c in r)]
    if not rows:
        return [], ["文件为空"]
    return _apply_mapping(rows[1:], _normalize_headers(rows[0]))


def coerce_time(value) -> str:
    """把 datetime/date/字符串统一为 ISO 字符串。"""
    if value is None:
        raise ValueError("测温时间不能为空")
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value).strip()
