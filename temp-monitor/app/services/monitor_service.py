"""平台监测数据导入与查询服务。

职责：批次创建、文件哈希去重、房间映射、按"测点+采集时间"幂等落库、统计。
数据独立存储，绝不写入人工测温表、考核明细与结算表。

幂等口径：
- 文件级：同一 SHA256 已导入且未删除 → 拒绝重复导入（可前端提示）；
- 行级：按 (point_id, collect_time) 唯一约束；skip 保留已有，overwrite 更新已有。
"""
from __future__ import annotations

import hashlib
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models import (
    MonitorBatch,
    MonitorMapping,
    MonitorReading,
    PlatformCheckIssue,
    Point,
)
from app.services.audit import log_action
from app.services.monitor_importer import coerce_collect_time, coerce_temp, parse_rows
from app.services.monitor_mapping import point_no_exists, resolve


def file_sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def duplicate_batch(db: Session, digest: str) -> MonitorBatch | None:
    """查询同一文件是否已导入（未删除）。"""
    return db.scalar(
        select(MonitorBatch).where(
            MonitorBatch.file_hash == digest,
            MonitorBatch.is_deleted.is_(False),
        )
    )


def import_file(
    db: Session,
    *,
    filename: str,
    content: bytes,
    mode: str,
    operator: str,
    force: bool = False,
) -> MonitorBatch:
    """解析并导入平台导出文件，返回批次统计。

    :param mode: skip（跳过已有） / overwrite（覆盖已有）
    :param force: 为 True 时允许同一文件重复导入
    """
    if mode not in ("skip", "overwrite"):
        raise ValueError("导入模式只能是 skip 或 overwrite")

    digest = file_sha256(content)
    if not force and duplicate_batch(db, digest) is not None:
        raise ValueError("该文件已导入过，请勿重复上传；如需重导请选择覆盖模式并确认")

    rows, parse_errors = parse_rows(filename, content)
    if parse_errors:
        raise ValueError("; ".join(parse_errors))

    batch = MonitorBatch(
        file_name=filename,
        file_hash=digest,
        total_rows=len(rows),
        mapped_rows=0,
        unmapped_rows=0,
        error_rows=0,
        mode=mode,
        origin="file",
        created_by=operator,
    )
    db.add(batch)
    db.flush()  # 取 batch.id

    # 测点编号 → ID 字典（只读引用）
    point_ids = {
        p.point_no: p.id
        for p in db.scalars(
            select(Point).where(Point.is_deleted.is_(False))
        ).all()
    }

    mapped = unmapped = errors = 0
    for idx, raw in enumerate(rows, start=2):
        room_name = str(raw.get("room_name") or "").strip()
        try:
            temp_value = coerce_temp(raw.get("temp_value"))
            collect_time = coerce_collect_time(raw.get("collect_time"))
            heat_status = str(raw.get("heat_status") or "").strip() or None
        except ValueError:
            errors += 1
            continue

        point_no, _ = resolve(db, room_name)
        point_id = point_ids.get(point_no) if point_no else None
        if point_id is None:
            unmapped += 1
        else:
            mapped += 1

        existing = db.scalar(
            select(MonitorReading).where(
                MonitorReading.point_id == point_id,
                MonitorReading.collect_time == collect_time,
                MonitorReading.is_deleted.is_(False),
            )
        ) if point_id is not None else None

        if existing is not None:
            if mode == "skip":
                continue
            existing.temp_value = temp_value
            existing.heat_status = heat_status
            existing.room_name = room_name
            existing.raw_row = raw
            existing.source_file = filename
            existing.batch_id = batch.id
            existing.is_mapped = True
            existing.updated_by = operator
            continue

        db.add(
            MonitorReading(
                batch_id=batch.id,
                point_id=point_id,
                room_name=room_name,
                temp_value=temp_value,
                heat_status=heat_status,
                collect_time=collect_time,
                raw_row=raw,
                source_file=filename,
                is_mapped=point_id is not None,
                created_by=operator,
            )
        )

    batch.mapped_rows = mapped
    batch.unmapped_rows = unmapped
    batch.error_rows = errors

    log_action(
        db,
        operator=operator,
        object_type="monitor_batch",
        object_id=batch.id,
        action="import",
        detail={
            "file_name": filename,
            "mode": mode,
            "total": batch.total_rows,
            "mapped": mapped,
            "unmapped": unmapped,
            "errors": errors,
        },
        commit=False,
    )
    db.commit()
    db.refresh(batch)
    return batch


def delete_monitor_batch(db: Session, batch_id: int, operator: str) -> MonitorBatch:
    """逻辑删除批次及其明细、待映射记录与检查问题，保留已生成检查单快照。"""
    batch = db.get(MonitorBatch, batch_id)
    if batch is None or batch.is_deleted:
        raise ValueError("导入批次不存在")

    deleted_at = datetime.now()
    batch.is_deleted = True
    batch.updated_by = operator
    batch.updated_at = deleted_at

    for model in (MonitorReading, PlatformCheckIssue):
        db.query(model).filter(
            model.batch_id == batch_id,
            model.is_deleted.is_(False),
        ).update(
            {
                model.is_deleted: True,
                model.updated_by: operator,
                model.updated_at: deleted_at,
            },
            synchronize_session=False,
        )

    log_action(
        db,
        operator=operator,
        object_type="monitor_batch",
        object_id=batch_id,
        action="delete",
        detail={"file_name": batch.file_name, "snapshots_preserved": True},
        commit=False,
    )
    db.commit()
    db.refresh(batch)
    return batch


