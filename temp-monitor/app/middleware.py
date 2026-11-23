"""HTTP 审计中间件：记录所有写操作（POST/PUT/PATCH/DELETE）。

读操作不记录，避免审计表膨胀；日志只追加，与第八章审计要求一致。
"""
from __future__ import annotations

import time
import uuid

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware

from app.config import get_settings
from app.core.security import decode_access_token
from app.database import SessionLocal
from app.services.audit import log_action

WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# 登录本身不记审计（避免密码相关噪声）
SKIP_PATHS = {"/api/v1/auth/login"}


class AuditMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.method not in WRITE_METHODS or request.url.path in SKIP_PATHS:
            return await call_next(request)

        trace_id = uuid.uuid4().hex[:16]
        request.state.trace_id = trace_id
        operator = self._operator(request)
        started = time.time()
        response = await call_next(request)
        elapsed_ms = int((time.time() - started) * 1000)

        try:
            with SessionLocal() as db:
                log_action(
                    db,
                    operator=operator,
                    object_type="http_request",
                    object_id=0,
                    action=f"{request.method} {request.url.path}",
                    detail={
                        "status_code": response.status_code,
                        "elapsed_ms": elapsed_ms,
                        "client": request.client.host if request.client else None,
                    },
                    trace_id=trace_id,
                )
        except Exception:
            # 审计失败不影响业务响应
            pass
        response.headers["X-Trace-Id"] = trace_id
        return response

    def _operator(self, request: Request) -> str:
        auth = request.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            token = auth.split(None, 1)[1]
            settings = get_settings()
            payload = decode_access_token(token, secret_key=settings.secret_key, algorithm=settings.algorithm)
            if payload:
                return str(payload.get("sub", "unknown"))
        return "anonymous"
