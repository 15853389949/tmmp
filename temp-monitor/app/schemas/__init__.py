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
    origin: str = "file"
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


class MonitorTrendPointOut(BaseModel):
    bucket_time: datetime
    bucket_end: datetime
    avg_temp: Decimal
    min_temp: Decimal
    max_temp: Decimal
    sample_count: int

    model_config = {"from_attributes": True}


class MonitorTrendOut(BaseModel):
    point_no: str
    bucket_minutes: int
    range_start: datetime | None = None
    range_end: datetime | None = None
    total_rows: int
    points: list[MonitorTrendPointOut]

    model_config = {"from_attributes": True}


class MonitorMapIn(BaseModel):
    point_no: str = Field(min_length=1, description="人工指定测点编号")


# ---------- 平台检查（独立参考资料，不进考核结算） ----------


class PlatformImportCheckOut(BaseModel):
    batch_id: int
    file_name: str
    total_rows: int
    total_slots: int
    complete_slots: int
    incomplete_slots: int
    point_count: int
    qualified_rows: int
    unqualified_rows: int
    start_time: datetime | None = None
    end_time: datetime | None = None
    issue_count: int = 0
    message: str = "导入文件已解析，天数与完整性不构成导入失败条件"


class PlatformSlotOut(BaseModel):
    slot_time: datetime
    point_count: int
    is_complete: bool
    source_file: str | None = None

    model_config = {"from_attributes": True}


class PlatformCheckPointOut(BaseModel):
    id: int
    slot_id: int
    point_no: str
    point_type: str
    room_name: str | None = None
    collect_time: datetime
    temp_value: Decimal | None = None
    is_qualified: bool
    evidence_source: str
    evidence_note: str | None = None

    model_config = {"from_attributes": True}


class PlatformCheckSlotDetailOut(BaseModel):
    id: int
    slot_time: datetime
    is_complete: bool
    points: list[PlatformCheckPointOut]

    model_config = {"from_attributes": True}


class PlatformCheckSheetOut(BaseModel):
    id: int
    source: str
    season: str
    business_start: str
    business_end: str
    slot_count: int
    total_count: int
    qualified_count: int
    pass_rate: Decimal
    deduct_rate: Decimal
    needs_rectification: bool
    is_formal: bool
    status: str
    note: str | None = None
    reused: bool = False
    created_at: datetime

    model_config = {"from_attributes": True}


class PlatformCheckSheetDetailOut(PlatformCheckSheetOut):
    slots: list[PlatformCheckSlotDetailOut] = []


class PlatformImportCheckIn(BaseModel):
    season: str | None = Field(default=None, description="无法从月度考核唯一判断时必填")


class PlatformCheckSheetIn(BaseModel):
    source_batch_id: int
    slot_times: list[datetime] = Field(min_length=3, max_length=3, description="必须选择3个真实存在的完整时点")
    season: str | None = Field(default=None, description="无法从月度考核唯一判断时必填")
    note: str | None = Field(default=None, max_length=500)
    allow_conflict: bool = Field(default=False, description="证据冲突时是否仍生成新检查单")


class PlatformCredentialIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=200)


class PlatformCredentialOut(BaseModel):
    id: int
    username: str
    is_enabled: bool
    last_verified_at: datetime | None = None

    model_config = {"from_attributes": True}


class PlatformOnlineCaptureIn(BaseModel):
    requested_time: datetime = Field(description="选择的营业时点，日期+时间")
    season: str | None = Field(default=None, pattern="^(heating|cooling)$")
    captcha: str | None = Field(default=None, description="自动识别失败时由管理员输入")


class PlatformOnlineCaptureOut(BaseModel):
    capture_id: int
    status: str
    message: str
    sheet_id: int | None = None
    actual_time: datetime | None = None
    captcha_image: str | None = None


class PlatformOnlineCheckSheetIn(BaseModel):
    capture_ids: list[int] = Field(min_length=3, max_length=3, description="必须选择3次在线读取记录")
    season: str | None = Field(default=None, pattern="^(heating|cooling)$")
    note: str | None = Field(default=None, max_length=500)
    allow_conflict: bool = Field(default=False, description="证据冲突时是否仍生成新检查单")
