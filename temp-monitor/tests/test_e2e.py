"""端到端集成测试：覆盖「测点基准 → 测温 → 考核 → 结算 → 归档」完整闭环。

使用内存 SQLite 覆盖 get_db 依赖，独立于本地数据库文件。
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.models import Base, Point
from app.database import get_db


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

    # 种子：本地账号 + 16 测点
    from app.services.bootstrap import ensure_defaults
    ensure_defaults(session)
    nos = [f"T{i:02d}" for i in range(1, 15)] + ["G01", "G02"]
    for i, no in enumerate(nos, start=1):
        session.add(Point(
            point_no=no,
            floor="机房" if i > 14 else f"{i}F",
            location=f"位置{i}",
            point_type="water" if i > 14 else "spatial",
        ))
    session.commit()

    def override_db():
        try:
            yield session
        finally:
            pass

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    session.close()
    engine.dispose()


def login(c, username, password):
    r = c.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_full_business_loop(client):
    c = client
    ha = login(c, "admin", "admin123")
    hb = login(c, "party_a", "partyA123")  # 业务账号（甲方，负责录入与结算发起）
    hpa = login(c, "party_a", "partyA123")

    # 1. 生成月度考核任务
    r = c.post("/api/v1/assessments/tasks", json={
        "month": "2026-11",
        "measure_dates": ["2026-11-05", "2026-11-15", "2026-11-25"],
        "season": "heating",
        "service_start": "2026-11-01",
        "service_end": "2026-11-30",
    }, headers=ha)
    assert r.status_code == 201
    tid = r.json()["id"]
    assert r.json()["total_count"] == 48
    assert len(c.get(f"/api/v1/assessments/tasks/{tid}/items").json()) == 48

    # 2. 通过 Excel 批量导入 48 条测温：45 达标 / 3 不达标
    from io import BytesIO
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["测点编号", "测温时间", "测温次序", "温度", "符合性"])
    nos = [f"T{i:02d}" for i in range(1, 15)] + ["G01", "G02"]
    for seq, day in enumerate([5, 15, 25], start=1):
        for i, no in enumerate(nos, start=1):
            if i > 14:
                ws.append([no, f"2026-11-{day:02d} 10:00:00", seq, "", "符合"])
            else:
                temp = "15" if (seq == 1 and i <= 3) else "19"
                ws.append([no, f"2026-11-{day:02d} 10:00:00", seq, temp, ""])
    buf = BytesIO()
    wb.save(buf)
    r = c.post(
        f"/api/v1/readings/import?assess_id={tid}",
        files={"file": ("测温记录.xlsx", buf.getvalue(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        headers=hb,
    )
    assert r.status_code == 200, r.text
    assert r.json()["imported"] == 48, r.json()
    assert r.json()["failed"] == 0

    # 3. 汇总：45/48 = 93.75%
    r = c.post(f"/api/v1/assessments/tasks/{tid}/summarize", headers=hpa)
    assert r.json()["qualified_count"] == 45
    assert r.json()["pass_rate"] == "0.937500"
    assert r.json()["status"] == "待签字"

    # 4. 服务费结算：93.75% 扣 2%，基准 205000，扣 4100，其他抵扣 1000，应付 199900
    r = c.post("/api/v1/settlements/service", json={
        "month": "2026-11", "other_deduct_amount": "1000",
    }, headers=hb)
    assert r.status_code == 201
    s = r.json()
    assert s["pass_rate"] == "0.937500"
    assert s["deduct_amount"] == "4100.00"
    assert s["payable_amount"] == "199900.00"
    assert s["payable_chinese"] == "壹拾玖万玖仟玖佰元整"
    sid = s["id"]

    # 6. 电费结算：0.80/(1-6%) = 0.851064，(11000-1000)*1*0.851064 = 8510.64
    r = c.post("/api/v1/settlements/power", json={
        "month": "2026-11", "party_a_price": "0.80", "bill_no": "SD-001",
        "start_reading": "1000", "end_reading": "11000", "multiplier": "1",
    }, headers=hb)
    assert r.status_code == 201
    assert r.json()["party_b_price"] == "0.851064"
    assert r.json()["payable_amount"] == "8510.64"

    # 7. 权限与状态流转
    # 未登录不可确认
    assert c.post(f"/api/v1/settlements/service/{sid}/transition",
                  json={"action": "confirm"}).status_code == 403
    # 甲方业务账号可确认（与管理员同权限，同一甲方主体）
    assert c.post(f"/api/v1/settlements/service/{sid}/transition",
                  json={"action": "confirm"}, headers=hpa).json()["status"] == "已确认"
    # 先锁任务、后锁结算单：任务未锁定时结算单锁定被拒
    assert c.post(f"/api/v1/settlements/service/{sid}/transition",
                  json={"action": "lock"}, headers=hpa).status_code == 409
    assert c.post(f"/api/v1/assessments/tasks/{tid}/lock",
                  json={}, headers=hpa).json()["status"] == "已锁定"
    assert c.post(f"/api/v1/settlements/service/{sid}/transition",
                  json={"action": "lock"}, headers=hpa).json()["status"] == "已锁定"
    # 锁定后不可修改
    assert c.post("/api/v1/settlements/service", json={
        "month": "2026-11", "other_deduct_amount": "2000",
    }, headers=hb).status_code == 400

    # 8. 历史档案与报表
    assert len(c.get("/api/v1/reports/assessments", headers=ha).json()) == 1
    hist = c.get("/api/v1/reports/settlements", headers=ha).json()
    assert hist["service"][0]["payable_amount"] == "199900.00"
    assert hist["power"][0]["payable_amount"] == "8510.64"
    assert c.get("/api/v1/reports/export/assessments.csv", headers=ha).status_code == 200
