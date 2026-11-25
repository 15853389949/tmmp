"""应用级路由测试：根路径托管前端、favicon、健康检查、SPA 兜底。"""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import HAS_WEB, app

client = TestClient(app)


def test_root_serves_frontend_or_fallback():
    r = client.get("/")
    assert r.status_code == 200
    if HAS_WEB:
        assert "温度监测管理平台" in r.text
        assert '<div id="app">' in r.text
    else:
        assert "/docs" in r.text


def test_html_not_cached():
    """HTML 入口必须禁止缓存，否则旧 HTML 引用已删除的哈希资源会导致首屏白屏。"""
    for path in ("/", "/some/spa/route"):
        r = client.get(path)
        assert r.status_code == 200
        assert "no-store" in r.headers.get("cache-control", "").lower()


def test_favicon_no_404():
    r = client.get("/favicon.ico")
    assert r.status_code == 204


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "app": "温度监测管理平台", "mode": "local"}


def test_docs_still_available():
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_api_404_not_hijacked_by_spa():
    r = client.get("/api/v1/not-exist")
    assert r.status_code == 404
