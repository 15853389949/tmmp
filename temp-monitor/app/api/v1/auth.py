"""本地账号登录与当前用户接口。"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, get_current_user
from app.config import get_settings
from app.core.security import create_access_token, verify_password
from app.database import get_db
from app.models import User

router = APIRouter()


class LoginIn(BaseModel):
    username: str
    password: str


class LoginOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    username: str
    real_name: str
    role: str


@router.post("/login", response_model=LoginOut, summary="本地账号登录")
def login(payload: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == payload.username, User.is_deleted.is_(False)).first()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")
    if user.status != 1:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="账号已停用")

    settings = get_settings()
    token = create_access_token(
        subject=user.username,
        role=user.role,
        secret_key=settings.secret_key,
        algorithm=settings.algorithm,
        expire_minutes=settings.access_token_expire_minutes,
    )
    user.last_login_at = datetime.now()
    db.commit()
    return LoginOut(
        access_token=token,
        username=user.username,
        real_name=user.real_name,
        role=user.role,
    )


@router.get("/me", summary="当前用户信息")
def whoami(current: CurrentUser = Depends(get_current_user)):
    return {
        "username": current.username,
        "role": current.role,
        "display_name": current.display_name,
        "authenticated": current.role != "anonymous",
    }
