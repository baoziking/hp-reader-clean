#!/usr/bin/env python3
"""
三版本音频迁移脚本

添加 audio_manual_filename 字段，并将现有的 manual 文件迁移到新字段

使用方法:
docker exec -it hp-reader-server python3 /app/migrate_triple_audio.py
"""

from app.database import engine
from sqlalchemy import text

def migrate():
    with engine.connect() as conn:
        # 1. 添加新字段
        print("添加 audio_manual_filename 字段...")
        try:
            conn.execute(text('ALTER TABLE sentences ADD COLUMN audio_manual_filename VARCHAR(200)'))
            conn.commit()
            print("✓ 字段添加成功")
        except Exception as e:
            if 'already exists' in str(e) or 'duplicate column' in str(e).lower():
                print("✓ 字段已存在，跳过")
            else:
                print(f"✗ 添加字段失败: {e}")
                return
        
        # 2. 迁移现有的 manual 文件到新字段
        # 把 audio_slice_filename 中包含 _manual 的迁移到 audio_manual_filename
        print("\n迁移现有的精细切割文件...")
        result = conn.execute(text('''
            UPDATE sentences 
            SET audio_manual_filename = audio_slice_filename,
                audio_source = 'manual'
            WHERE audio_slice_filename LIKE '%_manual%'
            RETURNING id
        '''))
        migrated = len(result.fetchall())
        conn.commit()
        print(f"✓ 迁移了 {migrated} 条精细切割音频记录")
        
        # 3. 恢复原始切割版引用（从磁盘扫描）
        print("\n恢复原始切割版引用...")
        from pathlib import Path
        audio_path = Path('/app/data/audio')
        
        # 获取所有 audio_slice_filename 包含 _manual 的句子
        result = conn.execute(text('''
            SELECT id, chapter_id, audio_slice_filename 
            FROM sentences 
            WHERE audio_slice_filename LIKE '%_manual%'
        '''))
        rows = result.fetchall()
        
        recovered = 0
        for row in rows:
            sid, chid, manual_fn = row
            # 查找原始切割文件
            slice_file = f'ch{chid}_s{sid}_slice.mp3'
            if (audio_path / slice_file).exists():
                conn.execute(text('''
                    UPDATE sentences 
                    SET audio_slice_filename = :fn 
                    WHERE id = :sid
                '''), {'fn': slice_file, 'sid': sid})
                recovered += 1
        
        conn.commit()
        print(f"✓ 恢复了 {recovered} 个原始切割版引用")
        
        # 4. 显示统计
        print("\n当前状态统计:")
        result = conn.execute(text('''
            SELECT 
                COUNT(*) as total,
                COUNT(audio_slice_filename) as has_slice,
                COUNT(audio_manual_filename) as has_manual,
                COUNT(audio_tts_filename) as has_tts
            FROM sentences
        '''))
        row = result.fetchone()
        print(f"  总句子数: {row[0]}")
        print(f"  有原始切割: {row[1]}")
        print(f"  有精细切割: {row[2]}")
        print(f"  有TTS版: {row[3]}")

if __name__ == '__main__':
    migrate()
