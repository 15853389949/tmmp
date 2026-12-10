"""测温录入 API（本地运行，数据全部来自人工录入/导入）。

- 单条录入：Web 后台逐点录入；
- 批量录入：一次提交多次测温；
- 统一导入：Excel(.xlsx) / CSV 二选一，自动识别表头；
- 模板下载：提供标准 Excel 模板供甲方填写。
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, require_admin, require_any_member
from app.database import get_db
from app.models import Assessment, Point, Reading
from app.schemas import BatchReadingIn, ReadingIn, ReadingOut
from app.services.assessment import (
    insert_validated_rows,
    record_reading,
    update_reading,
    validate_reading_rows,
)
from app.services.audit import log_action
from app.services.importer import coerce_time, parse_rows

router = APIRouter()


def _season_of(db: Session, assess_id: int | None, measure_time: datetime) -> str:
    if assess_id:
        task = db.get(Assessment, assess_id)
        if task is None or task.is_deleted:
            raise ValueError("考核任务不存在")
        return task.season
    return "cooling" if 4 <= measure_time.month <= 10 else "heating"


def _assert_editable(db: Session, reading: Reading) -> None:
    """测温记录门禁：仅所属任务处于"进行中"时可改；待签字/已锁定须先解封。"""
    if reading.assess_id is None:
        return  # 未绑定任务的散记录允许修改
    task = db.get(Assessment, reading.assess_id)
    if task is not None and not task.is_deleted and task.status != "进行中":
        raise HTTPException(
            status_code=409,
            detail=f"任务已处于「{task.status}」，测温记录不可修改；须先解封任务",
        )


@router.post("", response_model=ReadingOut, status_code=201, summary="录入单条测温")
def create_reading(payload: ReadingIn, db: Session = Depends(get_db), _: CurrentUser = Depends(require_any_member)):
    if payload.assess_id is not None:
        task = db.get(Assessment, payload.assess_id)
        if task is None or task.is_deleted:
            raise HTTPException(status_code=404, detail="考核任务不存在")
        if task.status != "进行中":
            raise HTTPException(
                status_code=409,
                detail=f"任务已处于「{task.status}」，测温已冻结；须先到月度考核解封",
            )
    try:
        season = _season_of(db, payload.assess_id, payload.measure_time)
        return record_reading(
            db,
            point_no=payload.point_no,
            measure_time=payload.measure_time,
            measure_seq=payload.measure_seq,
            season=season,
            temp_value=Decimal(payload.temp_value) if payload.temp_value else None,
            compliance=payload.compliance,
            assess_id=payload.assess_id,
        )
    except (ValueError, AttributeError, InvalidOperation) as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/batch", status_code=201, summary="批量录入（一次测温16测点）")
def batch_create(payload: BatchReadingIn, db: Session = Depends(get_db), _: CurrentUser = Depends(require_any_member)):
    task = db.get(Assessment, payload.assess_id)
    if task is None or task.is_deleted:
        raise HTTPException(status_code=404, detail="考核任务不存在")
    try:
        rows = []
        for item in payload.readings:
            rows.append({
                "point_no": item.point_no,
                "measure_time": item.measure_time,
                "measure_seq": item.measure_seq,
                "temp_value": Decimal(item.temp_value) if item.temp_value else None,
                "compliance": item.compliance,
            })
        prepared = validate_reading_rows(db, assess_id=payload.assess_id, season=task.season, rows=rows)
        count = insert_validated_rows(db, assess_id=payload.assess_id, season=task.season, prepared=prepared)
    except (ValueError, InvalidOperation) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    return {"imported": count, "failed": 0, "errors": [], "season": task.season}


@router.get("", response_model=list[ReadingOut], summary="测温记录列表")
def list_readings(assess_id: int | None = None, db: Session = Depends(get_db)):
    q = select(Reading).where(Reading.is_deleted.is_(False))
    if assess_id is not None:
        q = q.where(Reading.assess_id == assess_id)
    rows = db.scalars(q.order_by(Reading.measure_time, Reading.id)).all()
    point_nos = {p.id: p.point_no for p in db.scalars(select(Point)).all()}
    for r in rows:
        r.point_no = point_nos.get(r.point_id, "")
    return rows


@router.put("/{reading_id}", response_model=ReadingOut, summary="修改测温记录并重新判定")
def modify_reading(
    reading_id: int,
    payload: ReadingIn,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_any_member),
):
    reading = db.get(Reading, reading_id)
    if reading is None or reading.is_deleted:
        raise HTTPException(status_code=404, detail="测温记录不存在")
    _assert_editable(db, reading)
    try:
        season = _season_of(db, payload.assess_id, payload.measure_time)
        updated = update_reading(
            db,
            reading,
            point_no=payload.point_no,
            measure_time=payload.measure_time,
            measure_seq=payload.measure_seq,
            season=season,
            temp_value=Decimal(payload.temp_value) if payload.temp_value else None,
            compliance=payload.compliance,
            assess_id=payload.assess_id,
        )
    except (ValueError, AttributeError, InvalidOperation) as e:
        raise HTTPException(status_code=400, detail=str(e))
    updated.updated_by = current.username
    log_action(
        db, operator=current.username, object_type="reading", object_id=reading_id,
        action="edit", commit=False,
        detail={"point_no": payload.point_no, "measure_time": payload.measure_time.isoformat()},
    )
    db.commit()
    return updated


@router.delete("/{reading_id}", status_code=204, summary="删除测温记录")
def remove_reading(
    reading_id: int,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_any_member),
):
    reading = db.get(Reading, reading_id)
    if reading is None or reading.is_deleted:
        raise HTTPException(status_code=404, detail="测温记录不存在")
    _assert_editable(db, reading)
    reading.is_deleted = True
    reading.updated_by = current.username
    log_action(
        db, operator=current.username, object_type="reading", object_id=reading_id,
        action="delete", commit=False,
    )
    db.commit()
    return Response(status_code=204)


@router.post("/import", summary="批量导入测温（Excel .xlsx 或 CSV，自动识别）")
async def import_readings(
    assess_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_any_member),
):
    """导入列：测点编号/测温时间/测温次序/温度/符合性（中英文表头均可）。"""
    task = db.get(Assessment, assess_id)
    if task is None or task.is_deleted:
        raise HTTPException(status_code=404, detail="考核任务不存在")
    if task.status != "进行中":
        raise HTTPException(
            status_code=409,
            detail=f"任务已处于「{task.status}」，测温已冻结；须先到月度考核解封",
        )

    content = await file.read()
    try:
        rows, parse_errors = parse_rows(file.filename or "", content)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if parse_errors:
        raise HTTPException(status_code=400, detail="; ".join(parse_errors))

    # 整单预校验：发现任一行重复或无效值，整份文件不入库
    normalized = []
    errors = []
    for idx, row in enumerate(rows, start=2):
        try:
            normalized.append({
                "point_no": str(row["point_no"]).strip(),
                "measure_time": datetime.fromisoformat(coerce_time(row["measure_time"])),
                "measure_seq": int(row["measure_seq"]),
                "temp_value": Decimal(str(row["temp_value"]).strip()) if row.get("temp_value") not in (None, "") else None,
                "compliance": str(row["compliance"]).strip() if row.get("compliance") not in (None, "") else None,
            })
        except (ValueError, InvalidOperation, KeyError) as e:
            errors.append(f"第{idx}行: {e}")
    if errors:
        raise HTTPException(status_code=400, detail="导入整单拒绝：" + "; ".join(errors[:20]))
    try:
        prepared = validate_reading_rows(db, assess_id=assess_id, season=task.season, rows=normalized)
        imported = insert_validated_rows(db, assess_id=assess_id, season=task.season, prepared=prepared)
    except (ValueError, InvalidOperation) as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=f"导入整单拒绝：{e}")

    return {
        "imported": imported,
        "failed": 0,
        "errors": [],
        "season": task.season,
    }


@router.get("/template", summary="下载测温导入模板（Excel）")
def download_template():
    from io import BytesIO

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "测温记录"
    headers = ["测点编号", "测温时间", "测温次序", "温度", "符合性"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="4472C4")

    # 示例行：空间测点填温度，供回水测点填符合性
    ws.append(["T01", "2026-11-05 10:00:00", 1, "19.5", ""])
    ws.append(["G01", "2026-11-05 10:00:00", 1, "", "符合"])

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    from urllib.parse import quote

    filename = quote("测温导入模板.xlsx")
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
    )
