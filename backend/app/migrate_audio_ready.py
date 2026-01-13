#!/usr/bin/env python3
"""
数据库迁移脚本：添加 audio_ready 列到 chapters 表

运行方法：
    在 Docker 容器内执行:
    python3 /app/migrate_audio_ready.py

或者在宿主机执行:
    docker exec hp-reader-server python3 /app/migrate_audio_ready.py
"""

import sqlite3
import sys

DB_PATH = "/app/data/hp_reader.db"

def migrate():
    print(f"Connecting to database: {DB_PATH}")
    
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        
        # 检查列是否已存在
        cursor.execute("PRAGMA table_info(chapters)")
        columns = [col[1] for col in cursor.fetchall()]
        
        if 'audio_ready' in columns:
            print("✓ Column 'audio_ready' already exists. Nothing to do.")
            conn.close()
            return
        
        # 添加列
        print("Adding column 'audio_ready' to chapters table...")
        cursor.execute("ALTER TABLE chapters ADD COLUMN audio_ready BOOLEAN DEFAULT 0")
        
        conn.commit()
        print("✓ Migration completed successfully!")
        
        # 验证
        cursor.execute("PRAGMA table_info(chapters)")
        columns = [col[1] for col in cursor.fetchall()]
        print(f"Current columns: {columns}")
        
        conn.close()
        
    except Exception as e:
        print(f"✗ Migration failed: {e}")
        sys.exit(1)

if __name__ == "__main__":
    migrate()
