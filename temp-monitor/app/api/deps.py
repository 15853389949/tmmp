"""API 公共依赖：本地 JWT 鉴权 + 角色校验。

项目仅本地运行，账号存于本地 sys_user 表；角色区分管理员/甲方/乙方，
对应开发文档第八章权限矩阵。
"""
from __future__ import annotations

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.rules import UserRole
from app.core.security import decode_access_token, role_of
from app.config import get_settings
from app.database import get_db
from app.models import User

security = HTTPBearer(auto_error=False)


class CurrentUser:
    def __init__(self, username: str, role: str, display_name: str, user_id: int | None = None):
        self.username = username
        self.role = role
        self.display_name = display_name
        self.user_id = user_id

    def __repr__(self) -> str:
        return f"<CurrentUser {self.username}:{self.role}>"


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security),
    db: Session = Depends(get_db),
) -> CurrentUser:
    """从 Bearer Token 解析当前用户；无凭证按匿名放行（本地工具链友好）。

    写操作通过 require_roles 强制角色校验，读操作对匿名开放以便本地直接使用。
    """
    if credentials is None:
        return CurrentUser(username="anonymous", role="anonymous", display_name="匿名用户")

    settings = get_settings()
    payload = decode_access_token(
        credentials.credentials,
        secret_key=settings.secret_key,
        algorithm=settings.algorithm,
    )
    if payload is None or role_of(payload) is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效或过期的访问令牌",
            headers={"WWW-Authenticate": "Bearer"},
        )

    username = payload.get("sub", "")
    user = db.query(User).filter(User.username == username, User.is_deleted.is_(False)).first()
    if user is None or user.status != 1:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="账号不存在或已停用")

    return CurrentUser(
        username=user.username,
        role=user.role,
        display_name=user.real_name,
        user_id=user.id,
    )


def require_roles(*roles: UserRole):
    """角色校验依赖工厂：仅允许列表中的角色访问。"""
    allowed = {r.value for r in roles}

    def checker(current: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if current.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"需要角色：{'/'.join(sorted(allowed))}，当前：{current.role}",
            )
        return current

    return checker


# 常用角色组合
require_admin = require_roles(UserRole.ADMIN)
require_party_a = require_roles(UserRole.PARTY_A)
require_party_b = require_roles(UserRole.PARTY_B)
require_any_member = require_roles(UserRole.ADMIN, UserRole.PARTY_A, UserRole.PARTY_B)
