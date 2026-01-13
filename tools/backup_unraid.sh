#!/bin/bash
# HP Reader - Unraid 测试环境备份脚本
# 用途：在向 Unraid 部署代码前备份数据
# 用法：./backup_unraid.sh [备份名称]

set -e

# 配置
UNRAID_HOST="unraid"
BACKUP_DIR="/mnt/user/appdata/hp-reader-backups"
DATA_DIR="/mnt/user/appdata/hp-reader"
DB_CONTAINER="hp-reader-db-test"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_NAME="${1:-backup_$TIMESTAMP}"

echo "=========================================="
echo "HP Reader Unraid 备份"
echo "备份名称: $BACKUP_NAME"
echo "时间: $(date)"
echo "=========================================="

# 1. 在 Unraid 上创建备份目录
echo ""
echo "[1/4] 创建备份目录..."
ssh $UNRAID_HOST "mkdir -p $BACKUP_DIR/$BACKUP_NAME"

# 2. 备份数据库
echo ""
echo "[2/4] 备份 PostgreSQL 数据库..."
ssh $UNRAID_HOST "docker exec $DB_CONTAINER pg_dump -U hpreader -d hpreader" | \
    ssh $UNRAID_HOST "cat > $BACKUP_DIR/$BACKUP_NAME/database.sql"
echo "  -> database.sql 已创建"

# 3. 备份 data 目录（音频、配置、上传等）
echo ""
echo "[3/4] 备份 data 目录..."
ssh $UNRAID_HOST "tar -czf $BACKUP_DIR/$BACKUP_NAME/data.tar.gz -C $DATA_DIR data"
echo "  -> data.tar.gz 已创建"

# 4. 备份代码目录（记录当前状态）
echo ""
echo "[4/4] 备份代码目录..."
ssh $UNRAID_HOST "tar -czf $BACKUP_DIR/$BACKUP_NAME/code.tar.gz -C $DATA_DIR backend frontend"
echo "  -> code.tar.gz 已创建"

# 显示备份结果
echo ""
echo "=========================================="
echo "备份完成！"
echo "=========================================="
ssh $UNRAID_HOST "ls -lh $BACKUP_DIR/$BACKUP_NAME/"

# 显示所有备份
echo ""
echo "所有备份："
ssh $UNRAID_HOST "ls -lt $BACKUP_DIR/ | head -10"

echo ""
echo "恢复命令示例："
echo "  # 恢复数据库"
echo "  cat database.sql | docker exec -i $DB_CONTAINER psql -U hpreader -d hpreader"
echo "  # 恢复 data 目录"
echo "  tar -xzf data.tar.gz -C $DATA_DIR"
echo "  # 恢复代码"
echo "  tar -xzf code.tar.gz -C $DATA_DIR"
