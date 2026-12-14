"""月度考核任务 API：任务生成/编辑/删除、明细、汇总（数据全部人工录入/导入）。"""
from __future__ import annotations

from datetime import date

from decimal import Decimal, InvalidOperation
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, require_admin, require_roles
from app.core.rules import UserRole
from app.database import get_db
from app.models import Assessment, PowerSettlement, ServiceSettlement
from app.models import AssessmentDeduction, Attachment
from app.schemas import DeductionOut, TaskCreateIn, TaskLockIn, TaskOut, TaskProgressOut, TaskUnsealIn
from app.services.assessment import (
    create_deduction,
    create_month_task,
    deduction_total,
    delete_deduction,
    delete_month_task,
    list_deductions,
    lock_task,
    summarize_assessment,
    task_progress,
    unseal_task,
    update_deduction,
)
from app.services.assessment_evidence import (
    XLSX_MEDIA_TYPE,
    build_evidence_data,
    build_evidence_xlsx,
)
from app.services.attachment import save_attachment
from app.services.audit import log_action
from app.services.document_export import (
    DOCX_MEDIA_TYPE,
    PDF_MEDIA_TYPE,
    build_assessment_docx,
    build_pdf,
    render_assessment_html,
)
from app.services.system_config import document_snapshot

router = APIRouter()

# 汇总定结果与锁定任务：管理员或甲方（同一甲方主体的内部复核留痕）
require_confirmer = require_roles(UserRole.ADMIN, UserRole.PARTY_A)


def _active_task(db: Session, task_id: int) -> Assessment:
    task = db.get(Assessment, task_id)
    if task is None or task.is_deleted:
        raise HTTPException(status_code=404, detail="任务不存在")
    return task


@router.post("/tasks", response_model=TaskOut, status_code=201, summary="生成月度考核任务（48条明细）")
def create_task(payload: TaskCreateIn, db: Session = Depends(get_db), current: CurrentUser = Depends(require_admin)):
    try:
        task = create_month_task(
            db,
            payload.month,
            payload.measure_dates,
            payload.season,
            date.fromisoformat(payload.service_start),
            date.fromisoformat(payload.service_end),
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    log_action(
        db, operator=current.username, object_type="assessment", object_id=task.id,
        action="生成考核任务", commit=False,
        detail={
            "month": task.month, "season": task.season,
            "service_start": task.service_start.isoformat(),
            "service_end": task.service_end.isoformat(),
            "measure_dates": task.measure_dates,
        },
    )
    db.commit()
    return task


@router.get("/tasks", response_model=list[TaskOut], summary="考核任务列表")
def list_tasks(db: Session = Depends(get_db)):
    return list(
        db.scalars(
            select(Assessment)
            .where(Assessment.is_deleted.is_(False))
            .order_by(Assessment.month.desc())
        ).all()
    )


@router.get("/tasks/{task_id}", response_model=TaskOut, summary="考核任务详情")
def get_task(task_id: int, db: Session = Depends(get_db)):
    return _active_task(db, task_id)


@router.delete("/tasks/{task_id}", status_code=204, summary="撤销空考核任务")
def remove_task(
    task_id: int,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_admin),
):
    task = _active_task(db, task_id)
    try:
        delete_month_task(db, task)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    task.updated_by = current.username
    log_action(
        db, operator=current.username, object_type="assessment", object_id=task_id,
        action="delete", commit=False, detail={"month": task.month},
    )
    db.commit()
    return Response(status_code=204)


@router.get("/tasks/{task_id}/items", summary="考核明细（48条）")
def list_items(task_id: int, db: Session = Depends(get_db)):
    from app.models import AssessmentItem, Point

    _active_task(db, task_id)
    rows = db.execute(
        select(AssessmentItem, Point.point_no, Point.floor, Point.location)
        .join(Point, Point.id == AssessmentItem.point_id)
        .where(
            AssessmentItem.assess_id == task_id,
            AssessmentItem.is_deleted.is_(False),
        )
        .order_by(Point.point_no, AssessmentItem.measure_seq)
    ).all()
    return [
        {
            "point_no": no,
            "floor": floor,
            "location": loc,
            "measure_seq": item.measure_seq,
            "is_qualified": item.is_qualified,
            "judge_basis": item.judge_basis,
        }
        for item, no, floor, loc in rows
    ]


