"""应用配置：从环境变量读取，提供合理默认值便于本地开发。"""
from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # 服务
    app_name: str = "温度监测管理平台"
    debug: bool = False
    api_prefix: str = "/api/v1"

    # 数据库（本地默认 SQLite，便于无 MySQL 环境开发与测试；生产切换 MySQL）
    database_url: str = "sqlite:///./temp_monitor.db"

    # JWT
    secret_key: str = "change-me-in-production"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 480

    # 本地附件存储（本项目仅本地运行，不使用对象存储）
    storage_dir: str = "./storage"

    # 初始化账号（首次启动写入，密码可通过环境变量覆盖）
    init_admin_password: str = "admin123"
    init_party_a_password: str = "partyA123"
    init_party_b_password: str = "partyB123"


@lru_cache
def get_settings() -> Settings:
    return Settings()
