"""ORM 基类与通用字段。

对应开发文档第四章（一）设计约定：通用字段、逻辑删除、版本。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class CommonMixin:
    """通用审计字段：创建/更新人、时间、逻辑删除、乐观锁版本。"""

    created_by: Mapped[str | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_by: Mapped[str | None] = mapped_column(nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )
    is_deleted: Mapped[bool] = mapped_column(default=False, index=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
