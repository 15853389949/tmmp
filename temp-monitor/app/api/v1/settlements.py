"""结算单 API：服务费/电费生成、状态流转、签字件归档。"""
from __future__ import annotations

from decimal import Decimal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    CurrentUser, require_admin, require_any_member, require_party_a, require_roles,
)
from app.core.rules import UserRole
from app.core.money import to_chinese_amount
from app.database import get_db
from app.models import (
    Assessment,
    PowerSettlement,
    ServiceSettlement,
    SettlementChange,
)
from app.schemas import SettlementChangeIn, SettlementChangeOut
from app.services.assessment_evidence import (
    XLSX_MEDIA_TYPE as EVIDENCE_XLSX_MEDIA_TYPE,
    build_evidence_data,
    build_evidence_xlsx,
)
from app.services.assessment import change_unlock_task
from app.services.audit import log_action
from app.services.document_export import (
    DOCX_MEDIA_TYPE,
    PDF_MEDIA_TYPE,
    DocumentExportError,
    build_assessment_docx,
    build_pdf,
    build_power_docx,
    build_service_docx,
    render_assessment_html,
    render_power_html,
    render_service_html,
)
from app.services.settlement import (
    create_power_settlement,
    create_service_settlement,
    finalize_pending_change,
    settlement_snapshot,
    settlement_summary,
)
from app.services.settlement_export import XLSX_MEDIA_TYPE, build_settlement_xlsx

router = APIRouter()


class ServiceSettleIn(BaseModel):
    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    other_deduct_amount: str = "0"
    other_deduct_note: str | None = None


class PowerSettleIn(BaseModel):
    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    party_a_price: str
    bill_no: str
    start_reading: str
    end_reading: str
    multiplier: str = "1"


def _serialize(db: Session, s, kind: str) -> dict:
    data = {
        "id": s.id, "month": s.month, "status": s.status,
        "payable_amount": str(s.payable_amount),
        "payable_chinese": to_chinese_amount(s.payable_amount),
        "project_name": getattr(s, "project_name", None),
        "service_unit": getattr(s, "service_unit", None),
        "config_version_no": getattr(s, "config_version_no", None),
        "sign_file_id": s.sign_file_id,
        "created_by": s.created_by,
        "created_at": s.created_at.isoformat(sep=" ") if s.created_at else None,
        "updated_by": s.updated_by,
        "updated_at": s.updated_at.isoformat(sep=" ") if s.updated_at else None,
    }
    if kind == "service":
        data.update({
            "assess_id": s.assess_id,
            "invoice_file_id": s.invoice_file_id,
            "pass_rate": str(s.pass_rate), "deduct_rate": str(s.deduct_rate),
            "base_amount": str(s.base_amount), "deduct_amount": str(s.deduct_amount),
            "other_deduct_amount": str(s.other_deduct_amount),
            "other_deduct_note": s.other_deduct_note,
        })
    else:
        data.update({
            "bill_file_id": s.bill_file_id,
            "party_a_price": str(s.party_a_price), "party_b_price": str(s.party_b_price),
            "power_usage": str(s.power_usage), "loss_rate": str(s.loss_rate),
            "start_reading": str(s.start_reading), "end_reading": str(s.end_reading),
            "multiplier": str(s.multiplier), "bill_no": s.bill_no,
        })

    # 详情与打印所需的关联任务档案。电费单没有 assess_id 外键，按结算月份关联。
    task = db.get(Assessment, s.assess_id) if getattr(s, "assess_id", None) else db.scalar(
        select(Assessment).where(Assessment.month == s.month, Assessment.is_deleted.is_(False))
    )
    data["task"] = None
    if task is not None:
        data["task"] = {
            "id": task.id, "month": task.month,
            "season": "供热季" if task.season == "heating" else "供冷季",
            "service_start": task.service_start.isoformat() if task.service_start else None,
            "service_end": task.service_end.isoformat() if task.service_end else None,
            "measure_dates": task.measure_dates,
            "qualified_count": task.qualified_count, "total_count": task.total_count,
            "status": task.status,
        }
    return data


