"""核心业务规则计算引擎。

严格对应开发文档第七章：达标判定、综合达标率、档位匹配、
服务费与电费计算。纯标准库实现，不依赖 Web 框架与数据库。
"""
from __future__ import annotations

from datetime import time
from decimal import Decimal, ROUND_HALF_UP

from .rules import (
    BASE_SERVICE_FEE,
    DEDUCT_TIERS,
    LOSS_RATE,
    LOWEST_TIER_RATE,
    MONEY_QUANTUM,
    PRICE_QUANTUM,
    RATE_QUANTUM,
    SEASON_STANDARDS,
    TOTAL_COUNT,
    PointType,
    Season,
)


def _parse_hhmm(value: str) -> time:
    hour, minute = value.split(":")
    return time(int(hour), int(minute))


def in_business_hours(measure_time: time, season: Season) -> bool:
    """判断测温时刻是否在营业时段内（BR-03/BR-04/BR-06）。"""
    standard = SEASON_STANDARDS[season]
    return _parse_hhmm(standard.business_start) <= measure_time <= _parse_hhmm(standard.business_end)


def judge_qualified(
    point_type: PointType,
    season: Season,
    measure_time: time,
    temp_value: Decimal | None = None,
    compliance: str | None = None,
) -> bool:
    """单点达标判定（BR-03/04/06/07）。

    - 空间测点：营业时段内且温度满足单边界（供热 >=18℃、供冷 <=28℃）为达标；
    - 供回水测点：按"符合/异常"人工判定，计入分母；
    - 营业时段外不参与判定（调用方应据此不写入考核明细）。
    """
    if not in_business_hours(measure_time, season):
        return False

    if point_type == PointType.WATER:
        return compliance == "符合"

    if temp_value is None:
        raise ValueError("空间测点必须提供 temp_value")

    standard = SEASON_STANDARDS[season]
    if standard.temp_low is not None and temp_value < standard.temp_low:
        return False
    if standard.temp_high is not None and temp_value > standard.temp_high:
        return False
    return True


def calc_pass_rate(qualified_count: int) -> Decimal:
    """综合达标率 = 达标次数 / 48，保留 10 位小数（BR-08）。"""
    rate = Decimal(qualified_count) / Decimal(TOTAL_COUNT)
    return rate.quantize(RATE_QUANTUM, rounding=ROUND_HALF_UP)


def match_deduct_rate(pass_rate: Decimal) -> Decimal:
    """档位匹配：含下界、不含上界（BR-10/BR-11）。

    从高到低顺序判断，恰好命中下界归入该档：
    0.95 -> 不扣；0.90 -> 扣2%；0.85 -> 扣5%；0.80 -> 扣10%；低于 0.80 -> 扣15%。
    """
    for threshold, rate in DEDUCT_TIERS:
        if pass_rate >= threshold:
            return rate
    return LOWEST_TIER_RATE


def needs_rectification(pass_rate: Decimal) -> bool:
    """达标率 <80% 时触发书面限期整改（BR-10）。"""
    return pass_rate < DEDUCT_TIERS[-1][0]


def calc_service_fee(
    deduct_rate: Decimal,
    other_deduct_amount: Decimal = Decimal("0"),
    base_amount: Decimal = BASE_SERVICE_FEE,
) -> tuple[Decimal, Decimal]:
    """服务费计算（BR-09/BR-12/BR-13）。

    返回 (考核扣减额, 应付服务费)，均保留两位小数。
    """
    deduct_amount = (base_amount * deduct_rate).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)
    payable = (base_amount - deduct_amount - other_deduct_amount).quantize(
        MONEY_QUANTUM, rounding=ROUND_HALF_UP
    )
    return deduct_amount, payable


def calc_power_fee(
    party_a_price: Decimal,
    start_reading: Decimal,
    end_reading: Decimal,
    multiplier: Decimal,
    loss_rate: Decimal = LOSS_RATE,
) -> tuple[Decimal, Decimal, Decimal]:
    """转供电费计算（BR-15~BR-18）。

    返回 (本期用电量, 乙方电价(6位), 转供电费(2位))。
    """
    if end_reading < start_reading:
        raise ValueError("期末读数不得小于期初读数")

    party_b_price = (party_a_price / (Decimal("1") - loss_rate)).quantize(
        PRICE_QUANTUM, rounding=ROUND_HALF_UP
    )
    power_usage = (end_reading - start_reading) * multiplier
    payable = (power_usage * party_b_price).quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)
    return power_usage, party_b_price, payable


def assess_full_month(qualified_counts: list[int], other_deduct: Decimal = Decimal("0")) -> dict:
    """一次性完成月度考核到服务费结算的链路，便于端到端测试。"""
    if len(qualified_counts) != 16:
        raise ValueError("空间测点为14处、供回水2处，共需16组达标次数")
    total_qualified = sum(qualified_counts)
    rate = calc_pass_rate(total_qualified)
    deduct_rate = match_deduct_rate(rate)
    deduct_amount, payable = calc_service_fee(deduct_rate, other_deduct)
    return {
        "qualified_count": total_qualified,
        "total_count": TOTAL_COUNT,
        "pass_rate": rate,
        "deduct_rate": deduct_rate,
        "deduct_amount": deduct_amount,
        "payable_amount": payable,
        "needs_rectification": needs_rectification(rate),
    }
