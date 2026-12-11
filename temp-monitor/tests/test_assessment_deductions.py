"""其他扣减、受控变更、系统参数与考核依据附件回归。"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from sqlalchemy import create_engine

from app.database import get_db
from app.main import app
from app.models import (
    Assessment,
    Attachment,
    Base,
    Point,
    ServiceSettlement,
    SettlementChange,
    SysConfig,
)
from app.services.assessment import create_month_task, record_reading
from app.services.bootstrap import ensure_defaults


def _client_and_db(tmp_path):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    session = sessionmaker(bind=engine, autoflush=False)()
    ensure_defaults(session)
    nos = [f"T{i:02d}" for i in range(1, 15)] + ["G01", "G02"]
    for i, no in enumerate(nos, start=1):
        session.add(Point(
            point_no=no,
            floor="机房" if i > 14 else f"{i}F",
            location=f"位置{i}",
            point_type="water" if i > 14 else "spatial",
            created_by="test",
        ))
    session.commit()

    def fake_save_attachment(db, file, biz_type, biz_id, upload_by):
        att = Attachment(
            biz_type=biz_type,
            biz_id=biz_id,
            file_name=file.filename or "proof.pdf",
            object_key=f"{biz_type}/stub.pdf",
            file_hash="test-hash",
            upload_by=upload_by,
            created_by=upload_by,
        )
        db.add(att)
        db.commit()
        db.refresh(att)
        return att

    import app.api.v1.assessments as assessment_api
    original_save = assessment_api.save_attachment
    assessment_api.save_attachment = fake_save_attachment

    def override_db():
        yield session

    app.dependency_overrides[get_db] = override_db
    client = TestClient(app)
    yield client, session, tmp_path

    client.close()
    app.dependency_overrides.clear()
    assessment_api.save_attachment = original_save
    session.close()
    engine.dispose()


def _headers(client: TestClient) -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"username": "admin", "password": "admin123"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _fill_readings(db, task: Assessment) -> None:
    points = db.scalars(select(Point).order_by(Point.point_no)).all()
    dates = ["2026-11-20", "2026-12-05", "2026-12-10"]
    for point in points:
        for seq in range(1, 4):
            record_reading(
                db,
                point_no=point.point_no,
                measure_time=datetime.fromisoformat(f"{dates[seq - 1]}T10:00:00"),
                measure_seq=seq,
                season=task.season,
                temp_value=Decimal("20") if point.point_type == "spatial" else None,
                compliance="符合" if point.point_type == "water" else None,
                assess_id=task.id,
            )


def _add_deduction(client, headers, task_id: int, subject: str, amount: str, note: str) -> dict:
    response = client.post(
        f"/api/v1/assessments/tasks/{task_id}/deductions",
        data={"subject": subject, "amount": amount, "note": note},
        files={"file": ("proof.pdf", b"%PDF-1.4 test", "application/pdf")},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_deductions_auto_flow_into_service_settlement_and_change(tmp_path):
    gen = _client_and_db(tmp_path)
    client, db, _ = next(gen)
    headers = _headers(client)
    task = create_month_task(
        db, "2026-12", ["2026-11-20", "2026-12-05", "2026-12-10"], "heating",
        date(2026, 11, 15), date(2026, 12, 14),
    )
    _fill_readings(db, task)
    first = _add_deduction(client, headers, task.id, "温度整改不到位", "1000.00", "限期整改")
    second = _add_deduction(client, headers, task.id, "能耗异常", "500.00", "按合同约定扣除")
    assert first["attachment_id"] and second["attachment_id"]

    summary = client.get(f"/api/v1/assessments/tasks/{task.id}/deductions/summary", headers=headers)
    assert summary.json()["total"] == "1500.00"

    response = client.post(f"/api/v1/assessments/tasks/{task.id}/summarize", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "待签字"

    frozen = client.post(
        f"/api/v1/assessments/tasks/{task.id}/deductions",
        data={"subject": "冻结后录入", "amount": "1.00", "note": "应被拒绝"},
        files={"file": ("x.pdf", b"x", "application/pdf")},
        headers=headers,
    )
    assert frozen.status_code == 400

    generated = client.post(
        "/api/v1/settlements/service",
        json={"month": "2026-12", "other_deduct_amount": "9999", "other_deduct_note": "手工值"},
        headers=headers,
    )
    assert generated.status_code == 201, generated.text
    settlement = generated.json()
    assert settlement["other_deduct_amount"] == "1500.00"
    assert "温度整改不到位" in settlement["other_deduct_note"]
    assert "能耗异常" in settlement["other_deduct_note"]
    assert settlement["payable_amount"] == "203500.00"
    assert settlement["project_name"] == "淄博商厦总店冷热联供能源托管技术服务项目"
    assert settlement["service_unit"] == "山东泰和热力股份有限公司"

    locked_task = client.post(f"/api/v1/assessments/tasks/{task.id}/lock", json={}, headers=headers)
    assert locked_task.status_code == 200, locked_task.text
    assert client.post(
        f"/api/v1/settlements/service/{settlement['id']}/transition",
        json={"action": "confirm"}, headers=headers,
    ).status_code == 200
    assert client.post(
        f"/api/v1/settlements/service/{settlement['id']}/transition",
        json={"action": "lock"}, headers=headers,
    ).status_code == 200

    change = client.post(
        f"/api/v1/settlements/service/{settlement['id']}/change/unlock",
        json={"reason": "核实的额外扣减金额有误"}, headers=headers,
    )
    assert change.status_code == 200, change.text
    assert change.json()["before_snapshot"]["payable_amount"] == "203500.00"
    task_after = db.get(Assessment, task.id)
    settlement_after = db.get(ServiceSettlement, settlement["id"])
    assert task_after.status == "进行中"
    assert settlement_after.status == "待确认"

    updated = client.put(
        f"/api/v1/assessments/tasks/{task.id}/deductions/{second['id']}",
        data={"subject": "能耗异常", "amount": "700.00", "note": "复核后调整"},
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    assert client.post(f"/api/v1/assessments/tasks/{task.id}/summarize", headers=headers).status_code == 200
    db.refresh(settlement_after)
    assert settlement_after.other_deduct_amount == Decimal("1700.00")
    assert settlement_after.payable_amount == Decimal("203300.00")
    record = db.scalar(select(SettlementChange).where(SettlementChange.settlement_id == settlement["id"]))
    assert record is not None and record.after_snapshot["payable_amount"] == "203300.00"

    evidence = client.get(f"/api/v1/settlements/service/{settlement['id']}/evidence", headers=headers)
    assert evidence.status_code == 200, evidence.text
    data = evidence.json()
    assert data["project_name"] == "淄博商厦总店冷热联供能源托管技术服务项目"
    assert len(data["cells"]) == 16
    assert data["valid_count"] == 48
    assert data["qualified_count"] == 48
    assert data["deduction_total"] == "1700.00"

    exported = client.get(
        f"/api/v1/settlements/service/{settlement['id']}/evidence/export/xlsx", headers=headers
    )
    assert exported.status_code == 200, exported.text
    sheet = load_workbook(BytesIO(exported.content)).active
    values = [cell.value for row in sheet.iter_rows() for cell in row if cell.value is not None]
    assert any("淄博商厦总店冷热联供能源托管技术服务项目" in str(value) for value in values)
    assert any("山东泰和热力股份有限公司" in str(value) for value in values)
    assert sheet.page_setup.orientation == "landscape"

    try:
        next(gen)
    except StopIteration:
        pass


def test_system_config_is_versioned(tmp_path):
    gen = _client_and_db(tmp_path)
    client, db, _ = next(gen)
    headers = _headers(client)
    before = client.get("/api/v1/config/document", headers=headers)
    assert before.status_code == 200
    values = {row["config_key"]: row["config_value"] for row in before.json()}
    assert values["project_name"] == "淄博商厦总店冷热联供能源托管技术服务项目"

    response = client.put(
        "/api/v1/config/document/project_name",
        json={"value": "测试项目名称", "remark": "测试改版"}, headers=headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["version_no"] == 2
    current = client.get("/api/v1/config/document", headers=headers).json()
    project = next(row for row in current if row["config_key"] == "project_name")
    assert project["config_value"] == "测试项目名称"
    old_rows = db.scalars(
        select(SysConfig).where(SysConfig.config_key == "project_name", SysConfig.is_deleted.is_(True))
    ).all()
    assert len(old_rows) == 1

    try:
        next(gen)
    except StopIteration:
        pass
