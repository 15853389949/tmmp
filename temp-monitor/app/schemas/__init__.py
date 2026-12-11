"""Pydantic 请求/响应模型层。"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class ReadingIn(BaseModel):
    point_no: str = Field(description="测点编号 T01-T14 / G01-G02")
    measure_time: datetime = Field(description="测温时间")
    measure_seq: int = Field(ge=1, le=3, description="本月第几次测温")
    temp_value: str | None = Field(default=None, description="温度值（空间测点必填）")
    compliance: str | None = Field(default=None, description="符合/异常（供回水测点必填）")
    assess_id: int | None = Field(default=None, description="关联考核任务ID")


class BatchReadingIn(BaseModel):
    assess_id: int
    readings: list[ReadingIn]


class ReadingOut(BaseModel):
    id: int
    point_no: str = ""
    measure_time: datetime
    measure_seq: int | None
    temp_value: Decimal | None
    compliance: str | None
    is_qualified: bool | None
    in_business_hour: bool

    model_config = {"from_attributes": True}


class TaskCreateIn(BaseModel):
    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", description="结算月份 YYYY-MM（服务期结束月）")
    measure_dates: list[str] = Field(description="3 次测温日期 YYYY-MM-DD（固定 3 次，须落在服务期内）")
    season: str = Field(pattern="^(heating|cooling)$", description="供能季，创建时人工指定")
    service_start: str = Field(description="服务期开始日 YYYY-MM-DD")
    service_end: str = Field(description="服务期结束日 YYYY-MM-DD")


class TaskLockIn(BaseModel):
    """任务签字锁定请求：签字件扫描件附件 ID（可选）。"""
    sign_file_id: int | None = None


class TaskUnsealIn(BaseModel):
    """任务解封请求：必须说明原因，写入审计日志。"""
    reason: str = Field(min_length=1, max_length=500, description="解封原因")


class TaskOut(BaseModel):
    id: int
    month: str
    season: str
    service_start: date | None = None
    service_end: date | None = None
    measure_dates: object
    qualified_count: int
    total_count: int
    pass_rate: Decimal
    status: str

    model_config = {"from_attributes": True}


class DeductionOut(BaseModel):
    id: int
    assess_id: int
    item_no: int
    subject: str
    amount: Decimal
    note: str
    attachment_id: int | None = None
    attachment_name: str | None = None

    model_config = {"from_attributes": True}


class SystemConfigOut(BaseModel):
    config_key: str
    config_value: str
    version_no: int
    effective_date: date
    remark: str | None = None


class SystemConfigIn(BaseModel):
    value: str = Field(min_length=1, max_length=256)
    remark: str | None = Field(default=None, max_length=300)


class SettlementChangeIn(BaseModel):
    reason: str = Field(min_length=1, max_length=500, description="变更原因")


class SettlementChangeOut(BaseModel):
    id: int
    kind: str
    settlement_id: int
    task_id: int | None
    reason: str
    before_snapshot: dict
    after_snapshot: dict | None = None
    created_by: str | None = None
    created_at: datetime | None = None

    model_config = {"from_attributes": True}


class RoundProgress(BaseModel):
    measure_seq: int
    valid_count: int
    expected_count: int = 16
    completed: bool
    missing_points: list[str] = []


class TaskProgressOut(BaseModel):
    task_id: int
    month: str
    total_valid: int
    total_expected: int = 48
    all_completed: bool
    can_summarize: bool
    rounds: list[RoundProgress]


# ---------- 平台监测（仅作参考/佐证，不进考核） ----------


class MonitorMappingIn(BaseModel):
    match_key: str = Field(min_length=1, description="房间名称原文或定位键如 B1-W")
    point_no: str = Field(min_length=1, description="目标测点编号")
    enabled: bool = Field(default=True)


class MonitorMappingOut(BaseModel):
    id: int
    match_key: str
    point_no: str
    source: str
    enabled: bool

    model_config = {"from_attributes": True}


class MonitorBatchOut(BaseModel):
    id: int
    file_name: str
    total_rows: int
    mapped_rows: int
    unmapped_rows: int
    error_rows: int
    mode: str
    created_by: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class MonitorReadingOut(BaseModel):
    id: int
    batch_id: int
    point_id: int | None
    point_no: str = ""
    room_name: str
    temp_value: Decimal | None
    heat_status: str | None
    collect_time: datetime
    source_file: str
    is_mapped: bool

    model_config = {"from_attributes": True}


class MonitorMapIn(BaseModel):
    point_no: str = Field(min_length=1, description="人工指定测点编号")
