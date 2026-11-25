"""考核任务服务：月度任务生成、测温录入、48 次明细汇总。

核心口径（BR-01/02/05/06/07/08）：
- 每月固定 3 次测温，16 测点（空间 T01-T14 + 机房供回水 G01/G02）= 48 次；
- 所有测温数据来自人工录入/导入；
- 仅营业时段内的数据参与达标判定。
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.calculator import judge_qualified
from app.core.rules import (
    MEASURE_TIMES_PER_MONTH,
    PointType,
    Season,
    TOTAL_POINTS,
)
from app.models import Assessment, AssessmentItem, Point, Reading


def _season_for_month(month: str) -> str:
    """供冷季 4-10 月，供热季 11-3 月（样表口径，可配置化）。"""
    m = int(month.split("-")[1])
    return Season.COOLING.value if 4 <= m <= 10 else Season.HEATING.value


def month_bounds(month: str) -> tuple[date, date]:
    y, m = map(int, month.split("-"))
    start = date(y, m, 1)
    end = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
    return start, end


def create_month_task(db: Session, month: str, measure_dates: list[str]) -> Assessment:
    """创建/重置月度考核任务与 48 条明细骨架。"""
    if len(measure_dates) != MEASURE_TIMES_PER_MONTH:
        raise ValueError(f"每月测温次数固定 {MEASURE_TIMES_PER_MONTH} 次")

    existing = db.scalar(select(Assessment).where(Assessment.month == month))
    if existing:
        db.delete(existing)
        db.flush()

    points = db.scalars(
        select(Point).where(Point.is_deleted.is_(False)).order_by(Point.point_no)
    ).all()
    if len(points) != TOTAL_POINTS:
        raise ValueError(f"测点应为 {TOTAL_POINTS} 处（T01-T14 + G01/G02），当前 {len(points)} 处")

    task = Assessment(
        month=month,
        season=_season_for_month(month),
        measure_dates=[date.fromisoformat(d).isoformat() for d in measure_dates],
        qualified_count=0,
        total_count=TOTAL_POINTS * MEASURE_TIMES_PER_MONTH,
        pass_rate=Decimal("0"),
        status="进行中",
    )
    db.add(task)
    db.flush()

    for point in points:
        for seq in range(1, MEASURE_TIMES_PER_MONTH + 1):
            db.add(
                AssessmentItem(
                    assess_id=task.id,
                    point_id=point.id,
                    measure_seq=seq,
                    is_qualified=False,
                    judge_basis="温度" if point.point_type == PointType.SPATIAL.value else "符合性",
                )
            )
    db.commit()
    db.refresh(task)
    return task


def record_reading(
    db: Session,
    *,
    point_no: str,
    measure_time: datetime,
    measure_seq: int,
    season: str,
    temp_value: Decimal | None = None,
    compliance: str | None = None,
    assess_id: int | None = None,
    extra: dict | None = None,
) -> Reading:
    """录入一条测温记录并即时判定达标（仅营业时段内参与判定）。"""
    point = db.scalar(select(Point).where(Point.point_no == point_no, Point.is_deleted.is_(False)))
    if point is None:
        raise ValueError(f"测点 {point_no} 不存在")

    qualified = judge_qualified(
        point_type=PointType(point.point_type),
        season=Season(season),
        measure_time=measure_time.time(),
        temp_value=temp_value,
        compliance=compliance,
    )
    in_business = qualified or _in_business(measure_time, season)

    reading = Reading(
        point_id=point.id,
        assess_id=assess_id,
        measure_time=measure_time,
        measure_seq=measure_seq,
        temp_value=temp_value,
        compliance=compliance,
        is_qualified=qualified if in_business else None,
        in_business_hour=in_business,
        season=season,
        extra=extra,
    )
    db.add(reading)
    db.commit()
    db.refresh(reading)
    return reading


def _in_business(measure_time: datetime, season: str) -> bool:
    from app.core.calculator import in_business_hours

    return in_business_hours(measure_time.time(), Season(season))


def summarize_assessment(db: Session, assess_id: int) -> Assessment:
    """按录入测温重算 48 条明细与达标率，写入考核任务。"""
    from app.core.calculator import calc_pass_rate

    task = db.get(Assessment, assess_id)
    if task is None:
        raise ValueError("考核任务不存在")

    readings = db.scalars(
        select(Reading).where(
            Reading.assess_id == assess_id,
            Reading.is_deleted.is_(False),
            Reading.in_business_hour.is_(True),
        )
    ).all()
    readings_map = {(r.point_id, r.measure_seq): r for r in readings}

    items = db.scalars(
        select(AssessmentItem).where(AssessmentItem.assess_id == assess_id)
    ).all()
    qualified = 0
    for item in items:
        reading = readings_map.get((item.point_id, item.measure_seq))
        item.is_qualified = bool(reading and reading.is_qualified)
        item.manual_reading_id = reading.id if reading else None
        if item.is_qualified:
            qualified += 1

    task.qualified_count = qualified
    task.total_count = len(items)
    task.pass_rate = calc_pass_rate(qualified)
    if task.status == "进行中":
        task.status = "待签字"
    db.commit()
    db.refresh(task)
    return task