require_settlement_creator = require_roles(UserRole.ADMIN, UserRole.PARTY_A)


@router.post("/service", status_code=201, summary="生成服务费结算单")
def gen_service(payload: ServiceSettleIn, db: Session = Depends(get_db), current: CurrentUser = Depends(require_settlement_creator)):
    try:
        s = create_service_settlement(
            db, month=payload.month,
            other_deduct_amount=Decimal(payload.other_deduct_amount),
            other_deduct_note=payload.other_deduct_note,
            created_by=current.username,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    log_action(db, operator=current.username, object_type="service_settlement", object_id=s.id,
               action="生成服务费结算单", detail={"month": payload.month, "payable": str(s.payable_amount)})
    return _serialize(db, s, "service")


@router.get("/service", summary="服务费结算单列表")
def list_service(db: Session = Depends(get_db)):
    rows = db.scalars(select(ServiceSettlement).order_by(ServiceSettlement.month.desc())).all()
    return [_serialize(db, s, "service") for s in rows]


@router.post("/power", status_code=201, summary="生成转供电费结算单")
def gen_power(payload: PowerSettleIn, db: Session = Depends(get_db), current: CurrentUser = Depends(require_settlement_creator)):
    try:
        s = create_power_settlement(
            db, month=payload.month,
            party_a_price=Decimal(payload.party_a_price), bill_no=payload.bill_no,
            start_reading=Decimal(payload.start_reading), end_reading=Decimal(payload.end_reading),
            multiplier=Decimal(payload.multiplier), created_by=current.username,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    log_action(db, operator=current.username, object_type="power_settlement", object_id=s.id,
               action="生成电费结算单", detail={"month": payload.month, "payable": str(s.payable_amount)})
    return _serialize(db, s, "power")


@router.get("/power", summary="电费结算单列表")
def list_power(db: Session = Depends(get_db)):
    rows = db.scalars(select(PowerSettlement).order_by(PowerSettlement.month.desc())).all()
    return [_serialize(db, s, "power") for s in rows]


class TransitionIn(BaseModel):
    action: str = Field(pattern="^(submit|confirm|lock)$", description="submit提交/confirm甲方确认/lock锁定")
    sign_file_id: int | None = None


def _transition(db, kind, settlement_id, payload, current):
    model = ServiceSettlement if kind == "service" else PowerSettlement
    s = db.get(model, settlement_id)
    if s is None:
        raise HTTPException(status_code=404, detail="结算单不存在")
    if s.status == "已锁定":
        raise HTTPException(status_code=409, detail="已锁定的结算单不可变更")

    flow = {"待确认": {"confirm": "已确认"}, "已确认": {"lock": "已锁定"}}
    if payload.action == "submit":
        if s.status not in ("待确认", "已确认"):
            raise HTTPException(status_code=409, detail=f"当前状态 {s.status} 不允许提交")
        s.status = "待确认"
    elif payload.action == "confirm":
        new_status = flow.get(s.status, {}).get("confirm")
        if new_status is None:
            raise HTTPException(status_code=409, detail=f"当前状态 {s.status} 不允许确认")
        if current.role not in ("party_a", "admin"):
            raise HTTPException(status_code=403, detail="仅甲方或管理员可确认结算单")
        s.status = new_status
    elif payload.action == "lock":
        if current.role not in ("party_a", "admin"):
            raise HTTPException(status_code=403, detail="仅甲方或管理员可锁定")
        # 先锁任务、后锁结算单：任务未锁定时结算单不可锁定
        if s.assess_id:
            task = db.get(Assessment, s.assess_id)
            if task is not None and not task.is_deleted and task.status != "已锁定":
                raise HTTPException(
                    status_code=409,
                    detail=f"考核任务当前为「{task.status}」，须先锁定任务才能锁定结算单",
                )
        if payload.sign_file_id is not None:
            s.sign_file_id = payload.sign_file_id
        s.status = "已锁定"
    s.updated_by = current.username
    db.commit()
    log_action(db, operator=current.username, object_type=f"{kind}_settlement", object_id=s.id,
               action=f"结算单{payload.action}", detail={"new_status": s.status})
    return _serialize(db, s, kind)


@router.post("/service/{settlement_id}/transition", summary="服务费结算单状态流转")
def service_transition(settlement_id: int, payload: TransitionIn, db: Session = Depends(get_db), current: CurrentUser = Depends(require_any_member)):
    return _transition(db, "service", settlement_id, payload, current)


@router.post("/power/{settlement_id}/transition", summary="电费结算单状态流转")
def power_transition(settlement_id: int, payload: TransitionIn, db: Session = Depends(get_db), current: CurrentUser = Depends(require_any_member)):
    return _transition(db, "power", settlement_id, payload, current)


def _request_change(
    settlement_id: int,
    kind: str,
    reason: str,
    db: Session,
    current: CurrentUser,
) -> SettlementChange:
    model = ServiceSettlement if kind == "service" else PowerSettlement
    settlement = db.get(model, settlement_id)
    if settlement is None or settlement.is_deleted:
        raise HTTPException(status_code=404, detail="结算单不存在")
    if settlement.status != "已锁定":
        raise HTTPException(status_code=409, detail="仅已锁定结算单可申请受控变更")

    task = None
    if kind == "service" and settlement.assess_id:
        task = db.get(Assessment, settlement.assess_id)
    before = settlement_snapshot(settlement, task)
    record = SettlementChange(
        kind=kind,
        settlement_id=settlement_id,
        task_id=task.id if task else None,
        reason=reason.strip(),
        before_snapshot=before,
        created_by=current.username,
        updated_by=current.username,
    )
    db.add(record)
    settlement.status = "待确认"
    settlement.updated_by = current.username
    if task is not None:
        try:
            change_unlock_task(db, task)
        except ValueError as e:
            raise HTTPException(status_code=409, detail=str(e))
    db.commit()
    db.refresh(record)
    log_action(
        db, operator=current.username,
        object_type=f"{kind}_settlement", object_id=settlement_id,
        action="申请受控变更",
        detail={"reason": reason.strip(), "change_id": record.id, "before": before},
    )
    return record


@router.post("/service/{settlement_id}/change/unlock", response_model=SettlementChangeOut, summary="服务费结算单申请受控变更")
def service_change_unlock(
    settlement_id: int,
    payload: SettlementChangeIn,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_admin),
):
    return _request_change(settlement_id, "service", payload.reason, db, current)


@router.post("/power/{settlement_id}/change/unlock", response_model=SettlementChangeOut, summary="电费结算单申请受控变更")
def power_change_unlock(
    settlement_id: int,
    payload: SettlementChangeIn,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_admin),
):
    return _request_change(settlement_id, "power", payload.reason, db, current)


