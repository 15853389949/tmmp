"""测点档案接口（FR-01/FR-02）。"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, get_current_user, require_admin
from app.database import get_db
from app.models import Point, PointVersion
from app.services.audit import log_action

router = APIRouter()


class PointOut(BaseModel):
    id: int
    point_no: str
    floor: str
    location: str
    point_type: str
    status: int

    model_config = {"from_attributes": True}


class PointIn(BaseModel):
    # 空间测点 T01-T14；机房供回水 G01/G02（2026-11-25 修正）
    point_no: str = Field(pattern=r"^(T(0[1-9]|1[0-4])|G0[12])$", description="编号 T01-T14 / G01-G02")
    floor: str
    location: str
    point_type: str = Field(pattern=r"^(spatial|water)$")


@router.get("", response_model=list[PointOut], summary="测点列表")
def list_points(db: Session = Depends(get_db)):
    return db.query(Point).filter(Point.is_deleted.is_(False)).order_by(Point.point_no).all()


@router.post("", response_model=PointOut, status_code=201, summary="新增测点（同编号已撤销则恢复）")
def create_point(payload: PointIn, db: Session = Depends(get_db), current: CurrentUser = Depends(get_current_user)):
    # 编号为唯一键且被测温/考核明细引用：撤销后重新录入同编号时复活原档案，
    # 而不是新建，否则唯一约束报 500 且历史外键指向失效记录。
    exists = db.query(Point).filter(Point.point_no == payload.point_no).first()
    if exists is not None and not exists.is_deleted:
        raise HTTPException(status_code=409, detail="测点编号已存在")
    if exists is not None:
        exists.is_deleted = False
        exists.status = 1
        exists.updated_by = current.username
        for field in ("floor", "location", "point_type"):
            setattr(exists, field, getattr(payload, field))
        db.add(PointVersion(
            point_id=exists.id,
            version_no=1 + db.query(PointVersion).filter(PointVersion.point_id == exists.id).count(),
            effective_date=date.today(),
            change_type="新增",
            change_reason=f"撤销后恢复编号 {exists.point_no}",
            created_by=current.username,
        ))
        db.commit()
        log_action(
            db, operator=current.username, object_type="point", object_id=exists.id,
            action="restore", commit=False, detail={"point_no": exists.point_no},
        )
        db.commit()
        db.refresh(exists)
        return exists
    point = Point(**payload.model_dump())
    db.add(point)
    db.commit()
    db.refresh(point)
    return point


@router.delete("/{point_id}", status_code=204, summary="删除测点（逻辑删除，保留历史引用）")
def delete_point(
    point_id: int,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(require_admin),
):
    """逻辑删除测点：历史测温/明细仍可按原编号追溯，但未删除测点不再包含它。"""
    point = db.get(Point, point_id)
    if point is None or point.is_deleted:
        raise HTTPException(status_code=404, detail="测点不存在")
    point.is_deleted = True
    point.status = 2
    point.updated_by = current.username
    db.add(PointVersion(
        point_id=point_id,
        version_no=1 + db.query(PointVersion).filter(PointVersion.point_id == point_id).count(),
        effective_date=date.today(),
        change_type="撤销",
        change_reason=f"撤销测点 {point.point_no}（逻辑删除，历史数据保留）",
        created_by=current.username,
    ))
    db.commit()
    log_action(
        db, operator=current.username, object_type="point", object_id=point_id,
        action="delete", commit=False, detail={"point_no": point.point_no},
    )
    db.commit()
    return Response(status_code=204)


@router.put("/{point_id}", response_model=PointOut, summary="编辑测点（编号/楼层/位置/类型）")
def update_point(
    point_id: int,
    payload: PointIn,
    db: Session = Depends(get_db),
    current: CurrentUser = Depends(get_current_user),
):
    """修改测点档案（楼层/位置/类型），写 PointVersion 留痕与审计日志。编号不可变。"""
    point = db.get(Point, point_id)
    if point is None or point.is_deleted:
        raise HTTPException(status_code=404, detail="测点不存在")

    # 编号为业务主键（BR-02），普通编辑不允许变更；移位需走专门的留痕流程
    if payload.point_no != point.point_no:
        raise HTTPException(status_code=400, detail="测点编号不可修改，移位请走专项变更流程")

    old_no = point.point_no
    point.updated_by = current.username
    changed_fields = []
    for field in ("floor", "location", "point_type"):
        value = getattr(payload, field)
        old_value = getattr(point, field)
        if old_value != value:
            setattr(point, field, value)
            changed_fields.append(field)
            # 位置/类型变更写 PointVersion 留痕（BR-02 档案变更需追溯）
            db.add(PointVersion(
                point_id=point_id,
                version_no=1 + db.query(PointVersion).filter(
                    PointVersion.point_id == point_id
                ).count(),
                effective_date=date.today(),
                change_type="移位",
                change_reason=f"档案修订 {field}: {old_value} -> {value}",
                created_by=current.username,
            ))

    if changed_fields:
        db.commit()
        log_action(
            db, operator=current.username, object_type="point", object_id=point_id,
            action="edit", commit=False,
            detail={
                "old_no": old_no,
                "new_no": point.point_no,
                "changed_fields": changed_fields,
            },
        )
        db.commit()
    db.refresh(point)
    return point
