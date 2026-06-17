@echo off
REM imgchecker 一键安装脚本 (Windows)
REM 用法: install.bat

echo === imgchecker 依赖安装 ===

where python >nul 2>nul
if %errorlevel% neq 0 (
    echo 错误: 未找到 Python，请先安装 Python 3.10+
    exit /b 1
)

python --version

set VENV_DIR=.venv

if not exist "%VENV_DIR%\Scripts\activate.bat" (
    echo 创建虚拟环境...
    python -m venv %VENV_DIR%
)

call %VENV_DIR%\Scripts\activate.bat

echo 安装依赖...
pip install --upgrade pip
pip install -r requirements.txt

echo.
echo === 安装完成 ===
echo 启动应用: python -m app.main
pause
