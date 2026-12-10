"""结算单 API：服务费/电费生成、状态流转、签字件归档。"""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import (
    CurrentUser, require_admin, require_any_member, require_party_a, require_roles,
)
from app.core.rules import UserRole
from app.core.money import to_chinese_amount
from app.database import get_db
from app.models import Assessment, PowerSettlement, ServiceSettlement
from app.services.audit import log_action
from app.services.settlement import (
    create_power_settlement,
    create_service_settlement,
    settlement_summary,
)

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


def _serialize(s, kind: str) -> dict:
    data = {
        "id": s.id, "month": s.month, "status": s.status,
        "payable_amount": str(s.payable_amount),
        "payable_chinese": to_chinese_amount(s.payable_amount),
        "sign_file_id": s.sign_file_id,
    }
    if kind == "service":
        data.update({
            "pass_rate": str(s.pass_rate), "deduct_rate": str(s.deduct_rate),
            "base_amount": str(s.base_amount), "deduct_amount": str(s.deduct_amount),
            "other_deduct_amount": str(s.other_deduct_amount),
            "other_deduct_note": s.other_deduct_note,
        })
    else:
        data.update({
            "party_a_price": str(s.party_a_price), "party_b_price": str(s.party_b_price),
            "power_usage": str(s.power_usage), "loss_rate": str(s.loss_rate),
            "start_reading": str(s.start_reading), "end_reading": str(s.end_reading),
            "bill_no": s.bill_no,
        })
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
    return _serialize(s, "service")


@router.get("/service", summary="服务费结算单列表")
def list_service(db: Session = Depends(get_db)):
    rows = db.scalars(select(ServiceSettlement).order_by(ServiceSettlement.month.desc())).all()
    return [_serialize(s, "service") for s in rows]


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
    return _serialize(s, "power")


@router.get("/power", summary="电费结算单列表")
def list_power(db: Session = Depends(get_db)):
    rows = db.scalars(select(PowerSettlement).order_by(PowerSettlement.month.desc())).all()
    return [_serialize(s, "power") for s in rows]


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
    return _serialize(s, kind)


@router.post("/service/{settlement_id}/transition", summary="服务费结算单状态流转")
def service_transition(settlement_id: int, payload: TransitionIn, db: Session = Depends(get_db), current: CurrentUser = Depends(require_any_member)):
    return _transition(db, "service", settlement_id, payload, current)


@router.post("/power/{settlement_id}/transition", summary="电费结算单状态流转")
def power_transition(settlement_id: int, payload: TransitionIn, db: Session = Depends(get_db), current: CurrentUser = Depends(require_any_member)):
    return _transition(db, "power", settlement_id, payload, current)


@router.get("/service/{settlement_id}/summary", summary="服务费结算单附加信息（大写/整改标志）")
def service_extra(settlement_id: int, db: Session = Depends(get_db)):
    s = db.get(ServiceSettlement, settlement_id)
    if s is None:
        raise HTTPException(status_code=404, detail="结算单不存在")
    return settlement_summary(db, s)
