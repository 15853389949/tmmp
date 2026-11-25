"""等待本地服务就绪后再打开浏览器（由 start.bat 后台调用）。

解决两类启动问题：
1. 启动竞态：浏览器不能比 uvicorn 先访问，否则会显示"该页无法访问"。
2. 旧标签页干扰：调用 webbrowser.open() 时若 Edge 已在后台运行，URL 可能被
   送进已有窗口的空白标签页，地址栏显示 about:blank、页面长时间空白。
   这里改为直接拉起 Edge/Chrome 的独立新窗口并传入干净的 URL。
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

BASE = "http://127.0.0.1:8000"
HEALTH = f"{BASE}/health"
TIMEOUT_SECONDS = 40
# 使用干净地址。index.html 已设置 Cache-Control: no-store，且 Vite 构建保留旧哈希资源，
# 不需要再用 ?t= 抖动参数绕缓存；该参数反而会让 Edge 出现空白标签页问题。
LAUNCH_URL = f"{BASE}/"

PROGRAM_FILES = os.environ.get("ProgramFiles", r"C:\Program Files")
PROGRAM_FILES_X86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
LOCAL_APP_DATA = os.environ.get("LOCALAPPDATA", "")

# 常见的 Edge / Chrome 安装位置，按优先级排列
BROWSER_CANDIDATES = [
    Path(PROGRAM_FILES_X86) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
    Path(PROGRAM_FILES) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
    Path(PROGRAM_FILES) / "Google" / "Chrome" / "Application" / "chrome.exe",
    Path(PROGRAM_FILES_X86) / "Google" / "Chrome" / "Application" / "chrome.exe",
    Path(LOCAL_APP_DATA) / "Google" / "Chrome" / "Application" / "chrome.exe",
]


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


def open_page() -> str:
    """优先用独立窗口打开目标地址，返回实际采用的打开方式描述。"""
    for exe in BROWSER_CANDIDATES:
        if not exe.is_file():
            continue
        try:
            subprocess.Popen(
                [
                    str(exe),
                    "--new-window",
                    "--no-first-run",
                    "--no-default-browser-check",
                    LAUNCH_URL,
                ],
                close_fds=True,
            )
            return f"{exe.name} 独立窗口"
        except OSError:
            continue
    # 未找到已知浏览器时回退到系统默认浏览器
    webbrowser.open(LAUNCH_URL)
    return "系统默认浏览器"


def main() -> int:
    ready = wait_ready()
    # --probe-only 供自动化验证使用：只探测，不真正弹浏览器
    if "--probe-only" in sys.argv:
        print("ready" if ready else "timeout")
        return 0 if ready else 1
    mode = open_page()
    print(f"[浏览器] 已通过{mode}打开：{LAUNCH_URL}")
    print("[提示] 若浏览器未自动弹出，请手动复制上面的地址到浏览器打开。")
    return 0 if ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
