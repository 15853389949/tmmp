"""PDF/DOCX 导出版式回归：单页 A4、甲乙方、金额单位与真实表格结构。"""
from __future__ import annotations

from io import BytesIO
from zipfile import ZipFile

import pytest
from docx import Document
from pypdf import PdfReader

from app.services.document_export import (
    build_assessment_docx,
    build_pdf,
    build_power_docx,
    build_service_docx,
    render_assessment_html,
    render_power_html,
    render_service_html,
)


def _service_data() -> dict:
    return {
        "id": 1,
        "month": "2026-12",
        "project_name": "淄博商厦总店冷热联供能源托管技术服务项目",
        "service_unit": "山东泰和热力股份有限公司",
        "payable_amount": "205000.00",
        "payable_chinese": "贰拾万零伍仟元整",
        "pass_rate": "1.000000",
        "deduct_rate": "0.0000",
        "base_amount": "205000.00",
        "deduct_amount": "0.00",
        "other_deduct_amount": "0.00",
        "other_deduct_note": "无",
        "task": {
            "id": 1,
            "month": "2026-12",
            "season": "供热季",
            "service_start": "2026-11-15",
            "service_end": "2026-12-14",
            "qualified_count": 48,
            "total_count": 48,
        },
    }


def _power_data() -> dict:
    return {
        "id": 2,
        "month": "2026-12",
        "project_name": "淄博商厦总店冷热联供能源托管技术服务项目",
        "service_unit": "山东泰和热力股份有限公司",
        "payable_amount": "8510.64",
        "payable_chinese": "捌仟伍佰壹拾元陆角肆分",
        "party_a_price": "0.8000",
        "party_b_price": "0.851064",
        "loss_rate": "0.0600",
        "start_reading": "1000.00",
        "end_reading": "11000.00",
        "multiplier": "1.0000",
        "power_usage": "10000.00",
        "bill_no": "SD-202612",
        "task": {
            "id": 1,
            "month": "2026-12",
            "season": "供热季",
            "service_start": "2026-11-15",
            "service_end": "2026-12-14",
        },
    }


def _assessment_data() -> dict:
    cells = []
    for idx in range(1, 17):
        cells.append({
            "point_no": f"T{idx:02d}",
            "location": f"{idx}F-E 测试位置",
            "qualified_in_row": 3,
            "values": [
                {"measure_seq": 1, "value": "20", "status": "达标"},
                {"measure_seq": 2, "value": "21", "status": "达标"},
                {"measure_seq": 3, "value": "22", "status": "达标"},
            ],
        })
    return {
        "project_name": "淄博商厦总店冷热联供能源托管技术服务项目",
        "service_unit": "山东泰和热力股份有限公司",
        "task_id": 1,
        "month": "2026-12",
        "season": "供热季",
        "measure_dates": ["2026-11-26", "2026-12-07", "2026-12-11"],
        "cells": cells,
        "expected_count": 48,
        "valid_count": 48,
        "qualified_count": 48,
        "abnormal_count": 0,
        "out_of_hours_count": 0,
        "pass_rate": "1.000000",
        "deductions": [],
    }


def _docx_text(content: bytes) -> str:
    document = Document(BytesIO(content))
    parts = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)
    for section in document.sections:
        parts.extend(p.text for p in section.footer.paragraphs)
    return "\n".join(parts)


def test_html_templates_match_required_brand_and_units():
    service = render_service_html(_service_data())
    assessment = render_assessment_html(_assessment_data())
    power = render_power_html(_power_data())
    for html in (service, assessment, power):
        assert "淄博商厦总店" in html
        assert "山东泰和热力股份有限公司" in html
        assert "95331" not in html
        assert "127.0.0.1" not in html
        assert "@page{size:A4;margin:0;}" in html
    assert "¥ 205,000.00 元" in service
    assert "0.00%" in service
    assert assessment.count('<tr><td class="pt">') == 16
    assert "2026-11-26" in assessment and "2026-12-07" in assessment and "2026-12-11" in assessment
    assert "转供电费结算单" in power
    assert "¥ 8,510.64 元" in power
    assert "0.8000 元/kWh" in power and "0.851064 元/kWh" in power
    assert "10,000.00 kWh" in power and "SD-202612" in power
    assert "人民币捌仟伍佰壹拾元陆角肆分" in power
    assert 'class="doc-badge outline"' in power


def test_docx_templates_are_valid_and_keep_table_structure():
    service = build_service_docx(_service_data())
    assessment = build_assessment_docx(_assessment_data())
    power = build_power_docx(_power_data())
    for content in (service, assessment, power):
        with ZipFile(BytesIO(content)) as archive:
            assert "word/document.xml" in archive.namelist()
        text = _docx_text(content)
        assert "淄博商厦总店" in text
        assert "山东泰和热力股份有限公司" in text
        assert "95331" not in text and "127.0.0.1" not in text
    assert "¥ 205,000.00 元" in _docx_text(service)
    document = Document(BytesIO(assessment))
    matrix = next(table for table in document.tables if len(table.rows) == 17 and len(table.columns) == 6)
    assert matrix.cell(0, 2).text == "2026-11-26"
    assert matrix.cell(16, 0).text == "T16"
    assert matrix.cell(16, 5).text == "3/3"
    power_doc = Document(BytesIO(power))
    detail = next(table for table in power_doc.tables if len(table.rows) == 5 and len(table.columns) == 4)
    assert detail.cell(0, 1).text == "0.8000 元/kWh"
    assert detail.cell(0, 3).text == "0.851064 元/kWh"
    assert detail.cell(3, 3).text == "10,000.00 kWh"
    assert detail.cell(4, 3).text == "¥ 8,510.64 元"
    assert "转供电费结算单" in _docx_text(power)


def test_pdf_templates_are_single_a4_pages():
    for html in (
        render_service_html(_service_data()),
        render_assessment_html(_assessment_data()),
        render_power_html(_power_data()),
    ):
        reader = PdfReader(BytesIO(build_pdf(html)))
        assert len(reader.pages) == 1
        assert float(reader.pages[0].mediabox.width) == pytest.approx(595.28, abs=2)
        assert float(reader.pages[0].mediabox.height) == pytest.approx(841.89, abs=2)
