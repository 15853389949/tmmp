@echo off
setlocal EnableExtensions
title 温度监测管理平台 - 本地后端服务

cd /d "%~dp0"

echo.
echo  ==================================================
echo   温度监测管理平台 - 本地后端服务
echo  ==================================================
echo.

REM ========== 1. 探测已安装依赖的 Python ==========
set "PYEXE="

REM 优先：项目虚拟环境
if exist ".venv\Scripts\python.exe" (
    ".\.venv\Scripts\python.exe" -c "import uvicorn, fastapi" >nul 2>&1
    if not errorlevel 1 set "PYEXE=%CD%\.venv\Scripts\python.exe"
)

REM 其次：WorkBuddy 内置 Python（当前依赖安装于此）
if not defined PYEXE (
    for /d %%D in ("%USERPROFILE%\.workbuddy\binaries\python\versions\*") do (
        if not defined PYEXE (
            if exist "%%D\python.exe" (
                "%%D\python.exe" -c "import uvicorn, fastapi" >nul 2>&1
                if not errorlevel 1 set "PYEXE=%%D\python.exe"
            )
        )
    )
)

REM 兜底：PATH 中的 python
if not defined PYEXE (
    python -c "import uvicorn, fastapi" >nul 2>&1
    if not errorlevel 1 set "PYEXE=python"
)

if not defined PYEXE (
    echo  [错误] 未找到已安装依赖的 Python 解释器。
    echo  请先安装依赖后重试：
    echo    python -m pip install fastapi "uvicorn[standard]" pydantic pydantic-settings sqlalchemy pymysql python-jose[cryptography] passlib[bcrypt] openpyxl python-multipart httpx alembic -i https://pypi.org/simple
    echo.
    pause
    exit /b 1
)

echo  [OK] Python: %PYEXE%

REM 自检模式：只验证环境，不启动服务
if /i "%~1"=="--check" (
    echo  [OK] 环境自检通过（--check 模式，未启动服务）。
    echo.
    exit /b 0
)

REM ========== 2. 启动服务 ==========
echo  [信息] 正在启动服务，数据库会在首次启动时自动初始化...
echo  [信息] 服务地址: http://127.0.0.1:8000
echo  [信息] 登录页面: http://127.0.0.1:8000/
echo  [信息] 按 Ctrl+C 停止服务
echo.

if /i not "%~1"=="--no-browser" (
    REM 后台探测服务就绪后再打开浏览器，避免抢跑导致"该页无法访问"
    start "" /b "%PYEXE%" open_browser.py
)

"%PYEXE%" -m uvicorn app.main:app --host 127.0.0.1 --port 8000

echo.
echo  [信息] 服务已停止。
pause
