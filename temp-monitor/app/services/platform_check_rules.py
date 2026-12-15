"""平台检查专用判定规则。

与 app/core/rules.py 的人工考核规则隔离：仅营业时段按用户确认的
冬季 9:00-21:00 / 夏季 9:00-22:00 执行，温度阈值沿用项目现有标准。
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from decimal import Decimal

from app.core.rules import Season


@dataclass(frozen=True)
class PlatformSeasonStandard:
    season: Season
    business_start: time
    business_end: time
    temp_low: Decimal | None
    temp_high: Decimal | None


PLATFORM_STANDARDS: dict[Season, PlatformSeasonStandard] = {
    Season.HEATING: PlatformSeasonStandard(
        season=Season.HEATING,
        business_start=time(9, 0),
        business_end=time(21, 0),
        temp_low=Decimal("18"),
        temp_high=None,
    ),
    Season.COOLING: PlatformSeasonStandard(
        season=Season.COOLING,
        business_start=time(9, 0),
        business_end=time(22, 0),
        temp_low=None,
        temp_high=Decimal("28"),
    ),
}


def parse_season(value: str | None) -> Season | None:
    if not value:
        return None
    normalized = value.strip().lower()
    if normalized in {"heating", "winter", "供热", "冬季"}:
        return Season.HEATING
    if normalized in {"cooling", "summer", "供冷", "夏季"}:
        return Season.COOLING
    raise ValueError("供能季只能是 heating/冬季 或 cooling/夏季")


def platform_in_business(moment: datetime, season: Season) -> bool:
    standard = PLATFORM_STANDARDS[season]
    return standard.business_start <= moment.time() <= standard.business_end


def platform_judge_temp(temp_value: Decimal | None, season: Season, moment: datetime) -> bool:
    """空间测点判定：必须位于平台营业时段且满足温度单边界。"""
    if temp_value is None:
        return False
    if not platform_in_business(moment, season):
        return False
    standard = PLATFORM_STANDARDS[season]
    if standard.temp_low is not None and temp_value < standard.temp_low:
        return False
    if standard.temp_high is not None and temp_value > standard.temp_high:
        return False
    return True


def standard_snapshot(season: Season) -> dict:
    standard = PLATFORM_STANDARDS[season]
    return {
        "season": season.value,
        "business_start": standard.business_start.strftime("%H:%M"),
        "business_end": standard.business_end.strftime("%H:%M"),
        "temp_low": str(standard.temp_low) if standard.temp_low is not None else None,
        "temp_high": str(standard.temp_high) if standard.temp_high is not None else None,
    }
