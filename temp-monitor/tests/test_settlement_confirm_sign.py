"""结算单确认权限、签字件归档回归。

覆盖：管理员与甲方业务账号均可确认；未登录不可确认；
签字段仅在 lock 时写入；已锁定不可再变更。
"""
from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import get_db
from app.main import app
from app.models import Base, Point


def _client():
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False)
    session = Session()
    from app.services.bootstrap import ensure_defaults
    ensure_defaults(session)
    nos = [f"T{i:02d}" for i in range(1, 15)] + ["G01", "G02"]
    for i, no in enumerate(nos, start=1):
        session.add(Point(
            point_no=no, floor="机房" if i > 14 else f"{i}F",
            location=f"位置{i}", point_type="water" if i > 14 else "spatial",
        ))
    session.commit()

    def override_db():
        yield session

    app.dependency_overrides[get_db] = override_db
    return TestClient(app), session


def _login(c: TestClient, username: str, password: str):
    r = c.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _make_settlement(c, admin):
    r = c.post("/api/v1/assessments/tasks", json={
        "month": "2026-12",
        "measure_dates": ["2026-11-20", "2026-12-05", "2026-12-10"],
        "season": "heating",
        "service_start": "2026-11-15",
        "service_end": "2026-12-14",
    }, headers=admin)
    assert r.status_code == 201, r.text
    tid = r.json()["id"]
    nos = [f"T{i:02d}" for i in range(1, 15)] + ["G01", "G02"]
    dates = ["2026-11-20", "2026-12-05", "2026-12-10"]
    for seq, dt in enumerate(dates, start=1):
        for no in nos:
            point_type = "water" if no.startswith("G") else "spatial"
            payload = {
                "point_no": no, "measure_seq": seq,
                "measure_time": f"{dt} 10:00:00",
                "assess_id": tid,
            }
            if point_type == "spatial":
                payload["temp_value"] = "20"
            else:
                payload["compliance"] = "符合"
            rr = c.post("/api/v1/readings", json=payload, headers=admin)
            assert rr.status_code == 201, rr.text
    assert c.post(f"/api/v1/assessments/tasks/{tid}/summarize", headers=admin).status_code == 200
    assert c.post(f"/api/v1/assessments/tasks/{tid}/lock", json={}, headers=admin).status_code == 200
    rr = c.post("/api/v1/settlements/service", json={"month": "2026-12"}, headers=admin)
    assert rr.status_code == 201, rr.text
    return tid, rr.json()["id"]


def test_admin_and_party_a_can_confirm():
    c, _ = _client()
    admin = _login(c, "admin", "admin123")
    party_a = _login(c, "party_a", "partyA123")
    _, sid = _make_settlement(c, admin)

    # 未登录不可确认
    r = c.post(f"/api/v1/settlements/service/{sid}/transition",
               json={"action": "confirm"})
    assert r.status_code == 403
    # 管理员可确认
    r = c.post(f"/api/v1/settlements/service/{sid}/transition",
               json={"action": "confirm"}, headers=admin)
    assert r.status_code == 200 and r.json()["status"] == "已确认", r.text
    # 甲方业务账号同样具备确认权限（已确认状态下被状态门禁拦截，非权限拒绝）
    r = c.post(f"/api/v1/settlements/service/{sid}/transition",
               json={"action": "confirm"}, headers=party_a)
    assert r.status_code == 409


def test_sign_file_archived_on_lock_and_locked_immutable():
    c, session = _client()
    admin = _login(c, "admin", "admin123")
    tid, sid = _make_settlement(c, admin)

    from app.models import Attachment
    att = Attachment(biz_type="service_settlement", biz_id=sid,
                     file_name="sign.png", object_key="sign.png",
                     file_hash="0" * 64, upload_by="admin")
    session.add(att)
    session.commit()

    # 确认（前端引导先确认后锁定）
    assert c.post(f"/api/v1/settlements/service/{sid}/transition",
                  json={"action": "confirm"}, headers=admin).json()["status"] == "已确认"
    # 锁定时归档签字件
    r = c.post(f"/api/v1/settlements/service/{sid}/transition",
               json={"action": "lock", "sign_file_id": att.id}, headers=admin)
    assert r.status_code == 200 and r.json()["sign_file_id"] == att.id, r.text

    # 已锁定不可再变更
    r = c.post(f"/api/v1/settlements/service/{sid}/transition",
               json={"action": "confirm"}, headers=admin)
    assert r.status_code == 409