@router.get("/service/{settlement_id}/changes", response_model=list[SettlementChangeOut], summary="服务费结算单变更记录")
def service_changes(settlement_id: int, db: Session = Depends(get_db)):
    return list(db.scalars(
        select(SettlementChange)
        .where(
            SettlementChange.kind == "service",
            SettlementChange.settlement_id == settlement_id,
            SettlementChange.is_deleted.is_(False),
        )
        .order_by(SettlementChange.id.desc())
    ).all())


@router.get("/power/{settlement_id}/changes", response_model=list[SettlementChangeOut], summary="电费结算单变更记录")
def power_changes(settlement_id: int, db: Session = Depends(get_db)):
    return list(db.scalars(
        select(SettlementChange)
        .where(
            SettlementChange.kind == "power",
            SettlementChange.settlement_id == settlement_id,
            SettlementChange.is_deleted.is_(False),
        )
        .order_by(SettlementChange.id.desc())
    ).all())


def _export_excel(
    settlement_id: int,
    kind: str,
    db: Session,
    current: CurrentUser,
) -> Response:
    model = ServiceSettlement if kind == "service" else PowerSettlement
    settlement = db.get(model, settlement_id)
    if settlement is None:
        raise HTTPException(status_code=404, detail="结算单不存在")
    content = build_settlement_xlsx(_serialize(db, settlement, kind), kind)
    title = "服务费结算单" if kind == "service" else "转供电费结算单"
    display_name = f"{settlement.month}_{title}_{settlement.id}.xlsx"
    fallback_name = f"settlement_{settlement.month}_{settlement.id}.xlsx"
    log_action(
        db,
        operator=current.username,
        object_type=f"{kind}_settlement",
        object_id=settlement.id,
        action="导出结算单Excel",
        detail={"month": settlement.month, "format": "xlsx"},
    )
    return Response(
        content=content,
        media_type=XLSX_MEDIA_TYPE,
        headers={
            "Content-Disposition": (
                f"attachment; filename=\"{fallback_name}\"; "
                f"filename*=UTF-8''{quote(display_name)}"
            )
        },
    )