def _calendar_bucket_start(value: datetime, bucket_minutes: int) -> datetime:
    """按本地自然时间边界分桶，避免 Unix 纪元对齐导致日/周桶从 08:00 开始。"""
    day_start = value.replace(hour=0, minute=0, second=0, microsecond=0)
    if bucket_minutes < 1440:
        minute_of_day = value.hour * 60 + value.minute
        return day_start + timedelta(minutes=(minute_of_day // bucket_minutes) * bucket_minutes)
    if bucket_minutes < 10080:
        days_per_bucket = bucket_minutes // 1440
        ordinal = value.toordinal()
        return datetime.fromordinal((ordinal // days_per_bucket) * days_per_bucket)
    if bucket_minutes == 10080:
        return day_start - timedelta(days=value.weekday())
    return day_start.replace(day=1)


def trend_by_point(
    db: Session,
    point_no: str,
    bucket_minutes: int,
    batch_id: int | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    keyword: str | None = None,
) -> dict:
    """按时间桶聚合单个测点的完整查询结果，供趋势图使用。"""
    if bucket_minutes <= 0 or bucket_minutes > 43200:
        raise ValueError("bucket_minutes 必须在 1 到 43200 之间")
    if batch_id is not None:
        batch = db.get(MonitorBatch, batch_id)
        if batch is None or batch.is_deleted:
            raise ValueError("导入批次不存在")
    point = db.scalar(select(Point).where(Point.point_no == point_no, Point.is_deleted.is_(False)))
    if point is None:
        raise ValueError("测点不存在或已停用")

    q = (
        select(MonitorReading)
        .join(MonitorBatch, MonitorReading.batch_id == MonitorBatch.id)
        .where(
            MonitorReading.point_id == point.id,
            MonitorReading.is_deleted.is_(False),
            MonitorBatch.is_deleted.is_(False),
        )
    )
    if batch_id is not None:
        q = q.where(MonitorReading.batch_id == batch_id)
    if start_date:
        q = q.where(MonitorReading.collect_time >= datetime.combine(start_date, datetime.min.time()))
    if end_date:
        q = q.where(
            MonitorReading.collect_time < datetime.combine(end_date + timedelta(days=1), datetime.min.time())
        )
    if keyword and keyword.strip():
        term = f"%{keyword.strip()}%"
        q = q.where(
            or_(
                MonitorReading.room_name.ilike(term),
                MonitorReading.source_file.ilike(term),
            )
        )
    rows = db.scalars(q.order_by(MonitorReading.collect_time)).all()

    grouped: dict[datetime, list[Decimal]] = defaultdict(list)
    for row in rows:
        if row.temp_value is None:
            continue
        grouped[_calendar_bucket_start(row.collect_time, bucket_minutes)].append(row.temp_value)

    points = []
    for bucket_time in sorted(grouped):
        values = grouped[bucket_time]
        points.append(
            {
                "bucket_time": bucket_time,
                "bucket_end": bucket_time + timedelta(minutes=bucket_minutes),
                "avg_temp": (sum(values) / len(values)).quantize(Decimal("0.01")),
                "min_temp": min(values),
                "max_temp": max(values),
                "sample_count": len(values),
            }
        )
    if start_date:
        range_start = datetime.combine(start_date, time.min)
    elif rows:
        range_start = min(row.collect_time for row in rows)
    else:
        range_start = None
    if end_date:
        range_end = datetime.combine(end_date, time(23, 59, 59))
    elif rows:
        range_end = max(row.collect_time for row in rows)
    else:
        range_end = None
    return {
        "point_no": point_no,
        "bucket_minutes": bucket_minutes,
        "range_start": range_start,
        "range_end": range_end,
        "total_rows": len(rows),
        "points": points,
    }


def map_unmapped_reading(db: Session, reading_id: int, point_no: str, operator: str) -> MonitorReading:
    """为待映射记录人工指定测点，写入映射并回填该记录。"""
    reading = db.get(MonitorReading, reading_id)
    if reading is None or reading.is_deleted:
        raise ValueError("监测记录不存在")
    if not point_no_exists(db, point_no):
        raise ValueError(f"测点 {point_no} 不存在或已停用")

    # 把该房间名称写为人工映射（manual 优先），同时回填当前记录
    room_name = reading.room_name
    mapping = db.scalar(
        select(MonitorMapping).where(
            MonitorMapping.match_key == room_name,
            MonitorMapping.is_deleted.is_(False),
        )
    )
    if mapping is None:
        db.add(
            MonitorMapping(
                match_key=room_name,
                point_no=point_no,
                source="manual",
                enabled=True,
                created_by=operator,
            )
        )
    else:
        mapping.point_no = point_no
        mapping.source = "manual"
        mapping.enabled = True
        mapping.updated_by = operator

    point = db.scalar(select(Point).where(Point.point_no == point_no, Point.is_deleted.is_(False)))
    reading.point_id = point.id
    reading.is_mapped = True
    reading.updated_by = operator

    log_action(
        db,
        operator=operator,
        object_type="monitor_reading",
        object_id=reading_id,
        action="map",
        detail={"room_name": room_name, "point_no": point_no},
        commit=False,
    )
    db.commit()
    db.refresh(reading)
    return reading
