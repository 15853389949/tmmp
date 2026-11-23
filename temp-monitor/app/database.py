"""数据库连接与会话管理。"""
from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine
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


def init_db() -> None:
    """建表并初始化默认账号/配置（幂等）。"""
    from .models import Base  # 延迟导入确保模型全部注册
    from .services.bootstrap import ensure_defaults

    Base.metadata.create_all(bind=engine)
    with SessionLocal() as session:
        ensure_defaults(session)
