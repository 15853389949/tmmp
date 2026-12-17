"""平台检查服务：导入全量检查、截面分析与独立检查单生成。

本服务只写平台检查独立表，不写人工测温、考核与结算表。
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.calculator import match_deduct_rate, needs_rectification
from app.core.rules import Season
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
)
from app.services.audit import log_action
from app.services.monitor_importer import coerce_collect_time, coerce_temp
from app.services.monitor_mapping import resolve
from app.services.platform_check_rules import (
    parse_season,
    platform_in_business,
    platform_judge_temp,
    standard_snapshot,
)

SPATIAL_PREFIX = "T"
EXPECTED_SPATIAL_COUNT = 14


class PlatformCheckError(ValueError):
    """平台检查业务错误。"""


class PlatformCheckConflictError(PlatformCheckError):
    """同一供能季、同一组时点已有不同证据的检查单。"""


def resolve_season(db: Session, moments: list[datetime], requested: str | None = None) -> Season:
    """按已有月度考核配置解析季节；无法唯一判断时要求调用方指定。"""
    explicit = parse_season(requested)
    if explicit is not None:
        return explicit
    months = sorted({m.strftime("%Y-%m") for m in moments})
    if not months:
        raise PlatformCheckError("没有可判断供能季的数据")
    tasks = db.scalars(
        select(Assessment).where(
            Assessment.month.in_(months),
            Assessment.is_deleted.is_(False),
        )
    ).all()
    seasons = {t.season for t in tasks if t.season in {"heating", "cooling"}}
    if len(seasons) == 1:
        return Season(next(iter(seasons)))
    if len(seasons) > 1:
        raise PlatformCheckError("数据跨越多个供能季，请在请求中明确指定 heating 或 cooling")
    raise PlatformCheckError("未找到对应月份的供能季配置，请在请求中明确指定 heating 或 cooling")


def _ensure_file_batch(batch: MonitorBatch | None) -> MonitorBatch:
    """导入检查只接受文件批次，在线读取记录须走在线生成入口。"""
    if batch is None or batch.is_deleted:
        raise PlatformCheckError("导入批次不存在")
    if batch.origin != "file":
        raise PlatformCheckError("在线读取批次不能用于导入检查，请通过在线读取入口生成检查单")
    return batch


def _spatial_points(db: Session) -> list[Point]:
    rows = db.scalars(
        select(Point).where(Point.is_deleted.is_(False)).order_by(Point.point_no)
    ).all()
    return [p for p in rows if p.point_no.startswith(SPATIAL_PREFIX)][:EXPECTED_SPATIAL_COUNT]


def _slot_rows(db: Session, batch_id: int) -> dict[datetime, list[tuple[MonitorReading, Point | None]]]:
    rows = db.execute(
        select(MonitorReading, Point)
        .outerjoin(Point, MonitorReading.point_id == Point.id)
        .where(
            MonitorReading.batch_id == batch_id,
            MonitorReading.is_deleted.is_(False),
        )
        .order_by(MonitorReading.collect_time, MonitorReading.id)
    ).all()
    grouped: dict[datetime, list[tuple[MonitorReading, Point | None]]] = defaultdict(list)
    for reading, point in rows:
        grouped[reading.collect_time].append((reading, point if point and not point.is_deleted else None))
    return grouped


def analyze_import_batch(
    db: Session,
    batch_id: int,
    operator: str,
    season_requested: str | None = None,
) -> dict[str, Any]:
    """对导入批次做全量完整性/异常检查；不扩大判定分母，不写考核结算。"""
    batch = _ensure_file_batch(db.get(MonitorBatch, batch_id))

    grouped = _slot_rows(db, batch_id)
    moments = sorted(grouped)
    season = resolve_season(db, moments, season_requested)
    expected_points = _spatial_points(db)
    expected_nos = {p.point_no for p in expected_points}

    complete_slots = 0
    qualified_rows = 0
    unqualified_rows = 0
    issue_count = 0

    db.query(PlatformCheckIssue).filter(
        PlatformCheckIssue.batch_id == batch_id,
        PlatformCheckIssue.is_deleted.is_(False),
    ).update({PlatformCheckIssue.is_deleted: True}, synchronize_session=False)

    for slot_time, items in grouped.items():
        spatial_items = [
            (reading, point)
            for reading, point in items
            if point is not None and point.point_no.startswith(SPATIAL_PREFIX)
        ]
        present_nos = {point.point_no for _, point in spatial_items}
        missing = sorted(expected_nos - present_nos)
        if not missing and len(spatial_items) == EXPECTED_SPATIAL_COUNT:
            complete_slots += 1
        else:
            issue_count += 1
            db.add(
                PlatformCheckIssue(
                    batch_id=batch_id,
                    issue_type="incomplete_slot",
                    severity="warning",
                    slot_time=slot_time,
                    message=f"时间截面 {slot_time:%Y-%m-%d %H:%M:%S} 仅有 {len(spatial_items)}/14 个空间测点",
                    detail={"missing_points": missing, "present_points": sorted(present_nos)},
                    created_by=operator,
                )
            )

        seen: set[str] = set()
        for reading, point in spatial_items:
            point_no = point.point_no if point else reading.room_name
            if point_no in seen:
                issue_count += 1
                db.add(
                    PlatformCheckIssue(
                        batch_id=batch_id,
                        issue_type="duplicate_point",
                        severity="warning",
                        slot_time=slot_time,
                        point_no=point_no,
                        room_name=reading.room_name,
                        message=f"时间截面 {slot_time:%Y-%m-%d %H:%M:%S} 中 {point_no} 出现多条记录",
                        created_by=operator,
                    )
                )
            seen.add(point_no)

            # 营业外记录完全排除统计口径，但仍保留完整性检查。
            if not platform_in_business(slot_time, season):
                continue
            qualified = platform_judge_temp(reading.temp_value, season, slot_time)
            if qualified:
                qualified_rows += 1
            else:
                unqualified_rows += 1

    log_action(
        db,
        operator=operator,
        object_type="platform_check_import",
        object_id=batch_id,
        action="analyze",
        detail={
            "season": season.value,
            "total_slots": len(grouped),
            "complete_slots": complete_slots,
            "incomplete_slots": len(grouped) - complete_slots,
            "qualified_rows": qualified_rows,
            "unqualified_rows": unqualified_rows,
        },
        commit=False,
    )
    db.commit()

    return {
        "batch_id": batch_id,
        "file_name": batch.file_name,
        "total_rows": batch.total_rows,
        "total_slots": len(grouped),
        "complete_slots": complete_slots,
        "incomplete_slots": len(grouped) - complete_slots,
        "point_count": len(expected_points),
        "qualified_rows": qualified_rows,
        "unqualified_rows": unqualified_rows,
        "start_time": moments[0] if moments else None,
        "end_time": moments[-1] if moments else None,
        "issue_count": issue_count,
        "season": season.value,
        "rules": standard_snapshot(season),
    }


def list_complete_slots(db: Session, batch_id: int) -> list[dict[str, Any]]:
    """列出可用于正式抽查的完整14点时间截面。"""
    batch = _ensure_file_batch(db.get(MonitorBatch, batch_id))
    expected_nos = {p.point_no for p in _spatial_points(db)}
    grouped = _slot_rows(db, batch_id)
    result = []
    for slot_time, items in sorted(grouped.items()):
        present = {
            point.point_no
            for _, point in items
            if point is not None and point.point_no.startswith(SPATIAL_PREFIX)
        }
        if expected_nos.issubset(present) and len(present) == EXPECTED_SPATIAL_COUNT:
            result.append(
                {
                    "slot_time": slot_time,
                    "point_count": len(present),
                    "is_complete": True,
                    "source_file": batch.file_name,
                }
            )
    return result


def _deduct_result(pass_rate: Decimal) -> tuple[Decimal, bool]:
    return match_deduct_rate(pass_rate), needs_rectification(pass_rate)


def _find_sheet_by_check_key(
    db: Session,
    slot_times: list[datetime],
    season: str,
) -> PlatformCheckSheet | None:
    """跨来源按供能季+三个时点查找未删除检查单，避免重复结论。"""
    expected = {t.replace(microsecond=0) for t in slot_times}
    sheets = db.scalars(
        select(PlatformCheckSheet)
        .where(
            PlatformCheckSheet.is_deleted.is_(False),
            PlatformCheckSheet.season == season,
            PlatformCheckSheet.slot_count == len(expected),
        )
        .order_by(PlatformCheckSheet.id.desc())
    ).all()
    if not sheets:
        return None
    sheet_ids = [sheet.id for sheet in sheets]
    slot_rows = db.execute(
        select(PlatformCheckSlot.sheet_id, PlatformCheckSlot.slot_time).where(
            PlatformCheckSlot.is_deleted.is_(False),
            PlatformCheckSlot.sheet_id.in_(sheet_ids),
        )
    ).all()
    slots_by_sheet: dict[int, set[datetime]] = defaultdict(set)
    for sheet_id, slot_time in slot_rows:
        slots_by_sheet[sheet_id].add(slot_time.replace(microsecond=0))
    by_id = {sheet.id: sheet for sheet in sheets}
    for sheet_id, times in slots_by_sheet.items():
        if times == expected:
            return by_id[sheet_id]
    return None


def _evidence_fingerprint(
    slot_times: list[datetime],
    season: str,
    by_slots: dict[datetime, dict[str, MonitorReading | None]],
) -> str:
    """用供能季、真实时点和14个空间测点温度生成证据指纹。"""
    payload = {
        "season": season,
        "slots": [
            {
                "time": slot_time.replace(microsecond=0).isoformat(),
                "temps": {
                    point_no: (
                        str(row.temp_value) if row is not None and row.temp_value is not None else None
                    )
                    for point_no, row in sorted(by_slots.get(slot_time, {}).items())
                },
            }
            for slot_time in slot_times
        ],
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _reuse_or_conflict(
    db: Session,
    existing: PlatformCheckSheet | None,
    fingerprint: str,
    allow_conflict: bool,
) -> PlatformCheckSheet | None:
    """同证据直接复用；证据冲突默认阻断，显式确认后允许另建版本。"""
    if existing is None:
        return None
    if (
        existing.evidence_fingerprint is None
        or existing.evidence_fingerprint == fingerprint
    ):
        existing.reused = True
        return existing
    if not allow_conflict:
        raise PlatformCheckConflictError(
            f"证据冲突：同一供能季的三个时点已存在检查单 #{existing.id}，"
            "但当前温度证据不一致。请核对数据来源；确需另建版本时请确认后继续。"
        )
    return None


def delete_platform_check_sheet(db: Session, sheet_id: int, operator: str) -> PlatformCheckSheet:
    """逻辑删除检查单及其时点/明细快照，不删除在线读取记录。"""
    sheet = db.get(PlatformCheckSheet, sheet_id)
    if sheet is None or sheet.is_deleted:
        raise PlatformCheckError("平台检查单不存在")
    deleted_at = datetime.now()
    sheet.is_deleted = True
    sheet.updated_by = operator
    sheet.updated_at = deleted_at
    for model in (PlatformCheckSlot, PlatformCheckPoint, PlatformCheckIssue):
        db.query(model).filter(
            model.sheet_id == sheet_id,
            model.is_deleted.is_(False),
        ).update(
            {
                model.is_deleted: True,
                model.updated_by: operator,
                model.updated_at: deleted_at,
            },
            synchronize_session=False,
        )
    db.query(PlatformOnlineCapture).filter(
        PlatformOnlineCapture.sheet_id == sheet_id,
    ).update(
        {
            PlatformOnlineCapture.sheet_id: None,
            PlatformOnlineCapture.updated_by: operator,
            PlatformOnlineCapture.updated_at: deleted_at,
        },
        synchronize_session=False,
    )
    log_action(
        db,
        operator=operator,
        object_type="platform_check_sheet",
        object_id=sheet_id,
        action="delete",
        detail={"source": sheet.source},
        commit=False,
    )
    db.commit()
    db.refresh(sheet)
    return sheet


def _soft_delete_online_batch(
    db: Session,
    batch_id: int | None,
    operator: str,
    deleted_at: datetime,
    exclude_capture_id: int | None = None,
) -> bool:
    """软删除在线读取批次及其明细，保留检查单快照。"""
    if batch_id is None:
        return False
    batch = db.get(MonitorBatch, batch_id)
    if batch is None or batch.is_deleted or batch.origin != "online":
        return False
    stmt = select(PlatformOnlineCapture.id).where(
        PlatformOnlineCapture.batch_id == batch_id,
        PlatformOnlineCapture.is_deleted.is_(False),
    )
    if exclude_capture_id is not None:
        stmt = stmt.where(PlatformOnlineCapture.id != exclude_capture_id)
    if db.scalar(stmt.limit(1)) is not None:
        return False
    batch.is_deleted = True
    batch.updated_by = operator
    batch.updated_at = deleted_at
    db.query(MonitorReading).filter(
        MonitorReading.batch_id == batch_id,
        MonitorReading.is_deleted.is_(False),
    ).update(
        {
            MonitorReading.is_deleted: True,
            MonitorReading.updated_by: operator,
            MonitorReading.updated_at: deleted_at,
        },
        synchronize_session=False,
    )
    return True


def repair_deleted_online_capture_batches(db: Session, operator: str = "system") -> int:
    """修复历史数据：删除捕获记录已删除但仍有效的在线读取批次。"""
    active_batch_ids = select(PlatformOnlineCapture.batch_id).where(
        PlatformOnlineCapture.batch_id.is_not(None),
        PlatformOnlineCapture.is_deleted.is_(False),
    )
    stale_batches = db.scalars(
        select(MonitorBatch).where(
            MonitorBatch.origin == "online",
            MonitorBatch.is_deleted.is_(False),
            MonitorBatch.id.notin_(active_batch_ids),
        )
    ).all()
    if not stale_batches:
        return 0
    deleted_at = datetime.now()
    for batch in stale_batches:
        _soft_delete_online_batch(db, batch.id, operator, deleted_at)
    db.commit()
    return len(stale_batches)


def delete_online_capture(db: Session, capture_id: int, operator: str) -> PlatformOnlineCapture:
    """逻辑删除在线读取记录及其在线批次，保留已关联检查单快照。"""
    capture = db.get(PlatformOnlineCapture, capture_id)
    if capture is None or capture.is_deleted:
        raise PlatformCheckError("在线读取记录不存在")
    deleted_at = datetime.now()
    capture.is_deleted = True
    capture.updated_by = operator
    capture.updated_at = deleted_at
    batch_deleted = _soft_delete_online_batch(
        db, capture.batch_id, operator, deleted_at, exclude_capture_id=capture.id
    )
    log_action(
        db,
        operator=operator,
        object_type="platform_online_capture",
        object_id=capture_id,
        action="delete",
        detail={"sheet_id": capture.sheet_id, "batch_deleted": batch_deleted},
        commit=False,
    )
    db.commit()
    db.refresh(capture)
    return capture


def create_sheet_from_import(
    db: Session,
    batch_id: int,
    slot_times: list[datetime],
    operator: str,
    season_requested: str | None = None,
    note: str | None = None,
    allow_conflict: bool = False,
) -> PlatformCheckSheet:
    """按导入文件的3个完整时间截面生成独立平台检查单。"""
    batch = _ensure_file_batch(db.get(MonitorBatch, batch_id))
    normalized_times = sorted({t.replace(microsecond=0) for t in slot_times})
    if len(normalized_times) != 3:
        raise PlatformCheckError("每次平台检查必须选择3个不同的时间截面")

    season = resolve_season(db, normalized_times, season_requested)
    standard = standard_snapshot(season)
    expected_points = _spatial_points(db)
    expected_nos = {p.point_no for p in expected_points}
    grouped = _slot_rows(db, batch_id)
    by_slots: dict[datetime, dict[str, MonitorReading]] = {}
    for slot_time in normalized_times:
        by_point: dict[str, MonitorReading] = {}
        for reading, point in grouped.get(slot_time, []):
            if point is not None and point.point_no.startswith(SPATIAL_PREFIX):
                by_point[point.point_no] = reading
        if set(by_point) != expected_nos:
            raise PlatformCheckError("所选时点不存在或不足14个空间测点，不能用于正式抽查")
        by_slots[slot_time] = by_point

    fingerprint = _evidence_fingerprint(normalized_times, season.value, by_slots)
    existing = _find_sheet_by_check_key(db, normalized_times, season.value)
    reused = _reuse_or_conflict(db, existing, fingerprint, allow_conflict)
    if reused is not None:
        return reused

    is_formal = season == Season.HEATING
    total_count = 48 if is_formal else 42
    qualified_count = 0
    final_note = note
    if not final_note and not is_formal:
        final_note = "供冷季未补充G01/G02，仅为参考检查，不生成正式结论"
    if existing is not None and allow_conflict:
        final_note = f"{final_note}；证据冲突后显式新建（原检查单 #{existing.id}）" if final_note else f"证据冲突后显式新建（原检查单 #{existing.id}）"

    sheet = PlatformCheckSheet(
        source="import",
        season=season.value,
        season_source=season_requested or "assessment_task",
        business_start=standard["business_start"],
        business_end=standard["business_end"],
        temp_low=Decimal(standard["temp_low"]) if standard["temp_low"] else None,
        temp_high=Decimal(standard["temp_high"]) if standard["temp_high"] else None,
        slot_count=3,
        total_count=total_count,
        qualified_count=0,
        pass_rate=Decimal("0"),
        deduct_rate=Decimal("0"),
        needs_rectification=False,
        is_formal=is_formal,
        status="final" if is_formal else "provisional",
        source_batch_id=batch_id,
        note=final_note,
        evidence_fingerprint=fingerprint,
        rule_snapshot=standard,
        created_by=operator,
    )
    db.add(sheet)
    db.flush()

    for slot_time in normalized_times:
        slot = PlatformCheckSlot(
            sheet_id=sheet.id,
            slot_time=slot_time,
            source_file=batch.file_name,
            point_count=EXPECTED_SPATIAL_COUNT,
            is_complete=True,
            created_by=operator,
        )
        db.add(slot)
        db.flush()

        by_point = by_slots[slot_time]
        for point in expected_points:
            reading = by_point[point.point_no]
            qualified = platform_judge_temp(reading.temp_value, season, slot_time)
            if qualified:
                qualified_count += 1
            db.add(
                PlatformCheckPoint(
                    sheet_id=sheet.id,
                    slot_id=slot.id,
                    point_id=point.id,
                    point_no=point.point_no,
                    point_type=point.point_type,
                    room_name=reading.room_name,
                    collect_time=slot_time,
                    temp_value=reading.temp_value,
                    heat_status=reading.heat_status,
                    is_qualified=qualified,
                    evidence_source="platform",
                    source_reading_id=reading.id,
                    created_by=operator,
                )
            )

        if is_formal:
            for point_no in ("G01", "G02"):
                qualified_count += 1
                db.add(
                    PlatformCheckPoint(
                        sheet_id=sheet.id,
                        slot_id=slot.id,
                        point_no=point_no,
                        point_type="water",
                        room_name=None,
                        collect_time=slot_time,
                        temp_value=None,
                        heat_status=None,
                        is_qualified=True,
                        evidence_source="default_qualified",
                        evidence_note="默认合格／平台无数据",
                        created_by=operator,
                    )
                )

    pass_rate = (Decimal(qualified_count) / Decimal(total_count)).quantize(Decimal("0.000001"))
    deduct_rate, rectification = _deduct_result(pass_rate) if is_formal else (Decimal("0"), False)
    sheet.qualified_count = qualified_count
    sheet.pass_rate = pass_rate
    sheet.deduct_rate = deduct_rate
    sheet.needs_rectification = rectification

    log_action(
        db,
        operator=operator,
        object_type="platform_check_sheet",
        object_id=sheet.id,
        action="create_from_import",
        detail={
            "batch_id": batch_id,
            "season": season.value,
            "slot_times": [t.isoformat() for t in normalized_times],
            "qualified_count": qualified_count,
            "total_count": total_count,
            "formal": is_formal,
        },
        commit=False,
    )
    db.commit()
    db.refresh(sheet)
    return sheet


def save_platform_credential(
    db: Session,
    username: str,
    password: str,
    operator: str,
) -> PlatformCredential:
    """保存平台凭据，密码只以 Fernet 密文落库。"""
    from app.services.platform_gateway import encrypt_password

    credential = db.scalar(
        select(PlatformCredential)
        .where(PlatformCredential.is_deleted.is_(False), PlatformCredential.is_enabled.is_(True))
        .order_by(PlatformCredential.id.desc())
    )
    encrypted = encrypt_password(password)
    if credential is None:
        credential = PlatformCredential(
            username=username.strip(),
            password_encrypted=encrypted,
            is_enabled=True,
            created_by=operator,
        )
        db.add(credential)
    else:
        credential.username = username.strip()
        credential.password_encrypted = encrypted
        credential.is_enabled = True
        credential.updated_by = operator
    log_action(
        db,
        operator=operator,
        object_type="platform_credential",
        object_id=credential.id or 0,
        action="save",
        detail={"username": username.strip()},
        commit=False,
    )
    db.commit()
    db.refresh(credential)
    return credential


def get_active_credential(db: Session) -> PlatformCredential | None:
    return db.scalar(
        select(PlatformCredential)
        .where(PlatformCredential.is_deleted.is_(False), PlatformCredential.is_enabled.is_(True))
        .order_by(PlatformCredential.id.desc())
    )


def save_online_capture(
    db: Session,
    credential_id: int,
    requested_time: datetime,
    rows: list[dict[str, Any]],
    captcha_mode: str,
    operator: str,
) -> PlatformOnlineCapture:
    """把在线读取结果写入平台监测独立数据域，不写人工测温。"""
    point_ids = {p.point_no: p.id for p in _spatial_points(db)}
    digest = hashlib.sha256(
        json.dumps(rows, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    ).hexdigest()
    batch = MonitorBatch(
        file_name=f"在线读取_{requested_time:%Y%m%d%H%M%S}",
        file_hash=digest,
        total_rows=len(rows),
        mapped_rows=0,
        unmapped_rows=0,
        error_rows=0,
        mode="overwrite",
        origin="online",
        created_by=operator,
    )
    db.add(batch)
    db.flush()

    mapped = 0
    skipped = 0
    for raw in rows:
        room_name = str(raw.get("room_name") or "").strip()
        point_no, _ = resolve(db, room_name)
        if not point_no or not point_no.startswith(SPATIAL_PREFIX) or point_no not in point_ids:
            skipped += 1
            continue
        try:
            temp_value = coerce_temp(raw.get("room_temp"))
            collect_time = coerce_collect_time(raw.get("temp_data_time"))
        except ValueError:
            skipped += 1
            continue
        existing = db.scalar(
            select(MonitorReading).where(
                MonitorReading.point_id == point_ids[point_no],
                MonitorReading.collect_time == collect_time,
                MonitorReading.is_deleted.is_(False),
            )
        )
        values = {
            "batch_id": batch.id,
            "room_name": room_name,
            "temp_value": temp_value,
            "heat_status": str(raw.get("is_supply_name") or "") or None,
            "collect_time": collect_time,
            "raw_row": raw,
            "source_file": batch.file_name,
            "is_mapped": True,
            "updated_by": operator,
        }
        if existing is not None:
            for key, value in values.items():
                setattr(existing, key, value)
        else:
            db.add(MonitorReading(point_id=point_ids[point_no], created_by=operator, **values))
        mapped += 1

    batch.mapped_rows = mapped
    batch.unmapped_rows = len(rows) - mapped
    capture = PlatformOnlineCapture(
        credential_id=credential_id,
        batch_id=batch.id,
        requested_time=requested_time,
        actual_time=requested_time,
        status="success",
        captcha_mode=captcha_mode,
        message=f"读取 {mapped} 个空间测点，{skipped} 个测点无有效数据或未映射",
        raw_payload={"row_count": len(rows), "mapped_count": mapped, "skipped_count": skipped},
        created_by=operator,
    )
    db.add(capture)
    log_action(
        db,
        operator=operator,
        object_type="platform_online_capture",
        object_id=batch.id,
        action="capture",
        detail={"requested_time": requested_time.isoformat(), "mapped": mapped},
        commit=False,
    )
    db.commit()
    db.refresh(capture)
    return capture


def create_sheet_from_captures(
    db: Session,
    capture_ids: list[int],
    operator: str,
    season_requested: str | None = None,
    note: str | None = None,
    allow_conflict: bool = False,
) -> PlatformCheckSheet:
    """由3次在线读取形成一份平台检查单，来源固定为 online。"""
    normalized_ids = list(dict.fromkeys(capture_ids))
    if len(normalized_ids) != 3:
        raise PlatformCheckError("每次平台检查必须选择3次在线读取记录")
    captures = [db.get(PlatformOnlineCapture, i) for i in normalized_ids]
    if any(c is None or c.is_deleted or c.status != "success" for c in captures):
        raise PlatformCheckError("在线读取记录不存在或未成功完成")
    if any(not c.batch_id for c in captures):
        raise PlatformCheckError("在线读取记录缺少关联数据批次")

    # 必须按同一条记录的 requested_time 同时排序记录与其时点。
    # 若仅对 slot_times 排序，而 captures 仍按提交顺序排列，会把不同批次配错时间，
    # 导致完整数据被误报为“缺少测点 T01”。
    ordered_pairs = sorted(
        ((capture, capture.requested_time.replace(microsecond=0)) for capture in captures),
        key=lambda item: item[1],
    )
    slot_times = [slot_time for _, slot_time in ordered_pairs]
    if len(set(slot_times)) != 3:
        raise PlatformCheckError("3次在线读取必须对应3个不同时点")

    season = resolve_season(db, slot_times, season_requested)
    standard = standard_snapshot(season)
    expected_points = _spatial_points(db)
    expected_nos = {p.point_no for p in expected_points}
    by_slots: dict[datetime, dict[str, MonitorReading]] = {}
    for capture, slot_time in ordered_pairs:
        grouped = _slot_rows(db, capture.batch_id)
        by_point: dict[str, MonitorReading] = {}
        for reading, point in grouped.get(slot_time, []):
            if point is not None and point.point_no.startswith(SPATIAL_PREFIX):
                by_point[point.point_no] = reading
        missing = sorted(expected_nos - set(by_point))
        if missing:
            raise PlatformCheckError(f"在线读取时点 {slot_time} 缺少测点 {', '.join(missing)}")
        by_slots[slot_time] = by_point

    fingerprint = _evidence_fingerprint(slot_times, season.value, by_slots)
    existing = _find_sheet_by_check_key(db, slot_times, season.value)
    reused = _reuse_or_conflict(db, existing, fingerprint, allow_conflict)
    if reused is not None:
        for capture in captures:
            capture.sheet_id = reused.id
            capture.updated_by = operator
        db.commit()
        return reused
    if any(c.sheet_id for c in captures):
        raise PlatformCheckError("所选在线读取记录已用于生成检查单")

    is_formal = season == Season.HEATING
    total_count = 48 if is_formal else 42
    qualified_count = 0
    final_note = note
    if not final_note and not is_formal:
        final_note = "供冷季未补充G01/G02，仅为参考检查，不生成正式结论"
    if existing is not None and allow_conflict:
        final_note = f"{final_note}；证据冲突后显式新建（原检查单 #{existing.id}）" if final_note else f"证据冲突后显式新建（原检查单 #{existing.id}）"

    sheet = PlatformCheckSheet(
        source="online",
        season=season.value,
        season_source=season_requested or "assessment_task",
        business_start=standard["business_start"],
        business_end=standard["business_end"],
        temp_low=Decimal(standard["temp_low"]) if standard["temp_low"] else None,
        temp_high=Decimal(standard["temp_high"]) if standard["temp_high"] else None,
        slot_count=3,
        total_count=total_count,
        qualified_count=0,
        pass_rate=Decimal("0"),
        deduct_rate=Decimal("0"),
        needs_rectification=False,
        is_formal=is_formal,
        status="final" if is_formal else "provisional",
        note=final_note,
        evidence_fingerprint=fingerprint,
        rule_snapshot=standard,
        created_by=operator,
    )
    db.add(sheet)
    db.flush()

    for capture, slot_time in ordered_pairs:
        batch = db.get(MonitorBatch, capture.batch_id)
        slot = PlatformCheckSlot(
            sheet_id=sheet.id,
            slot_time=slot_time,
            source_file=batch.file_name if batch else None,
            point_count=EXPECTED_SPATIAL_COUNT,
            is_complete=True,
            created_by=operator,
        )
        db.add(slot)
        db.flush()
        by_point = by_slots[slot_time]
        for point in expected_points:
            reading = by_point[point.point_no]
            qualified = platform_judge_temp(reading.temp_value, season, slot_time)
            if qualified:
                qualified_count += 1
            db.add(
                PlatformCheckPoint(
                    sheet_id=sheet.id,
                    slot_id=slot.id,
                    point_id=point.id,
                    point_no=point.point_no,
                    point_type=point.point_type,
                    room_name=reading.room_name,
                    collect_time=slot_time,
                    temp_value=reading.temp_value,
                    heat_status=reading.heat_status,
                    is_qualified=qualified,
                    evidence_source="platform",
                    source_reading_id=reading.id,
                    created_by=operator,
                )
            )
        if is_formal:
            for point_no in ("G01", "G02"):
                qualified_count += 1
                db.add(
                    PlatformCheckPoint(
                        sheet_id=sheet.id,
                        slot_id=slot.id,
                        point_no=point_no,
                        point_type="water",
                        room_name=None,
                        collect_time=slot_time,
                        is_qualified=True,
                        evidence_source="default_qualified",
                        evidence_note="默认合格／平台无数据",
                        created_by=operator,
                    )
                )
        capture.sheet_id = sheet.id
        capture.updated_by = operator

    pass_rate = (Decimal(qualified_count) / Decimal(total_count)).quantize(Decimal("0.000001"))
    deduct_rate, rectification = _deduct_result(pass_rate) if is_formal else (Decimal("0"), False)
    sheet.qualified_count = qualified_count
    sheet.pass_rate = pass_rate
    sheet.deduct_rate = deduct_rate
    sheet.needs_rectification = rectification
    log_action(
        db,
        operator=operator,
        object_type="platform_check_sheet",
        object_id=sheet.id,
        action="create_from_online",
        detail={"capture_ids": normalized_ids, "qualified_count": qualified_count},
        commit=False,
    )
    db.commit()
    db.refresh(sheet)
    return sheet


def list_online_captures(db: Session, limit: int = 50) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(PlatformOnlineCapture)
        .where(PlatformOnlineCapture.is_deleted.is_(False))
        .order_by(PlatformOnlineCapture.created_at.desc(), PlatformOnlineCapture.id.desc())
        .limit(min(limit, 200))
    ).all()
    return [
        {
            "id": r.id,
            "requested_time": r.requested_time,
            "actual_time": r.actual_time,
            "status": r.status,
            "message": r.message,
            "sheet_id": r.sheet_id,
            "captcha_mode": r.captcha_mode,
            "created_at": r.created_at,
        }
        for r in rows
    ]


def list_sheets(db: Session, limit: int = 50) -> list[PlatformCheckSheet]:
    return db.scalars(
        select(PlatformCheckSheet)
        .where(PlatformCheckSheet.is_deleted.is_(False))
        .order_by(PlatformCheckSheet.created_at.desc(), PlatformCheckSheet.id.desc())
        .limit(min(limit, 200))
    ).all()


def sheet_detail(db: Session, sheet_id: int) -> dict[str, Any]:
    sheet = db.get(PlatformCheckSheet, sheet_id)
    if sheet is None or sheet.is_deleted:
        raise PlatformCheckError("平台检查单不存在")
    slots = db.scalars(
        select(PlatformCheckSlot)
        .where(PlatformCheckSlot.sheet_id == sheet_id, PlatformCheckSlot.is_deleted.is_(False))
        .order_by(PlatformCheckSlot.slot_time)
    ).all()
    points = db.scalars(
        select(PlatformCheckPoint)
        .where(PlatformCheckPoint.sheet_id == sheet_id, PlatformCheckPoint.is_deleted.is_(False))
        .order_by(PlatformCheckPoint.slot_id, PlatformCheckPoint.point_no)
    ).all()
    points_by_slot: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for point in points:
        points_by_slot[point.slot_id].append(
            {
                "id": point.id,
                "slot_id": point.slot_id,
                "point_no": point.point_no,
                "point_type": point.point_type,
                "room_name": point.room_name,
                "collect_time": point.collect_time,
                "temp_value": point.temp_value,
                "is_qualified": point.is_qualified,
                "evidence_source": point.evidence_source,
                "evidence_note": point.evidence_note,
            }
        )
    return {
        "id": sheet.id,
        "source": sheet.source,
        "season": sheet.season,
        "business_start": sheet.business_start,
        "business_end": sheet.business_end,
        "slot_count": sheet.slot_count,
        "total_count": sheet.total_count,
        "qualified_count": sheet.qualified_count,
        "pass_rate": sheet.pass_rate,
        "deduct_rate": sheet.deduct_rate,
        "needs_rectification": sheet.needs_rectification,
        "is_formal": sheet.is_formal,
        "status": sheet.status,
        "note": sheet.note,
        "created_at": sheet.created_at,
        "slots": [
            {
                "id": slot.id,
                "slot_time": slot.slot_time,
                "is_complete": slot.is_complete,
                "points": points_by_slot[slot.id],
            }
            for slot in slots
        ],
    }
