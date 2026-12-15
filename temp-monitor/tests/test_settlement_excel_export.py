"""结算单 Excel 导出回归：字段精简、数值格式、权限与审计。"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import pytest
from docx import Document
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import get_db
from app.main import app
from app.models import Assessment, AuditLog, Base, PowerSettlement, ServiceSettlement
from app.services.bootstrap import ensure_defaults
from app.services.document_export import DOCX_MEDIA_TYPE, PDF_MEDIA_TYPE
from app.services.settlement_export import XLSX_MEDIA_TYPE


@pytest.fixture
def export_client():
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine, autoflush=False)()
    ensure_defaults(session)
    task = Assessment(
        month="2026-12",
        season="heating",
        service_start=date(2026, 11, 15),
        service_end=date(2026, 12, 14),
        measure_dates=["2026-11-20", "2026-12-05", "2026-12-10"],
        qualified_count=45,
        total_count=48,
        pass_rate=Decimal("0.937500"),
        status="已锁定",
        created_by="admin",
    )
    session.add(task)
    session.flush()
    service = ServiceSettlement(
        month="2026-12",
        assess_id=task.id,
        pass_rate=Decimal("0.937500"),
        deduct_rate=Decimal("0.0200"),
        base_amount=Decimal("205000.00"),
        deduct_amount=Decimal("4100.00"),
        other_deduct_amount=Decimal("1000.00"),
        other_deduct_note="合同其他违约扣减",
        payable_amount=Decimal("199900.00"),
        status="已锁定",
        sign_file_id=99,
        invoice_file_id=98,
        created_by="admin",
        updated_by="admin",
    )
    power = PowerSettlement(
        month="2026-12",
        party_a_price=Decimal("0.8000"),
        party_b_price=Decimal("0.851064"),
        loss_rate=Decimal("0.0600"),
        start_reading=Decimal("1000.00"),
        end_reading=Decimal("11000.00"),
        multiplier=Decimal("1.0000"),
        power_usage=Decimal("10000.00"),
        bill_no="SD-202612",
        payable_amount=Decimal("8510.64"),
        status="已锁定",
        sign_file_id=97,
        bill_file_id=96,
        created_by="admin",
        updated_by="admin",
    )
    session.add_all([service, power])
    session.commit()

    def override_db():
        yield session

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            yield client, session, service.id, power.id
    finally:
        app.dependency_overrides.clear()
        session.close()
        engine.dispose()


def _login(client: TestClient) -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _rows(content: bytes):
    workbook = load_workbook(BytesIO(content), data_only=True)
    sheet = workbook["结算单"]
    values = [cell.value for row in sheet.iter_rows() for cell in row if cell.value is not None]
    return sheet, values


def _assert_no_process_metadata(values):
    forbidden = (
        "结算状态", "生成人", "任务状态", "附件与留痕", "签字件", "发票附件", "账单附件",
        "最后更新人", "最后更新时间", "已锁定",
    )
    assert not any(item in str(value) for value in values for item in forbidden)


def _value_for(sheet, label: str):
    for row in sheet.iter_rows(min_col=1, max_col=2):
        if row[0].value == label:
            return row[1].value, row[1].number_format
    raise AssertionError(f"Excel 中缺少字段：{label}")


def test_service_export_contains_only_business_fields(export_client):
    client, session, service_id, _ = export_client
    response = client.get(
        f"/api/v1/settlements/service/{service_id}/export/xlsx",
        headers=_login(client),
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == XLSX_MEDIA_TYPE
    assert "filename*=UTF-8''" in response.headers["content-disposition"]
    sheet, values = _rows(response.content)
    _assert_no_process_metadata(values)
    assert "服务费结算单" in values
    assert "2026-11-15 至 2026-12-14" in values
    assert "供热季" in values
    assert _value_for(sheet, "达标次数")[0] == "45 / 48"
    for label in ("服务费基准（元）", "考核扣减金额（元）", "其他扣减金额（元）"):
        assert "元" in _value_for(sheet, label)[1]
    pass_rate, pass_format = _value_for(sheet, "达标率")
    assert pass_rate == pytest.approx(0.9375)
    assert pass_format == "0.00%"
    payable, payable_format = _value_for(sheet, "应付金额（人民币）")
    assert payable == pytest.approx(199900.0)
    assert "0.00" in payable_format and "元" in payable_format
    assert _value_for(sheet, "大写金额（人民币）")[0] == "壹拾玖万玖仟玖佰元整"
    assert all(cell.fill.fgColor.rgb != "FF292524" for row in sheet.iter_rows() for cell in row)
    audit = session.scalar(select(AuditLog).where(AuditLog.action == "导出结算单Excel"))
    assert audit is not None and audit.object_id == service_id


def test_power_export_contains_only_business_fields(export_client):
    client, _, _, power_id = export_client
    response = client.get(
        f"/api/v1/settlements/power/{power_id}/export/xlsx",
        headers=_login(client),
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == XLSX_MEDIA_TYPE
    sheet, values = _rows(response.content)
    _assert_no_process_metadata(values)
    assert "转供电费结算单" in values
    assert _value_for(sheet, "账单号")[0] == "SD-202612"
    usage, usage_format = _value_for(sheet, "用电量（kWh）")
    assert usage == pytest.approx(10000.0)
    assert "0.00" in usage_format
    loss_rate, loss_format = _value_for(sheet, "损耗率")
    assert loss_rate == pytest.approx(0.06)
    assert loss_format == "0.00%"
    payable, payable_format = _value_for(sheet, "应付金额（人民币）")
    assert payable == pytest.approx(8510.64)
    assert "元" in payable_format
    assert all(cell.fill.fgColor.rgb != "FF292524" for row in sheet.iter_rows() for cell in row)


def test_frontend_settlement_amount_labels_include_currency_unit():
    source = (Path(__file__).parents[1] / "web" / "src" / "components" / "SettlementDetailDialog.vue").read_text(encoding="utf-8")
    assert "¥ ${moneyFormatter.format(n)} 元" in source
    assert "大写：人民币{{ data.payable_chinese }}" in source


def test_frontend_power_document_export_buttons_are_enabled():
    source = (Path(__file__).parents[1] / "web" / "src" / "components" / "SettlementDetailDialog.vue").read_text(encoding="utf-8")
    assert "settlementsApi.exportPowerPdf" in source
    assert "settlementsApi.exportPowerDocx" in source
    assert '<button class="btn" :disabled="exportingPdf"' in source
    assert '<button class="btn" :disabled="exportingDocx"' in source
    assert "if (props.kind === 'power')" not in source


def test_export_requires_member_and_missing_settlement_returns_404(export_client):
    client, _, service_id, power_id = export_client
    assert client.get(f"/api/v1/settlements/service/{service_id}/export/xlsx").status_code == 403
    assert client.get(f"/api/v1/settlements/power/{power_id}/export/xlsx").status_code == 403
    headers = _login(client)
    assert client.get("/api/v1/settlements/service/999999/export/xlsx", headers=headers).status_code == 404
    assert client.get("/api/v1/settlements/power/999999/export/xlsx", headers=headers).status_code == 404


def test_power_docx_export_uses_assessment_style_and_business_fields(export_client):
    client, session, _, power_id = export_client
    response = client.get(
        f"/api/v1/settlements/power/{power_id}/export/docx",
        headers=_login(client),
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == DOCX_MEDIA_TYPE
    assert "filename*=UTF-8''" in response.headers["content-disposition"]
    document = Document(BytesIO(response.content))
    text = "\n".join(
        [p.text for p in document.paragraphs]
        + [cell.text for table in document.tables for row in table.rows for cell in row.cells]
    )
    assert "转供电费结算单" in text
    assert "淄博商厦总店" in text and "山东泰和热力股份有限公司" in text
    assert "¥ 8,510.64 元" in text
    assert "0.8000 元/kWh" in text and "0.851064 元/kWh" in text
    assert "10,000.00 kWh" in text and "SD-202612" in text
    detail = next(table for table in document.tables if len(table.rows) == 5 and len(table.columns) == 4)
    assert detail.cell(4, 3).text == "¥ 8,510.64 元"
    audit = session.scalar(select(AuditLog).where(AuditLog.action == "导出转供电费结算单DOCX"))
    assert audit is not None and audit.object_id == power_id


def test_power_pdf_export_uses_document_builder(export_client, monkeypatch):
    client, session, _, power_id = export_client
    captured: dict[str, str] = {}

    def fake_build_pdf(html: str) -> bytes:
        captured["html"] = html
        return b"%PDF-1.4\npower-settlement"

    monkeypatch.setattr("app.api.v1.settlements.build_pdf", fake_build_pdf)
    response = client.get(
        f"/api/v1/settlements/power/{power_id}/export/pdf",
        headers=_login(client),
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == PDF_MEDIA_TYPE
    assert response.content == b"%PDF-1.4\npower-settlement"
    assert "转供电费结算单" in captured["html"]
    assert "¥ 8,510.64 元" in captured["html"]
    assert "0.851064 元/kWh" in captured["html"]
    assert "10,000.00 kWh" in captured["html"]
    audit = session.scalar(select(AuditLog).where(AuditLog.action == "导出转供电费结算单PDF"))
    assert audit is not None and audit.object_id == power_id


def test_power_document_export_requires_member_and_missing_returns_404(export_client):
    client, _, _, power_id = export_client
    for fmt in ("pdf", "docx"):
        assert client.get(f"/api/v1/settlements/power/{power_id}/export/{fmt}").status_code == 403
    headers = _login(client)
    for fmt in ("pdf", "docx"):
        assert client.get(f"/api/v1/settlements/power/999999/export/{fmt}", headers=headers).status_code == 404
