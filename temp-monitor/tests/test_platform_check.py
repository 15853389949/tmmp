"""平台检查：导入全量检查、3时点48次判定及考核结算隔离。"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.database import get_db
from app.main import app
from app.models import (
    Assessment,
    MonitorBatch,
    MonitorReading,
    PlatformCheckIssue,
    PlatformCheckPoint,
    PlatformCheckSheet,
    PlatformCheckSlot,
    PlatformCredential,
    PlatformOnlineCapture,
    Point,
    ServiceSettlement,
)
from app.services import bootstrap
from app.services.monitor_importer import parse_rows
from app.services.platform_check_service import (
    PlatformCheckConflictError,
    analyze_import_batch,
    create_sheet_from_captures,
    create_sheet_from_import,
    list_complete_slots,
    repair_deleted_online_capture_batches,
)
from app.services.platform_gateway import PlatformGateway, PlatformGatewayError


@pytest.fixture
def client(test_db):
    app.dependency_overrides[get_db] = lambda: test_db
    bootstrap.ensure_defaults(test_db)
    c = TestClient(app)
    yield c
    app.dependency_overrides.clear()


def _token(client, username="admin", password="admin123"):
    r = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def _seed_batch(test_db, points, *, incomplete_slot: bool = False) -> MonitorBatch:
    test_db.add(
        Assessment(
            month="2026-12",
            season="heating",
            measure_dates=["2026-12-07", "2026-12-08", "2026-12-09"],
            created_by="test",
        )
    )
    batch = MonitorBatch(
        file_name="历史数据.xls",
        file_hash="test-platform-check",
        total_rows=42,
        mapped_rows=42,
        unmapped_rows=0,
        error_rows=0,
        mode="skip",
        created_by="test",
    )
    test_db.add(batch)
    test_db.flush()
    spatial = [p for p in points if p.point_no.startswith("T")][:14]
    slots = [datetime(2026, 12, 7, 9), datetime(2026, 12, 7, 12), datetime(2026, 12, 7, 20)]
    for slot in slots:
        for point in spatial:
            test_db.add(
                MonitorReading(
                    batch_id=batch.id,
                    point_id=point.id,
                    room_name=f"room-{point.point_no}",
                    temp_value=Decimal("20.00"),
                    heat_status="供暖",
                    collect_time=slot,
                    raw_row={"room_name": f"room-{point.point_no}"},
                    source_file=batch.file_name,
                    is_mapped=True,
                    created_by="test",
                )
            )
    if incomplete_slot:
        for point in spatial[:-1]:
            test_db.add(
                MonitorReading(
                    batch_id=batch.id,
                    point_id=point.id,
                    room_name=f"room-{point.point_no}",
                    temp_value=Decimal("19.00"),
                    heat_status="供暖",
                    collect_time=datetime(2026, 12, 7, 21, 30),
                    raw_row={},
                    source_file=batch.file_name,
                    is_mapped=True,
                    created_by="test",
                )
            )
    test_db.commit()
    return batch


def test_parse_new_platform_sample_headers():
    rows, errors = parse_rows(
        "历史数据.csv",
        "换热站,机组,房间名称,数据时间,室温℃\n淄博商厦,,1-1-6层东餐厅,2026-12-07 09:00:00,24.62\n".encode(),
    )
    assert errors == []
    assert rows[0]["room_name"] == "1-1-6层东餐厅"
    assert rows[0]["temp_value"] == "24.62"
    assert rows[0]["collect_time"] == "2026-12-07 09:00:00"


def test_gateway_accepts_no_data_time_marker_but_rejects_wrong_time():
    class FakeResponse:
        status_code = 200

        def __init__(self, payload):
            self.payload = payload

        def json(self):
            return self.payload

    class FakeClient:
        def __init__(self, rows):
            self.rows = rows

        def post(self, *_args, **_kwargs):
            return FakeResponse({"code": 200, "total": len(self.rows), "rows": self.rows})

        def close(self):
            return None

    rows = [
        {"temp_data_time": "2026-12-16 12:00:00", "room_name": f"room-{i}"}
        for i in range(10)
    ] + [{"temp_data_time": "-", "room_name": f"empty-{i}"} for i in range(4)]
    gateway = PlatformGateway()
    gateway.user_id = 1
    gateway.company_id = 1
    gateway.token = "test"
    gateway.client = FakeClient(rows)
    assert len(gateway.fetch_time_slice(datetime(2026, 12, 16, 12))) == 14

    rows[0]["temp_data_time"] = "2026-12-16 12:30:00"
    with pytest.raises(PlatformGatewayError, match="12:30:00"):
        gateway.fetch_time_slice(datetime(2026, 12, 16, 12))


def test_online_capture_with_no_data_rows(client, seeded_points, monkeypatch):
    h = _token(client)
    db = client.app.dependency_overrides[get_db]()
    bootstrap.ensure_monitor_mappings(db)
    saved = client.post(
        "/api/v1/monitoring/platform/credentials",
        json={"username": "platform_user", "password": "dummy-secret"},
        headers=h,
    )
    assert saved.status_code == 200

    keys = [
        "B1-E", "B1-W", "1F-E", "1F-W", "2F-E", "2F-W", "3F-E",
        "3F-W", "4F-E", "4F-W", "5F-E", "5F-W", "6F-E", "6F-W",
    ]

    class FakeGateway:
        captcha_mode = "auto"

        def login(self, *_args, **_kwargs):
            return None

        def resolve_company(self):
            return None

        def fetch_time_slice(self, requested_time):
            return [
                {
                    "room_name": key,
                    "room_temp": "20.00",
                    "temp_data_time": requested_time.strftime("%Y-%m-%d %H:%M:%S") if i < 10 else "-",
                    "is_supply_name": "供暖",
                }
                for i, key in enumerate(keys)
            ]

        def close(self):
            return None

    monkeypatch.setattr("app.api.v1.platform_check.PlatformGateway", FakeGateway)
    result = client.post(
        "/api/v1/monitoring/platform/online/capture",
        json={"requested_time": "2026-12-16T12:00:00", "season": "heating"},
        headers=h,
    )
    assert result.status_code == 200, result.text
    assert "读取 10 个空间测点，4 个测点无有效数据或未映射" in result.json()["message"]


def test_analyze_and_create_sheet(test_db, seeded_points):
    batch = _seed_batch(test_db, seeded_points, incomplete_slot=True)
    report = analyze_import_batch(test_db, batch.id, operator="admin")
    assert report["total_slots"] == 4
    assert report["complete_slots"] == 3
    assert report["incomplete_slots"] == 1
    assert report["qualified_rows"] == 42
    assert report["unqualified_rows"] == 0  # 21:30 营业外数据完全排除
    assert len(list_complete_slots(test_db, batch.id)) == 3

    times = [item["slot_time"] for item in list_complete_slots(test_db, batch.id)]
    sheet = create_sheet_from_import(test_db, batch.id, times, operator="admin")
    duplicate = create_sheet_from_import(test_db, batch.id, list(reversed(times)), operator="admin")
    assert duplicate.id == sheet.id and duplicate.reused is True
    assert test_db.query(PlatformCheckSheet).count() == 1
    assert sheet.total_count == 48
    assert sheet.qualified_count == 48
    assert sheet.pass_rate == Decimal("1.000000")
    assert sheet.deduct_rate == Decimal("0")
    assert sheet.is_formal is True
    assert len(test_db.query(PlatformCheckPoint).all()) == 48


def test_api_platform_check_endpoints(client, seeded_points):
    h = _token(client)
    batch = _seed_batch(client.app.dependency_overrides[get_db](), seeded_points)
    r = client.post(f"/api/v1/monitoring/platform/import-check/{batch.id}", json={}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["complete_slots"] == 3

    slots = client.get(f"/api/v1/monitoring/platform/slots/{batch.id}", headers=h)
    assert slots.status_code == 200
    times = [item["slot_time"] for item in slots.json()]

    created = client.post(
        "/api/v1/monitoring/platform/check-sheets",
        json={"source_batch_id": batch.id, "slot_times": times, "note": "测试检查单"},
        headers=h,
    )
    assert created.status_code == 200, created.text
    sheet_id = created.json()["id"]
    detail = client.get(f"/api/v1/monitoring/platform/check-sheets/{sheet_id}", headers=h)
    assert detail.status_code == 200, detail.text
    assert detail.json()["total_count"] == 48
    assert len(detail.json()["slots"]) == 3
    assert sum(len(s["points"]) for s in detail.json()["slots"]) == 48
    assert any(p["evidence_source"] == "default_qualified" for s in detail.json()["slots"] for p in s["points"])


def test_online_batch_is_excluded_from_import_check(client, seeded_points):
    h = _token(client)
    db = client.app.dependency_overrides[get_db]()
    file_batch = _seed_batch(db, seeded_points)
    online_batch = MonitorBatch(
        file_name="在线读取_20261207090000",
        file_hash="online-origin-batch",
        total_rows=14,
        mapped_rows=14,
        unmapped_rows=0,
        error_rows=0,
        mode="overwrite",
        origin="online",
        created_by="test",
    )
    db.add(online_batch)
    db.commit()

    assert client.get("/api/v1/monitoring/batches", params={"origin": "file"}, headers=h).json()[0]["id"] == file_batch.id
    assert all(
        item["id"] != online_batch.id
        for item in client.get("/api/v1/monitoring/batches", params={"origin": "file"}, headers=h).json()
    )
    check = client.post(
        f"/api/v1/monitoring/platform/import-check/{online_batch.id}",
        json={"season": "heating"},
        headers=h,
    )
    assert check.status_code == 400
    assert "在线读取批次" in check.text
    assert client.get(f"/api/v1/monitoring/platform/slots/{online_batch.id}", headers=h).status_code == 400
    created = client.post(
        "/api/v1/monitoring/platform/check-sheets",
        json={
            "source_batch_id": online_batch.id,
            "slot_times": ["2026-12-07T09:00:00", "2026-12-07T12:00:00", "2026-12-07T20:00:00"],
            "season": "heating",
        },
        headers=h,
    )
    assert created.status_code == 400


def test_cross_source_dedup_and_conflict(test_db, seeded_points):
    batch = _seed_batch(test_db, seeded_points)
    times = [item["slot_time"] for item in list_complete_slots(test_db, batch.id)]
    import_sheet = create_sheet_from_import(test_db, batch.id, times, operator="admin")
    assert import_sheet.evidence_fingerprint

    def bind_online_captures() -> list[int]:
        capture_ids: list[int] = []
        for index, slot in enumerate(times):
            online_batch = MonitorBatch(
                file_name=f"在线读取_{slot:%Y%m%d%H%M%S}_{index}",
                file_hash=f"online-dedup-{index}-{slot:%H%M}",
                total_rows=14,
                mapped_rows=14,
                unmapped_rows=0,
                error_rows=0,
                mode="overwrite",
                origin="online",
                created_by="test",
            )
            test_db.add(online_batch)
            test_db.flush()
            for reading in test_db.query(MonitorReading).filter(
                MonitorReading.collect_time == slot
            ).all():
                reading.batch_id = online_batch.id
            capture = PlatformOnlineCapture(
                batch_id=online_batch.id,
                requested_time=slot,
                actual_time=slot,
                status="success",
                captcha_mode="auto",
                created_by="test",
            )
            test_db.add(capture)
            test_db.flush()
            capture_ids.append(capture.id)
        test_db.commit()
        return capture_ids

    reused_ids = bind_online_captures()
    reused = create_sheet_from_captures(test_db, reused_ids, operator="admin")
    assert reused.id == import_sheet.id
    assert reused.reused is True
    assert test_db.query(PlatformCheckSheet).count() == 1
    assert all(
        test_db.get(PlatformOnlineCapture, capture_id).sheet_id == import_sheet.id
        for capture_id in reused_ids
    )

    changed = test_db.query(MonitorReading).filter(
        MonitorReading.collect_time == times[0]
    ).first()
    changed.temp_value = Decimal("19.00")
    test_db.commit()
    conflict_ids = bind_online_captures()
    with pytest.raises(PlatformCheckConflictError, match="证据冲突"):
        create_sheet_from_captures(test_db, conflict_ids, operator="admin")
    new_sheet = create_sheet_from_captures(
        test_db, conflict_ids, operator="admin", allow_conflict=True
    )
    assert new_sheet.id != import_sheet.id
    assert test_db.query(PlatformCheckSheet).count() == 2


def test_credential_encrypted_and_online_capture_flow(client, seeded_points, monkeypatch):
    h = _token(client)
    db = client.app.dependency_overrides[get_db]()
    _seed_batch(db, seeded_points)
    bootstrap.ensure_monitor_mappings(db)

    saved = client.post(
        "/api/v1/monitoring/platform/credentials",
        json={"username": "platform_user", "password": "dummy-secret"},
        headers=h,
    )
    assert saved.status_code == 200, saved.text
    credential = db.query(PlatformCredential).one()
    assert credential.password_encrypted != "dummy-secret"
    assert "dummy-secret" not in credential.password_encrypted

    class FakeGateway:
        captcha_mode = "auto"

        def __init__(self):
            pass

        def login(self, username, password, captcha=None):
            assert username == "platform_user" and password == "dummy-secret"

        def resolve_company(self):
            return None

        def fetch_time_slice(self, requested_time):
            keys = [
                "B1-E", "B1-W", "1F-E", "1F-W", "2F-E", "2F-W", "3F-E",
                "3F-W", "4F-E", "4F-W", "5F-E", "5F-W", "6F-E", "6F-W",
            ]
            return [
                {
                    "room_name": key,
                    "room_temp": "20.00",
                    "temp_data_time": requested_time.strftime("%Y-%m-%d %H:%M:%S"),
                    "is_supply_name": "供暖",
                }
                for key in keys
            ]

        def close(self):
            return None

    monkeypatch.setattr("app.api.v1.platform_check.PlatformGateway", FakeGateway)
    capture_ids = []
    for hour in (9, 12, 18):
        r = client.post(
            "/api/v1/monitoring/platform/online/capture",
            json={"requested_time": f"2026-12-07T{hour:02d}:00:00", "season": "heating"},
            headers=h,
        )
        assert r.status_code == 200, r.text
        capture_ids.append(r.json()["capture_id"])

    sheet = client.post(
        "/api/v1/monitoring/platform/online/check-sheets",
        # 倒序提交必须仍按各自 requested_time 正确配对，不能错位到其他批次。
        json={"capture_ids": list(reversed(capture_ids)), "season": "heating"},
        headers=h,
    )
    assert sheet.status_code == 200, sheet.text
    assert sheet.json()["source"] == "online"
    assert sheet.json()["total_count"] == 48
    assert sheet.json()["qualified_count"] == 48

    duplicate = client.post(
        "/api/v1/monitoring/platform/online/check-sheets",
        # 不同提交顺序仍应命中同一组三时点检查单。
        json={"capture_ids": capture_ids, "season": "heating"},
        headers=h,
    )
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()["id"] == sheet.json()["id"]
    assert duplicate.json()["reused"] is True
    assert db.query(PlatformCheckSheet).count() == 1


def test_delete_online_capture_removes_orphan_batch(client, seeded_points):
    h = _token(client)
    db = client.app.dependency_overrides[get_db]()
    point = db.query(Point).filter(Point.point_no == "T01").first()
    batch = MonitorBatch(
        file_name="在线读取_20261216120000",
        file_hash="online-delete-cascade",
        total_rows=1,
        mapped_rows=1,
        unmapped_rows=0,
        error_rows=0,
        mode="overwrite",
        origin="online",
        created_by="test",
    )
    db.add(batch)
    db.flush()
    reading = MonitorReading(
        batch_id=batch.id,
        point_id=point.id,
        room_name="room-T01",
        temp_value=Decimal("20.00"),
        collect_time=datetime(2026, 12, 16, 12),
        source_file=batch.file_name,
        is_mapped=True,
        created_by="test",
    )
    db.add(reading)
    capture = PlatformOnlineCapture(
        batch_id=batch.id,
        requested_time=datetime(2026, 12, 16, 12),
        status="success",
        captcha_mode="auto",
        created_by="test",
    )
    db.add(capture)
    db.commit()

    assert client.delete(f"/api/v1/monitoring/platform/online/captures/{capture.id}", headers=h).status_code == 204
    db.refresh(batch)
    db.refresh(reading)
    db.refresh(capture)
    assert capture.is_deleted is True
    assert batch.is_deleted is True
    assert reading.is_deleted is True
    assert all(
        item["id"] != batch.id
        for item in client.get("/api/v1/monitoring/batches", headers=h).json()
    )


def test_repair_stale_online_batches(test_db, seeded_points):
    point = test_db.query(Point).filter(Point.point_no == "T01").first()
    batch = MonitorBatch(
        file_name="在线读取_20261216123000",
        file_hash="online-repair-cascade",
        total_rows=1,
        mapped_rows=1,
        unmapped_rows=0,
        error_rows=0,
        mode="overwrite",
        origin="online",
        created_by="test",
    )
    test_db.add(batch)
    test_db.flush()
    test_db.add(
        MonitorReading(
            batch_id=batch.id,
            point_id=point.id,
            room_name="room-T01",
            temp_value=Decimal("20.00"),
            collect_time=datetime(2026, 12, 16, 12, 30),
            source_file=batch.file_name,
            is_mapped=True,
            created_by="test",
        )
    )
    test_db.commit()

    assert repair_deleted_online_capture_batches(test_db) == 1
    test_db.refresh(batch)
    assert batch.is_deleted is True
    assert test_db.query(MonitorReading).filter(MonitorReading.is_deleted.is_(False)).count() == 0


def test_platform_check_does_not_touch_assessment_or_settlement(test_db, seeded_points):
    batch = _seed_batch(test_db, seeded_points)
    assessment = test_db.query(Assessment).one()
    before = (assessment.qualified_count, assessment.pass_rate, assessment.status)
    test_db.add(
        ServiceSettlement(
            month="2026-12",
            assess_id=assessment.id,
            pass_rate=Decimal("1.000000"),
            deduct_rate=Decimal("0"),
            base_amount=Decimal("205000.00"),
            deduct_amount=Decimal("0"),
            other_deduct_amount=Decimal("0"),
            payable_amount=Decimal("205000.00"),
            status="已锁定",
            created_by="test",
        )
    )
    test_db.commit()
    settlement = test_db.query(ServiceSettlement).one()
    settlement_before = (settlement.pass_rate, settlement.deduct_rate, settlement.payable_amount, settlement.status)

    times = [item["slot_time"] for item in list_complete_slots(test_db, batch.id)]
    create_sheet_from_import(test_db, batch.id, times, operator="admin")

    test_db.refresh(assessment)
    test_db.refresh(settlement)
    assert (assessment.qualified_count, assessment.pass_rate, assessment.status) == before
    assert (settlement.pass_rate, settlement.deduct_rate, settlement.payable_amount, settlement.status) == settlement_before


def test_platform_delete_endpoints_soft_delete_only(client, seeded_points):
    h = _token(client)
    party_a = _token(client, "party_a", "partyA123")
    db = client.app.dependency_overrides[get_db]()
    batch = _seed_batch(db, seeded_points)
    db.add(
        PlatformCheckIssue(
            batch_id=batch.id,
            issue_type="incomplete_slot",
            severity="warning",
            slot_time=datetime(2026, 12, 7, 21, 30),
            message="测试问题",
            created_by="test",
        )
    )
    times = [item["slot_time"] for item in list_complete_slots(db, batch.id)]
    sheet = create_sheet_from_import(db, batch.id, times, operator="admin")
    capture = PlatformOnlineCapture(
        batch_id=batch.id,
        requested_time=datetime(2026, 12, 7, 9),
        actual_time=datetime(2026, 12, 7, 9),
        status="success",
        captcha_mode="auto",
        sheet_id=sheet.id,
        created_by="test",
    )
    db.add(capture)
    db.commit()

    assert client.delete(f"/api/v1/monitoring/batches/{batch.id}", headers=party_a).status_code == 403
    assert client.delete(f"/api/v1/monitoring/batches/{batch.id}", headers=h).status_code == 204
    db.refresh(batch)
    db.refresh(sheet)
    assert batch.is_deleted is True
    assert db.query(MonitorReading).filter(MonitorReading.is_deleted.is_(False)).count() == 0
    assert db.query(PlatformCheckIssue).filter(PlatformCheckIssue.is_deleted.is_(False)).count() == 0
    assert sheet.is_deleted is False  # 已生成检查单快照始终保留
    assert client.get("/api/v1/monitoring/readings", headers=h).json() == []

    capture_id = capture.id
    assert client.delete(f"/api/v1/monitoring/platform/online/captures/{capture_id}", headers=h).status_code == 204
    db.refresh(capture)
    db.refresh(sheet)
    assert capture.is_deleted is True and capture.sheet_id == sheet.id
    assert sheet.is_deleted is False

    assert client.delete(f"/api/v1/monitoring/platform/check-sheets/{sheet.id}", headers=h).status_code == 204
    db.refresh(sheet)
    assert sheet.is_deleted is True
    assert db.query(PlatformCheckSlot).filter(PlatformCheckSlot.is_deleted.is_(False)).count() == 0
