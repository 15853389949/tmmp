"""测点档案编辑接口测试：原地更新、编号唯一性、变更留痕。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import get_db
from app.main import app
from app.models import AuditLog, Base, Point, PointVersion


@pytest.fixture
def ctx():
    """独立内存库 + 16 测点种子 + TestClient。"""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False)
    session = Session()
    nos = [f"T{i:02d}" for i in range(1, 15)] + ["G01", "G02"]
    points = []
    for i, no in enumerate(nos, start=1):
        p = Point(
            point_no=no,
            floor="机房" if i > 14 else f"{i}F",
            location=f"位置{i}",
            point_type="water" if i > 14 else "spatial",
            created_by="test",
        )
        session.add(p)
        points.append(p)
    session.commit()

    def override_db():
        try:
            yield session
        finally:
            pass

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as c:
        yield c, session, points
    app.dependency_overrides.clear()
    session.close()
    engine.dispose()


def _payload(no="T05", floor="3F-E", location="三层东侧（调整）", point_type="spatial"):
    return {"point_no": no, "floor": floor, "location": location, "point_type": point_type}


def test_update_point_in_place(ctx):
    """编辑不删除记录：point_id 不变，列表读到新值。"""
    c, _, points = ctx
    r = c.put(f"/api/v1/points/{points[4].id}", json=_payload(location="三层东侧NEW"))
    assert r.status_code == 200, r.text
    assert r.json()["location"] == "三层东侧NEW"
    r2 = c.get("/api/v1/points")
    assert any(p["location"] == "三层东侧NEW" for p in r2.json())
    assert len(r2.json()) == 16


def test_update_point_rejects_no_change(ctx):
    """任何改号尝试（含改成已有编号）均被拒绝。"""
    c, _, points = ctx
    r = c.put(f"/api/v1/points/{points[0].id}", json=_payload(no="T02"))
    assert r.status_code == 400
    assert "不可修改" in r.json()["detail"]


def test_update_point_audit_trace(ctx):
    """档案变更写审计日志。"""
    c, session, points = ctx
    pid = points[4].id  # T05
    r = c.put(f"/api/v1/points/{pid}", json=_payload(location="三层东侧调整后"))
    assert r.status_code == 200, r.text

    logs = session.query(AuditLog).filter(
        AuditLog.object_type == "point", AuditLog.object_id == pid, AuditLog.action == "edit"
    ).all()
    assert len(logs) == 1
    assert logs[0].detail["old_no"] == "T05"
    assert "location" in logs[0].detail["changed_fields"]


def test_point_no_is_immutable(ctx):
    """编号为业务主键，不允许通过普通编辑变更（移位需走专门留痕流程）。"""
    c, _, points = ctx
    pid = points[14].id  # G01
    r = c.put(f"/api/v1/points/{pid}", json=_payload(no="T14", point_type="water"))
    assert r.status_code == 400
    assert "不可修改" in r.json()["detail"]


def test_invalid_point_no_rejected(ctx):
    """编号格式校验：不允许旧 T15/T16。"""
    c, _, points = ctx
    assert c.put(
        f"/api/v1/points/{points[0].id}", json=_payload(no="T15")
    ).status_code == 422
