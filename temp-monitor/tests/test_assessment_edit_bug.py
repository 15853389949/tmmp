"""回归测试：编辑考核任务后达标率不得无故归零。

锁定两个方向：
1. 同季编辑（只改月份/日期但供能季不变）——原判定必须保留，汇总达标率不变；
2. 换季编辑——原判定被清空，但"汇总核算"会按新供能季重判并写回，可自愈。
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import select

from app.models import Reading
from app.services.assessment import (
    create_month_task,
    record_reading,
    summarize_assessment,
    update_month_task,
)


def _record_full_rounds(test_db, task_id: int, days: list[int], temp: str) -> None:
    """按指定日期录入整轮（16 测点）达标测温。"""
    nos = [f"T{i:02d}" for i in range(1, 15)] + ["G01", "G02"]
    for seq, day in enumerate(days, start=1):
        for i, no in enumerate(nos, start=1):
            payload = dict(
                point_no=no,
                measure_time=datetime(2026, 11, day, 10, 0),
                measure_seq=seq,
                season="heating",
                assess_id=task_id,
            )
            if i > 14:
                payload["compliance"] = "符合"
            else:
                payload["temp_value"] = Decimal(temp)
            record_reading(test_db, **payload)


def test_edit_same_season_keeps_pass_rate(test_db, seeded_points):
    """用户报告场景：两次全达标 66.67%，同季编辑保存后汇总不应变成 0%。"""
    task = create_month_task(
        test_db, "2026-11", ["2026-11-05", "2026-11-15", "2026-11-25"]
    )
    _record_full_rounds(test_db, task.id, [5, 15], "20")

    first = summarize_assessment(test_db, task.id)
    assert first.qualified_count == 32
    assert first.pass_rate == Decimal("0.666667")

    # 只改测温日期，供能季仍是供热季
    update_month_task(
        test_db, task, "2026-11", ["2026-11-06", "2026-11-16", "2026-11-26"]
    )
    test_db.expire_all()
    readings = test_db.scalars(
        select(Reading).where(Reading.assess_id == task.id)
    ).all()
    assert len(readings) == 32
    assert all(r.is_qualified is True for r in readings)

    second = summarize_assessment(test_db, task.id)
    assert second.qualified_count == 32
    assert second.pass_rate == first.pass_rate


def test_edit_season_change_resummarize_rejudges(test_db, seeded_points):
    """换季编辑会清空判定；但汇总按新季节重判后可自愈，且双向有效。"""
    task = create_month_task(
        test_db, "2026-11", ["2026-11-05", "2026-11-15", "2026-11-25"]
    )
    # 30℃ 在供热季达标（>=18℃）
    record_reading(
        test_db,
        point_no="T01",
        measure_time=datetime(2026, 11, 5, 10, 0),
        measure_seq=1,
        season="heating",
        temp_value=Decimal("30"),
        assess_id=task.id,
    )
    assert summarize_assessment(test_db, task.id).qualified_count == 1

    # 换到供冷季：原判定被清空
    update_month_task(
        test_db, task, "2026-06", ["2026-06-05", "2026-06-15", "2026-06-25"]
    )
    test_db.expire_all()
    reading = test_db.scalars(
        select(Reading).where(Reading.assess_id == task.id)
    ).one()
    assert reading.season == "cooling" and reading.is_qualified is None

    # 汇总按供冷季重判：30℃ > 28℃ 不达标，并写回快照
    result = summarize_assessment(test_db, task.id)
    assert result.qualified_count == 0
    test_db.expire_all()
    reading = test_db.scalars(
        select(Reading).where(Reading.assess_id == task.id)
    ).one()
    assert reading.is_qualified is False
    assert reading.in_business_hour is True

    # 改回供热季后再次汇总：同一温度重新达标（反向自愈）
    update_month_task(
        test_db, task, "2026-11", ["2026-11-05", "2026-11-15", "2026-11-25"]
    )
    result = summarize_assessment(test_db, task.id)
    assert result.qualified_count == 1
