"""历史档案与统计报表 API。

本地留存：所有考核任务、结算单、测点版本、审计日志均可查询与导出，
数据只增不删，满足甲方对乙方服务的历史追溯与考核留档要求。
"""
from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, require_any_member, require_admin
from app.core.rules import UserRole
from app.database import get_db
from app.models import Assessment, AuditLog, PointVersion, PowerSettlement, ServiceSettlement

router = APIRouter()


@router.get("/assessments", summary="历史考核档案")
def history_assessments(db: Session = Depends(get_db), _: CurrentUser = Depends(require_any_member)):
    rows = db.scalars(
        select(Assessment)
        .where(Assessment.is_deleted.is_(False))
        .order_by(Assessment.month.desc())
    ).all()
    return [
        {
            "month": r.month, "season": r.season,
            "service_start": r.service_start.isoformat() if r.service_start else None,
            "service_end": r.service_end.isoformat() if r.service_end else None,
            "qualified_count": r.qualified_count, "total_count": r.total_count,
            "pass_rate": str(r.pass_rate), "status": r.status,
            "measure_dates": r.measure_dates,
        }
        for r in rows
    ]


@router.get("/settlements", summary="历史结算档案（服务费+电费）")
def history_settlements(db: Session = Depends(get_db), _: CurrentUser = Depends(require_any_member)):
    services = db.scalars(select(ServiceSettlement).order_by(ServiceSettlement.month.desc())).all()
    powers = db.scalars(select(PowerSettlement).order_by(PowerSettlement.month.desc())).all()
    return {
        "service": [
            {
                "month": s.month, "pass_rate": str(s.pass_rate),
                "deduct_rate": str(s.deduct_rate), "payable_amount": str(s.payable_amount),
                "status": s.status,
            }
            for s in services
        ],
        "power": [
            {
                "month": p.month, "power_usage": str(p.power_usage),
                "party_b_price": str(p.party_b_price),
                "payable_amount": str(p.payable_amount), "status": p.status,
            }
            for p in powers
        ],
    }


@router.get("/point-versions", summary="测点变更历史")
def point_versions(db: Session = Depends(get_db), _: CurrentUser = Depends(require_any_member)):
    rows = db.scalars(select(PointVersion).order_by(PointVersion.effective_date.desc())).all()
    return [
        {
            "point_id": r.point_id, "version_no": r.version_no,
            "effective_date": r.effective_date.isoformat(), "change_type": r.change_type,
            "change_reason": r.change_reason, "review_quarter": r.review_quarter,
        }
        for r in rows
    ]


@router.get("/audit-logs", summary="审计日志（写操作留痕）")
def audit_logs(
    operator: str | None = None,
    limit: int = 100,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(require_admin),
):
    q = select(AuditLog).order_by(AuditLog.operate_time.desc())
    if operator:
        q = q.where(AuditLog.operator == operator)
    rows = db.scalars(q.limit(min(limit, 1000))).all()
    return [
        {
            "operator": r.operator, "operate_time": r.operate_time.isoformat(),
            "action": r.action, "object_type": r.object_type,
            "object_id": r.object_id, "trace_id": r.trace_id, "detail": r.detail,
        }
        for r in rows
    ]


@router.get("/summary", summary="达标率与扣费统计")
def statistics(db: Session = Depends(get_db), _: CurrentUser = Depends(require_any_member)):
    tasks = db.scalars(
        select(Assessment)
        .where(Assessment.is_deleted.is_(False))
        .order_by(Assessment.month)
    ).all()
    result = []
    for t in tasks:
        s = db.scalar(select(ServiceSettlement).where(ServiceSettlement.month == t.month))
        result.append({
            "month": t.month,
            "pass_rate": str(t.pass_rate),
            "qualified": t.qualified_count,
            "deduct_amount": str(s.deduct_amount) if s else None,
            "payable_amount": str(s.payable_amount) if s else None,
        })
    return {"months": result, "total_months": len(result)}


@router.get("/export/assessments.csv", summary="导出考核档案 CSV")
def export_assessments_csv(db: Session = Depends(get_db), _: CurrentUser = Depends(require_any_member)):
    rows = db.scalars(
        select(Assessment)
        .where(Assessment.is_deleted.is_(False))
        .order_by(Assessment.month)
    ).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["月份", "供能季", "达标次数", "总次数", "达标率", "状态", "测温日期"])
    for r in rows:
        writer.writerow([
            r.month, r.season, r.qualified_count, r.total_count,
            f"{float(r.pass_rate) * 100:.2f}%", r.status, "/".join(r.measure_dates),
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue().encode("utf-8-sig")]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=assessments.csv"},
    )
