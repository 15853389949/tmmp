"""月度考核任务 API：任务生成/编辑/删除、明细、汇总（数据全部人工录入/导入）。"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, require_admin, require_roles
from app.core.rules import UserRole
from app.database import get_db
from app.models import Assessment, PowerSettlement, ServiceSettlement
from app.schemas import TaskCreateIn, TaskLockIn, TaskOut, TaskProgressOut, TaskUnsealIn
from app.services.assessment import (
    create_month_task,
    delete_month_task,
    lock_task,
    summarize_assessment,
    task_progress,
    unseal_task,
)
from app.services.audit import log_action

router = APIRouter()

# 汇总定结果与锁定任务：甲方或管理员（乙方录数据，不参与定结果）
require_confirmer = require_roles(UserRole.PARTY_A, UserRole.ADMIN)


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
    """汇总核算：仅甲方或管理员可定结果，乙方录的数据不能由乙方自己确认。"""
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
