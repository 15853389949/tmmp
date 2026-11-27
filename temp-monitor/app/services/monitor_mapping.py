"""平台房间名称 → 本地测点映射服务。

规则（设计文档第三章）：
1. 精确映射：整段房间名称命中 biz_monitor_mapping.match_key（人工 manual 优先）；
2. 定位键映射：从房间名称解析"楼层+东西方位"生成定位键（如 B1-W、6F-E），再查映射；
3. 未命中返回 None，由导入服务归入待映射列表，不静默丢弃。

映射优先级：manual > auto（同一定位键若有人工映射则覆盖自动生成）。
"""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import MonitorMapping, Point


def parse_location_key(room_name: str) -> str | None:
    """从房间名称解析定位键（B1-E / 6F-W 等），无法解析返回 None。

    示例：
      1-1-负1层西牙刷 → B1-W
      1-1-2层东HOPESHOW → 2F-E
      1-1-6层西羽绒服柱子 → 6F-W
    """
    if not room_name:
        return None
    text = str(room_name).strip()

    floor: str | None = None
    if re.search(r"(负\s*1\s*层|地下\s*1\s*层|B1)", text, re.IGNORECASE):
        floor = "B1"
    else:
        m = re.search(r"(?<!\d)([1-6])\s*层", text)
        if m:
            floor = f"{m.group(1)}F"
        else:
            m = re.search(r"(?<!\d)([1-6])F", text, re.IGNORECASE)
            if m:
                floor = f"{m.group(1)}F"
    if floor is None:
        return None

    # 方位：房间名称中的中文"东/西"（商铺名可能含 E/W 字母，不据此判断）
    east = "东" in text
    west = "西" in text
    if east and not west:
        direction = "E"
    elif west and not east:
        direction = "W"
    else:
        return None
    return f"{floor}-{direction}"


def resolve(db: Session, room_name: str) -> tuple[str | None, str | None]:
    """解析房间名称，返回 (point_no 或 None, 命中的 match_key 或 None)。

    查找顺序：
    1. 房间名称整段精确匹配（人工优先）；
    2. 定位键匹配（人工优先）；
    3. 未命中返回 (None, 定位键或 None)。
    """
    if not room_name:
        return None, None
    text = str(room_name).strip()

    point_no = _lookup(db, text)
    if point_no:
        return point_no, text

    key = parse_location_key(text)
    if key:
        point_no = _lookup(db, key)
        if point_no:
            return point_no, key
        return None, key
    return None, None


def _lookup(db: Session, match_key: str) -> str | None:
    """按 match_key 查启用的映射，manual 优先于 auto。"""
    rows = db.scalars(
        select(MonitorMapping).where(
            MonitorMapping.match_key == match_key,
            MonitorMapping.enabled.is_(True),
            MonitorMapping.is_deleted.is_(False),
        )
    ).all()
    if not rows:
        return None
    rows.sort(key=lambda m: (m.source != "manual", m.id))
    return rows[0].point_no


def point_no_exists(db: Session, point_no: str) -> bool:
    """校验映射目标测点是否存在且未删除。"""
    return (
        db.scalar(
            select(Point).where(
                Point.point_no == point_no,
                Point.is_deleted.is_(False),
            )
        )
        is not None
    )
