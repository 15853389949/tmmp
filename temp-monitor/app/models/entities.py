"""核心业务实体 ORM 模型。

对应开发文档第四章（三）核心表结构。数据全部来自人工录入/导入，无自动采集表。
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean, CHAR, Date, DateTime, ForeignKey, Integer, JSON, Numeric, String, Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, CommonMixin


class Point(Base, CommonMixin):
    """测点台账（空间 T01-T14 + 机房供回水 G01/G02）。"""
    __tablename__ = "biz_point"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    point_no: Mapped[str] = mapped_column(String(16), unique=True, index=True, comment="空间T01-T14/机房G01-G02")
    floor: Mapped[str] = mapped_column(String(8), comment="楼层 B1/1F-6F")
    location: Mapped[str] = mapped_column(String(200), comment="具体位置")
    point_type: Mapped[str] = mapped_column(String(16), comment="spatial/water")
    device_no: Mapped[str | None] = mapped_column(String(64), nullable=True, comment="传感器设备编号")
    map_mark: Mapped[str | None] = mapped_column(String(32), nullable=True, comment="平面图标注号")
    status: Mapped[int] = mapped_column(Integer, default=1, comment="1启用 2停用")

    versions: Mapped[list["PointVersion"]] = relationship(back_populates="point")


class PointVersion(Base, CommonMixin):
    """测点版本：新增/移位/撤销留痕。"""
    __tablename__ = "biz_point_version"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    point_id: Mapped[int] = mapped_column(ForeignKey("biz_point.id"), index=True)
    version_no: Mapped[int] = mapped_column(Integer)
    effective_date: Mapped[date] = mapped_column(Date)
    change_type: Mapped[str] = mapped_column(String(16), comment="新增/移位/撤销")
    change_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    sign_file_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="签字件附件ID")
    review_quarter: Mapped[str | None] = mapped_column(String(8), nullable=True, comment="季度复核标识")

    point: Mapped[Point] = relationship(back_populates="versions")


class Reading(Base, CommonMixin):
    """测温记录（全部人工录入/导入，BR-06）。"""
    __tablename__ = "biz_reading"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    point_id: Mapped[int] = mapped_column(ForeignKey("biz_point.id"), index=True)
    assess_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    measure_time: Mapped[datetime] = mapped_column(DateTime, index=True)
    measure_seq: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="第1-3次")
    temp_value: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    compliance: Mapped[str | None] = mapped_column(String(8), nullable=True, comment="符合/异常")
    is_qualified: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    in_business_hour: Mapped[bool] = mapped_column(Boolean, default=True, comment="营业时段内")
    season: Mapped[str] = mapped_column(String(16), comment="heating/cooling")
    sign_file_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    extra: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class Assessment(Base, CommonMixin):
    """月度考核任务（BR-08：总次数固定48）。"""
    __tablename__ = "biz_assessment"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    month: Mapped[str] = mapped_column(CHAR(7), unique=True, index=True, comment="服务期结束月 YYYY-MM")
    season: Mapped[str] = mapped_column(String(16), comment="供热/供冷，创建时人工指定")
    service_start: Mapped[date | None] = mapped_column(
        Date, nullable=True, comment="服务期开始日（默认考核月上月15日，可调整）"
    )
    service_end: Mapped[date | None] = mapped_column(
        Date, nullable=True, comment="服务期结束日（默认考核月14日，可调整）"
    )
    measure_dates: Mapped[dict] = mapped_column(JSON, comment="3次测温日期（须落在服务期内）")
    qualified_count: Mapped[int] = mapped_column(Integer, default=0)
    total_count: Mapped[int] = mapped_column(Integer, default=48)
    pass_rate: Mapped[Decimal] = mapped_column(Numeric(8, 6), default=0)
    status: Mapped[str] = mapped_column(String(16), default="进行中", comment="进行中/待签字/已锁定")
    sign_file_id: Mapped[int | None] = mapped_column(Integer, nullable=True)


class AssessmentItem(Base, CommonMixin):
    """考核明细：48条/任务。"""
    __tablename__ = "biz_assessment_item"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    assess_id: Mapped[int] = mapped_column(ForeignKey("biz_assessment.id"), index=True)
    point_id: Mapped[int] = mapped_column(ForeignKey("biz_point.id"), index=True)
    measure_seq: Mapped[int] = mapped_column(Integer, comment="1-3")
    manual_reading_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_qualified: Mapped[bool] = mapped_column(Boolean)
    judge_basis: Mapped[str] = mapped_column(String(16), comment="温度/符合性")


class AssessmentDeduction(Base, CommonMixin):
    """考核任务内的其他扣减明细（每笔必须附凭据）。"""

    __tablename__ = "biz_assessment_deduction"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    assess_id: Mapped[int] = mapped_column(ForeignKey("biz_assessment.id"), index=True)
    item_no: Mapped[int] = mapped_column(Integer, default=1, comment="任务内序号")
    subject: Mapped[str] = mapped_column(String(200), comment="扣减事项")
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), comment="扣减金额（正数）")
    note: Mapped[str] = mapped_column(Text, comment="扣减说明")
    attachment_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="凭据附件ID")


class ServiceSettlement(Base, CommonMixin):
    """服务费结算（BR-09/BR-12/BR-13）。"""
    __tablename__ = "biz_service_settlement"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    month: Mapped[str] = mapped_column(CHAR(7), unique=True, index=True)
    assess_id: Mapped[int] = mapped_column(ForeignKey("biz_assessment.id"))
    pass_rate: Mapped[Decimal] = mapped_column(Numeric(8, 6))
    deduct_rate: Mapped[Decimal] = mapped_column(Numeric(5, 4))
    base_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    deduct_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    other_deduct_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=0)
    other_deduct_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    payable_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    project_name: Mapped[str | None] = mapped_column(String(200), nullable=True, comment="生成时项目名称快照")
    service_unit: Mapped[str | None] = mapped_column(String(200), nullable=True, comment="生成时服务单位快照")
    config_version_no: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="参数快照版本")
    invoice_file_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sign_file_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="待确认")


class PowerSettlement(Base, CommonMixin):
    """转供电费结算（BR-15~BR-18）。"""
    __tablename__ = "biz_power_settlement"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    month: Mapped[str] = mapped_column(CHAR(7), unique=True, index=True)
    party_a_price: Mapped[Decimal] = mapped_column(Numeric(10, 4))
    bill_no: Mapped[str] = mapped_column(String(64))
    bill_file_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    loss_rate: Mapped[Decimal] = mapped_column(Numeric(5, 4), default=Decimal("0.06"))
    start_reading: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    end_reading: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    multiplier: Mapped[Decimal] = mapped_column(Numeric(8, 4))
    power_usage: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    party_b_price: Mapped[Decimal] = mapped_column(Numeric(10, 6))
    payable_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    sign_file_id: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="线下签字扫描件附件ID")
    status: Mapped[str] = mapped_column(String(16), default="待确认")


class SettlementChange(Base, CommonMixin):
    """结算单受控变更记录：保存变更前后的业务快照，记录只追加不物理删除。"""

    __tablename__ = "biz_settlement_change"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(16), comment="service/power")
    settlement_id: Mapped[int] = mapped_column(Integer, index=True)
    task_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    reason: Mapped[str] = mapped_column(Text, comment="变更原因")
    before_snapshot: Mapped[dict] = mapped_column(JSON)
    after_snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class SysConfig(Base, CommonMixin):
    """配置参数：带版本与生效日期（防跨期重算）。"""
    __tablename__ = "sys_config"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    config_key: Mapped[str] = mapped_column(String(64), index=True)
    config_value: Mapped[str] = mapped_column(String(256))
    version_no: Mapped[int] = mapped_column(Integer)
    effective_date: Mapped[date] = mapped_column(Date)
    remark: Mapped[str | None] = mapped_column(String(300), nullable=True)


class AuditLog(Base):
    """审计日志：只追加不删除。"""
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    operator: Mapped[str] = mapped_column(String(64), index=True)
    operate_time: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
    object_type: Mapped[str] = mapped_column(String(32), index=True)
    object_id: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(32))
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class Attachment(Base, CommonMixin):
    """附件：签字件/发票/账单，记录哈希防替换。

    本地运行：object_key 为相对 storage 根目录的路径。
    """
    __tablename__ = "attachment"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    biz_type: Mapped[str] = mapped_column(String(32), index=True)
    biz_id: Mapped[int] = mapped_column(Integer, index=True)
    file_name: Mapped[str] = mapped_column(String(200))
    object_key: Mapped[str] = mapped_column(String(300))
    file_hash: Mapped[str] = mapped_column(String(64))
    upload_by: Mapped[str] = mapped_column(String(64))


class User(Base, CommonMixin):
    """本地账号：管理员/甲方，仅本地运行使用。"""
    __tablename__ = "sys_user"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    real_name: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(16), index=True, comment="admin/party_a")
    status: Mapped[int] = mapped_column(Integer, default=1, comment="1启用 2停用")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


# ---------------------------------------------------------------------------
# 平台监测数据：仅作人工测温的参考/佐证，与考核/结算物理隔离（见联动设计文档第四章）
# ---------------------------------------------------------------------------


class MonitorBatch(Base, CommonMixin):
    """平台监测导入批次。"""

    __tablename__ = "biz_monitor_batch"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    file_name: Mapped[str] = mapped_column(String(200))
    file_hash: Mapped[str] = mapped_column(String(64), index=True, comment="文件SHA256，防重复导入")
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    mapped_rows: Mapped[int] = mapped_column(Integer, default=0)
    unmapped_rows: Mapped[int] = mapped_column(Integer, default=0)
    error_rows: Mapped[int] = mapped_column(Integer, default=0)
    mode: Mapped[str] = mapped_column(String(16), comment="skip 跳过 / overwrite 覆盖")
    origin: Mapped[str] = mapped_column(
        String(16), default="file", server_default="file", index=True,
        comment="file 文件导入 / online 在线读取",
    )


class MonitorReading(Base, CommonMixin):
    """平台监测明细（房间名称+室内温度+供暖状态+采集时间）。"""

    __tablename__ = "biz_monitor_reading"
    __table_args__ = (
        UniqueConstraint("point_id", "collect_time", name="uq_monitor_point_time"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("biz_monitor_batch.id"), index=True)
    point_id: Mapped[int | None] = mapped_column(
        ForeignKey("biz_point.id"), index=True, nullable=True, comment="未匹配时为空"
    )
    room_name: Mapped[str] = mapped_column(String(200), comment="平台房间名称原文")
    temp_value: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    heat_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    collect_time: Mapped[datetime] = mapped_column(DateTime, index=True)
    raw_row: Mapped[dict | None] = mapped_column(JSON, nullable=True, comment="原始行数据，便于回溯")
    source_file: Mapped[str] = mapped_column(String(200))
    is_mapped: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否已成功映射测点")


class MonitorMapping(Base, CommonMixin):
    """房间名称/定位键 → 测点映射（manual 优先于 auto）。"""

    __tablename__ = "biz_monitor_mapping"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    match_key: Mapped[str] = mapped_column(String(64), unique=True, index=True, comment="房间名原文或定位键如 B1-W")
    point_no: Mapped[str] = mapped_column(String(16))
    source: Mapped[str] = mapped_column(String(16), default="auto", comment="auto 自动 / manual 人工")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
