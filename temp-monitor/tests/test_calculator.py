"""核心规则引擎单元测试。

测试用例全部来自开发文档第七章（四）边界值对照表与第十一章关键用例。
"""
from datetime import time
from decimal import Decimal

import pytest

from app.core import (
    calc_pass_rate,
    calc_power_fee,
    calc_service_fee,
    judge_qualified,
    match_deduct_rate,
    needs_rectification,
    to_chinese_amount,
)
from app.core.rules import PointType, Season


# ---------- 达标判定 ----------

def test_heating_qualified():
    assert judge_qualified(PointType.SPATIAL, Season.HEATING, time(10, 0), Decimal("20")) is True


def test_heating_outside_business_hours_not_counted():
    """供热营业时段 8:00-21:30，22:00 的数据不参与判定。"""
    assert judge_qualified(PointType.SPATIAL, Season.HEATING, time(22, 0), Decimal("20")) is False


def test_heating_temperature_single_boundary():
    """供热单边界：18℃及以上均达标（含 22℃以上），低于 18℃ 不达标。"""
    assert judge_qualified(PointType.SPATIAL, Season.HEATING, time(10, 0), Decimal("18")) is True
    assert judge_qualified(PointType.SPATIAL, Season.HEATING, time(10, 0), Decimal("22")) is True
    assert judge_qualified(PointType.SPATIAL, Season.HEATING, time(10, 0), Decimal("25")) is True
    assert judge_qualified(PointType.SPATIAL, Season.HEATING, time(10, 0), Decimal("17.99")) is False


def test_cooling_temperature_single_boundary():
    """供冷单边界：28℃及以下均达标（含 24℃以下），高于 28℃ 不达标。"""
    assert judge_qualified(PointType.SPATIAL, Season.COOLING, time(12, 0), Decimal("28")) is True
    assert judge_qualified(PointType.SPATIAL, Season.COOLING, time(12, 0), Decimal("24")) is True
    assert judge_qualified(PointType.SPATIAL, Season.COOLING, time(12, 0), Decimal("20")) is True
    assert judge_qualified(PointType.SPATIAL, Season.COOLING, time(12, 0), Decimal("28.01")) is False


def test_water_point_by_compliance():
    """供回水测点按符合/异常判定，且计入分母。"""
    assert judge_qualified(PointType.WATER, Season.HEATING, time(10, 0), compliance="符合") is True
    assert judge_qualified(PointType.WATER, Season.HEATING, time(10, 0), compliance="异常") is False


# ---------- 达标率与档位（边界值对照表） ----------

@pytest.mark.parametrize(
    "qualified,expected_rate",
    [
        (48, Decimal("1")),
        (46, Decimal("0.9583333333")),
        (45, Decimal("0.9375")),
        (44, Decimal("0.9166666667")),
        (43, Decimal("0.8958333333")),
        (41, Decimal("0.8541666667")),
        (40, Decimal("0.8333333333")),
        (39, Decimal("0.8125")),
        (38, Decimal("0.7916666667")),
    ],
)
def test_pass_rate_precision(qualified, expected_rate):
    assert calc_pass_rate(qualified) == expected_rate


@pytest.mark.parametrize(
    "qualified,expected_deduct,expected_rectify",
    [
        (48, Decimal("0"), False),    # 100.00%  不扣
        (46, Decimal("0"), False),    # 95.83%   不扣
        (45, Decimal("0.02"), False), # 93.75%   扣2%
        (44, Decimal("0.02"), False), # 91.67%   扣2%
        (43, Decimal("0.05"), False), # 89.58%   扣5%
        (41, Decimal("0.05"), False), # 85.42%   扣5%
        (40, Decimal("0.10"), False), # 83.33%   扣10%
        (39, Decimal("0.10"), False), # 81.25%   扣10%
        (38, Decimal("0.15"), True),  # 79.17%   扣15%+整改
    ],
)
def test_tier_boundaries(qualified, expected_deduct, expected_rectify):
    """边界值靠上匹配：恰 95% 不扣、恰 90% 扣2%（含下界不含上界）。"""
    rate = calc_pass_rate(qualified)
    assert match_deduct_rate(rate) == expected_deduct
    assert needs_rectification(rate) is expected_rectify


def test_exact_boundary_values():
    """直接验证 0.95 与 0.90 两个临界点。"""
    assert match_deduct_rate(Decimal("0.95")) == Decimal("0")
    assert match_deduct_rate(Decimal("0.90")) == Decimal("0.02")
    assert match_deduct_rate(Decimal("0.85")) == Decimal("0.05")
    assert match_deduct_rate(Decimal("0.80")) == Decimal("0.10")


# ---------- 服务费与电费计算 ----------

def test_service_fee_with_other_deduct():
    """达标率 93.75% -> 扣2%=4100，其他抵扣1000，应付199900.00。"""
    rate = calc_pass_rate(45)
    deduct, payable = calc_service_fee(match_deduct_rate(rate), Decimal("1000"))
    assert deduct == Decimal("4100.00")
    assert payable == Decimal("199900.00")
    assert to_chinese_amount(payable) == "壹拾玖万玖仟玖佰元整"


def test_service_fee_no_deduction():
    deduct, payable = calc_service_fee(Decimal("0"))
    assert deduct == Decimal("0.00")
    assert payable == Decimal("205000.00")
    assert to_chinese_amount(payable) == "贰拾万零伍仟元整"


def test_power_fee():
    """甲方电价0.80，读数差10000，倍率1 -> 电量10000，乙方电价0.851064，应付8510.64。"""
    usage, price, payable = calc_power_fee(
        Decimal("0.80"), Decimal("1000"), Decimal("11000"), Decimal("1")
    )
    assert usage == Decimal("10000")
    assert price == Decimal("0.851064")
    assert payable == Decimal("8510.64")


def test_power_fee_rejects_reversed_reading():
    with pytest.raises(ValueError, match="期末读数不得小于期初读数"):
        calc_power_fee(Decimal("0.80"), Decimal("100"), Decimal("50"), Decimal("1"))


# ---------- 大写金额 ----------

@pytest.mark.parametrize(
    "amount,expected",
    [
        ("0", "零元整"),
        ("0.01", "零元零壹分"),
        ("205000.00", "贰拾万零伍仟元整"),
        ("199900.00", "壹拾玖万玖仟玖佰元整"),
        ("8510.64", "捌仟伍佰壹拾元陆角肆分"),
        ("1000000.50", "壹佰万元伍角"),
    ],
)
def test_chinese_amount(amount, expected):
    assert to_chinese_amount(amount) == expected
