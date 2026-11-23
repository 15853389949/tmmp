"""本地鉴权工具：密码哈希与 JWT 签发/校验。

本地运行项目无需对接统一身份认证，使用本地账号 + JWT 即可满足
角色区分（管理员/甲方/乙方）与操作留痕需求。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from jose import JWTError, jwt
from passlib.context import CryptContext

from .rules import UserRole

# pbkdf2_sha256 为纯 Python 实现，避免 bcrypt 二进制后端在本机 Python 3.13 的兼容问题
_pwd = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")


def hash_password(plain: str) -> str:
    return _pwd.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return _pwd.verify(plain, hashed)
    except ValueError:
        return False


def create_access_token(
    subject: str,
    role: str,
    *,
    secret_key: str,
    algorithm: str = "HS256",
    expire_minutes: int = 480,
    extra: dict[str, Any] | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": subject,
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=expire_minutes),
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, secret_key, algorithm=algorithm)


def decode_access_token(
    token: str, *, secret_key: str, algorithm: str = "HS256"
) -> dict[str, Any] | None:
    """解析 JWT，失败返回 None（不抛异常，便于依赖层统一处理为 401）。"""
    try:
        return jwt.decode(token, secret_key, algorithms=[algorithm])
    except JWTError:
        return None


def role_of(payload: dict[str, Any]) -> str | None:
    role = payload.get("role")
    return role if role in {r.value for r in UserRole} else None
