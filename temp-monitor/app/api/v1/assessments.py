"""月度考核任务 API：任务生成、明细、汇总（数据全部人工录入/导入）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, require_admin, require_any_member
from app.database import get_db
from app.models import Assessment, AssessmentItem, Point
from app.schemas import TaskCreateIn, TaskOut
from app.services.assessment import create_month_task, summarize_assessment

router = APIRouter()


@router.post("/tasks", response_model=TaskOut, status_code=201, summary="生成月度考核任务（48条明细）")
def create_task(payload: TaskCreateIn, db: Session = Depends(get_db), _: CurrentUser = Depends(require_admin)):
    try:
        return create_month_task(db, payload.month, payload.measure_dates)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/tasks", response_model=list[TaskOut], summary="考核任务列表")
def list_tasks(db: Session = Depends(get_db)):
    return list(db.scalars(select(Assessment).order_by(Assessment.month.desc())).all())


@router.get("/tasks/{task_id}", response_model=TaskOut, summary="考核任务详情")
def get_task(task_id: int, db: Session = Depends(get_db)):
    task = db.get(Assessment, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return task


@router.get("/tasks/{task_id}/items", summary="考核明细（48条）")
def list_items(task_id: int, db: Session = Depends(get_db)):
    rows = db.execute(
        select(AssessmentItem, Point.point_no, Point.floor, Point.location)
        .join(Point, Point.id == AssessmentItem.point_id)
        .where(AssessmentItem.assess_id == task_id)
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


@router.post("/tasks/{task_id}/summarize", response_model=TaskOut, summary="按人工测温重算达标率")
def summarize(task_id: int, db: Session = Depends(get_db), _: CurrentUser = Depends(require_any_member)):
    try:
        return summarize_assessment(db, task_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
