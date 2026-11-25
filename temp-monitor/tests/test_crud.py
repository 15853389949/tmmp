"""月度任务与测温记录的编辑/保存/删除回归测试（独立内存库，不触碰实际数据）。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import get_db
from app.main import app
from app.models import Assessment, Base, Point, Reading


@pytest.fixture
def client():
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
    nos = [f"T{i:02d}" for i in range(1, 15)] + ["G01", "G02"]
    for i, no in enumerate(nos, start=1):
        session.add(
            Point(
                point_no=no,
                floor="机房" if i > 14 else f"{i}F",
                location=f"位置{i}",
                point_type="water" if i > 14 else "spatial",
            )
        )
    session.commit()

    def override_db():
        yield session

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as c:
        yield c, session
    app.dependency_overrides.clear()
    session.close()
    engine.dispose()


def login(c: TestClient, username: str, password: str):
    r = c.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_task_update_and_delete(client):
    c, session = client
    admin = login(c, "admin", "admin123")
    party_b = login(c, "party_b", "partyB123")

    r = c.post(
        "/api/v1/assessments/tasks",
        json={"month": "2026-11", "measure_dates": ["2026-11-05", "2026-11-15", "2026-11-25"]},
        headers=admin,
    )
    assert r.status_code == 201
    tid = r.json()["id"]
    assert r.json()["season"] == "heating"

    # 录入一条供热季测温（25℃ 达标）
    r = c.post(
        "/api/v1/readings",
        json={
            "point_no": "T01", "measure_time": "2026-11-05T10:00:00",
            "measure_seq": 1, "temp_value": "25", "assess_id": tid,
        },
        headers=party_b,
    )
    assert r.status_code == 201 and r.json()["is_qualified"] is True
    rid = r.json()["id"]

    # 非管理员不得编辑任务
    r = c.put(
        f"/api/v1/assessments/tasks/{tid}",
        json={"month": "2026-12", "measure_dates": ["2026-12-05", "2026-12-15", "2026-12-25"]},
        headers=party_b,
    )
    assert r.status_code == 403

    # 编辑保存：月份从供热季改到供冷季，测温日期同步更新
    r = c.put(
        f"/api/v1/assessments/tasks/{tid}",
        json={"month": "2026-06", "measure_dates": ["2026-06-05", "2026-06-15", "2026-06-25"]},
        headers=admin,
    )
    assert r.status_code == 200, r.text
    assert r.json()["month"] == "2026-06" and r.json()["season"] == "cooling"
    assert r.json()["measure_dates"] == ["2026-06-05", "2026-06-15", "2026-06-25"]
    task = session.get(Assessment, tid)
    assert task.measure_dates == ["2026-06-05", "2026-06-15", "2026-06-25"]
    reading = session.get(Reading, rid)
    assert reading.season == "cooling" and reading.is_qualified is None

    # 删除任务：列表不再出现，但测温记录保留并解除绑定
    r = c.delete(f"/api/v1/assessments/tasks/{tid}", headers=admin)
    assert r.status_code == 204
    assert tid not in [t["id"] for t in c.get("/api/v1/assessments/tasks").json()]
    session.expire_all()
    assert session.get(Assessment, tid).is_deleted is True
    assert session.get(Reading, rid).is_deleted is False
    assert session.get(Reading, rid).assess_id is None

    # 明细过滤已删除任务
    assert c.get(f"/api/v1/assessments/tasks/{tid}/items").status_code == 404


def test_reading_update_and_delete(client):
    c, session = client
    party_b = login(c, "party_b", "partyB123")

    r = c.post(
        "/api/v1/readings",
        json={
            "point_no": "T01", "measure_time": "2026-11-05T10:00:00",
            "measure_seq": 1, "temp_value": "15",  # 供热季不达标
        },
        headers=party_b,
    )
    assert r.status_code == 201 and r.json()["is_qualified"] is False
    rid = r.json()["id"]

    # 修改温度后重新判定为达标，ID 不变
    r = c.put(
        f"/api/v1/readings/{rid}",
        json={
            "point_no": "T01", "measure_time": "2026-11-05T10:00:00",
            "measure_seq": 1, "temp_value": "22",
        },
        headers=party_b,
    )
    assert r.status_code == 200, r.text
    assert r.json()["id"] == rid and r.json()["is_qualified"] is True
    assert r.json()["temp_value"] == "22.00"

    # 删除后列表不再出现（逻辑删除，数据仍在库）
    r = c.delete(f"/api/v1/readings/{rid}", headers=party_b)
    assert r.status_code == 204
    assert rid not in [x["id"] for x in c.get("/api/v1/readings").json()]
    session.expire_all()
    assert session.get(Reading, rid).is_deleted is True

    r = c.put(
        f"/api/v1/readings/{rid}",
        json={"point_no": "T01", "measure_time": "2026-11-05T10:00:00", "measure_seq": 1},
        headers=party_b,
    )
    assert r.status_code == 404
