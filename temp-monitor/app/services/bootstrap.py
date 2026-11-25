"""首次启动初始化：本地演示账号与默认系统配置。"""
from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.rules import UserRole
from app.core.security import hash_password
from app.models import SysConfig, User


def _ensure_user(db: Session, username: str, role: str, real_name: str, password: str) -> None:
    if db.query(User).filter(User.username == username).first():
        return
    db.add(
        User(
            username=username,
            password_hash=hash_password(password),
            real_name=real_name,
            role=role,
            status=1,
            created_by="system",
        )
    )


def ensure_defaults(db: Session) -> None:
    """幂等初始化：账号与 sys_config 默认值。"""
    settings = get_settings()
    _ensure_user(db, "admin", UserRole.ADMIN.value, "系统管理员", settings.init_admin_password)
    _ensure_user(db, "party_a", UserRole.PARTY_A.value, "甲方（用能方）", settings.init_party_a_password)
    _ensure_user(db, "party_b", UserRole.PARTY_B.value, "乙方（供能服务商）", settings.init_party_b_password)

    defaults = {
        "base_service_fee": "205000.00",
        "loss_rate": "0.06",
        "invoice_tax_rate": "0.09",
        "total_points": "16",
        "measure_times_per_month": "3",
        "temp_heating_low": "18",
        "temp_heating_high": "",     # 供热 18℃及以上，上限不限
        "temp_cooling_low": "",      # 供冷 28℃及以下，下限不限
        "temp_cooling_high": "28",
        "business_heating_start": "08:00",
        "business_heating_end": "21:30",
        "business_cooling_start": "08:00",
        "business_cooling_end": "22:00",
    }
    today = date.today()
    for key, value in defaults.items():
        exists = (
            db.query(SysConfig)
            .filter(SysConfig.config_key == key, SysConfig.is_deleted.is_(False))
            .first()
        )
        if exists is None:
            db.add(
                SysConfig(
                    config_key=key,
                    config_value=value,
                    version_no=1,
                    effective_date=today,
                    remark="系统默认（BR 规则固化，变更需审批）",
                    created_by="system",
                )
            )
    db.commit()
