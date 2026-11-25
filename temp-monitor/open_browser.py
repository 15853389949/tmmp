"""等待本地服务就绪后再打开浏览器（由 start.bat 后台调用）。

解决启动竞态：浏览器不能比 uvicorn 先访问，否则会显示"该页无法访问"。
"""

from __future__ import annotations

import sys
import time
import urllib.request
import webbrowser

BASE = "http://127.0.0.1:8000"
HEALTH = f"{BASE}/health"
TIMEOUT_SECONDS = 40
# 每次启动用不同的查询参数打开首页，绕过浏览器可能残留的旧 index.html 缓存，
# 避免旧 HTML 引用已被重新构建删除的 JS 文件导致首屏白屏。
LAUNCH_URL = f"{BASE}/?t={int(time.time())}"


def wait_ready() -> bool:
    deadline = time.monotonic() + TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(HEALTH, timeout=1) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(0.25)
    return False


def main() -> int:
    ready = wait_ready()
    # --probe-only 供自动化验证使用：只探测，不真正弹浏览器
    if "--probe-only" in sys.argv:
        print("ready" if ready else "timeout")
        return 0 if ready else 1
    webbrowser.open(LAUNCH_URL)
    return 0 if ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
