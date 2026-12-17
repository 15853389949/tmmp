"""平台检查独立数据模型。

所有表均为新增表，不承载人工测温、月度考核与结算数据。
平台检查单仅作为甲方考核乙方服务质量的辅助参考资料。
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, CommonMixin


class PlatformCheckSheet(Base, CommonMixin):
    """平台检查单：固定3个时点、48次判定，独立于考核与结算。"""

    __tablename__ = "biz_platform_check_sheet"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    source: Mapped[str] = mapped_column(String(16), comment="import 导入 / online 在线读取")
    season: Mapped[str] = mapped_column(String(16), comment="heating 供热 / cooling 供冷")
    season_source: Mapped[str] = mapped_column(String(32), comment="季节判断来源")
    business_start: Mapped[str] = mapped_column(String(5))
    business_end: Mapped[str] = mapped_column(String(5))
    temp_low: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    temp_high: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    slot_count: Mapped[int] = mapped_column(Integer, default=3)
    total_count: Mapped[int] = mapped_column(Integer, default=48)
    qualified_count: Mapped[int] = mapped_column(Integer, default=0)
    pass_rate: Mapped[Decimal] = mapped_column(Numeric(8, 6), default=0)
    deduct_rate: Mapped[Decimal] = mapped_column(Numeric(8, 4), default=0)
    needs_rectification: Mapped[bool] = mapped_column(Boolean, default=False)
    is_formal: Mapped[bool] = mapped_column(Boolean, default=True, comment="供冷季未补G01/G02时为False")
    status: Mapped[str] = mapped_column(String(16), default="final", comment="final / provisional")
    source_batch_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    evidence_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    rule_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class PlatformCheckSlot(Base, CommonMixin):
    """检查单选择的精确时间截面。"""

    __tablename__ = "biz_platform_check_slot"
    __table_args__ = (
        UniqueConstraint("sheet_id", "slot_time", name="uq_platform_check_sheet_time"),
        Index("ix_platform_check_slot_time", "slot_time"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    sheet_id: Mapped[int] = mapped_column(ForeignKey("biz_platform_check_sheet.id"), index=True)
    slot_time: Mapped[datetime] = mapped_column(DateTime)
    source_file: Mapped[str | None] = mapped_column(String(200), nullable=True)
    point_count: Mapped[int] = mapped_column(Integer, default=0)
    is_complete: Mapped[bool] = mapped_column(Boolean, default=True)


class PlatformCheckPoint(Base, CommonMixin):
    """检查单逐点明细。每条都保留证据来源，默认合格不得伪造温度。"""

    __tablename__ = "biz_platform_check_point"
    __table_args__ = (
        UniqueConstraint("sheet_id", "slot_id", "point_no", name="uq_platform_check_point"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    sheet_id: Mapped[int] = mapped_column(ForeignKey("biz_platform_check_sheet.id"), index=True)
    slot_id: Mapped[int] = mapped_column(ForeignKey("biz_platform_check_slot.id"), index=True)
    point_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    point_no: Mapped[str] = mapped_column(String(16))
    point_type: Mapped[str] = mapped_column(String(16))
    room_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    collect_time: Mapped[datetime] = mapped_column(DateTime)
    temp_value: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    heat_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_qualified: Mapped[bool] = mapped_column(Boolean)
    evidence_source: Mapped[str] = mapped_column(
        String(24), comment="platform 平台真实数据 / default_qualified 默认合格"
    )
    evidence_note: Mapped[str | None] = mapped_column(String(200), nullable=True)
    source_reading_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class PlatformCheckIssue(Base, CommonMixin):
    """全量导入检查发现的完整性或异常问题，不影响导入成功。"""

    __tablename__ = "biz_platform_check_issue"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    batch_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    sheet_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    issue_type: Mapped[str] = mapped_column(String(32), comment="missing_point/duplicate/invalid_temp等")
    severity: Mapped[str] = mapped_column(String(16), default="warning")
    slot_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    point_no: Mapped[str | None] = mapped_column(String(16), nullable=True)
    room_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    message: Mapped[str] = mapped_column(String(300))
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class PlatformCredential(Base, CommonMixin):
    """管理员配置的乙方平台凭据，密码仅保存 Fernet 密文。"""

    __tablename__ = "sys_platform_credential"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64))
    password_encrypted: Mapped[str] = mapped_column(String(500))
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class PlatformOnlineCapture(Base, CommonMixin):
    """在线读取批次，记录请求时点、实际匹配时点与处理结果。"""

    __tablename__ = "biz_platform_online_capture"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    credential_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    batch_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    requested_time: Mapped[datetime] = mapped_column(DateTime, index=True)
    actual_time: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="pending", comment="success/captcha_required/failed")
    captcha_mode: Mapped[str] = mapped_column(String(16), default="auto")
    message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    raw_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    sheet_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
