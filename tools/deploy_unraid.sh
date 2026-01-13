#!/bin/bash
# HP Reader - 部署到 Unraid 测试环境
# 用途：先备份，再同步代码到 Unraid
# 用法：./deploy_unraid.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
UNRAID_HOST="unraid"
UNRAID_DIR="/mnt/user/appdata/hp-reader"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)

echo "=========================================="
echo "HP Reader 部署到 Unraid"
echo "时间: $(date)"
echo "=========================================="

# 1. 先执行备份
echo ""
echo "[1/3] 执行备份..."
bash "$SCRIPT_DIR/backup_unraid.sh" "pre_deploy_$TIMESTAMP"

# 2. 同步后端代码
echo ""
echo "[2/3] 同步后端代码..."
rsync -av --delete \
    --exclude '__pycache__' \
    --exclude '*.pyc' \
    "$PROJECT_DIR/backend/app/" \
    "$UNRAID_HOST:$UNRAID_DIR/backend/app/"
echo "  -> backend/app/ 已同步"

# 3. 同步前端代码
echo ""
echo "[3/3] 同步前端代码..."
rsync -av --delete \
    "$PROJECT_DIR/frontend/src/" \
    "$UNRAID_HOST:$UNRAID_DIR/frontend/src/"
echo "  -> frontend/src/ 已同步"

echo ""
echo "=========================================="
echo "部署完成！"
echo "=========================================="
echo ""
echo "如需重启服务："
echo "  ssh unraid 'docker restart hp-reader-server-test'"
