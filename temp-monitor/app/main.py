"""FastAPI 应用入口（本地运行，所有数据来自人工录入/导入）。"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import RedirectResponse, Response

from .api.v1.assessments import router as assessments_router
from .api.v1.attachments import router as attachments_router
from .api.v1.auth import router as auth_router
from .api.v1.calculation import router as calculation_router
from .api.v1.points import router as points_router
from .api.v1.readings import router as readings_router
from .api.v1.reports import router as reports_router
from .api.v1.settlements import router as settlements_router
from .config import get_settings
from .database import init_db
from .middleware import AuditMiddleware

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()  # 建表 + 幂等初始化本地账号/配置
    yield


app = FastAPI(
    title=settings.app_name,
    description="温度监测管理平台后端 API - 淄博商厦总店冷热联供项目（本地运行版，数据全部人工录入/导入）",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(AuditMiddleware)

# FastAPI 0.165 的 include_router 返回包装对象，二次 include 不生效，故在入口直接 include。
app.include_router(auth_router, prefix=f"{settings.api_prefix}/auth", tags=["本地账号"])
app.include_router(points_router, prefix=f"{settings.api_prefix}/points", tags=["测点档案"])
app.include_router(
    calculation_router, prefix=f"{settings.api_prefix}/calculation", tags=["规则计算"]
)
app.include_router(
    assessments_router, prefix=f"{settings.api_prefix}/assessments", tags=["月度考核"]
)
app.include_router(readings_router, prefix=f"{settings.api_prefix}/readings", tags=["测温录入"])
app.include_router(
    settlements_router, prefix=f"{settings.api_prefix}/settlements", tags=["结算单"]
)
app.include_router(
    attachments_router, prefix=f"{settings.api_prefix}/attachments", tags=["附件"]
)
app.include_router(reports_router, prefix=f"{settings.api_prefix}/reports", tags=["历史档案与报表"])


@app.get("/", include_in_schema=False)
def root():
    """根路径直接跳转到接口文档，避免访问首页出现 404。"""
    return RedirectResponse(url="/docs")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    """返回空图标响应，消除浏览器自动请求 favicon 产生的 404。"""
    return Response(status_code=204)


@app.get("/health", tags=["系统"], summary="健康检查")
def health():
    return {"status": "ok", "app": settings.app_name, "mode": "local"}
