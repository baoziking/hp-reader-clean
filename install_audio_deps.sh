#!/bin/bash
# install_audio_deps.sh
# 在 Docker 容器中安装音频切割工具的依赖

set -e

echo "=========================================="
echo "  安装有声书切割工具依赖"
echo "=========================================="

# 安装 FFmpeg
echo ""
echo "[1/3] 安装 FFmpeg..."
apt-get update
apt-get install -y ffmpeg

# 检查 FFmpeg
ffmpeg -version | head -1
echo "✅ FFmpeg 安装成功"

# 安装 Whisper
echo ""
echo "[2/3] 安装 OpenAI Whisper..."
pip install openai-whisper --break-system-packages

# 下载 Whisper 模型 (base 模型约 150MB)
echo ""
echo "[3/3] 预下载 Whisper base 模型..."
python3 -c "import whisper; whisper.load_model('base')"

echo ""
echo "=========================================="
echo "  ✅ 安装完成！"
echo "=========================================="
echo ""
echo "可用的 Whisper 模型："
echo "  - tiny   : 最快，准确度较低 (~39MB)"
echo "  - base   : 推荐，平衡速度和准确度 (~142MB)"
echo "  - small  : 更准确，较慢 (~461MB)"
echo "  - medium : 高准确度，慢 (~1.5GB)"
echo "  - large  : 最准确，非常慢 (~2.9GB)"
echo ""
echo "如需其他模型，运行："
echo "  python3 -c \"import whisper; whisper.load_model('small')\""
