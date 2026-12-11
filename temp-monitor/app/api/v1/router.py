"""API v1 路由聚合清单。

注意：main.py 直接 include 各子路由（FastAPI 0.165 的 include_router
返回 _IncludedRouter 包装对象，二次 include 不会生效），本文件保留
作为子路由清单，供需要统一引用的场景使用。
"""
from app.api.v1.assessments import router as assessments_router
from app.api.v1.attachments import router as attachments_router
from app.api.v1.auth import router as auth_router
from app.api.v1.calculation import router as calculation_router
from app.api.v1.config import router as config_router
from app.api.v1.points import router as points_router
from app.api.v1.readings import router as readings_router
from app.api.v1.reports import router as reports_router
from app.api.v1.settlements import router as settlements_router

routers = [
    (auth_router, "/auth", "本地账号"),
    (points_router, "/points", "测点档案"),
    (calculation_router, "/calculation", "规则计算"),
    (config_router, "/config", "系统参数"),
    (assessments_router, "/assessments", "月度考核"),
    (readings_router, "/readings", "测温录入"),
    (settlements_router, "/settlements", "结算单"),
    (attachments_router, "/attachments", "附件"),
    (reports_router, "/reports", "历史档案与报表"),
]
