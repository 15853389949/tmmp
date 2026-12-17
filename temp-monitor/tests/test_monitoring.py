"""平台监测数据联动测试：解析/映射/导入/去重/隔离/接口/权限。

数据仅作参考佐证，重点验证与人工测温、考核、结算的物理隔离。
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.database import get_db
from app.main import app
from app.models import (
    Assessment,
    MonitorBatch,
    MonitorMapping,
    MonitorReading,
    Point,
    Reading,
)
from app.services import bootstrap
from app.services.monitor_importer import (
    coerce_collect_time,
    coerce_temp,
    parse_rows,
)
from app.services.monitor_mapping import parse_location_key, resolve
from app.services.monitor_service import import_file, map_unmapped_reading


# ---------- 解析测试 ----------


def test_parse_xls_and_csv_and_xlsx():
    """三种格式都能解析出关注字段。"""
    header = ["房间名称", "室内温度", "供暖状态", "采集时间"]
    row = ["1-1-2层东HOPESHOW", "24.37", "供暖", "2026-11-27 05:49:59"]

    # CSV
    import csv, io
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header + ["房屋面积"])
    w.writerow(row + ["100.00"])
    rows, errors = parse_rows("data.csv", buf.getvalue().encode("utf-8"))
    assert not errors and len(rows) == 1
    assert rows[0]["room_name"] == row[0]
    assert rows[0]["temp_value"] == "24.37"

    # XLSX
    from openpyxl import Workbook
    from io import BytesIO
    wb = Workbook()
    ws = wb.active
    ws.append(header)
    ws.append(row)
    b = BytesIO()
    wb.save(b)
    rows, errors = parse_rows("data.xlsx", b.getvalue())
    assert not errors and len(rows) == 1
    assert rows[0]["room_name"] == row[0]

    # XLS（用 xlrd 生成不可用，改用真实样本若存在则跳过）
    import os
    sample = r"C:\Users\Administrator\Downloads\数据查询.xls"
    if os.path.exists(sample):
        with open(sample, "rb") as f:
            rows, errors = parse_rows("数据查询.xls", f.read())
        assert not errors and len(rows) == 14
        assert rows[0]["room_name"] == "1-1-负1层西牙刷"


def test_parse_missing_header():
    rows, errors = parse_rows("bad.csv", "分公司,房间号\nA,B\n".encode())
    assert rows == [] and errors


def test_coerce_temp_and_time():
    assert coerce_temp(" 24.375 ") == Decimal("24.38")  # ROUND_HALF_UP 两位
    with pytest.raises(ValueError):
        coerce_temp("abc")
    assert coerce_collect_time("2026-11-27 06:30:17") == datetime(2026, 11, 27, 6, 30, 17)
    assert coerce_collect_time("2026-11-27T06:30:17") == datetime(2026, 11, 27, 6, 30, 17)
    with pytest.raises(ValueError):
        coerce_collect_time("不是时间")


# ---------- 映射测试 ----------


@pytest.mark.parametrize("name,key", [
    ("1-1-负1层西牙刷", "B1-W"),
    ("1-1-负1层东熟食", "B1-E"),
    ("1-1-2层东HOPESHOW", "2F-E"),  # 商铺名含 W 字母不应误判
    ("1-1-6层西羽绒服柱子", "6F-W"),
    ("1-1-机房设备", None),
])
def test_parse_location_key(name, key):
    assert parse_location_key(name) == key


def test_resolve_manual_over_auto(test_db):
    bootstrap.ensure_monitor_mappings(test_db)
    # 自动映射
    assert resolve(test_db, "1-1-2层东HOPESHOW")[0] == "T05"
    # 人工映射覆盖（更新已有 auto 映射，match_key 唯一）
    auto_map = test_db.query(MonitorMapping).filter(MonitorMapping.match_key == "2F-E").first()
    auto_map.point_no = "T06"
    auto_map.source = "manual"
    test_db.commit()
    assert resolve(test_db, "1-1-2层东HOPESHOW")[0] == "T06"
    # 整段房间名精确映射优先
    test_db.add(MonitorMapping(match_key="1-1-2层东HOPESHOW", point_no="T07", source="manual", enabled=True, created_by="test"))
    test_db.commit()
    assert resolve(test_db, "1-1-2层东HOPESHOW")[0] == "T07"


# ---------- 导入测试 ----------


def _xls_bytes() -> bytes:
    """构造最小 .xls 内容：用真实样本，若不存在则跳过。"""
    import os
    sample = r"C:\Users\Administrator\Downloads\数据查询.xls"
    if not os.path.exists(sample):
        pytest.skip("真实样本 xls 不存在")
    with open(sample, "rb") as f:
        return f.read()


def test_import_maps_14_and_isolates(test_db, seeded_points):
    bootstrap.ensure_monitor_mappings(test_db)
    content = _xls_bytes()
    batch = import_file(test_db, filename="数据查询.xls", content=content, mode="skip", operator="tester")
    assert batch.total_rows == 14 and batch.mapped_rows == 14
    assert batch.unmapped_rows == 0 and batch.error_rows == 0

    rows = test_db.query(MonitorReading).all()
    assert len(rows) == 14
    assert {r.point_no if hasattr(r, "point_no") else r.point_id for r in rows}
    # 隔离：人工测温与考核明细零变化
    assert test_db.query(Reading).count() == 0
    assert test_db.query(Assessment).count() == 0


def test_import_dedup_and_overwrite(test_db, seeded_points):
    bootstrap.ensure_monitor_mappings(test_db)
    content = _xls_bytes()
    import_file(test_db, filename="数据查询.xls", content=content, mode="skip", operator="tester")
    # 同文件二次导入被拦截
    from app.services.monitor_service import duplicate_batch, file_sha256
    assert duplicate_batch(test_db, file_sha256(content)) is not None
    # 强制覆盖：行数不变
    import_file(test_db, filename="数据查询.xls", content=content, mode="overwrite", operator="tester", force=True)
    assert test_db.query(MonitorReading).count() == 14


def test_map_unmapped_reading(test_db, seeded_points):
    bootstrap.ensure_monitor_mappings(test_db)
    # 造一条无法自动映射的记录
    r = MonitorReading(
        batch_id=1, point_id=None, room_name="未来机房新点", temp_value=Decimal("19.00"),
        heat_status="供暖", collect_time=datetime(2026, 11, 27, 9, 0, 0),
        source_file="x.xls", is_mapped=False, created_by="test",
    )
    test_db.add(r)
    test_db.commit()
    result = map_unmapped_reading(test_db, r.id, "G01", "tester")
    assert result.is_mapped and result.point_id is not None
    # 已建立人工映射
    m = test_db.query(MonitorMapping).filter(MonitorMapping.match_key == "未来机房新点").first()
    assert m and m.point_no == "G01" and m.source == "manual"


# ---------- 接口与权限测试 ----------


@pytest.fixture
def client(test_db):
    app.dependency_overrides[get_db] = lambda: test_db
    bootstrap.ensure_defaults(test_db)
    bootstrap.ensure_monitor_mappings(test_db)
    c = TestClient(app)
    yield c
    app.dependency_overrides.clear()


def _token(client, username="admin", password="admin123"):
    r = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def test_api_import_and_queries(client, seeded_points):
    h = _token(client)
    content = _xls_bytes()
    r = client.post(
        "/api/v1/monitoring/import",
        files={"file": ("数据查询.xls", content, "application/vnd.ms-excel")},
        data={"mode": "skip"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["mapped_rows"] == 14
    assert len(client.get("/api/v1/monitoring/readings", headers=h).json()) == 14
    assert client.get("/api/v1/monitoring/unmapped", headers=h).json() == []
    assert len(client.get("/api/v1/monitoring/mappings", headers=h).json()) >= 14
    assert len(client.get("/api/v1/monitoring/batches", headers=h).json()) == 1

    cmp = client.get("/api/v1/monitoring/compare?point_no=T01&day=2026-11-27", headers=h)
    assert cmp.status_code == 200 and len(cmp.json()["platform"]) == 1
    assert "仅供参考" in cmp.json()["note"]


def test_api_mapping_permissions(client, seeded_points):
    admin = _token(client, "admin")
    party_a = _token(client, "party_a", "partyA123")
    # 甲方业务账号可导入
    content = _xls_bytes()
    r = client.post(
        "/api/v1/monitoring/import",
        files={"file": ("数据查询.xls", content, "application/vnd.ms-excel")},
        data={"mode": "skip"}, headers=party_a,
    )
    assert r.status_code == 200
    # 甲方业务账号不可维护映射（映射仅管理员）
    r = client.post(
        "/api/v1/monitoring/mappings",
        json={"match_key": "X", "point_no": "T01", "enabled": True}, headers=party_a,
    )
    assert r.status_code == 403
    # 管理员可维护映射
    r = client.post(
        "/api/v1/monitoring/mappings",
        json={"match_key": "1-1-6层东餐厅", "point_no": "T13", "enabled": True}, headers=admin,
    )
    assert r.status_code == 200 and r.json()["source"] == "manual"


def test_api_reject_duplicate_and_bad_mode(client, seeded_points):
    h = _token(client)
    content = _xls_bytes()
    client.post(
        "/api/v1/monitoring/import",
        files={"file": ("数据查询.xls", content, "application/vnd.ms-excel")},
        data={"mode": "skip"}, headers=h,
    )
    r = client.post(
        "/api/v1/monitoring/import",
        files={"file": ("数据查询.xls", content, "application/vnd.ms-excel")},
        data={"mode": "skip"}, headers=h,
    )
    assert r.status_code == 400 and "已导入" in r.json()["detail"]
    r = client.post(
        "/api/v1/monitoring/import",
        files={"file": ("bad.txt", b"x", "text/plain")},
        data={"mode": "skip"}, headers=h,
    )
    assert r.status_code == 400


def test_trend_uses_calendar_buckets_and_query_range(client, seeded_points):
    h = _token(client)
    db = client.app.dependency_overrides[get_db]()
    point = db.query(Point).filter(Point.point_no == "T01").first()
    batch = MonitorBatch(
        file_name="趋势分桶.xls",
        file_hash="calendar-bucket-test",
        total_rows=3,
        mapped_rows=3,
        unmapped_rows=0,
        error_rows=0,
        mode="skip",
        origin="file",
        created_by="test",
    )
    db.add(batch)
    db.flush()
    for moment in (
        datetime(2026, 12, 7, 23, 30),
        datetime(2026, 12, 8, 0, 30),
        datetime(2026, 12, 14, 8, 0),
    ):
        db.add(
            MonitorReading(
                batch_id=batch.id,
                point_id=point.id,
                room_name="趋势房间",
                temp_value=Decimal("20.00"),
                collect_time=moment,
                source_file=batch.file_name,
                is_mapped=True,
                created_by="test",
            )
        )
    db.commit()

    res = client.get(
        "/api/v1/monitoring/readings/trend",
        params={
            "point_no": "T01",
            "batch_id": batch.id,
            "bucket_minutes": 1440,
            "start_date": "2026-12-07",
            "end_date": "2026-12-14",
        },
        headers=h,
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["range_start"] == "2026-12-07T00:00:00"
    assert data["range_end"] == "2026-12-14T23:59:59"
    assert [item["bucket_time"] for item in data["points"]] == [
        "2026-12-07T00:00:00",
        "2026-12-08T00:00:00",
        "2026-12-14T00:00:00",
    ]


def test_api_readings_pagination_filters_and_batch_delete(client, seeded_points):
    h = _token(client)
    db = client.app.dependency_overrides[get_db]()
    point = db.query(Point).filter(Point.point_no == "T01").first()
    batch = MonitorBatch(
        file_name="分页测试数据.xls",
        file_hash="pagination-test",
        total_rows=3,
        mapped_rows=3,
        unmapped_rows=0,
        error_rows=0,
        mode="skip",
        created_by="test",
    )
    db.add(batch)
    db.flush()
    for hour, room in enumerate(("一号商铺", "二号商铺", "三号商铺"), start=9):
        db.add(
            MonitorReading(
                batch_id=batch.id,
                point_id=point.id,
                room_name=room,
                temp_value=Decimal("20.00"),
                collect_time=datetime(2026, 12, 7, hour),
                source_file=batch.file_name,
                is_mapped=True,
                created_by="test",
            )
        )
    db.commit()

    legacy = client.get("/api/v1/monitoring/readings", headers=h)
    assert legacy.status_code == 200 and len(legacy.json()) == 3
    assert legacy.headers["X-Total-Count"] == "3"

    first = client.get("/api/v1/monitoring/readings?page=1&page_size=2", headers=h)
    second = client.get("/api/v1/monitoring/readings?page=2&page_size=2", headers=h)
    assert len(first.json()) == 2 and len(second.json()) == 1
    assert first.headers["X-Page"] == "1" and first.headers["X-Page-Size"] == "2"

    filtered = client.get(
        "/api/v1/monitoring/readings",
        params={
            "start_date": date(2026, 12, 7).isoformat(),
            "end_date": date(2026, 12, 7).isoformat(),
            "point_no": "T01",
            "keyword": "二号",
        },
        headers=h,
    )
    assert len(filtered.json()) == 1 and filtered.json()[0]["room_name"] == "二号商铺"
    assert client.get("/api/v1/monitoring/readings?page=0", headers=h).status_code == 400

    trend = client.get(
        "/api/v1/monitoring/readings/trend",
        params={"point_no": "T01", "bucket_minutes": 60, "start_date": "2026-12-07", "end_date": "2026-12-07"},
        headers=h,
    )
    assert trend.status_code == 200, trend.text
    assert trend.json()["total_rows"] == 3
    assert len(trend.json()["points"]) == 3
    assert all(item["avg_temp"] == "20.00" and item["sample_count"] == 1 for item in trend.json()["points"])
    assert client.get("/api/v1/monitoring/readings/trend", params={"point_no": "T99"}, headers=h).status_code == 400

    assert client.delete(f"/api/v1/monitoring/batches/{batch.id}", headers=h).status_code == 204
    assert client.get("/api/v1/monitoring/readings", headers=h).json() == []

    other = MonitorBatch(
        file_name="另一批.xls",
        file_hash="pagination-other-batch",
        total_rows=1,
        mapped_rows=1,
        unmapped_rows=0,
        error_rows=0,
        mode="skip",
        created_by="test",
    )
    db.add(other)
    db.flush()
    db.add(
        MonitorReading(
            batch_id=other.id,
            point_id=point.id,
            room_name="另一批商铺",
            temp_value=Decimal("21.00"),
            collect_time=datetime(2026, 12, 8, 9),
            source_file=other.file_name,
            is_mapped=True,
            created_by="test",
        )
    )
    db.commit()
    scoped = client.get("/api/v1/monitoring/readings", params={"batch_id": other.id}, headers=h)
    assert scoped.status_code == 200 and len(scoped.json()) == 1
    assert scoped.json()[0]["room_name"] == "另一批商铺"
    scoped_trend = client.get(
        "/api/v1/monitoring/readings/trend",
        params={"point_no": "T01", "bucket_minutes": 60, "batch_id": other.id},
        headers=h,
    )
    assert scoped_trend.status_code == 200 and scoped_trend.json()["total_rows"] == 1
    assert client.get("/api/v1/monitoring/readings", params={"batch_id": 999999}, headers=h).status_code == 400
