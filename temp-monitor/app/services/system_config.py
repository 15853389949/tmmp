"""系统参数读取与版本化维护。"""
from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.rules import DEFAULT_PROJECT_NAME, DEFAULT_SERVICE_UNIT
from app.models import SysConfig

PROJECT_NAME_KEY = "project_name"
SERVICE_UNIT_KEY = "service_unit"
DEFAULTS = {
    PROJECT_NAME_KEY: DEFAULT_PROJECT_NAME,
    SERVICE_UNIT_KEY: DEFAULT_SERVICE_UNIT,
}


def current_config(db: Session, key: str) -> SysConfig | None:
    return db.scalar(
        select(SysConfig)
        .where(SysConfig.config_key == key, SysConfig.is_deleted.is_(False))
        .order_by(SysConfig.version_no.desc(), SysConfig.id.desc())
        .limit(1)
    )


def current_value(db: Session, key: str) -> str:
    row = current_config(db, key)
    return row.config_value if row is not None else DEFAULTS.get(key, "")


def document_snapshot(db: Session) -> dict[str, str | int | None]:
    project = current_config(db, PROJECT_NAME_KEY)
    unit = current_config(db, SERVICE_UNIT_KEY)
    return {
        "project_name": project.config_value if project else DEFAULT_PROJECT_NAME,
        "service_unit": unit.config_value if unit else DEFAULT_SERVICE_UNIT,
        "config_version_no": max(
            project.version_no if project else 1,
            unit.version_no if unit else 1,
        ),
    }


def update_config_value(db: Session, key: str, value: str, operator: str, remark: str | None = None) -> SysConfig:
    """新增一个版本并软删除旧版本，保持历史快照可追溯。"""
    if key not in DEFAULTS:
        raise ValueError("不支持的系统参数")
    value = value.strip()
    if not value:
        raise ValueError("参数值不能为空")
    if len(value) > 256:
        raise ValueError("参数值不能超过 256 个字符")

    previous = current_config(db, key)
    version = (previous.version_no + 1) if previous else 1
    if previous is not None:
        previous.is_deleted = True
        previous.updated_by = operator
    row = SysConfig(
        config_key=key,
        config_value=value,
        version_no=version,
        effective_date=date.today(),
        remark=remark or "管理员修改",
        created_by=operator,
        updated_by=operator,
    )
    db.add(row)
    db.flush()
    return row
