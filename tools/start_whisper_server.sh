#!/bin/bash
# MLX Whisper 转录服务启动脚本 (Apple Silicon Mac 专用)
#
# 使用方法:
#   chmod +x start_whisper_server.sh
#   ./start_whisper_server.sh
#
# 可选参数:
#   ./start_whisper_server.sh [model] [port]
#   例: ./start_whisper_server.sh medium 8001
#
# 可用模型:
#   tiny, base, small, medium, large, large-v2, large-v3, turbo
#
# 推荐:
#   - M1 (8GB): base 或 small
#   - M1 Pro/Max (16GB+): medium 或 large
#   - M4 (16GB+): large 或 turbo

set -e

# 默认参数 - 改为 medium，平衡速度和准确度
MODEL=${1:-medium}
PORT=${2:-8001}
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "=============================================="
echo "  MLX Whisper 转录服务"
echo "  Apple Silicon GPU 加速 (M1/M2/M3/M4)"
echo "=============================================="
echo ""

# 检查是否是 Apple Silicon
if [[ "$(uname -m)" != "arm64" ]]; then
    echo "Warning: This script is optimized for Apple Silicon (arm64)"
    echo "         Current architecture: $(uname -m)"
    echo ""
fi

# 检查 Python3
if ! command -v python3 &> /dev/null; then
    echo "Error: python3 not found. Please install Python 3.9+"
    echo "   brew install python@3.11"
    exit 1
fi

PYTHON_VERSION=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
echo "Python: $PYTHON_VERSION"

# 检查并安装依赖
echo ""
echo "Checking dependencies..."

install_if_missing() {
    if ! python3 -c "import $1" &> /dev/null; then
        echo "  Installing $2..."
        pip3 install --quiet $2
    else
        echo "  $2 installed"
    fi
}

# 核心依赖
install_if_missing "mlx" "mlx"
install_if_missing "mlx_whisper" "mlx-whisper"
install_if_missing "fastapi" "fastapi"
install_if_missing "uvicorn" "uvicorn"
install_if_missing "multipart" "python-multipart"
install_if_missing "numpy" "numpy"

echo ""
echo "All dependencies ready!"
echo ""

# 显示模型信息
echo "=============================================="
echo "  Model: $MODEL"
echo "  Port: $PORT"
echo ""
echo "  Available models:"
echo "    tiny    - Fastest, least accurate"
echo "    base    - Fast, basic accuracy"
echo "    small   - Good balance"
echo "    medium  - Better accuracy (recommended)"
echo "    large   - Best accuracy, slower"
echo "    turbo   - Large v3 turbo variant"
echo "=============================================="
echo ""

# 首次运行提示
echo "Note: First run will download model from Hugging Face"
echo "      This may take a few minutes..."
echo ""

# 启动服务
python3 "$SCRIPT_DIR/whisper_server.py" --host 0.0.0.0 --port "$PORT" --preload "$MODEL"
