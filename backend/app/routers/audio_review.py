"""
Audio Review Router
音频审核 API - 管理员审核章节音频，标记完成后对孩子可见
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from pathlib import Path
from typing import List, Optional
from pydantic import BaseModel
import json

from ..database import get_db
from ..config import get_settings
from .. import models
from ..services.elevenlabs import tts_service

router = APIRouter(prefix="/audio-review", tags=["audio-review"])
settings = get_settings()

# 审核进度存储目录
PROGRESS_PATH = Path("/app/data/review_progress")
PROGRESS_PATH.mkdir(parents=True, exist_ok=True)


class ReviewProgressUpdate(BaseModel):
    reviewed_ids: List[int]


class MarkReadyRequest(BaseModel):
    ready: bool = True


def get_progress_file(book_id: int, chapter_num: int) -> Path:
    """获取审核进度文件路径"""
    return PROGRESS_PATH / f"book{book_id}_ch{chapter_num}.json"


@router.get("/sentences/{book_id}/{chapter_num}")
async def get_chapter_sentences(book_id: int, chapter_num: int, db: Session = Depends(get_db)):
    """获取章节所有句子（用于审核）"""
    # 获取章节
    chapter = db.query(models.Chapter).filter(
        models.Chapter.book_id == book_id,
        models.Chapter.number == chapter_num
    ).first()
    
    if not chapter:
        raise HTTPException(status_code=404, detail="章节不存在")
    
    # 获取句子
    sentences = db.query(models.Sentence).filter(
        models.Sentence.chapter_id == chapter.id
    ).order_by(models.Sentence.order_index).all()
    
    return {
        "chapter_id": chapter.id,
        "chapter_num": chapter.number,
        "chapter_title": chapter.title,
        "audio_ready": chapter.audio_ready if hasattr(chapter, 'audio_ready') else False,
        "sentences": [
            {
                "id": s.id,
                "paragraph_num": s.paragraph_num,
                "sentence_num": s.sentence_num,
                "order_index": s.order_index,
                "original_text": s.original_text,
                "translation": s.translation,
                "content_type": getattr(s, 'content_type', 'normal'),  # 内容类型
                # 四版本音频信息
                "audio_slice_filename": s.audio_slice_filename,
                "audio_slice_dg_filename": getattr(s, 'audio_slice_dg_filename', None),  # Deepgram 切割
                "audio_manual_filename": getattr(s, 'audio_manual_filename', None),
                "audio_tts_filename": s.audio_tts_filename,
                "audio_source": s.audio_source,
                "has_slice": bool(s.audio_slice_filename),
                "has_slice_dg": bool(getattr(s, 'audio_slice_dg_filename', None)),  # Deepgram 切割
                "has_manual": bool(getattr(s, 'audio_manual_filename', None)),
                "has_tts": bool(s.audio_tts_filename),
                # 兼容旧字段
                "audio_generated": s.audio_generated,
                "audio_filename": s.audio_filename,
                # 音频问题标记
                "audio_issue": getattr(s, 'audio_issue', False),
                "audio_issue_note": getattr(s, 'audio_issue_note', None)
            }
            for s in sentences
        ]
    }


@router.get("/progress/{book_id}/{chapter_num}")
async def get_review_progress(book_id: int, chapter_num: int):
    """获取审核进度"""
    progress_file = get_progress_file(book_id, chapter_num)
    
    if progress_file.exists():
        try:
            with open(progress_file, 'r') as f:
                data = json.load(f)
                return {
                    "reviewed_ids": data.get("reviewed_ids", []),
                    "last_saved": data.get("last_saved")
                }
        except Exception as e:
            print(f"Load review progress failed: {e}")
    
    return {"reviewed_ids": [], "last_saved": None}


@router.post("/progress/{book_id}/{chapter_num}")
async def save_review_progress(book_id: int, chapter_num: int, progress: ReviewProgressUpdate):
    """保存审核进度"""
    from datetime import datetime
    
    progress_file = get_progress_file(book_id, chapter_num)
    
    try:
        data = {
            "book_id": book_id,
            "chapter_num": chapter_num,
            "reviewed_ids": progress.reviewed_ids,
            "last_saved": datetime.now().isoformat()
        }
        
        with open(progress_file, 'w') as f:
            json.dump(data, f)
        
        return {"success": True, "saved_count": len(progress.reviewed_ids)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/regenerate-tts/{sentence_id}")
async def regenerate_tts(sentence_id: int, db: Session = Depends(get_db)):
    """为单个句子重新生成 TTS 音频"""
    sentence = db.query(models.Sentence).filter(models.Sentence.id == sentence_id).first()
    
    if not sentence:
        raise HTTPException(status_code=404, detail="句子不存在")
    
    try:
        # 调用 TTS 服务生成
        filename = await tts_service.generate_audio(
            text=sentence.original_text,
            chapter_id=sentence.chapter_id,
            sentence_id=sentence.id
        )
        
        # 更新数据库 - 使用新字段
        sentence.audio_tts_filename = filename
        # 如果当前没有选择或选择的是 TTS，自动切换
        if not sentence.audio_source or sentence.audio_source == 'tts':
            sentence.audio_source = 'tts'
            sentence.audio_filename = filename
            sentence.audio_generated = True
        db.commit()
        
        return {
            "success": True,
            "sentence_id": sentence_id,
            "filename": filename
        }
    except Exception as e:
        return {
            "success": False,
            "error": str(e)
        }


@router.post("/regenerate-all-tts/{book_id}/{chapter_num}")
async def regenerate_all_tts(book_id: int, chapter_num: int, db: Session = Depends(get_db)):
    """为整章重新生成 TTS 音频（会覆盖已有音频）"""
    # 获取章节
    chapter = db.query(models.Chapter).filter(
        models.Chapter.book_id == book_id,
        models.Chapter.number == chapter_num
    ).first()
    
    if not chapter:
        raise HTTPException(status_code=404, detail="章节不存在")
    
    # 获取所有句子
    sentences = db.query(models.Sentence).filter(
        models.Sentence.chapter_id == chapter.id
    ).order_by(models.Sentence.order_index).all()
    
    generated = 0
    failed = 0
    
    for sentence in sentences:
        try:
            filename = await tts_service.generate_audio(
                text=sentence.original_text,
                chapter_id=sentence.chapter_id,
                sentence_id=sentence.id
            )
            
            sentence.audio_filename = filename
            sentence.audio_generated = True
            generated += 1
        except Exception as e:
            print(f"TTS failed for sentence {sentence.id}: {e}")
            failed += 1
    
    db.commit()
    
    return {
        "success": True,
        "total": len(sentences),
        "generated": generated,
        "failed": failed
    }


@router.post("/mark-ready/{book_id}/{chapter_num}")
async def mark_chapter_ready(book_id: int, chapter_num: int, request: MarkReadyRequest, db: Session = Depends(get_db)):
    """标记章节音频已完成/未完成"""
    chapter = db.query(models.Chapter).filter(
        models.Chapter.book_id == book_id,
        models.Chapter.number == chapter_num
    ).first()
    
    if not chapter:
        raise HTTPException(status_code=404, detail="章节不存在")
    
    # 更新状态
    chapter.audio_ready = request.ready
    db.commit()
    
    return {
        "success": True,
        "book_id": book_id,
        "chapter_num": chapter_num,
        "audio_ready": request.ready
    }


@router.get("/status/{book_id}")
async def get_book_audio_status(book_id: int, db: Session = Depends(get_db)):
    """获取整本书的音频审核状态"""
    chapters = db.query(models.Chapter).filter(
        models.Chapter.book_id == book_id
    ).order_by(models.Chapter.number).all()
    
    result = []
    for ch in chapters:
        # 统计音频数量
        total = db.query(models.Sentence).filter(
            models.Sentence.chapter_id == ch.id
        ).count()
        
        has_audio = db.query(models.Sentence).filter(
            models.Sentence.chapter_id == ch.id,
            models.Sentence.audio_generated == True
        ).count()
        
        result.append({
            "chapter_num": ch.number,
            "title": ch.title,
            "total_sentences": total,
            "has_audio": has_audio,
            "audio_ready": ch.audio_ready if hasattr(ch, 'audio_ready') else False
        })
    
    return {"chapters": result}


# ========== 精细切割工具 API ==========

class MergeAudioRequest(BaseModel):
    sentence_ids: List[int]


class SliceAndSaveRequest(BaseModel):
    sentence_ids: List[int]
    start_time: float
    end_time: float
    target_sentence_id: int


@router.post("/merge-audio")
async def merge_audio(request: MergeAudioRequest, db: Session = Depends(get_db)):
    """合并多个句子的音频（固定使用原始切割版）"""
    import subprocess
    import tempfile
    from fastapi.responses import FileResponse
    
    if len(request.sentence_ids) == 0:
        raise HTTPException(status_code=400, detail="没有选择句子")
    
    # 获取音频文件路径 - 只使用原始切割版
    audio_files = []
    for sid in request.sentence_ids:
        sentence = db.query(models.Sentence).filter(models.Sentence.id == sid).first()
        if not sentence:
            raise HTTPException(status_code=400, detail=f"句子 {sid} 不存在")
        
        # 只使用原始切割版
        audio_filename = sentence.audio_slice_filename
        if not audio_filename:
            raise HTTPException(status_code=400, detail=f"句子 {sid} 没有原始切割版音频")
        
        audio_path = Path(settings.audio_path) / audio_filename
        if not audio_path.exists():
            raise HTTPException(status_code=400, detail=f"音频文件不存在: {audio_filename}")
        
        audio_files.append(str(audio_path))
    
    # 如果只有一个文件，直接返回
    if len(audio_files) == 1:
        return FileResponse(audio_files[0], media_type="audio/mpeg")
    
    # 使用 ffmpeg 合并
    try:
        with tempfile.NamedTemporaryFile(suffix='.txt', delete=False, mode='w') as f:
            for af in audio_files:
                f.write(f"file '{af}'\n")
            concat_list = f.name
        
        with tempfile.NamedTemporaryFile(suffix='.mp3', delete=False) as f:
            output_path = f.name
        
        cmd = [
            'ffmpeg', '-y', '-f', 'concat', '-safe', '0',
            '-i', concat_list,
            '-acodec', 'libmp3lame', '-q:a', '2',
            output_path
        ]
        
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        
        # 清理临时文件
        Path(concat_list).unlink(missing_ok=True)
        
        if result.returncode != 0:
            raise Exception(f"FFmpeg error: {result.stderr}")
        
        return FileResponse(output_path, media_type="audio/mpeg", filename="merged.mp3")
        
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=500, detail="合并超时")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/slice-and-save")
async def slice_and_save(request: SliceAndSaveRequest, db: Session = Depends(get_db)):
    """从合并的音频中切割指定片段并保存到精细切割版"""
    import subprocess
    import tempfile
    import shutil
    from datetime import datetime
    import uuid
    
    if len(request.sentence_ids) == 0:
        raise HTTPException(status_code=400, detail="没有选择句子")
    
    if request.end_time <= request.start_time:
        raise HTTPException(status_code=400, detail="终点必须大于起点")
    
    # 验证目标句子
    target_sentence = db.query(models.Sentence).filter(
        models.Sentence.id == request.target_sentence_id
    ).first()
    
    if not target_sentence:
        raise HTTPException(status_code=404, detail="目标句子不存在")
    
    # 获取音频文件路径 - 只使用原始切割版
    audio_files = []
    for sid in request.sentence_ids:
        sentence = db.query(models.Sentence).filter(models.Sentence.id == sid).first()
        if not sentence:
            raise HTTPException(status_code=400, detail=f"句子 {sid} 不存在")
        
        # 只使用原始切割版
        audio_filename = sentence.audio_slice_filename
        if not audio_filename:
            raise HTTPException(status_code=400, detail=f"句子 {sid} 没有原始切割版音频")
        
        audio_path = Path(settings.audio_path) / audio_filename
        if not audio_path.exists():
            raise HTTPException(status_code=400, detail=f"音频文件不存在: {audio_filename}")
        
        audio_files.append(str(audio_path))
    
    try:
        # 备份原有的精细切割版音频（如果存在）
        backup_dir = Path(settings.audio_path) / "backup"
        backup_dir.mkdir(exist_ok=True)
        
        old_manual = getattr(target_sentence, 'audio_manual_filename', None)
        if old_manual:
            original_file = Path(settings.audio_path) / old_manual
            if original_file.exists():
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                backup_name = f"{original_file.stem}_{timestamp}{original_file.suffix}"
                backup_path = backup_dir / backup_name
                shutil.copy2(original_file, backup_path)
        
        # 如果多个文件，先合并
        if len(audio_files) > 1:
            with tempfile.NamedTemporaryFile(suffix='.txt', delete=False, mode='w') as f:
                for af in audio_files:
                    f.write(f"file '{af}'\n")
                concat_list = f.name
            
            with tempfile.NamedTemporaryFile(suffix='.mp3', delete=False) as f:
                merged_path = f.name
            
            cmd = [
                'ffmpeg', '-y', '-f', 'concat', '-safe', '0',
                '-i', concat_list,
                '-acodec', 'libmp3lame', '-q:a', '2',
                merged_path
            ]
            
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            Path(concat_list).unlink(missing_ok=True)
            
            if result.returncode != 0:
                raise Exception(f"FFmpeg merge error: {result.stderr}")
            
            source_audio = merged_path
        else:
            source_audio = audio_files[0]
            merged_path = None
        
        # 切割 - 保存到 manual 文件
        duration = request.end_time - request.start_time
        output_filename = f"ch{target_sentence.chapter_id}_s{target_sentence.id}_manual.mp3"
        output_path = Path(settings.audio_path) / output_filename
        
        # 使用临时文件作为输出
        with tempfile.NamedTemporaryFile(suffix='.mp3', delete=False) as f:
            temp_output = f.name
        
        cmd = [
            'ffmpeg', '-y',
            '-i', source_audio,
            '-ss', str(request.start_time),
            '-t', str(duration),
            '-acodec', 'libmp3lame', '-q:a', '2',
            temp_output
        ]
        
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        
        # 清理合并临时文件
        if merged_path:
            Path(merged_path).unlink(missing_ok=True)
        
        if result.returncode != 0:
            Path(temp_output).unlink(missing_ok=True)
            raise Exception(f"FFmpeg slice error: {result.stderr}")
        
        # 移动临时文件到最终位置
        shutil.move(temp_output, output_path)
        
        # 更新数据库 - 保存到精细切割字段，并切换到使用该版本
        target_sentence.audio_manual_filename = output_filename
        target_sentence.audio_source = 'manual'
        target_sentence.audio_filename = output_filename
        target_sentence.audio_generated = True
        db.commit()
        
        return {
            "success": True,
            "sentence_id": target_sentence.id,
            "filename": output_filename,
            "duration": round(duration, 2)
        }
        
    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=500, detail="处理超时")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ========== 音频版本切换 API ==========

class SwitchAudioSourceRequest(BaseModel):
    source: str  # 'slice' or 'tts'


@router.post("/switch-source/{sentence_id}")
async def switch_audio_source(sentence_id: int, request: SwitchAudioSourceRequest, db: Session = Depends(get_db)):
    """切换句子的音频版本（slice/slice_dg/manual/tts）"""
    valid_sources = ['slice', 'slice_dg', 'manual', 'tts']
    if request.source not in valid_sources:
        raise HTTPException(status_code=400, detail=f"source 必须是 {valid_sources} 之一")

    sentence = db.query(models.Sentence).filter(models.Sentence.id == sentence_id).first()
    if not sentence:
        raise HTTPException(status_code=404, detail="句子不存在")

    # 检查目标版本是否存在
    if request.source == 'slice':
        if not sentence.audio_slice_filename:
            raise HTTPException(status_code=400, detail="没有本地切割版音频")
        sentence.audio_source = 'slice'
        sentence.audio_filename = sentence.audio_slice_filename
    elif request.source == 'slice_dg':
        slice_dg_file = getattr(sentence, 'audio_slice_dg_filename', None)
        if not slice_dg_file:
            raise HTTPException(status_code=400, detail="没有 Deepgram 切割版音频")
        sentence.audio_source = 'slice_dg'
        sentence.audio_filename = slice_dg_file
    elif request.source == 'manual':
        manual_file = getattr(sentence, 'audio_manual_filename', None)
        if not manual_file:
            raise HTTPException(status_code=400, detail="没有精细切割版音频")
        sentence.audio_source = 'manual'
        sentence.audio_filename = manual_file
    else:  # tts
        if not sentence.audio_tts_filename:
            raise HTTPException(status_code=400, detail="没有 TTS 版音频")
        sentence.audio_source = 'tts'
        sentence.audio_filename = sentence.audio_tts_filename

    sentence.audio_generated = True
    db.commit()

    return {
        "success": True,
        "sentence_id": sentence_id,
        "audio_source": sentence.audio_source,
        "audio_filename": sentence.audio_filename
    }


@router.get("/audio/{source}/{sentence_id}")
async def get_audio_by_source(source: str, sentence_id: int, db: Session = Depends(get_db)):
    """获取指定版本的音频（slice/slice_dg/manual/tts）"""
    from fastapi.responses import FileResponse

    valid_sources = ['slice', 'slice_dg', 'manual', 'tts']
    if source not in valid_sources:
        raise HTTPException(status_code=400, detail=f"source 必须是 {valid_sources} 之一")

    sentence = db.query(models.Sentence).filter(models.Sentence.id == sentence_id).first()
    if not sentence:
        raise HTTPException(status_code=404, detail="句子不存在")

    if source == 'slice':
        filename = sentence.audio_slice_filename
    elif source == 'slice_dg':
        filename = getattr(sentence, 'audio_slice_dg_filename', None)
    elif source == 'manual':
        filename = getattr(sentence, 'audio_manual_filename', None)
    else:  # tts
        filename = sentence.audio_tts_filename

    if not filename:
        source_names = {'slice': '本地切割', 'slice_dg': 'Deepgram切割', 'manual': '精细切割', 'tts': 'TTS'}
        raise HTTPException(status_code=404, detail=f"没有{source_names.get(source, source)}版音频")

    audio_path = Path(settings.audio_path) / filename
    if not audio_path.exists():
        raise HTTPException(status_code=404, detail="音频文件不存在")

    return FileResponse(audio_path, media_type="audio/mpeg", filename=filename)


# ========== 章节原始音频功能 ==========

@router.get("/chapter-audio/{chapter_id}")
async def get_chapter_source_audio(chapter_id: int, db: Session = Depends(get_db)):
    """获取章节原始音频文件"""
    from fastapi.responses import FileResponse
    
    chapter = db.query(models.Chapter).filter(models.Chapter.id == chapter_id).first()
    if not chapter:
        raise HTTPException(status_code=404, detail="章节不存在")
    
    source_audio = getattr(chapter, 'source_audio_filename', None)
    if not source_audio:
        raise HTTPException(status_code=404, detail="章节没有设置原始音频文件")
    
    # 支持完整路径或相对路径
    if source_audio.startswith('/'):
        audio_path = Path(source_audio)
    else:
        audio_path = Path(settings.audio_path) / source_audio
    
    if not audio_path.exists():
        raise HTTPException(status_code=404, detail=f"音频文件不存在: {source_audio}")
    
    return FileResponse(audio_path, media_type="audio/mpeg", filename=audio_path.name)
    
    return FileResponse(audio_path, media_type="audio/mpeg", filename=source_audio)


@router.get("/chapter-audio-info/{chapter_id}")
async def get_chapter_audio_info(chapter_id: int, db: Session = Depends(get_db)):
    """获取章节音频信息"""
    chapter = db.query(models.Chapter).filter(models.Chapter.id == chapter_id).first()
    if not chapter:
        raise HTTPException(status_code=404, detail="章节不存在")
    
    source_audio = getattr(chapter, 'source_audio_filename', None)
    has_source = False
    
    if source_audio:
        # 支持完整路径或相对路径
        if source_audio.startswith('/'):
            audio_path = Path(source_audio)
        else:
            audio_path = Path(settings.audio_path) / source_audio
        has_source = audio_path.exists()
    
    return {
        "chapter_id": chapter_id,
        "source_audio_filename": source_audio,
        "has_source_audio": has_source
    }


@router.post("/set-chapter-audio/{chapter_id}")
async def set_chapter_source_audio(chapter_id: int, filename: str = Query(...), db: Session = Depends(get_db)):
    """设置章节原始音频文件（支持完整路径或文件名）"""
    chapter = db.query(models.Chapter).filter(models.Chapter.id == chapter_id).first()
    if not chapter:
        raise HTTPException(status_code=404, detail="章节不存在")
    
    # 支持完整路径或仅文件名
    if filename.startswith('/'):
        audio_path = Path(filename)
    else:
        # 在多个目录中搜索
        audio_path = None
        for search_dir in [Path(settings.audio_path), Path(settings.audio_path).parent / "uploads"]:
            candidate = search_dir / filename
            if candidate.exists():
                audio_path = candidate
                break
        
        if not audio_path:
            audio_path = Path(settings.audio_path) / filename
    
    if not audio_path.exists():
        raise HTTPException(status_code=404, detail=f"音频文件不存在: {filename}")
    
    # 保存完整路径
    chapter.source_audio_filename = str(audio_path)
    db.commit()
    
    return {"success": True, "filename": str(audio_path)}


@router.get("/estimate-position/{sentence_id}")
async def estimate_sentence_position(sentence_id: int, db: Session = Depends(get_db)):
    """估算句子在章节原始音频中的大致位置

    使用相邻句子夹逼法：
    1. 找到前一个有音频的句子，累加它之前所有音频时长 + 它自己的时长 = 当前句子开始位置
    2. 找到后一个有音频的句子，累加它之前所有音频时长 = 当前句子结束位置
    3. 如果没有后续有音频的句子，用文本长度估算
    """
    import subprocess

    def get_audio_duration(audio_file):
        """获取音频文件时长"""
        if not audio_file:
            return 0.0
        audio_path = Path(settings.audio_path) / audio_file
        if not audio_path.exists():
            return 0.0
        try:
            cmd = [
                'ffprobe', '-v', 'quiet', '-show_entries', 'format=duration',
                '-of', 'default=noprint_wrappers=1:nokey=1', str(audio_path)
            ]
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                return float(result.stdout.strip())
        except:
            pass
        return 0.0

    sentence = db.query(models.Sentence).filter(models.Sentence.id == sentence_id).first()
    if not sentence:
        raise HTTPException(status_code=404, detail="句子不存在")

    chapter_id = sentence.chapter_id
    order_index = sentence.order_index

    def get_sentence_audio_duration(s):
        """根据句子的 audio_source 获取正确音频文件的时长"""
        # 优先使用当前选定的音频源
        if s.audio_source == 'manual' and s.audio_manual_filename:
            return get_audio_duration(s.audio_manual_filename)
        elif s.audio_source == 'slice_dg' and s.audio_slice_dg_filename:
            return get_audio_duration(s.audio_slice_dg_filename)
        elif s.audio_source == 'slice' and s.audio_slice_filename:
            return get_audio_duration(s.audio_slice_filename)
        elif s.audio_source == 'tts' and s.audio_tts_filename:
            return get_audio_duration(s.audio_tts_filename)
        # 没有指定源时，按优先级尝试: manual > slice_dg > slice > tts
        if s.audio_manual_filename:
            dur = get_audio_duration(s.audio_manual_filename)
            if dur > 0:
                return dur
        if s.audio_slice_dg_filename:
            dur = get_audio_duration(s.audio_slice_dg_filename)
            if dur > 0:
                return dur
        if s.audio_slice_filename:
            dur = get_audio_duration(s.audio_slice_filename)
            if dur > 0:
                return dur
        if s.audio_tts_filename:
            dur = get_audio_duration(s.audio_tts_filename)
            if dur > 0:
                return dur
        return 0.0

    # ========== 计算开始位置 ==========
    # 累加当前句子之前所有有音频句子的时长（使用实际选定的音频版本）
    prev_sentences = db.query(models.Sentence).filter(
        models.Sentence.chapter_id == chapter_id,
        models.Sentence.order_index < order_index
    ).order_by(models.Sentence.order_index).all()

    estimated_start = 0.0
    prev_with_audio = None
    for s in prev_sentences:
        dur = get_sentence_audio_duration(s)
        if dur > 0:
            estimated_start += dur
            prev_with_audio = s

    # ========== 计算结束位置 ==========
    # 如果当前句子有音频，直接用
    current_duration = get_sentence_audio_duration(sentence)
    duration_source = "audio" if current_duration > 0 else "none"
    estimated_end = None
    next_with_audio = None

    if current_duration == 0:
        # 找到下一个有音频的句子
        next_sentences = db.query(models.Sentence).filter(
            models.Sentence.chapter_id == chapter_id,
            models.Sentence.order_index > order_index
        ).order_by(models.Sentence.order_index).all()

        for next_s in next_sentences:
            next_dur = get_sentence_audio_duration(next_s)
            if next_dur > 0:
                next_with_audio = next_s
                # 计算从开头到这个句子的所有音频时长 = 这个句子的开始位置 = 当前句子的结束位置
                # 注意：这里我们假设有音频的句子之间没有大的间隙
                estimated_end = estimated_start  # 从当前句子的开始位置开始
                # 累加当前句子到下一个有音频句子之间所有句子（不包括下一个）的文本估算时长
                between_sentences = db.query(models.Sentence).filter(
                    models.Sentence.chapter_id == chapter_id,
                    models.Sentence.order_index >= order_index,
                    models.Sentence.order_index < next_s.order_index
                ).all()

                for bs in between_sentences:
                    bs_dur = get_sentence_audio_duration(bs)
                    if bs_dur > 0:
                        estimated_end += bs_dur
                    elif bs.original_text:
                        # 用文本长度估算
                        word_count = len(bs.original_text.split())
                        estimated_end += word_count / 2.5

                current_duration = estimated_end - estimated_start
                duration_source = "neighbor_estimate"
                break

        # 如果找不到下一个有音频的句子，用文本长度估算
        if estimated_end is None and sentence.original_text:
            word_count = len(sentence.original_text.split())
            current_duration = word_count / 2.5  # 2.5 词/秒
            estimated_end = estimated_start + current_duration
            duration_source = "text_estimate"

    if estimated_end is None:
        estimated_end = estimated_start + current_duration

    return {
        "sentence_id": sentence_id,
        "order_index": order_index,
        "estimated_start": round(estimated_start, 2),
        "estimated_end": round(estimated_end, 2),
        "current_duration": round(current_duration, 2),
        "prev_sentences_count": len(prev_sentences),
        "duration_source": duration_source,
        "prev_audio_sentence": {
            "id": prev_with_audio.id,
            "paragraph_num": prev_with_audio.paragraph_num
        } if prev_with_audio else None,
        "next_audio_sentence": {
            "id": next_with_audio.id,
            "paragraph_num": next_with_audio.paragraph_num
        } if next_with_audio else None
    }


@router.get("/list-audio-files")
async def list_audio_files():
    """列出音频目录中的文件（用于选择章节原始音频）"""
    files = []
    
    # 搜索多个目录
    search_dirs = [
        Path(settings.audio_path),  # /app/data/audio
        Path(settings.audio_path).parent / "uploads",  # /app/data/uploads
    ]
    
    for audio_dir in search_dirs:
        if not audio_dir.exists():
            continue
            
        for f in audio_dir.iterdir():
            if f.is_file() and f.suffix.lower() in ['.mp3', '.m4a', '.wav', '.flac', '.aac']:
                # 排除切割后的小文件（通常以 ch*_s* 开头）
                if not (f.name.startswith('ch') and '_s' in f.name):
                    files.append({
                        "name": f.name,
                        "path": str(f),  # 完整路径
                        "size_mb": round(f.stat().st_size / 1024 / 1024, 2),
                        "dir": audio_dir.name
                    })
    
    files.sort(key=lambda x: x['name'])
    return {"files": files}


class SliceFromChapterRequest(BaseModel):
    chapter_id: int
    target_sentence_id: int
    start_time: float
    end_time: float


@router.post("/slice-from-chapter")
async def slice_from_chapter_audio(request: SliceFromChapterRequest, db: Session = Depends(get_db)):
    """从章节原始音频中切割指定片段并保存到句子"""
    import subprocess
    import tempfile
    import shutil
    from datetime import datetime
    
    if request.end_time <= request.start_time:
        raise HTTPException(status_code=400, detail="终点必须大于起点")
    
    # 获取章节
    chapter = db.query(models.Chapter).filter(models.Chapter.id == request.chapter_id).first()
    if not chapter:
        raise HTTPException(status_code=404, detail="章节不存在")
    
    source_audio = getattr(chapter, 'source_audio_filename', None)
    if not source_audio:
        raise HTTPException(status_code=400, detail="章节没有设置原始音频文件")
    
    # 支持完整路径或相对路径
    if source_audio.startswith('/'):
        source_path = Path(source_audio)
    else:
        source_path = Path(settings.audio_path) / source_audio
    
    if not source_path.exists():
        raise HTTPException(status_code=404, detail=f"章节音频文件不存在: {source_audio}")
    
    # 验证目标句子
    target_sentence = db.query(models.Sentence).filter(
        models.Sentence.id == request.target_sentence_id
    ).first()
    
    if not target_sentence:
        raise HTTPException(status_code=404, detail="目标句子不存在")
    
    if target_sentence.chapter_id != request.chapter_id:
        raise HTTPException(status_code=400, detail="句子不属于该章节")
    
    try:
        # 备份原有的精细切割版音频（如果存在）
        backup_dir = Path(settings.audio_path) / "backup"
        backup_dir.mkdir(exist_ok=True)
        
        old_manual = getattr(target_sentence, 'audio_manual_filename', None)
        if old_manual:
            original_file = Path(settings.audio_path) / old_manual
            if original_file.exists():
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                backup_name = f"{original_file.stem}_{timestamp}{original_file.suffix}"
                backup_path = backup_dir / backup_name
                shutil.copy2(original_file, backup_path)
        
        # 切割
        duration = request.end_time - request.start_time
        output_filename = f"ch{target_sentence.chapter_id}_s{target_sentence.id}_manual.mp3"
        output_path = Path(settings.audio_path) / output_filename
        
        # 使用临时文件作为输出
        with tempfile.NamedTemporaryFile(suffix='.mp3', delete=False) as f:
            temp_output = f.name
        
        cmd = [
            'ffmpeg', '-y',
            '-i', str(source_path),
            '-ss', str(request.start_time),
            '-t', str(duration),
            '-acodec', 'libmp3lame', '-q:a', '2',
            temp_output
        ]
        
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        
        if result.returncode != 0:
            Path(temp_output).unlink(missing_ok=True)
            raise Exception(f"FFmpeg error: {result.stderr}")
        
        # 移动临时文件到最终位置
        shutil.move(temp_output, output_path)

        # 更新数据库 - 保存到精细切割字段
        target_sentence.audio_manual_filename = output_filename
        target_sentence.audio_source = 'manual'
        target_sentence.audio_filename = output_filename
        target_sentence.audio_generated = True
        db.commit()

        return {
            "success": True,
            "sentence_id": target_sentence.id,
            "filename": output_filename,
            "duration": round(duration, 2)
        }

    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=500, detail="处理超时")
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ========== 音频源标记 API (Checker 页面用) ==========

class SetAudioSourceRequest(BaseModel):
    source: str  # 'slice' / 'slice_dg' / 'manual' / 'tts'


@router.post("/set-source/{sentence_id}")
async def set_audio_source(sentence_id: int, request: SetAudioSourceRequest, db: Session = Depends(get_db)):
    """设置句子的音频源标记（不检查文件存在性）"""
    sentence = db.query(models.Sentence).filter(models.Sentence.id == sentence_id).first()
    if not sentence:
        raise HTTPException(status_code=404, detail="句子不存在")

    # 验证 source 值
    valid_sources = ['slice', 'slice_dg', 'manual', 'tts']
    if request.source not in valid_sources:
        raise HTTPException(status_code=400, detail=f"无效的音频源，必须是: {', '.join(valid_sources)}")

    sentence.audio_source = request.source
    sentence.audio_issue = False  # 标记音频源时清除问题标记
    sentence.audio_issue_note = None
    db.commit()

    return {
        "success": True,
        "sentence_id": sentence_id,
        "audio_source": sentence.audio_source
    }


# ========== 音频问题标记 API ==========

class MarkAudioIssueRequest(BaseModel):
    has_issue: bool
    note: Optional[str] = None


@router.post("/mark-issue/{sentence_id}")
async def mark_audio_issue(sentence_id: int, request: MarkAudioIssueRequest, db: Session = Depends(get_db)):
    """标记/取消标记句子的音频问题"""
    sentence = db.query(models.Sentence).filter(models.Sentence.id == sentence_id).first()
    if not sentence:
        raise HTTPException(status_code=404, detail="句子不存在")

    sentence.audio_issue = request.has_issue
    sentence.audio_issue_note = request.note if request.has_issue else None
    db.commit()

    return {
        "success": True,
        "sentence_id": sentence_id,
        "audio_issue": sentence.audio_issue,
        "audio_issue_note": sentence.audio_issue_note
    }


@router.get("/issues/{book_id}/{chapter_num}")
async def get_chapter_audio_issues(book_id: int, chapter_num: int, db: Session = Depends(get_db)):
    """获取章节中有音频问题的句子列表"""
    # 获取章节
    chapter = db.query(models.Chapter).filter(
        models.Chapter.book_id == book_id,
        models.Chapter.number == chapter_num
    ).first()

    if not chapter:
        raise HTTPException(status_code=404, detail="章节不存在")

    # 获取有问题的句子
    issues = db.query(models.Sentence).filter(
        models.Sentence.chapter_id == chapter.id,
        models.Sentence.audio_issue == True
    ).order_by(models.Sentence.order_index).all()

    return {
        "chapter_id": chapter.id,
        "chapter_num": chapter.number,
        "total_issues": len(issues),
        "issues": [
            {
                "id": s.id,
                "paragraph_num": s.paragraph_num,
                "sentence_num": s.sentence_num,
                "order_index": s.order_index,
                "original_text": s.original_text[:100] + "..." if len(s.original_text) > 100 else s.original_text,
                "audio_issue_note": s.audio_issue_note,
                "audio_source": s.audio_source
            }
            for s in issues
        ]
    }
