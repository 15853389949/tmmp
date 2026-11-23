"""规则计算接口：把核心算法以 HTTP 形式暴露，便于前端与联调验证。"""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core import (
    calc_pass_rate,
    calc_power_fee,
    calc_service_fee,
    match_deduct_rate,
    needs_rectification,
    to_chinese_amount,
)

router = APIRouter()


class AssessmentCalcIn(BaseModel):
    qualified_count: int = Field(ge=0, le=48, description="达标次数（总次数固定48）")
    other_deduct_amount: str = "0"


class AssessmentCalcOut(BaseModel):
    qualified_count: int
    total_count: int
    pass_rate: str
    deduct_rate: str
    deduct_amount: str
    payable_amount: str
    payable_chinese: str
    needs_rectification: bool


@router.post("/assessment", response_model=AssessmentCalcOut, summary="考核达标率与服务费计算")
def calculate_assessment(payload: AssessmentCalcIn):
    rate = calc_pass_rate(payload.qualified_count)
    deduct_rate = match_deduct_rate(rate)
    deduct_amount, payable = calc_service_fee(deduct_rate, Decimal(payload.other_deduct_amount))
    return AssessmentCalcOut(
        qualified_count=payload.qualified_count,
        total_count=48,
        pass_rate=str(rate),
        deduct_rate=str(deduct_rate),
        deduct_amount=str(deduct_amount),
        payable_amount=str(payable),
        payable_chinese=to_chinese_amount(payable),
        needs_rectification=needs_rectification(rate),
    )


class PowerCalcIn(BaseModel):
    party_a_price: str
    start_reading: str
    end_reading: str
    multiplier: str = "1"


class PowerCalcOut(BaseModel):
    power_usage: str
    party_b_price: str
    payable_amount: str
    payable_chinese: str


@router.post("/power-fee", response_model=PowerCalcOut, summary="转供电费计算")
def calculate_power_fee(payload: PowerCalcIn):
    usage, price, payable = calc_power_fee(
        Decimal(payload.party_a_price),
        Decimal(payload.start_reading),
        Decimal(payload.end_reading),
        Decimal(payload.multiplier),
    )
    return PowerCalcOut(
        power_usage=str(usage),
        party_b_price=str(price),
        payable_amount=str(payable),
        payable_chinese=to_chinese_amount(payable),
    )