@router.get("/service/{settlement_id}/export/xlsx", summary="导出服务费结算单 Excel")
def export_service_excel(
    settlement_id: int,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_any_member),
):
    return _export_excel(settlement_id, "service", db, current)


@router.get("/power/{settlement_id}/export/xlsx", summary="导出转供电费结算单 Excel")
def export_power_excel(
    settlement_id: int,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_any_member),
):
    return _export_excel(settlement_id, "power", db, current)


def _export_service_document(
    settlement_id: int,
    fmt: str,
    db: Session,
    current: CurrentUser,
) -> Response:
    settlement = db.get(ServiceSettlement, settlement_id)
    if settlement is None or settlement.is_deleted:
        raise HTTPException(status_code=404, detail="结算单不存在")
    data = _serialize(db, settlement, "service")
    if fmt == "pdf":
        try:
            content = build_pdf(render_service_html(data))
        except DocumentExportError as e:
            raise HTTPException(status_code=500, detail=str(e))
        media_type = PDF_MEDIA_TYPE
    else:
        content = build_service_docx(data)
        media_type = DOCX_MEDIA_TYPE
    display_name = f"{settlement.month}_服务费结算单_{settlement.id}.{fmt}"
    log_action(
        db, operator=current.username, object_type="service_settlement",
        object_id=settlement.id, action=f"导出服务费结算单{fmt.upper()}",
        detail={"month": settlement.month, "format": fmt},
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": (
            f"attachment; filename=\"service_{settlement.id}.{fmt}\"; "
            f"filename*=UTF-8''{quote(display_name)}"
        )},
    )


@router.get("/service/{settlement_id}/export/pdf", summary="导出服务费结算单 PDF（A4 单页）")
def export_service_pdf(
    settlement_id: int,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_any_member),
):
    return _export_service_document(settlement_id, "pdf", db, current)


@router.get("/service/{settlement_id}/export/docx", summary="导出服务费结算单 DOCX")
def export_service_docx(
    settlement_id: int,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_any_member),
):
    return _export_service_document(settlement_id, "docx", db, current)


def _export_power_document(
    settlement_id: int,
    fmt: str,
    db: Session,
    current: CurrentUser,
) -> Response:
    settlement = db.get(PowerSettlement, settlement_id)
    if settlement is None or settlement.is_deleted:
        raise HTTPException(status_code=404, detail="结算单不存在")
    data = _serialize(db, settlement, "power")
    if fmt == "pdf":
        try:
            content = build_pdf(render_power_html(data))
        except DocumentExportError as e:
            raise HTTPException(status_code=500, detail=str(e))
        media_type = PDF_MEDIA_TYPE
    else:
        content = build_power_docx(data)
        media_type = DOCX_MEDIA_TYPE
    display_name = f"{settlement.month}_转供电费结算单_{settlement.id}.{fmt}"
    log_action(
        db, operator=current.username, object_type="power_settlement",
        object_id=settlement.id, action=f"导出转供电费结算单{fmt.upper()}",
        detail={"month": settlement.month, "format": fmt},
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": (
            f"attachment; filename=\"power_{settlement.id}.{fmt}\"; "
            f"filename*=UTF-8''{quote(display_name)}"
        )},
    )


