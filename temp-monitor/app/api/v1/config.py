"""系统参数：项目名称、服务单位的版本化维护（仅管理员）。"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, require_admin
from app.database import get_db
from app.schemas import SystemConfigIn, SystemConfigOut
from app.services.audit import log_action
from app.services.system_config import (
    DEFAULTS,
    current_config,
    current_value,
    update_config_value,
)

router = APIRouter()


@router.get("/document", response_model=list[SystemConfigOut], summary="结算单据系统参数")
def list_document_config(db: Session = Depends(get_db)):
    return [
        SystemConfigOut(
            config_key=key,
            config_value=current_value(db, key),
            version_no=row.version_no if row else 1,
            effective_date=row.effective_date if row else date.today(),
            remark=row.remark if row else "系统默认值",
        )
        for key in DEFAULTS
        for row in [current_config(db, key)]
    ]


@router.put("/document/{config_key}", response_model=SystemConfigOut, summary="修改结算单据系统参数")
def update_document_config(
    config_key: str,
    payload: SystemConfigIn,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_admin),
):
    try:
        row = update_config_value(
            db, config_key, payload.value, current.username, payload.remark
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    log_action(
        db, operator=current.username, object_type="sys_config", object_id=row.id,
        action="修改结算单据参数",
        detail={"key": config_key, "version": row.version_no},
    )
    db.commit()
    db.refresh(row)
    return row
