"""平台监测数据 API（数据仅作人工测温的参考/佐证，不进考核与结算）。

接口权限：查询对所有登录用户开放；导入允许管理员/甲方；映射维护仅管理员。
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from io import BytesIO

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, get_current_user, require_admin, require_any_member
from app.database import get_db
from app.models import (
    MonitorBatch,
    MonitorMapping,
    MonitorReading,
    PlatformOnlineCapture,
    Point,
    Reading,
)
from app.schemas import (
    MonitorBatchOut,
    MonitorMapIn,
    MonitorMappingIn,
    MonitorMappingOut,
    MonitorReadingOut,
    MonitorTrendOut,
)
from app.services.audit import log_action
from app.services.monitor_service import (
    delete_monitor_batch,
    duplicate_batch,
    file_sha256,
    import_file,
    map_unmapped_reading,
    trend_by_point,
)

router = APIRouter()

# 上传大小上限：20MB（平台导出单表通常几十 KB）
MAX_UPLOAD = 20 * 1024 * 1024


def _attach_point_no(db: Session, rows: list[MonitorReading]) -> list[MonitorReading]:
    point_nos = {p.id: p.point_no for p in db.scalars(select(Point)).all()}
    for r in rows:
        r.point_no = point_nos.get(r.point_id, "") if r.point_id else ""
    return rows


@router.post("/import", response_model=MonitorBatchOut, summary="上传平台导出文件并导入")
async def import_monitor_file(
    file: UploadFile = File(...),
    mode: str = "skip",
    force: bool = False,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_any_member),
):
    """导入平台导出的 .xls/.xlsx/.csv，仅提取房间名称/室内温度/供暖状态/采集时间。"""
    content = await file.read()
    if len(content) > MAX_UPLOAD:
        raise HTTPException(status_code=400, detail="文件超过 20MB 上限")
    try:
        batch = import_file(
            db,
            filename=file.filename or "upload.xls",
            content=content,
            mode=mode,
            operator=current.username,
            force=force,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return batch


@router.get("/batches", response_model=list[MonitorBatchOut], summary="监测批次列表")
def list_batches(
    origin: str | None = None,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(get_current_user),
):
    if origin is not None and origin not in ("file", "online"):
        raise HTTPException(status_code=400, detail="origin 只能是 file 或 online")
    active_online_batches = select(PlatformOnlineCapture.batch_id).where(
        PlatformOnlineCapture.batch_id.is_not(None),
        PlatformOnlineCapture.is_deleted.is_(False),
    )
    q = select(MonitorBatch).where(
        MonitorBatch.is_deleted.is_(False),
        or_(
            MonitorBatch.origin != "online",
            MonitorBatch.id.in_(active_online_batches),
        ),
    )
    if origin is not None:
        q = q.where(MonitorBatch.origin == origin)
    return db.scalars(
        q.order_by(MonitorBatch.created_at.desc(), MonitorBatch.id.desc()).limit(50)
    ).all()


@router.delete("/batches/{batch_id}", status_code=204, summary="逻辑删除导入批次及其明细")
def remove_batch(
    batch_id: int,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_admin),
):
    try:
        delete_monitor_batch(db, batch_id, current.username)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return Response(status_code=204)


@router.get("/readings/trend", response_model=MonitorTrendOut, summary="监测明细趋势聚合")
def monitor_reading_trend(
    point_no: str,
    bucket_minutes: int = 60,
    batch_id: int | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    keyword: str | None = None,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(get_current_user),
):
    try:
        return trend_by_point(db, point_no, bucket_minutes, batch_id, start_date, end_date, keyword)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/readings", response_model=list[MonitorReadingOut], summary="监测明细查询")
def list_monitor_readings(
    response: Response,
    point_no: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    keyword: str | None = None,
    batch_id: int | None = None,
    mapped: bool | None = None,
    limit: int = 500,
    page: int | None = None,
    page_size: int = 100,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(get_current_user),
):
    """查询有效批次的监测明细；未传 page 时保持原有列表行为。"""
    q = (
        select(MonitorReading)
        .join(MonitorBatch, MonitorReading.batch_id == MonitorBatch.id)
        .where(
            MonitorReading.is_deleted.is_(False),
            MonitorBatch.is_deleted.is_(False),
        )
    )
    if batch_id is not None:
        batch = db.get(MonitorBatch, batch_id)
        if batch is None or batch.is_deleted:
            raise HTTPException(status_code=400, detail="导入批次不存在")
        q = q.where(MonitorReading.batch_id == batch_id)
    if point_no:
        point = db.scalar(select(Point).where(Point.point_no == point_no, Point.is_deleted.is_(False)))
        if point is None:
            response.headers["X-Total-Count"] = "0"
            return []
        q = q.where(MonitorReading.point_id == point.id)
    if start:
        q = q.where(MonitorReading.collect_time >= start)
    if end:
        q = q.where(MonitorReading.collect_time <= end)
    if start_date:
        q = q.where(MonitorReading.collect_time >= datetime.combine(start_date, datetime.min.time()))
    if end_date:
        q = q.where(MonitorReading.collect_time < datetime.combine(end_date + timedelta(days=1), datetime.min.time()))
    if keyword and keyword.strip():
        term = f"%{keyword.strip()}%"
        q = q.where(
            or_(
                MonitorReading.room_name.ilike(term),
                MonitorReading.source_file.ilike(term),
            )
        )
    if mapped is not None:
        q = q.where(MonitorReading.is_mapped.is_(mapped))

    total = db.scalar(select(func.count()).select_from(q.subquery())) or 0
    response.headers["X-Total-Count"] = str(total)
    ordered = q.order_by(MonitorReading.collect_time.desc(), MonitorReading.id.desc())
    if page is None:
        rows = db.scalars(ordered.limit(min(limit, 2000))).all()
    else:
        if page < 1:
            raise HTTPException(status_code=400, detail="page 必须从 1 开始")
        page_size = max(1, min(page_size, 200))
        rows = db.scalars(ordered.offset((page - 1) * page_size).limit(page_size)).all()
        response.headers["X-Page"] = str(page)
        response.headers["X-Page-Size"] = str(page_size)
    return _attach_point_no(db, rows)


@router.get("/unmapped", response_model=list[MonitorReadingOut], summary="待映射房间列表")
def list_unmapped(
    db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)
):
    rows = db.scalars(
        select(MonitorReading)
        .join(MonitorBatch, MonitorReading.batch_id == MonitorBatch.id)
        .where(
            MonitorReading.is_deleted.is_(False),
            MonitorBatch.is_deleted.is_(False),
            MonitorReading.is_mapped.is_(False),
        )
        .order_by(MonitorReading.room_name, MonitorReading.collect_time.desc())
    ).all()
    return _attach_point_no(db, rows)


@router.post("/readings/{reading_id}/map", response_model=MonitorReadingOut, summary="为待映射记录人工指定测点")
def map_reading(
    reading_id: int,
    payload: MonitorMapIn,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_admin),
):
    try:
        reading = map_unmapped_reading(db, reading_id, payload.point_no.strip(), current.username)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return _attach_point_no(db, [reading])[0]


@router.get("/mappings", response_model=list[MonitorMappingOut], summary="映射关系列表")
def list_mappings(db: Session = Depends(get_db), _: CurrentUser = Depends(get_current_user)):
    return db.scalars(
        select(MonitorMapping)
        .where(MonitorMapping.is_deleted.is_(False))
        .order_by(MonitorMapping.source, MonitorMapping.match_key)
    ).all()


@router.post("/mappings", response_model=MonitorMappingOut, summary="新增或更新映射（人工优先）")
def upsert_mapping(
    payload: MonitorMappingIn,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_admin),
):
    key = payload.match_key.strip()
    point_no = payload.point_no.strip()
    exists_point = db.scalar(
        select(Point).where(Point.point_no == point_no, Point.is_deleted.is_(False))
    )
    if exists_point is None:
        raise HTTPException(status_code=400, detail=f"测点 {point_no} 不存在或已停用")
    mapping = db.scalar(
        select(MonitorMapping).where(
            MonitorMapping.match_key == key,
            MonitorMapping.is_deleted.is_(False),
        )
    )
    if mapping is None:
        mapping = MonitorMapping(
            match_key=key, point_no=point_no, source="manual",
            enabled=payload.enabled, created_by=current.username,
        )
        db.add(mapping)
        db.flush()  # 取自增 id，供审计日志使用
        action = "create"
    else:
        mapping.point_no = point_no
        mapping.source = "manual"
        mapping.enabled = payload.enabled
        mapping.updated_by = current.username
        action = "edit"
    log_action(
        db, operator=current.username, object_type="monitor_mapping",
        object_id=mapping.id, action=action,
        detail={"match_key": key, "point_no": point_no}, commit=False,
    )
    db.commit()
    db.refresh(mapping)
    return mapping


@router.delete("/mappings/{mapping_id}", status_code=204, summary="删除映射")
def delete_mapping(
    mapping_id: int,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_admin),
):
    mapping = db.get(MonitorMapping, mapping_id)
    if mapping is None or mapping.is_deleted:
        raise HTTPException(status_code=404, detail="映射不存在")
    mapping.is_deleted = True
    mapping.updated_by = current.username
    log_action(
        db, operator=current.username, object_type="monitor_mapping",
        object_id=mapping_id, action="delete", commit=False,
    )
    db.commit()
    return Response(status_code=204)


@router.get("/template", summary="下载平台数据导入说明（CSV）")
def download_template():
    content = (
        "平台监测数据导入说明\n"
        "1. 本功能仅作人工测温的参考/佐证，不参与达标率、考核与结算。\n"
        "2. 直接上传平台导出的 .xls/.xlsx/.csv 原文件，无需修改表头。\n"
        "3. 必须包含以下列：房间名称、室内温度、采集时间；供暖状态可选。\n"
        "4. 房间名称需含楼层与东/西方位，如“1-1-负1层西牙刷”；无法识别的房间进入待映射列表人工指定。\n"
        "5. 重复文件默认拦截；按“测点+采集时间”去重，可选跳过或覆盖。\n"
        "6. G01/G02 平台数据待平台方补充后，可新增“房间名称→测点”精确映射。\n"
    )
    buf = BytesIO(content.encode("utf-8-sig"))
    from urllib.parse import quote

    filename = quote("平台监测导入说明.csv")
    return StreamingResponse(
        buf,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )


@router.get("/compare", summary="平台监测值与人工测温并排参考")
def compare_readings(
    point_no: str,
    day: date | None = None,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(get_current_user),
):
    """按测点与日期返回平台监测值与人工测温记录并排数据。

    仅并列展示，不计算达标率、不写回任何判定字段。
    """
    point = db.scalar(select(Point).where(Point.point_no == point_no, Point.is_deleted.is_(False)))
    if point is None:
        raise HTTPException(status_code=404, detail="测点不存在")

    target_day = day or date.today()
    start = datetime.combine(target_day, datetime.min.time())
    end = start + timedelta(days=1)

    platform = db.scalars(
        select(MonitorReading)
        .join(MonitorBatch, MonitorReading.batch_id == MonitorBatch.id)
        .where(
            MonitorReading.point_id == point.id,
            MonitorReading.is_deleted.is_(False),
            MonitorBatch.is_deleted.is_(False),
            MonitorReading.collect_time >= start,
            MonitorReading.collect_time < end,
        )
        .order_by(MonitorReading.collect_time)
    ).all()
    manual = db.scalars(
        select(Reading).where(
            Reading.point_id == point.id,
            Reading.is_deleted.is_(False),
            Reading.measure_time >= start,
            Reading.measure_time < end,
        ).order_by(Reading.measure_time)
    ).all()

    return {
        "point_no": point_no,
        "day": target_day.isoformat(),
        "note": "平台数据仅供参考，不参与达标率与结算",
        "platform": [
            {
                "id": r.id,
                "collect_time": r.collect_time.isoformat(),
                "temp_value": str(r.temp_value) if r.temp_value is not None else None,
                "room_name": r.room_name,
                "heat_status": r.heat_status,
            }
            for r in platform
        ],
        "manual": [
            {
                "id": r.id,
                "measure_time": r.measure_time.isoformat(),
                "temp_value": str(r.temp_value) if r.temp_value is not None else None,
                "measure_seq": r.measure_seq,
                "is_qualified": r.is_qualified,
            }
            for r in manual
        ],
    }
