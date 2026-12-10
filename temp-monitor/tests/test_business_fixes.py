"""本轮缺陷修复回归：服务期、手工供能季、判重、整单拒绝、进度、结算权限、CSV 百分比。"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

import openpyxl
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


def _task_payload(month="2026-12"):
    return {
        "month": month,
        "measure_dates": ["2026-11-20", "2026-12-05", "2026-12-10"],
        "season": "heating",
        "service_start": "2026-11-15",
        "service_end": "2026-12-14",
    }


def _make_task(c, admin, month="2026-12"):
    r = c.post("/api/v1/assessments/tasks", json=_task_payload(month), headers=admin)
    assert r.status_code == 201, r.text
    return r.json()


def _reading(no: str, seq: int, day: int, temp="20"):
    payload = {
        "point_no": no,
        "measure_time": f"2026-11-{day:02d}T10:00:00" if day < 30 else f"2026-12-{day - 30:02d}T10:00:00",
        "measure_seq": seq,
    }
    if no.startswith("G"):
        payload["compliance"] = "符合"
    else:
        payload["temp_value"] = temp
    return payload


def test_task_service_period_and_season_manual():
    c, _ = _client()
    admin = _login(c, "admin", "admin123")
    task = _make_task(c, admin)
    assert task["month"] == "2026-12"
    assert task["season"] == "heating"
    assert task["service_start"] == "2026-11-15"
    assert task["service_end"] == "2026-12-14"

    # 测温日期越出服务期 → 拒绝
    bad = _task_payload()
    bad["measure_dates"][2] = "2026-12-20"
    assert c.post("/api/v1/assessments/tasks", json=bad, headers=admin).status_code == 400

    # 不传供能季 → 422，不允许系统推断
    no_season = _task_payload()
    no_season.pop("season")
    assert c.post("/api/v1/assessments/tasks", json=no_season, headers=admin).status_code == 422


def test_duplicate_and_progress():
    c, _ = _client()
    admin = _login(c, "admin", "admin123")
    party_b = _login(c, "party_b", "partyB123")
    task = _make_task(c, admin)
    tid = task["id"]
    url = "/api/v1/readings"

    payload = dict(_reading("T01", 1, 20), assess_id=tid)
    assert c.post(url, json=payload, headers=party_b).status_code == 201
    dup = c.post(url, json=payload, headers=party_b)
    assert dup.status_code == 400 and "重复" in dup.json()["detail"]

    # 空间测点空温度 → 400
    invalid = {"point_no": "T02", "measure_time": "2026-11-20T10:00:00",
               "measure_seq": 1, "assess_id": tid}
    assert c.post(url, json=invalid, headers=party_b).status_code == 400

    # 进度：第1次只录了 1 条
    p = c.get(f"/api/v1/assessments/tasks/{tid}/progress").json()
    assert p["total_valid"] == 1 and not p["rounds"][0]["completed"]
    assert "T02" in p["rounds"][0]["missing_points"]

    # 录满第1轮 16 条 → 进度完成，任务未完成
    for no in [f"T{i:02d}" for i in range(2, 15)] + ["G01", "G02"]:
        assert c.post(url, json=dict(_reading(no, 1, 20), assess_id=tid), headers=party_b).status_code == 201
    p = c.get(f"/api/v1/assessments/tasks/{tid}/progress").json()
    assert p["rounds"][0]["completed"] and not p["all_completed"]

    # 不足 48 条禁止汇总
    assert c.post(f"/api/v1/assessments/tasks/{tid}/summarize", headers=admin).status_code == 400


def test_import_whole_file_reject_on_duplicate():
    c, _ = _client()
    admin = _login(c, "admin", "admin123")
    party_b = _login(c, "party_b", "partyB123")
    tid = _make_task(c, admin)["id"]

    def build(rows):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["测点编号", "测温时间", "测温次序", "温度", "符合性"])
        for r in rows:
            ws.append(r)
        buf = BytesIO()
        wb.save(buf)
        return buf.getvalue()

    good = [["T01", "2026-11-20 10:00:00", 1, "20", ""]]
    r = c.post(
        f"/api/v1/readings/import?assess_id={tid}",
        files={"file": ("ok.xlsx", build(good), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=party_b,
    )
    assert r.status_code == 200 and r.json()["imported"] == 1

    # 文件内同测点同轮次重复 + 与库内重复 → 整单拒绝，库内不增加
    dup_rows = [
        ["T02", "2026-11-20 10:00:00", 1, "20", ""],
        ["T02", "2026-11-20 11:00:00", 1, "21", ""],
    ]
    r = c.post(
        f"/api/v1/readings/import?assess_id={tid}",
        files={"file": ("dup.xlsx", build(dup_rows), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=party_b,
    )
    assert r.status_code == 400 and "整单拒绝" in r.json()["detail"]
    assert c.get(f"/api/v1/readings?assess_id={tid}").json().__len__() == 1


def test_admin_can_create_service_settlement_and_csv_percent():
    c, _ = _client()
    admin = _login(c, "admin", "admin123")
    party_b = _login(c, "party_b", "partyB123")
    party_a = _login(c, "party_a", "partyA123")
    tid = _make_task(c, admin)["id"]

    # 全 48 条有效录入（供热季 20℃ / 符合）
    nos = [f"T{i:02d}" for i in range(1, 15)] + ["G01", "G02"]
    days = [20, 35, 40]  # 11-20、12-05、12-10
    for seq, day in enumerate(days, start=1):
        for no in nos:
            payload = _reading(no, seq, day)
            r = c.post("/api/v1/readings", json=dict(payload, assess_id=tid), headers=party_b)
            assert r.status_code == 201, r.text

    result = c.post(f"/api/v1/assessments/tasks/{tid}/summarize", headers=admin)
    assert result.status_code == 200 and result.json()["pass_rate"] == "1.000000"

    # 甲方不可生成，管理员可生成
    assert c.post("/api/v1/settlements/service", json={"month": "2026-12"}, headers=party_a).status_code == 403
    r = c.post("/api/v1/settlements/service", json={"month": "2026-12"}, headers=admin)
    assert r.status_code == 201, r.text
    assert r.json()["pass_rate"] == "1.000000"

    # 月份不匹配拒绝
    assert c.post("/api/v1/settlements/service", json={"month": "2026-11"}, headers=admin).status_code == 400

    # CSV 达标率为 100.00%
    csv = c.get("/api/v1/reports/export/assessments.csv", headers=admin).text
    assert "100.00%" in csv
