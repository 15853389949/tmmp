"""等待本地服务就绪后，用系统默认浏览器打开页面（由 start.bat 后台调用）。

解决两类启动问题：
1. 启动竞态：浏览器不能比 uvicorn 先访问，否则会显示"该页无法访问"。
2. 空白标签页：通过 Windows 关联查询拿到默认浏览器的真实 exe，用独立窗口
   打开干净的 URL，避免 Edge/Chromium 后台运行时把 URL 送进旧 about:blank 标签页。

默认浏览器完全跟随系统设置（例如本机为 Slimjet）。如需强制指定，可设置
环境变量 TM_BROWSER=<浏览器 exe 完整路径>。
"""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

BASE = "http://127.0.0.1:8000"
HEALTH = f"{BASE}/health"
TIMEOUT_SECONDS = 40
# 干净根地址。HTML 已设置 Cache-Control: no-store 且构建保留旧哈希资源，
# 不需要 ?t= 抖动参数；该参数反而会触发部分浏览器的空白标签页问题。
LAUNCH_URL = f"{BASE}/"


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


def _exe_from_command(command: str) -> Path | None:
    """从 Shell 打开命令（如 "C:\\...\\slimjet.exe" -- "%1"）提取 exe 路径。"""
    if not command:
        return None
    try:
        parts = shlex.split(command, posix=False)
    except ValueError:
        parts = command.split()
    for part in parts:
        candidate = Path(part.strip().strip('"'))
        if candidate.suffix.lower() == ".exe":
            return candidate if candidate.is_file() else None
    return None


def _exe_from_shell_association() -> Path | None:
    """用 Windows 关联查询获取 http 协议的默认浏览器（可绕过哈希 ProgId）。"""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        buf = ctypes.create_unicode_buffer(2048)
        size = wintypes.DWORD(len(buf))
        hr = ctypes.windll.shlwapi.AssocQueryStringW(
            0,  # ASSOCF_NONE
            1,  # ASSOCSTR_COMMAND
            "http",
            None,
            buf,
            ctypes.byref(size),
        )
        if hr == 0:
            return _exe_from_command(buf.value)
    except Exception:
        pass
    return None


def _exe_from_registry() -> Path | None:
    """回退：从 UserChoice / App Paths 读取默认浏览器。"""
    if sys.platform != "win32":
        return None
    try:
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice",
            ) as key:
                progid = winreg.QueryValueEx(key, "ProgId")[0]
            for root, sub in (
                (winreg.HKEY_CLASSES_ROOT, rf"{progid}\shell\open\command"),
                (winreg.HKEY_CURRENT_USER, rf"Software\Classes\{progid}\shell\open\command"),
                (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Classes\{progid}\shell\open\command"),
            ):
                try:
                    with winreg.OpenKey(root, sub) as key:
                        exe = _exe_from_command(winreg.QueryValueEx(key, "")[0])
                        if exe:
                            return exe
                except OSError:
                    continue
        except OSError:
            pass

        for name in ("slimjet.exe", "msedge.exe", "chrome.exe", "firefox.exe"):
            for root in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                try:
                    with winreg.OpenKey(
                        root,
                        rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{name}",
                    ) as key:
                        exe = Path(winreg.QueryValueEx(key, "")[0].strip().strip('"'))
                        if exe.is_file():
                            return exe
                except OSError:
                    continue
    except Exception:
        pass
    return None


def resolve_default_browser() -> Path | None:
    """按 环境变量 -> 系统关联 -> 注册表 的顺序解析默认浏览器可执行文件。"""
    override = os.environ.get("TM_BROWSER", "").strip().strip('"')
    if override:
        candidate = Path(override)
        if candidate.is_file():
            return candidate
    return _exe_from_shell_association() or _exe_from_registry()


def _new_window_args(exe_name: str) -> list[str]:
    """Chromium 内核用 --new-window，Firefox 用 -new-window，其余不传参数。"""
    name = exe_name.lower()
    if "firefox" in name:
        return ["-new-window"]
    if any(
        key in name
        for key in ("slimjet", "edge", "chrome", "chromium", "brave", "opera", "vivaldi")
    ):
        return ["--new-window"]
    return []


def open_page() -> str:
    """用默认浏览器独立窗口打开目标地址，返回实际采用的打开方式描述。"""
    exe = resolve_default_browser()
    if exe is not None:
        try:
            subprocess.Popen(
                [str(exe), *_new_window_args(exe.name), LAUNCH_URL],
                close_fds=True,
            )
            return f"{exe.name}（默认浏览器）独立窗口"
        except OSError:
            pass
    # 兜底：交给系统默认浏览器（不保证独立窗口，但始终是默认浏览器）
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
