"""数据库连接与会话管理。"""
from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import get_settings

settings = get_settings()

# SQLite 需关闭 check_same_thread 以支持 FastAPI 多线程；MySQL 无需此参数
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    pool_pre_ping=True,
    echo=settings.debug,
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db() -> Generator:
    """FastAPI 依赖：每个请求一个会话，用后关闭。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _ensure_columns() -> None:
    """幂等补齐 SQLite 旧库缺失的可空列（create_all 不会 ALTER 已存在的表）。

    仅处理本轮新增的 service_start/service_end；对已有列无副作用。
    判重唯一约束因需处理历史重复数据，不在自动迁移内，改由服务层校验。
    """
    if not settings.database_url.startswith("sqlite"):
        return
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    additions_by_table = {
        "biz_assessment": [
            ("service_start", "DATE"),
            ("service_end", "DATE"),
        ],
        "biz_service_settlement": [
            ("project_name", "VARCHAR(200)"),
            ("service_unit", "VARCHAR(200)"),
            ("config_version_no", "INTEGER"),
        ],
        "biz_platform_online_capture": [
            ("batch_id", "INTEGER"),
        ],
        "biz_platform_check_sheet": [
            ("evidence_fingerprint", "VARCHAR(64)"),
        ],
        "biz_monitor_batch": [
            ("origin", "VARCHAR(16) DEFAULT 'file'"),
        ],
    }
    with engine.begin() as conn:
        for table, additions in additions_by_table.items():
            if table not in tables:
                continue
            existing = {c["name"] for c in inspector.get_columns(table)}
            for name, coltype in additions:
                if name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {coltype}"))

        # 存量监测批次补齐来源：文件导入为 file，历史在线读取批次按文件名回填。
        if "biz_monitor_batch" in tables:
            conn.execute(
                text("UPDATE biz_monitor_batch SET origin = 'file' WHERE origin IS NULL")
            )
            conn.execute(
                text(
                    "UPDATE biz_monitor_batch SET origin = 'online' "
                    "WHERE file_name LIKE '在线读取_%'"
                )
            )

        # 存量结算单补齐参数快照，不改动金额和状态。
        if "biz_service_settlement" in tables:
            from .core.rules import DEFAULT_PROJECT_NAME, DEFAULT_SERVICE_UNIT

            conn.execute(
                text(
                    "UPDATE biz_service_settlement SET project_name = :project, "
                    "service_unit = :unit, config_version_no = 1 "
                    "WHERE project_name IS NULL OR service_unit IS NULL"
                ),
                {"project": DEFAULT_PROJECT_NAME, "unit": DEFAULT_SERVICE_UNIT},
            )


def init_db() -> None:
    """建表、幂等补列并初始化默认账号/配置。"""
    from .models import Base  # 延迟导入确保模型全部注册
    from .services.bootstrap import ensure_defaults

    Base.metadata.create_all(bind=engine)
    _ensure_columns()
    with SessionLocal() as session:
        ensure_defaults(session)
        from .services.platform_check_service import repair_deleted_online_capture_batches

        repair_deleted_online_capture_batches(session, operator="system")
