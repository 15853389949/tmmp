"""FastAPI 应用入口（本地运行，所有数据来自人工录入/导入）。

同时托管 Vue 前端构建产物（web/dist）：根路径返回登录页，/assets 为静态资源。
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from .api.v1.assessments import router as assessments_router
from .api.v1.attachments import router as attachments_router
from .api.v1.auth import router as auth_router
from .api.v1.calculation import router as calculation_router
from .api.v1.config import router as config_router
from .api.v1.monitoring import router as monitoring_router
from .api.v1.platform_check import router as platform_check_router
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
    config_router, prefix=f"{settings.api_prefix}/config", tags=["系统参数"]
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
app.include_router(
    monitoring_router, prefix=f"{settings.api_prefix}/monitoring", tags=["平台监测(仅供参考)"]
)
app.include_router(
    platform_check_router,
    prefix=f"{settings.api_prefix}/monitoring/platform",
    tags=["平台检查(辅助参考，不进考核结算)"],
)


# ---------- 前端静态资源托管 ----------
WEB_DIST = Path(__file__).resolve().parent.parent / "web" / "dist"
HAS_WEB = (WEB_DIST / "index.html").is_file()

if HAS_WEB:
    app.mount(
        "/assets",
        StaticFiles(directory=WEB_DIST / "assets"),
        name="assets",
    )


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    """返回空图标响应，消除浏览器自动请求 favicon 产生的 404。"""
    return Response(status_code=204)


@app.get("/health", tags=["系统"], summary="健康检查")
def health():
    return {"status": "ok", "app": settings.app_name, "mode": "local"}


# HTML 入口禁止缓存：index.html 引用带哈希的 JS/CSS，一旦浏览器缓存了旧 HTML，
# 其中的旧文件名在重新构建后会被删除，导致首屏请求 404 白屏（刷新后才恢复）。
NO_CACHE = {"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"}


@app.get("/", include_in_schema=False)
def root():
    """根路径：有前端构建产物则返回登录页，否则回退到接口文档。"""
    if HAS_WEB:
        return FileResponse(WEB_DIST / "index.html", headers=NO_CACHE)
    return Response(
        content='<meta http-equiv="refresh" content="0;url=/docs">前端尚未构建，跳转接口文档…',
        media_type="text/html; charset=utf-8",
        headers=NO_CACHE,
    )


# SPA 兜底：非 API 的未知路径回退到 index.html；API 路径仍返回 404 JSON，避免掩盖接口错误。
@app.get("/{full_path:path}", include_in_schema=False)
def spa_fallback(full_path: str):
    if not HAS_WEB or full_path.startswith("api/") or full_path.startswith("assets/"):
        raise HTTPException(status_code=404, detail="未找到资源")
    return FileResponse(WEB_DIST / "index.html", headers=NO_CACHE)
