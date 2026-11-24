"""应用级路由测试：根路径跳转、favicon、健康检查。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_root_redirects_to_docs():
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"] == "/docs"


def test_favicon_no_404():
    r = client.get("/favicon.ico")
    assert r.status_code == 204


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "app": "温度监测管理平台", "mode": "local"}