def _deduction_out(db: Session, row: AssessmentDeduction) -> DeductionOut:
    attachment = db.get(Attachment, row.attachment_id) if row.attachment_id else None
    return DeductionOut(
        id=row.id,
        assess_id=row.assess_id,
        item_no=row.item_no,
        subject=row.subject,
        amount=row.amount,
        note=row.note,
        attachment_id=row.attachment_id,
        attachment_name=attachment.file_name if attachment else None,
    )


def _parse_amount(value: str) -> Decimal:
    try:
        return Decimal(value)
    except (InvalidOperation, ValueError):
        raise HTTPException(status_code=400, detail="扣减金额格式无效")


@router.get("/tasks/{task_id}/deductions", response_model=list[DeductionOut], summary="任务其他扣减明细")
def list_task_deductions(task_id: int, db: Session = Depends(get_db)):
    _active_task(db, task_id)
    return [_deduction_out(db, row) for row in list_deductions(db, task_id)]


@router.get("/tasks/{task_id}/deductions/summary", summary="任务其他扣减汇总")
def task_deduction_summary(task_id: int, db: Session = Depends(get_db)):
    _active_task(db, task_id)
    return {"total": str(deduction_total(db, task_id)), "count": len(list_deductions(db, task_id))}


@router.post("/tasks/{task_id}/deductions", response_model=DeductionOut, status_code=201, summary="新增其他扣减（含必传凭据）")
def add_task_deduction(
    task_id: int,
    subject: str = Form(...),
    amount: str = Form(...),
    note: str = Form(...),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_admin),
):
    _active_task(db, task_id)
    try:
        row = create_deduction(
            db, assess_id=task_id, subject=subject, amount=_parse_amount(amount),
            note=note, attachment_id=None, operator=current.username,
        )
        attachment = save_attachment(db, file, "assessment_deduction", row.id, current.username)
        row.attachment_id = attachment.id
        row.updated_by = current.username
        db.commit()
        db.refresh(row)
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    log_action(db, operator=current.username, object_type="assessment", object_id=task_id,
               action="新增其他扣减", detail={"deduction_id": row.id, "amount": str(row.amount)})
    return _deduction_out(db, row)


@router.put("/tasks/{task_id}/deductions/{deduction_id}", response_model=DeductionOut, summary="修改其他扣减")
def edit_task_deduction(
    task_id: int,
    deduction_id: int,
    subject: str = Form(...),
    amount: str = Form(...),
    note: str = Form(...),
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_admin),
):
    row = db.get(AssessmentDeduction, deduction_id)
    if row is None or row.is_deleted or row.assess_id != task_id:
        raise HTTPException(status_code=404, detail="扣减明细不存在")
    try:
        updated = update_deduction(
            db, row, subject=subject, amount=_parse_amount(amount),
            note=note, operator=current.username,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    log_action(db, operator=current.username, object_type="assessment", object_id=task_id,
               action="修改其他扣减", detail={"deduction_id": row.id, "amount": str(row.amount)})
    return _deduction_out(db, updated)


@router.delete("/tasks/{task_id}/deductions/{deduction_id}", status_code=204, summary="删除其他扣减")
def remove_task_deduction(
    task_id: int,
    deduction_id: int,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_admin),
):
    row = db.get(AssessmentDeduction, deduction_id)
    if row is None or row.is_deleted or row.assess_id != task_id:
        raise HTTPException(status_code=404, detail="扣减明细不存在")
    try:
        delete_deduction(db, row, current.username)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    log_action(db, operator=current.username, object_type="assessment", object_id=task_id,
               action="删除其他扣减", detail={"deduction_id": deduction_id})
    return Response(status_code=204)


def _evidence_for_task(db: Session, task_id: int) -> dict:
    task = _active_task(db, task_id)
    snapshot = document_snapshot(db)
    return build_evidence_data(
        db, task,
        str(snapshot["project_name"]),
        str(snapshot["service_unit"]),
    )


@router.get("/tasks/{task_id}/evidence", summary="考核依据附件内容")
def task_evidence(task_id: int, db: Session = Depends(get_db)):
    return _evidence_for_task(db, task_id)


