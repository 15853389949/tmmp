"""考核服务层单元测试：任务生成、测温判定、汇总、双轨比对。"""
from datetime import date, datetime
from decimal import Decimal

import pytest

from app.core.calculator import judge_qualified, in_business_hours
from app.core.rules import PointType, Season
from app.services.assessment import (
    create_month_task, derive_service_period, record_reading, summarize_assessment,
)


def test_service_period_default():
    assert derive_service_period("2026-12") == (__import__("datetime").date(2026, 11, 15), __import__("datetime").date(2026, 12, 14))
    assert derive_service_period("2026-01") == (__import__("datetime").date(2025, 12, 15), __import__("datetime").date(2026, 1, 14))


def test_business_hours_and_judgement():
    # 供热季 8:00-21:30，18℃及以上（单边界）
    assert in_business_hours(datetime(2026, 11, 5, 10, 0).time(), Season.HEATING)
    assert not in_business_hours(datetime(2026, 11, 5, 23, 0).time(), Season.HEATING)
    assert judge_qualified(PointType.SPATIAL, Season.HEATING, datetime(2026, 11, 5, 10, 0).time(), Decimal("20"))
    assert judge_qualified(PointType.SPATIAL, Season.HEATING, datetime(2026, 11, 5, 10, 0).time(), Decimal("23"))
    assert not judge_qualified(PointType.SPATIAL, Season.HEATING, datetime(2026, 11, 5, 10, 0).time(), Decimal("17.9"))
    assert judge_qualified(PointType.WATER, Season.HEATING, datetime(2026, 11, 5, 10, 0).time(), compliance="符合")
    assert not judge_qualified(PointType.WATER, Season.HEATING, datetime(2026, 11, 5, 10, 0).time(), compliance="异常")


def test_record_and_summarize(test_db, seeded_points):
    task = create_month_task(
        test_db, "2026-11", ["2026-11-05", "2026-11-15", "2026-11-25"], season="heating",
        service_start=date(2026, 11, 1), service_end=date(2026, 11, 30),
    )
    from app.models import AssessmentItem

    assert test_db.query(AssessmentItem).filter_by(assess_id=task.id).count() == 48

    nos = [f"T{i:02d}" for i in range(1, 15)] + ["G01", "G02"]
    for seq, day in enumerate([5, 15, 25], start=1):
        for i, no in enumerate(nos, start=1):
            is_water = i > 14
            payload = dict(
                point_no=no,
                measure_time=datetime(2026, 11, day, 10, 0),
                measure_seq=seq,
                season="heating",
                assess_id=task.id,
            )
            if is_water:
                payload["compliance"] = "符合"
            else:
                payload["temp_value"] = Decimal("15") if (seq == 1 and i <= 3) else Decimal("19")
            record_reading(test_db, **payload)

    result = summarize_assessment(test_db, task.id)
    assert result.qualified_count == 45
    assert result.pass_rate == Decimal("0.937500")
