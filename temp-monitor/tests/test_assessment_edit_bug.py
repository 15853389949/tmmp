"""回归测试：编辑考核任务后达标率不得无故归零。

锁定两个方向：
1. 同季编辑（只改月份/日期但供能季不变）——原判定必须保留，汇总达标率不变；
2. 换季编辑——原判定被清空，但"汇总核算"会按新供能季重判并写回，可自愈。
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select

from app.models import Reading
from app.services.assessment import (
    create_month_task,
    record_reading,
    summarize_assessment,
    unseal_task,
    update_month_task,
)


def _record_all(test_db, task_id: int, special: dict[tuple[str, int], str] | None = None) -> None:
    """录全 48 条（16 测点 × 3 次）；special 覆盖指定 (测点, 次序) 的温度。"""
    nos = [f"T{i:02d}" for i in range(1, 15)] + ["G01", "G02"]
    days = [5, 15, 25]
    for seq, day in enumerate(days, start=1):
        for i, no in enumerate(nos, start=1):
            payload = dict(
                point_no=no,
                measure_time=datetime(2026, 11, day, 10, 0),
                measure_seq=seq,
                season="heating",
                assess_id=task_id,
            )
            override = (special or {}).get((no, seq))
            if i > 14:
                payload["compliance"] = override or "符合"
            else:
                payload["temp_value"] = Decimal(override or "20")
            record_reading(test_db, **payload)


def test_edit_same_season_keeps_pass_rate(test_db, seeded_points):
    """用户报告场景：32/48 达标，同季编辑保存后汇总不应变成 0%。"""
    task = create_month_task(
        test_db, "2026-11", ["2026-11-05", "2026-11-15", "2026-11-25"],
        season="heating", service_start=date(2026, 11, 1), service_end=date(2026, 11, 30),
    )
    # 第 3 轮全部 17℃（供热季不达标），其余达标 → 32/48
    bad = {(f"T{i:02d}", 3): "17" for i in range(1, 15)}
    bad.update({("G01", 3): "异常", ("G02", 3): "异常"})
    _record_all(test_db, task.id, bad)

    first = summarize_assessment(test_db, task.id)
    assert first.qualified_count == 32
    assert first.pass_rate == Decimal("0.666667")

    # 只改测温日期，供能季仍是供热季
    update_month_task(
        test_db, task, "2026-11", ["2026-11-06", "2026-11-16", "2026-11-26"], season="heating"
    )
    test_db.expire_all()
    readings = test_db.scalars(
        select(Reading).where(Reading.assess_id == task.id)
    ).all()
    assert len(readings) == 48
    assert sum(1 for r in readings if r.is_qualified is True) == 32

    # 待签字后须先解封才能再次汇总
    unseal_task(test_db, task)
    second = summarize_assessment(test_db, task.id)
    assert second.qualified_count == 32
    assert second.pass_rate == first.pass_rate


def test_edit_season_change_resummarize_rejudges(test_db, seeded_points):
    """换季编辑会清空判定；但汇总按新季节重判后可自愈，且双向有效。"""
    task = create_month_task(
        test_db, "2026-11", ["2026-11-05", "2026-11-15", "2026-11-25"],
        season="heating", service_start=date(2026, 11, 1), service_end=date(2026, 11, 30),
    )
    # T01 第 1 次 30℃：供热季达标（>=18℃），供冷季不达标（>28℃）
    _record_all(test_db, task.id, {("T01", 1): "30"})
    assert summarize_assessment(test_db, task.id).qualified_count == 48

    # 换到供冷季：所有判定被清空
    update_month_task(
        test_db, task, "2026-06", ["2026-06-05", "2026-06-15", "2026-06-25"], season="cooling"
    )
    test_db.expire_all()
    readings = test_db.scalars(
        select(Reading).where(Reading.assess_id == task.id)
    ).all()
    assert all(r.season == "cooling" and r.is_qualified is None for r in readings)

    # 汇总按供冷季重判：仅 30℃ 那条不达标 → 47/48，并写回快照
    unseal_task(test_db, task)
    result = summarize_assessment(test_db, task.id)
    assert result.qualified_count == 47
    test_db.expire_all()
    hot = test_db.scalar(
        select(Reading).where(
            Reading.assess_id == task.id,
            Reading.temp_value == Decimal("30.00"),
        )
    )
    assert hot.is_qualified is False
    assert hot.in_business_hour is True

    # 改回供热季后再次汇总：同一温度重新达标 → 48/48（反向自愈）
    update_month_task(
        test_db, task, "2026-11", ["2026-11-05", "2026-11-15", "2026-11-25"], season="heating"
    )
    unseal_task(test_db, task)
    result = summarize_assessment(test_db, task.id)
    assert result.qualified_count == 48