@router.get("/power/{settlement_id}/export/pdf", summary="导出转供电费结算单 PDF（A4 单页）")
def export_power_pdf(
    settlement_id: int,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_any_member),
):
    return _export_power_document(settlement_id, "pdf", db, current)


@router.get("/power/{settlement_id}/export/docx", summary="导出转供电费结算单 DOCX")
def export_power_docx(
    settlement_id: int,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_any_member),
):
    return _export_power_document(settlement_id, "docx", db, current)


def _service_evidence(db: Session, settlement_id: int) -> dict:
    settlement = db.get(ServiceSettlement, settlement_id)
    if settlement is None or settlement.is_deleted:
        raise HTTPException(status_code=404, detail="结算单不存在")
    task = db.get(Assessment, settlement.assess_id) if settlement.assess_id else None
    if task is None:
        raise HTTPException(status_code=409, detail="该结算单没有关联考核任务")
    return build_evidence_data(
        db, task,
        settlement.project_name or "",
        settlement.service_unit or "",
    )


@router.get("/service/{settlement_id}/evidence", summary="服务费结算单关联考核依据")
def service_evidence(settlement_id: int, db: Session = Depends(get_db)):
    return _service_evidence(db, settlement_id)


@router.get("/service/{settlement_id}/evidence/export/xlsx", summary="导出结算单关联考核依据 Excel")
def service_evidence_xlsx(settlement_id: int, db: Session = Depends(get_db)):
    data = _service_evidence(db, settlement_id)
    display_name = f"{data['month']}_考核依据附件_{settlement_id}.xlsx"
    return Response(
        content=build_evidence_xlsx(data),
        media_type=EVIDENCE_XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": (
            f"attachment; filename=\"evidence_{settlement_id}.xlsx\"; "
            f"filename*=UTF-8''{quote(display_name)}"
        )},
    )


@router.get("/service/{settlement_id}/evidence/export/pdf", summary="导出结算单关联考核表 PDF（A4 单页）")
def service_evidence_pdf(settlement_id: int, db: Session = Depends(get_db)):
    data = _service_evidence(db, settlement_id)
    display_name = f"{data['month']}_考核表_结算单{settlement_id}.pdf"
    try:
        content = build_pdf(render_assessment_html(data))
    except DocumentExportError as e:
        raise HTTPException(status_code=500, detail=str(e))
    return Response(
        content=content,
        media_type=PDF_MEDIA_TYPE,
        headers={"Content-Disposition": (
            f"attachment; filename=\"assessment_{settlement_id}.pdf\"; "
            f"filename*=UTF-8''{quote(display_name)}"
        )},
    )


@router.get("/service/{settlement_id}/evidence/export/docx", summary="导出结算单关联考核表 DOCX")
def service_evidence_docx(settlement_id: int, db: Session = Depends(get_db)):
    data = _service_evidence(db, settlement_id)
    display_name = f"{data['month']}_考核表_结算单{settlement_id}.docx"
    return Response(
        content=build_assessment_docx(data),
        media_type=DOCX_MEDIA_TYPE,
        headers={"Content-Disposition": (
            f"attachment; filename=\"assessment_{settlement_id}.docx\"; "
            f"filename*=UTF-8''{quote(display_name)}"
        )},
    )


@router.get("/service/{settlement_id}/summary", summary="服务费结算单附加信息（大写/整改标志）")
def service_extra(settlement_id: int, db: Session = Depends(get_db)):
    s = db.get(ServiceSettlement, settlement_id)
    if s is None:
        raise HTTPException(status_code=404, detail="结算单不存在")
    return settlement_summary(db, s)
