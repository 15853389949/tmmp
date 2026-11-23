"""导入解析单元测试：Excel/CSV 表头兼容、中英文列名、错误处理。"""
from __future__ import annotations

from io import BytesIO

import pytest

from app.services.importer import parse_rows


def _make_xlsx(headers, rows):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_parse_xlsx_chinese_headers():
    content = _make_xlsx(
        ["测点编号", "测温时间", "测温次序", "温度", "符合性"],
        [["T01", "2026-11-05 10:00:00", 1, "19.5", ""]],
    )
    rows, errors = parse_rows("data.xlsx", content)
    assert not errors
    assert len(rows) == 1
    assert rows[0]["point_no"] == "T01"
    assert rows[0]["measure_seq"] == 1
    assert rows[0]["temp_value"] == "19.5"


def test_parse_xlsx_english_headers():
    content = _make_xlsx(
        ["point_no", "measure_time", "measure_seq", "temp_value", "compliance"],
        [["T15", "2026-11-05 10:00:00", 2, "", "符合"]],
    )
    rows, errors = parse_rows("data.xlsx", content)
    assert not errors
    assert rows[0]["point_no"] == "T15"
    assert rows[0]["compliance"] == "符合"


def test_parse_csv():
    content = "测点编号,测温时间,测温次序,温度,符合性\nT02,2026-11-15 10:00:00,2,20.5,\n".encode("utf-8-sig")
    rows, errors = parse_rows("data.csv", content)
    assert not errors
    assert rows[0]["point_no"] == "T02"
    assert rows[0]["temp_value"] == "20.5"


def test_parse_missing_required_column():
    content = _make_xlsx(["测点编号", "温度"], [["T01", "19.5"]])
    rows, errors = parse_rows("bad.xlsx", content)
    assert rows == []
    assert any("measure_time" in e for e in errors)


def test_parse_unsupported_format():
    with pytest.raises(ValueError, match="不支持"):
        parse_rows("data.txt", b"anything")


def test_template_download():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        r = c.get("/api/v1/readings/template")
        assert r.status_code == 200
        assert "spreadsheetml" in r.headers["content-type"]
        from openpyxl import load_workbook

        wb = load_workbook(BytesIO(r.content))
        assert wb.active["A1"].value == "测点编号"
