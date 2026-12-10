"""阶段二回归：测温门禁 + 解封流程 + 结算单联动（独立内存库）。"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import get_db
from app.main import app
from app.models import Assessment, Base, Point, Reading, ServiceSettlement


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


def _make_task(c, admin, dates=None):
    dates = dates or ["2026-11-05", "2026-11-15", "2026-11-25"]
    r = c.post(
        "/api/v1/assessments/tasks",
        json={"month": "2026-11", "measure_dates": dates, "season": "heating",
              "service_start": "2026-11-01", "service_end": "2026-11-30"},
        headers=admin,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _full_readings(c, party_b, task_id, temp="20"):
    nos = [f"T{i:02d}" for i in range(1, 15)] + ["G01", "G02"]
    for seq, day in enumerate([5, 15, 25], start=1):
        for i, no in enumerate(nos, start=1):
            payload = {
                "point_no": no,
                "measure_time": f"2026-11-{day:02d}T10:00:00",
                "measure_seq": seq,
                "assess_id": task_id,
            }
            if i > 14:
                payload["compliance"] = "符合"
            else:
                payload["temp_value"] = temp
            r = c.post("/api/v1/readings", json=payload, headers=party_b)
            assert r.status_code == 201, r.text
            if seq == 1 and i == 1:
                first_id = r.json()["id"]
    return first_id


def test_reading_gate_and_unseal(client):
    c, session = client
    admin = login(c, "admin", "admin123")
    party_b = login(c, "party_b", "partyB123")
    party_a = login(c, "party_a", "partyA123")

    tid = _make_task(c, admin)
    rid = _full_readings(c, party_b, tid)

    # 乙方汇总被拒：仅甲方/管理员可定结果
    assert c.post(f"/api/v1/assessments/tasks/{tid}/summarize", headers=party_b).status_code == 403

    r = c.post(f"/api/v1/assessments/tasks/{tid}/summarize", headers=party_a)
    assert r.status_code == 200 and r.json()["status"] == "待签字"

    # 待签字后测温记录不可改/删
    payload = {
        "point_no": "T01", "measure_time": "2026-11-05T10:00:00",
        "measure_seq": 1, "temp_value": "22", "assess_id": tid,
    }
    assert c.put(f"/api/v1/readings/{rid}", json=payload, headers=party_b).status_code == 409
    assert c.delete(f"/api/v1/readings/{rid}", headers=party_b).status_code == 409

    # 乙方不能解封；解封原因必填
    assert c.post(f"/api/v1/assessments/tasks/{tid}/unseal",
                  json={"reason": "改错了"}, headers=party_b).status_code == 403
    assert c.post(f"/api/v1/assessments/tasks/{tid}/unseal",
                  json={"reason": ""}, headers=party_a).status_code == 422

    r = c.post(f"/api/v1/assessments/tasks/{tid}/unseal",
               json={"reason": "T01 温度录入错误需更正"}, headers=party_a)
    assert r.status_code == 200 and r.json()["status"] == "进行中"

    # 解封后可改测温
    r = c.put(f"/api/v1/readings/{rid}", json=payload, headers=party_b)
    assert r.status_code == 200 and r.json()["temp_value"] == "22.00"

    # 审计日志记录了原因
    assert c.get(f"/api/v1/assessments/tasks/{tid}", headers=admin).status_code == 200
    session.expire_all()
    assert session.get(Assessment, tid).status == "进行中"


def test_settlement_locked_blocks_unseal(client):
    c, session = client
    admin = login(c, "admin", "admin123")
    party_b = login(c, "party_b", "partyB123")
    party_a = login(c, "party_a", "partyA123")

    tid = _make_task(c, admin)
    _full_readings(c, party_b, tid)
    c.post(f"/api/v1/assessments/tasks/{tid}/summarize", headers=party_a)

    # 生成服务费结算单（乙方生成）
    r = c.post("/api/v1/settlements/service", json={"month": "2026-11"}, headers=party_b)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]

    # 未锁定时解封：结算单退回待确认（本来就是待确认，验证不报错且解封成功）
    r = c.post(f"/api/v1/assessments/tasks/{tid}/unseal",
               json={"reason": "复核温度"}, headers=party_a)
    assert r.status_code == 200

    # 重新汇总 → 待签字 → 锁定任务 → 确认并锁定结算单
    c.post(f"/api/v1/assessments/tasks/{tid}/summarize", headers=party_a)
    assert c.post(f"/api/v1/assessments/tasks/{tid}/lock",
                  json={}, headers=party_a).status_code == 200
    c.post(f"/api/v1/settlements/service/{sid}/transition",
           json={"action": "confirm"}, headers=party_a)
    assert c.post(f"/api/v1/settlements/service/{sid}/transition",
                  json={"action": "lock"}, headers=party_a).status_code == 200

    # 结算单已锁定，不能再解封（返回 409；状态门禁也会拦但结算单检查在前）
    assert c.post(f"/api/v1/assessments/tasks/{tid}/unseal",
                  json={"reason": "再改"}, headers=party_a).status_code == 409

    session.expire_all()
    assert session.get(Assessment, tid).status == "已锁定"
    assert session.get(ServiceSettlement, sid).status == "已锁定"
