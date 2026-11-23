"""审计日志服务：关键写操作只追加留痕。"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import AuditLog


def log_action(
    db: Session,
    *,
    operator: str,
    object_type: str,
    object_id: int,
    action: str,
    detail: dict | None = None,
    trace_id: str | None = None,
    commit: bool = True,
) -> AuditLog:
    """写入一条审计日志（不允许删除）。"""
    entry = AuditLog(
        operator=operator,
        object_type=object_type,
        object_id=object_id,
        action=action,
        detail=detail,
        trace_id=trace_id,
    )
    db.add(entry)
    if commit:
        db.commit()
    return entry
