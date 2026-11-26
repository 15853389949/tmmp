"""测点删除回归测试：逻辑删除/留痕/编号恢复/权限（独立内存库）。"""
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
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False)
    session = Session()
    from app.services.bootstrap import ensure_defaults

    ensure_defaults(session)
    points = []
    for i, no in enumerate([f"T{i:02d}" for i in range(1, 15)] + ["G01", "G02"], start=1):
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
        yield session

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as c:
        yield c, session, points
    app.dependency_overrides.clear()
    session.close()
    engine.dispose()


def login(c: TestClient, username: str = "admin", password: str = "admin123"):
    r = c.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_delete_point_logical(ctx):
    """删除后列表不再显示，但记录仍在库、状态停用。"""
    c, session, points = ctx
    h = login(c)
    pid = points[4].id  # T05
    r = c.delete(f"/api/v1/points/{pid}", headers=h)
    assert r.status_code == 204, r.text

    listed = c.get("/api/v1/points").json()
    assert len(listed) == 15
    assert all(p["point_no"] != "T05" for p in listed)
    session.expire_all()
    point = session.get(Point, pid)
    assert point is not None and point.is_deleted is True and point.status == 2


def test_delete_point_audit_and_version(ctx):
    """撤销写 PointVersion 留痕与审计日志。"""
    c, session, points = ctx
    h = login(c)
    pid = points[14].id  # G01
    assert c.delete(f"/api/v1/points/{pid}", headers=h).status_code == 204
    versions = session.query(PointVersion).filter(PointVersion.point_id == pid).all()
    assert len(versions) == 1 and versions[0].change_type == "撤销"
    logs = session.query(AuditLog).filter(
        AuditLog.object_type == "point", AuditLog.object_id == pid, AuditLog.action == "delete"
    ).all()
    assert len(logs) == 1 and logs[0].detail["point_no"] == "G01"


def test_delete_point_requires_admin(ctx):
    """非管理员不允许删除测点。"""
    c, _, points = ctx
    for user, pwd in (("party_a", "partyA123"), ("party_b", "partyB123")):
        h = login(c, user, pwd)
        r = c.delete(f"/api/v1/points/{points[0].id}", headers=h)
        assert r.status_code == 403, (user, r.text)


def test_readd_deleted_no_restores_archive(ctx):
    """同编号重新新增时复用原档案，保留外键历史，不触发唯一约束错误。"""
    c, session, points = ctx
    h = login(c)
    pid = points[4].id  # T05
    assert c.delete(f"/api/v1/points/{pid}", headers=h).status_code == 204
    r = c.post("/api/v1/points", json={
        "point_no": "T05", "floor": "3F", "location": "三层新位置", "point_type": "spatial",
    }, headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["id"] == pid
    session.expire_all()
    point = session.get(Point, pid)
    assert point.is_deleted is False and point.status == 1
    assert point.location == "三层新位置"
    assert len(c.get("/api/v1/points").json()) == 16


def test_delete_missing_point_returns_404(ctx):
    c, _, _ = ctx
    h = login(c)
    assert c.delete("/api/v1/points/99999", headers=h).status_code == 404