@router.get("/tasks/{task_id}/evidence/export/xlsx", summary="导出考核依据附件 Excel")
def task_evidence_xlsx(task_id: int, db: Session = Depends(get_db)):
    data = _evidence_for_task(db, task_id)
    display_name = f"{data['month']}_考核依据附件_任务{task_id}.xlsx"
    return Response(
        content=build_evidence_xlsx(data),
        media_type=XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": (
            f"attachment; filename=\"evidence_{task_id}.xlsx\"; "
            f"filename*=UTF-8''{quote(display_name)}"
        )},
    )


@router.get("/tasks/{task_id}/evidence/export/pdf", summary="导出考核表 PDF（A4 单页）")
def task_evidence_pdf(task_id: int, db: Session = Depends(get_db)):
    data = _evidence_for_task(db, task_id)
    display_name = f"{data['month']}_考核表_任务{task_id}.pdf"
    return Response(
        content=build_pdf(render_assessment_html(data)),
        media_type=PDF_MEDIA_TYPE,
        headers={"Content-Disposition": (
            f"attachment; filename=\"assessment_{task_id}.pdf\"; "
            f"filename*=UTF-8''{quote(display_name)}"
        )},
    )


@router.get("/tasks/{task_id}/evidence/export/docx", summary="导出考核表 DOCX")
def task_evidence_docx(task_id: int, db: Session = Depends(get_db)):
    data = _evidence_for_task(db, task_id)
    display_name = f"{data['month']}_考核表_任务{task_id}.docx"
    return Response(
        content=build_assessment_docx(data),
        media_type=DOCX_MEDIA_TYPE,
        headers={"Content-Disposition": (
            f"attachment; filename=\"assessment_{task_id}.docx\"; "
            f"filename*=UTF-8''{quote(display_name)}"
        )},
    )


@router.get("/tasks/{task_id}/progress", response_model=TaskProgressOut, summary="三轮测温录入进度")
def get_progress(task_id: int, db: Session = Depends(get_db)):
    _active_task(db, task_id)
    try:
        return task_progress(db, task_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/tasks/{task_id}/summarize", response_model=TaskOut, summary="按人工测温重算达标率")
def summarize(
    task_id: int,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_confirmer),
):
    """汇总核算：仅管理员或甲方可定结果（同一甲方主体的内部复核留痕）。"""
    _active_task(db, task_id)
    try:
        result = summarize_assessment(db, task_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    log_action(
        db, operator=current.username, object_type="assessment", object_id=task_id,
        action="汇总核算", commit=False,
        detail={"qualified_count": result.qualified_count, "pass_rate": str(result.pass_rate)},
    )
    db.commit()
    return result


@router.post("/tasks/{task_id}/lock", response_model=TaskOut, summary="签字锁定任务（待签字→已锁定）")
def lock(
    task_id: int,
    payload: TaskLockIn,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_confirmer),
):
    """锁定任务：仅甲方/管理员；先锁任务后锁结算单。"""
    task = _active_task(db, task_id)
    try:
        result = lock_task(db, task, payload.sign_file_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    log_action(
        db, operator=current.username, object_type="assessment", object_id=task_id,
        action="签字锁定", commit=False,
        detail={"sign_file_id": payload.sign_file_id},
    )
    db.commit()
    return result


@router.post("/tasks/{task_id}/unseal", response_model=TaskOut, summary="解封任务（待签字→进行中）")
def unseal(
    task_id: int,
    payload: TaskUnsealIn,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_confirmer),
):
    """解封任务：仅甲方/管理员，须填原因；结算单已锁定则禁止。"""
    task = _active_task(db, task_id)

    # 结算单联动：已锁定禁止解封；未锁定则退回待确认（达标率将随重新汇总变化）
    for model in (ServiceSettlement, PowerSettlement):
        settlement = db.scalar(
            select(model).where(model.month == task.month, model.is_deleted.is_(False))
        )
        if settlement is not None:
            if settlement.status == "已锁定":
                raise HTTPException(
                    status_code=409,
                    detail=f"{task.month} 结算单已锁定，不可解封；须先走结算单变更流程",
                )
            settlement.status = "待确认"
            settlement.updated_by = current.username

    try:
        result = unseal_task(db, task)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    log_action(
        db, operator=current.username, object_type="assessment", object_id=task_id,
        action="解封", commit=False,
        detail={"reason": payload.reason, "from": "待签字", "to": "进行中"},
    )
    db.commit()
    return result
