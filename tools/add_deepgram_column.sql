-- 添加 Deepgram 切割音频列
-- 运行方式: docker exec -i hp-reader-db psql -U hpreader -d hpreader < add_deepgram_column.sql

-- 检查列是否存在，如果不存在则添加
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM information_schema.columns
        WHERE table_name = 'sentences' AND column_name = 'audio_slice_dg_filename'
    ) THEN
        ALTER TABLE sentences ADD COLUMN audio_slice_dg_filename VARCHAR(200);
        RAISE NOTICE 'Column audio_slice_dg_filename added successfully';
    ELSE
        RAISE NOTICE 'Column audio_slice_dg_filename already exists';
    END IF;
END $$;
