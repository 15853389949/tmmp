"""结算服务：服务费与转供电费结算单生成、状态流转、锁定。

规则锚定：
- BR-09 基准 205000.00；BR-10/11 档位含下界不含上界；
- BR-12/13 服务费扣减与大额抵扣；BR-15~18 电费损耗率 6%、乙方电价；
- 线下签字后扫描件归档（BR-20），锁定后须走变更审批。
"""
from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.calculator import (
    calc_power_fee,
    calc_service_fee,
    match_deduct_rate,
    needs_rectification,
)
from app.core.money import to_chinese_amount
from app.core.rules import BASE_SERVICE_FEE, LOSS_RATE
from app.models import Assessment, PowerSettlement, ServiceSettlement


def create_service_settlement(
    db: Session,
    *,
    month: str,
    other_deduct_amount: Decimal = Decimal("0"),
    other_deduct_note: str | None = None,
    created_by: str = "system",
) -> ServiceSettlement:
    """按当月考核达标率生成服务费结算单。"""
    task = db.scalar(
        select(Assessment).where(
            Assessment.month == month, Assessment.is_deleted.is_(False)
        )
    )
    if task is None:
        raise ValueError(f"{month} 考核任务不存在")
    if task.status == "进行中":
        raise ValueError("考核任务尚未完成汇总，不能生成结算单")
    if task.service_end is not None and task.month != task.service_end.strftime("%Y-%m"):
        raise ValueError("任务月份与服务期结束月不一致，请先核对考核任务档案")
    if month != task.month:
        raise ValueError(f"结算月份应为服务期结束月 {task.month}")

    deduct_rate = match_deduct_rate(task.pass_rate)
    deduct_amount, payable = calc_service_fee(deduct_rate, other_deduct_amount)
    existing = db.scalar(
        select(ServiceSettlement).where(ServiceSettlement.month == month)
    )
    if existing and existing.status == "已锁定":
        raise ValueError("结算单已锁定，须走变更审批后才能修改")

    settlement = existing or ServiceSettlement(month=month)
    settlement.assess_id = task.id
    settlement.pass_rate = task.pass_rate
    settlement.deduct_rate = deduct_rate
    settlement.base_amount = BASE_SERVICE_FEE
    settlement.deduct_amount = deduct_amount
    settlement.other_deduct_amount = other_deduct_amount
    settlement.other_deduct_note = other_deduct_note
    settlement.payable_amount = payable
    settlement.status = "待确认"
    settlement.updated_by = created_by
    if existing is None:
        settlement.created_by = created_by
        db.add(settlement)
    db.commit()
    db.refresh(settlement)
    return settlement


def create_power_settlement(
    db: Session,
    *,
    month: str,
    party_a_price: Decimal,
    bill_no: str,
    start_reading: Decimal,
    end_reading: Decimal,
    multiplier: Decimal,
    created_by: str = "system",
) -> PowerSettlement:
    """按电表读数生成转供电费结算单（乙方应付甲方，月清月结）。"""
    usage, party_b_price, payable = calc_power_fee(
        party_a_price, start_reading, end_reading, multiplier, LOSS_RATE
    )
    existing = db.scalar(select(PowerSettlement).where(PowerSettlement.month == month))
    if existing and existing.status == "已锁定":
        raise ValueError("结算单已锁定，须走变更审批后才能修改")

    settlement = existing or PowerSettlement(month=month)
    settlement.party_a_price = party_a_price
    settlement.bill_no = bill_no
    settlement.loss_rate = LOSS_RATE
    settlement.start_reading = start_reading
    settlement.end_reading = end_reading
    settlement.multiplier = multiplier
    settlement.power_usage = usage
    settlement.party_b_price = party_b_price
    settlement.payable_amount = payable
    settlement.status = "待确认"
    settlement.updated_by = created_by
    if existing is None:
        settlement.created_by = created_by
        db.add(settlement)
    db.commit()
    db.refresh(settlement)
    return settlement


def settlement_summary(db: Session, settlement: ServiceSettlement) -> dict:
    return {
        "payable_chinese": to_chinese_amount(settlement.payable_amount),
        "needs_rectification": needs_rectification(settlement.pass_rate),
    }
