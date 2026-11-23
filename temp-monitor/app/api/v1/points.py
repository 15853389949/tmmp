"""测点档案接口（FR-01/FR-02）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Point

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
    point_no: str = Field(pattern=r"^T(0[1-9]|1[0-6])$", description="统一编号 T01-T16")
    floor: str
    location: str
    point_type: str = Field(pattern=r"^(spatial|water)$")


@router.get("", response_model=list[PointOut], summary="测点列表")
def list_points(db: Session = Depends(get_db)):
    return db.query(Point).filter(Point.is_deleted.is_(False)).order_by(Point.point_no).all()


@router.post("", response_model=PointOut, status_code=201, summary="新增测点")
def create_point(payload: PointIn, db: Session = Depends(get_db)):
    exists = db.query(Point).filter(Point.point_no == payload.point_no).first()
    if exists:
        raise HTTPException(status_code=409, detail="测点编号已存在")
    point = Point(**payload.model_dump())
    db.add(point)
    db.commit()
    db.refresh(point)
    return point
