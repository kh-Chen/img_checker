#!/bin/bash
# imgchecker 一键安装脚本
# 用法: bash install.sh

set -e

echo "=== imgchecker 依赖安装 ==="

# 检测 Python
if command -v python3 &>/dev/null; then
    PYTHON=python3
elif command -v python &>/dev/null; then
    PYTHON=python
else
    echo "错误: 未找到 Python，请先安装 Python 3.10+"
    exit 1
fi

echo "使用 Python: $($PYTHON --version)"

# 虚拟环境
VENV_DIR=".venv"

if [ ! -d "$VENV_DIR" ]; then
    echo "创建虚拟环境..."
    $PYTHON -m venv "$VENV_DIR"
fi

# 激活虚拟环境
if [ -f "$VENV_DIR/Scripts/activate" ]; then
    source "$VENV_DIR/Scripts/activate"
else
    source "$VENV_DIR/bin/activate"
fi

echo "安装依赖..."
pip install --upgrade pip
pip install -r requirements.txt

echo ""
echo "=== 安装完成 ==="
echo "启动应用: python -m app.main"
