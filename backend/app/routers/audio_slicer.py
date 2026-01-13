"""
Audio Slicer Router
有声书切割 API - 支持多引擎并行执行
"""

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, BackgroundTasks
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from pathlib import Path
from typing import Optional, List, Dict, Any
from pydantic import BaseModel
import asyncio
import shutil
import uuid
import json
import re
import time
from datetime import datetime

from ..database import get_db
from ..config import get_settings
from .. import models
from ..services.audio_slicer import audio_slicer, AlignedSentence

router = APIRouter(prefix="/audio-slicer", tags=["audio-slicer"])
settings = get_settings()

# 任务存储 - 新结构支持多引擎独立状态
slice_tasks: Dict[str, Dict[str, Any]] = {}

# 引擎显示名称
ENGINE_NAMES = {
    "local": "🖥️ 本地 MLX Whisper",
    "deepgram": "☁️ Deepgram Nova-3"
}

UPLOAD_PATH = Path("/app/data/uploads")
UPLOAD_PATH.mkdir(parents=True, exist_ok=True)


class SliceRequest(BaseModel):
    book_id: int
    chapter_num: int
    audio_filename: str
    whisper_model: str = "medium"  # tiny, base, small, medium, large
    transcribe_sources: List[str] = ["auto"]  # auto, local, deepgram 或多选 ["local", "deepgram"]


class TranscribeConfigUpdate(BaseModel):
    local_whisper_url: Optional[str] = None
    deepgram_api_key: Optional[str] = None
    # 兼容旧版
    remote_url: Optional[str] = None


class AlignmentResult(BaseModel):
    sentence_id: int
    sentence_text: str
    matched_text: str
    start: float
    end: float
    confidence: float


@router.get("/check-dependencies")
async def check_dependencies():
    """检查转录服务和 ffmpeg 是否可用"""
    deps = audio_slicer.check_dependencies()
    config = audio_slicer.get_config()

    # 只要有任一转录服务可用，加上 ffmpeg，就可以工作
    has_transcribe = config.get('deepgram_configured') or config.get('local_whisper_configured')
    all_ok = deps.get('ffmpeg', False) and has_transcribe

    install_hints = []
    if not deps.get('ffmpeg'):
        install_hints.append("apt-get install ffmpeg")
    if not has_transcribe:
        install_hints.append("请配置 Deepgram API Key 或本地 Whisper 服务地址")

    return {
        "ready": all_ok,
        "dependencies": deps,
        "deepgram_configured": config.get('deepgram_configured', False),
        "local_whisper_configured": config.get('local_whisper_configured', False),
        "local_whisper_url": config.get('local_whisper_url'),
        # 兼容旧版
        "remote_configured": config.get('local_whisper_configured', False),
        "remote_url": config.get('local_whisper_url'),
        "install_hints": install_hints
    }


@router.get("/transcribe-config")
async def get_transcribe_config():
    """获取转录服务配置"""
    return audio_slicer.get_config()


@router.post("/transcribe-config")
async def update_transcribe_config(config: TranscribeConfigUpdate):
    """更新转录服务配置"""
    # 新版配置
    if config.local_whisper_url is not None:
        audio_slicer.set_local_whisper_url(config.local_whisper_url)
    if config.deepgram_api_key is not None:
        audio_slicer.set_deepgram_api_key(config.deepgram_api_key)
    # 兼容旧版
    if config.remote_url is not None and config.local_whisper_url is None:
        audio_slicer.set_local_whisper_url(config.remote_url)

    return {"success": True, "config": audio_slicer.get_config()}


@router.post("/test-local-whisper")
async def test_local_whisper():
    """测试本地 Whisper 服务连接"""
    result = await audio_slicer.test_local_whisper_connection()
    return result


@router.post("/test-deepgram")
async def test_deepgram():
    """测试 Deepgram API 连接"""
    result = await audio_slicer.test_deepgram_connection()
    return result


# 兼容旧版
@router.post("/test-remote")
async def test_remote_transcribe():
    """测试远程转录服务连接（兼容旧接口）"""
    result = await audio_slicer.test_local_whisper_connection()
    return result


class UploadMode(BaseModel):
    overwrite: bool = False


@router.post("/upload")
async def upload_audiobook(file: UploadFile = File(...), overwrite: bool = False):
    """上传有声书音频文件（保留原始文件名）

    Args:
        file: 音频文件
        overwrite: 是否覆盖已存在的同名文件
    """
    # 检查文件类型
    if not file.filename.lower().endswith(('.mp3', '.m4a', '.wav', '.flac', '.ogg')):
        raise HTTPException(status_code=400, detail="不支持的音频格式，请上传 MP3/M4A/WAV/FLAC/OGG")

    # 保留原始文件名
    filename = file.filename
    filepath = UPLOAD_PATH / filename
    renamed = False

    # 如果文件已存在
    if filepath.exists():
        if overwrite:
            # 覆盖模式：删除旧文件
            filepath.unlink()
        else:
            # 重命名模式：添加序号
            stem = Path(filename).stem
            ext = Path(filename).suffix
            counter = 1
            while filepath.exists():
                filename = f"{stem}_{counter}{ext}"
                filepath = UPLOAD_PATH / filename
                counter += 1
            renamed = True

    with open(filepath, "wb") as f:
        shutil.copyfileobj(file.file, f)

    file_size = filepath.stat().st_size

    return {
        "success": True,
        "filename": filename,
        "original_name": file.filename,
        "size_mb": round(file_size / 1024 / 1024, 2),
        "renamed": renamed,
        "overwritten": overwrite and not renamed
    }


@router.get("/uploads")
async def list_uploads():
    """列出已上传的音频文件"""
    files = []
    audio_extensions = ('.mp3', '.m4a', '.wav', '.flac', '.ogg')

    if not UPLOAD_PATH.exists():
        return {"files": []}

    for f in UPLOAD_PATH.iterdir():
        if f.is_file() and f.suffix.lower() in audio_extensions:
            files.append({
                "filename": f.name,
                "size_mb": round(f.stat().st_size / 1024 / 1024, 2),
                "path": str(f)
            })

    files.sort(key=lambda x: x["filename"])
    return {"files": files}


@router.delete("/uploads/{filename:path}")
async def delete_upload(filename: str):
    """删除上传的音频文件"""
    filepath = UPLOAD_PATH / filename
    if filepath.exists():
        filepath.unlink()
        return {"success": True}
    raise HTTPException(status_code=404, detail="文件不存在")


@router.get("/uploads/check/{filename:path}")
async def check_upload_exists(filename: str):
    """检查文件是否已存在"""
    filepath = UPLOAD_PATH / filename
    return {
        "exists": filepath.exists(),
        "filename": filename
    }


class AssociateAudioRequest(BaseModel):
    book_id: int
    chapter_num: int
    audio_filename: str


class BatchAssociateItem(BaseModel):
    filename: str
    chapter_num: int


class BatchAssociateRequest(BaseModel):
    book_id: int
    associations: List[BatchAssociateItem]


def extract_chapter_num(filename: str) -> Optional[int]:
    """从文件名提取章节号

    支持格式:
    - CH01 THE BOY WHO LIVED.mp3
    - Chapter 01.mp3 / chapter_01.mp3
    - 01.mp3 / 1.mp3
    """
    name = filename.rsplit('.', 1)[0]  # 去掉扩展名

    patterns = [
        r'(?i)ch(\d+)',              # CH01, ch01 (优先匹配)
        r'(?i)chapter[_\s-]*(\d+)',  # Chapter 01, chapter_01
        r'^(\d+)[_\s-]',             # 01_title, 01 title
        r'^(\d+)$',                  # 纯数字 01
    ]

    for pattern in patterns:
        match = re.search(pattern, name)
        if match:
            return int(match.group(1))

    return None


@router.post("/associate")
async def associate_audio_to_chapter(request: AssociateAudioRequest, db: Session = Depends(get_db)):
    """将音频文件关联到章节（不执行切割，仅建立关联供审核时使用）"""
    chapter = db.query(models.Chapter).filter(
        models.Chapter.book_id == request.book_id,
        models.Chapter.number == request.chapter_num
    ).first()

    if not chapter:
        raise HTTPException(status_code=404, detail="章节不存在")

    audio_path = UPLOAD_PATH / request.audio_filename
    if not audio_path.exists():
        raise HTTPException(status_code=404, detail="音频文件不存在")

    chapter.source_audio_filename = str(audio_path)
    db.commit()

    return {
        "success": True,
        "book_id": request.book_id,
        "chapter_num": request.chapter_num,
        "audio_filename": request.audio_filename,
        "message": f"已关联音频到第 {request.chapter_num} 章"
    }


@router.get("/associations/{book_id}")
async def get_audio_associations(book_id: int, db: Session = Depends(get_db)):
    """获取书籍各章节的音频关联和切割情况"""
    chapters = db.query(models.Chapter).filter(
        models.Chapter.book_id == book_id
    ).order_by(models.Chapter.number).all()

    result = []
    for ch in chapters:
        # 检查该章节是否有句子已切割（有 audio_slice_filename）
        sliced_count = db.query(models.Sentence).filter(
            models.Sentence.chapter_id == ch.id,
            models.Sentence.audio_slice_filename.isnot(None),
            models.Sentence.audio_slice_filename != ""
        ).count()

        total_sentences = db.query(models.Sentence).filter(
            models.Sentence.chapter_id == ch.id
        ).count()

        # 提取关联音频的文件名（不含路径）
        source_audio_name = None
        if ch.source_audio_filename:
            source_audio_name = Path(ch.source_audio_filename).name

        result.append({
            "chapter_num": ch.number,
            "title": ch.title,
            "source_audio": ch.source_audio_filename,
            "source_audio_name": source_audio_name,
            "has_audio": bool(ch.source_audio_filename),
            "sliced_count": sliced_count,
            "total_sentences": total_sentences,
            "is_sliced": sliced_count > 0
        })

    return {"chapters": result}


@router.post("/auto-match/{book_id}")
async def auto_match_audio_files(book_id: int, db: Session = Depends(get_db)):
    """自动匹配上传的音频文件到章节"""
    # 获取书籍的所有章节
    chapters = db.query(models.Chapter).filter(
        models.Chapter.book_id == book_id
    ).order_by(models.Chapter.number).all()

    if not chapters:
        raise HTTPException(status_code=404, detail="书籍不存在或没有章节")

    chapter_map = {ch.number: ch for ch in chapters}
    chapter_nums = set(ch.number for ch in chapters)

    # 获取已上传的音频文件
    if not UPLOAD_PATH.exists():
        return {"matches": [], "unmatched_files": [], "unmatched_chapters": list(chapter_nums)}

    audio_extensions = ('.mp3', '.m4a', '.wav', '.flac', '.ogg')
    audio_files = [
        f.name for f in UPLOAD_PATH.iterdir()
        if f.is_file() and f.suffix.lower() in audio_extensions
    ]
    audio_files.sort()

    # 自动匹配
    matches = []
    matched_chapters = set()

    for filename in audio_files:
        chapter_num = extract_chapter_num(filename)
        chapter = chapter_map.get(chapter_num) if chapter_num else None

        if chapter and chapter_num not in matched_chapters:
            # 检查是否已经关联
            already_associated = bool(chapter.source_audio_filename)
            # 检查现有关联的文件名是否与当前文件相同
            current_audio = Path(chapter.source_audio_filename).name if chapter.source_audio_filename else None

            matches.append({
                "filename": filename,
                "chapter_num": chapter_num,
                "chapter_title": chapter.title,
                "confidence": "high",
                "already_associated": already_associated,
                "current_audio": current_audio
            })
            matched_chapters.add(chapter_num)
        else:
            matches.append({
                "filename": filename,
                "chapter_num": None,
                "chapter_title": None,
                "confidence": "none",
                "already_associated": False,
                "current_audio": None
            })

    # 统计
    unmatched_files = [m["filename"] for m in matches if m["chapter_num"] is None]
    unmatched_chapters = sorted(list(chapter_nums - matched_chapters))

    return {
        "matches": matches,
        "unmatched_files": unmatched_files,
        "unmatched_chapters": unmatched_chapters,
        "total_files": len(audio_files),
        "total_chapters": len(chapters)
    }


@router.post("/batch-associate")
async def batch_associate_audio(request: BatchAssociateRequest, db: Session = Depends(get_db)):
    """批量关联音频文件到章节"""
    results = []
    success_count = 0

    for item in request.associations:
        try:
            chapter = db.query(models.Chapter).filter(
                models.Chapter.book_id == request.book_id,
                models.Chapter.number == item.chapter_num
            ).first()

            if not chapter:
                results.append({
                    "chapter_num": item.chapter_num,
                    "filename": item.filename,
                    "success": False,
                    "error": "章节不存在"
                })
                continue

            audio_path = UPLOAD_PATH / item.filename
            if not audio_path.exists():
                results.append({
                    "chapter_num": item.chapter_num,
                    "filename": item.filename,
                    "success": False,
                    "error": "音频文件不存在"
                })
                continue

            chapter.source_audio_filename = str(audio_path)
            success_count += 1
            results.append({
                "chapter_num": item.chapter_num,
                "filename": item.filename,
                "success": True
            })

        except Exception as e:
            results.append({
                "chapter_num": item.chapter_num,
                "filename": item.filename,
                "success": False,
                "error": str(e)
            })

    db.commit()

    return {
        "success": success_count > 0,
        "associated_count": success_count,
        "total_requested": len(request.associations),
        "results": results
    }


@router.post("/start-task")
async def start_slice_task(
    request: SliceRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    """启动音频切割任务 - 支持多引擎并行执行

    支持同时使用多种转录服务：
    - transcribe_sources: ["auto"] 自动选择
    - transcribe_sources: ["local"] 仅本地 Whisper
    - transcribe_sources: ["deepgram"] 仅 Deepgram
    - transcribe_sources: ["local", "deepgram"] 两者并行执行
    """
    # 检查依赖
    deps = audio_slicer.check_dependencies()
    config = audio_slicer.get_config()

    if not deps.get('ffmpeg'):
        raise HTTPException(status_code=400, detail="FFmpeg 未安装，请运行: apt-get install ffmpeg")

    # 确定要使用的转录来源
    sources = request.transcribe_sources
    if "auto" in sources:
        # 自动选择：优先 Deepgram
        if config.get('deepgram_configured'):
            sources = ["deepgram"]
        elif config.get('local_whisper_configured'):
            sources = ["local"]
        else:
            raise HTTPException(status_code=400, detail="请配置 Deepgram API Key 或本地 Whisper 服务地址")
    else:
        # 验证所选来源是否已配置
        if "local" in sources and not config.get('local_whisper_configured'):
            raise HTTPException(status_code=400, detail="本地 Whisper 服务未配置")
        if "deepgram" in sources and not config.get('deepgram_configured'):
            raise HTTPException(status_code=400, detail="Deepgram API Key 未配置")

    # 检查章节
    chapter = db.query(models.Chapter).filter(
        models.Chapter.book_id == request.book_id,
        models.Chapter.number == request.chapter_num
    ).first()

    if not chapter:
        raise HTTPException(status_code=404, detail="章节不存在")

    # 检查句子
    sentences = db.query(models.Sentence).filter(
        models.Sentence.chapter_id == chapter.id
    ).order_by(models.Sentence.order_index).all()

    if not sentences:
        raise HTTPException(status_code=400, detail="该章节没有句子数据，请先导入分析")

    # 检查音频文件
    audio_path = UPLOAD_PATH / request.audio_filename
    if not audio_path.exists():
        raise HTTPException(status_code=404, detail="音频文件不存在")

    # 创建任务 - 新结构
    task_id = str(uuid.uuid4())[:8]

    # 初始化每个引擎的状态
    engines = {}
    timestamp = datetime.now().strftime("%H:%M:%S")
    for source in sources:
        source_label = ENGINE_NAMES.get(source, source)
        engines[source] = {
            "status": "pending",  # pending, running, completed, failed, cancelled
            "progress": 0,
            "stage": "等待开始",
            "logs": [f"[{timestamp}] {source_label} 已加入队列，等待启动..."],
            "result": None,
            "error": None,
            "started_at": None,
            "completed_at": None,
            "task_ref": None  # asyncio.Task 引用，用于取消
        }

    slice_tasks[task_id] = {
        "status": "running",
        "cancelled": False,
        "created_at": datetime.now().isoformat(),
        "engines": engines,
        "sources": sources,
        "common": {
            "chapter_id": chapter.id,
            "book_id": request.book_id,
            "chapter_num": request.chapter_num,
            "total_sentences": len(sentences),
            "audio_path": str(audio_path),
            "whisper_model": request.whisper_model
        },
        "sentences": [{"id": s.id, "original_text": s.original_text, "order_index": s.order_index} for s in sentences]
    }

    # 启动后台任务 - 并行执行所有引擎
    background_tasks.add_task(
        run_parallel_slice_task,
        task_id
    )

    return {
        "task_id": task_id,
        "status": "started",
        "sentence_count": len(sentences),
        "transcribe_sources": sources,
        "engines": list(engines.keys()),
        # 兼容旧版
        "use_remote": "local" in sources
    }


async def run_parallel_slice_task(task_id: str):
    """并行执行多引擎切割任务"""
    task = slice_tasks.get(task_id)
    if not task:
        return

    sources = task["sources"]
    common = task["common"]
    sentences = task["sentences"]

    # 创建每个引擎的任务
    engine_tasks = []
    for source in sources:
        engine_task = asyncio.create_task(
            run_single_engine_task(task_id, source)
        )
        task["engines"][source]["task_ref"] = engine_task
        engine_tasks.append(engine_task)

    # 并行等待所有引擎完成（允许部分失败）
    await asyncio.gather(*engine_tasks, return_exceptions=True)

    # 检查整体状态
    all_completed = all(
        task["engines"][s]["status"] in ("completed", "failed", "cancelled")
        for s in sources
    )

    if all_completed:
        # 判断整体状态
        has_success = any(task["engines"][s]["status"] == "completed" for s in sources)
        all_cancelled = all(task["engines"][s]["status"] == "cancelled" for s in sources)

        if all_cancelled:
            task["status"] = "cancelled"
        elif has_success:
            task["status"] = "completed"
        else:
            task["status"] = "failed"


async def run_single_engine_task(task_id: str, source: str):
    """执行单个引擎的转录和切割任务"""
    task = slice_tasks.get(task_id)
    if not task:
        return

    engine = task["engines"].get(source)
    if not engine:
        return

    common = task["common"]
    sentences = task["sentences"]
    audio_path = common["audio_path"]
    chapter_id = common["chapter_id"]
    whisper_model = common["whisper_model"]
    total_sentences = common["total_sentences"]

    source_label = ENGINE_NAMES.get(source, source)

    def add_log(message: str):
        timestamp = datetime.now().strftime("%H:%M:%S")
        engine["logs"].append(f"[{timestamp}] {message}")

    def update_progress(stage: str, progress: int, message: str = None):
        engine["stage"] = stage
        engine["progress"] = progress
        if message:
            add_log(message)

    try:
        engine["status"] = "running"
        engine["started_at"] = datetime.now().isoformat()
        add_log(f"开始处理，共 {total_sentences} 句")

        # 检查是否被取消
        if task.get("cancelled") or engine.get("status") == "cancelled":
            engine["status"] = "cancelled"
            add_log("任务已取消")
            return

        # 1. 转录音频
        update_progress("transcribing", 5, f"正在转录音频...")

        segments, actual_source = await audio_slicer.transcribe_audio(
            audio_path,
            language="en",
            model=whisper_model,
            source=source,
            progress_callback=lambda stage, msg: update_progress(
                stage,
                10 if stage == "transcribing" else 30,
                msg
            )
        )

        # 检查取消
        if task.get("cancelled") or engine.get("status") == "cancelled":
            engine["status"] = "cancelled"
            add_log("任务已取消")
            return

        word_count = sum(len(s.words) for s in segments)
        update_progress("transcribed", 35, f"转录完成: {len(segments)} 段, {word_count} 词")

        # 2. 对齐句子
        update_progress("aligning", 40, "正在对齐句子...")

        aligned = audio_slicer.align_sentences(
            segments,
            sentences,
            progress_callback=lambda stage, msg: update_progress(
                stage,
                50 if stage == "aligning" else 60,
                msg
            )
        )

        # 检查取消
        if task.get("cancelled") or engine.get("status") == "cancelled":
            engine["status"] = "cancelled"
            add_log("任务已取消")
            return

        matched_count = sum(1 for a in aligned if a.confidence > 0.5)
        update_progress("aligned", 65, f"对齐完成: {matched_count}/{len(aligned)} 句匹配成功")

        # 3. 切割音频
        update_progress("slicing", 70, "正在切割音频片段...")

        slice_results = await audio_slicer.slice_audio(
            audio_path,
            aligned,
            chapter_id,
            source=source,
            progress_callback=lambda stage, msg: update_progress(
                stage,
                80 if stage == "slicing" else 95,
                msg
            )
        )

        # 检查取消
        if task.get("cancelled") or engine.get("status") == "cancelled":
            engine["status"] = "cancelled"
            add_log("任务已取消")
            return

        update_progress("completed", 100, f"切割完成: {len(slice_results)} 个音频片段")

        # 保存结果
        engine["status"] = "completed"
        engine["completed_at"] = datetime.now().isoformat()
        engine["result"] = {
            "matched_count": matched_count,
            "sliced_count": len(slice_results),
            "audio_files": slice_results,
            "alignments": [
                {
                    "sentence_id": a.sentence_id,
                    "sentence_text": a.sentence_text,
                    "matched_text": a.matched_text,
                    "start": round(a.start, 2),
                    "end": round(a.end, 2),
                    "confidence": round(a.confidence, 2),
                    "has_audio": a.sentence_id in slice_results
                }
                for a in aligned
            ]
        }

    except asyncio.CancelledError:
        engine["status"] = "cancelled"
        engine["completed_at"] = datetime.now().isoformat()
        add_log("任务被取消")

    except Exception as e:
        import traceback
        engine["status"] = "failed"
        engine["error"] = str(e)
        engine["completed_at"] = datetime.now().isoformat()
        add_log(f"错误: {str(e)}")
        traceback.print_exc()


@router.get("/task/{task_id}")
async def get_task_status(task_id: str):
    """获取任务状态 - 返回每个引擎的独立状态"""
    if task_id not in slice_tasks:
        raise HTTPException(status_code=404, detail="任务不存在")

    task = slice_tasks[task_id]

    # 构建引擎状态（不包含 task_ref）
    engines_status = {}
    for source, engine in task.get("engines", {}).items():
        engines_status[source] = {
            "status": engine["status"],
            "progress": engine["progress"],
            "stage": engine["stage"],
            "logs": engine["logs"][-30:],  # 最近30条日志
            "error": engine.get("error"),
            "started_at": engine.get("started_at"),
            "completed_at": engine.get("completed_at"),
            "result": engine.get("result")
        }

    # 计算整体进度（所有引擎的平均值）
    total_progress = 0
    if engines_status:
        total_progress = sum(e["progress"] for e in engines_status.values()) // len(engines_status)

    return {
        "task_id": task_id,
        "status": task["status"],
        "cancelled": task.get("cancelled", False),
        "created_at": task.get("created_at"),
        "sources": task.get("sources", []),
        "common": task.get("common", {}),
        "engines": engines_status,
        "total_progress": total_progress,
        # 兼容旧版 - 使用第一个完成的引擎结果
        "progress": total_progress,
        "stage": _get_overall_stage(engines_status),
        "logs": _merge_engine_logs(engines_status),
        "result": _build_combined_result(task),
        "error": _get_first_error(engines_status)
    }


def _get_overall_stage(engines: dict) -> str:
    """获取整体阶段描述"""
    stages = [e["stage"] for e in engines.values() if e["stage"]]
    if not stages:
        return "准备中"
    # 返回正在运行的引擎的阶段
    for source, e in engines.items():
        if e["status"] == "running":
            label = ENGINE_NAMES.get(source, source)
            return f"{label}: {e['stage']}"
    return stages[0]


def _merge_engine_logs(engines: dict) -> list:
    """合并所有引擎的日志（兼容旧版）"""
    all_logs = []
    for source, e in engines.items():
        label = ENGINE_NAMES.get(source, source)
        for log in e.get("logs", [])[-10:]:
            all_logs.append(f"{label}: {log}")
    return all_logs[-20:]


def _get_first_error(engines: dict) -> str:
    """获取第一个错误信息"""
    for e in engines.values():
        if e.get("error"):
            return e["error"]
    return None


def _build_combined_result(task: dict) -> dict:
    """构建合并后的结果（兼容旧版）"""
    engines = task.get("engines", {})
    common = task.get("common", {})

    # 找到第一个完成的引擎
    completed_engines = [
        (source, e) for source, e in engines.items()
        if e["status"] == "completed" and e.get("result")
    ]

    if not completed_engines:
        return None

    # 合并所有完成引擎的结果
    all_audio_files = {}
    source_stats = {}
    primary_alignments = None
    primary_source = None

    for source, e in completed_engines:
        result = e["result"]
        source_stats[source] = {
            "matched": result.get("matched_count", 0),
            "sliced": result.get("sliced_count", 0)
        }
        all_audio_files[source] = result.get("audio_files", {})

        # 第一个完成的作为主要来源
        if primary_alignments is None:
            primary_alignments = result.get("alignments", [])
            primary_source = source

    # 计算每个句子有哪些音频来源
    for alignment in (primary_alignments or []):
        sentence_id = alignment["sentence_id"]
        audio_sources = []
        for source, files in all_audio_files.items():
            if sentence_id in files:
                audio_sources.append(source)
        alignment["audio_sources"] = audio_sources

    return {
        "chapter_id": common.get("chapter_id"),
        "source_audio_path": common.get("audio_path"),
        "total_sentences": common.get("total_sentences"),
        "sources_used": task.get("sources", []),
        "primary_source": primary_source,
        "source_stats": source_stats,
        "matched_sentences": sum(1 for a in (primary_alignments or []) if a.get("confidence", 0) > 0.5),
        "sliced_files": len(all_audio_files.get(primary_source, {})) if primary_source else 0,
        "alignments": primary_alignments or [],
        "audio_files_by_source": all_audio_files,
        "audio_files": all_audio_files.get(primary_source, {}) if primary_source else {}
    }


@router.post("/cancel-task/{task_id}")
async def cancel_task(task_id: str):
    """取消整个任务（所有引擎）"""
    if task_id not in slice_tasks:
        raise HTTPException(status_code=404, detail="任务不存在")

    task = slice_tasks[task_id]

    # 标记整体取消
    task["cancelled"] = True

    # 取消所有引擎
    cancelled_engines = []
    for source, engine in task.get("engines", {}).items():
        if engine["status"] in ("pending", "running"):
            engine["status"] = "cancelled"
            # 尝试取消 asyncio Task
            task_ref = engine.get("task_ref")
            if task_ref and not task_ref.done():
                task_ref.cancel()
            cancelled_engines.append(source)

    task["status"] = "cancelled"

    return {
        "success": True,
        "task_id": task_id,
        "cancelled_engines": cancelled_engines,
        "message": f"已取消任务，停止了 {len(cancelled_engines)} 个引擎"
    }


@router.post("/cancel-engine/{task_id}/{engine}")
async def cancel_engine(task_id: str, engine: str):
    """取消单个引擎"""
    if task_id not in slice_tasks:
        raise HTTPException(status_code=404, detail="任务不存在")

    task = slice_tasks[task_id]
    engine_data = task.get("engines", {}).get(engine)

    if not engine_data:
        raise HTTPException(status_code=404, detail=f"引擎 {engine} 不存在")

    if engine_data["status"] not in ("pending", "running"):
        return {
            "success": False,
            "message": f"引擎 {engine} 状态为 {engine_data['status']}，无法取消"
        }

    # 标记取消
    engine_data["status"] = "cancelled"
    timestamp = datetime.now().strftime("%H:%M:%S")
    engine_data["logs"].append(f"[{timestamp}] 用户取消了任务")

    # 尝试取消 asyncio Task
    task_ref = engine_data.get("task_ref")
    if task_ref and not task_ref.done():
        task_ref.cancel()

    return {
        "success": True,
        "task_id": task_id,
        "engine": engine,
        "message": f"已取消 {ENGINE_NAMES.get(engine, engine)}"
    }


class ApplyOptions(BaseModel):
    force_replace: bool = False  # 强制替换已审核的句子


@router.post("/apply/{task_id}")
async def apply_slice_result(
    task_id: str,
    options: ApplyOptions = None,
    db: Session = Depends(get_db)
):
    """将切割结果应用到数据库 - 支持多来源

    Args:
        task_id: 任务ID
        options: 应用选项
            - force_replace: 是否强制替换已审核的句子（默认 False）
    """
    if options is None:
        options = ApplyOptions()

    if task_id not in slice_tasks:
        raise HTTPException(status_code=404, detail="任务不存在")

    task = slice_tasks[task_id]

    # 检查是否有完成的引擎
    engines = task.get("engines", {})
    has_completed = any(e["status"] == "completed" for e in engines.values())

    if not has_completed:
        raise HTTPException(status_code=400, detail="没有已完成的引擎")

    # 使用动态生成的合并结果
    result = _build_combined_result(task)
    if not result:
        raise HTTPException(status_code=400, detail="没有可应用的结果")

    # 获取章节信息
    chapter_id = result.get("chapter_id")
    common = task.get("common", {})
    book_id = common.get("book_id")
    chapter_num = common.get("chapter_num")

    # 更新章节的原始音频路径
    source_audio_path = result.get("source_audio_path")
    if chapter_id and source_audio_path:
        chapter = db.query(models.Chapter).filter(models.Chapter.id == chapter_id).first()
        if chapter:
            chapter.source_audio_filename = source_audio_path

    # 加载已审核的句子ID
    reviewed_ids = set()
    if not options.force_replace and book_id and chapter_num:
        progress_file = Path(settings.audio_path).parent / "review_progress" / f"book{book_id}_ch{chapter_num}.json"
        if progress_file.exists():
            try:
                with open(progress_file) as f:
                    progress_data = json.load(f)
                    reviewed_ids = set(progress_data.get("reviewed_ids", []))
            except Exception:
                pass

    # 获取各来源的音频文件
    audio_files_by_source = result.get("audio_files_by_source", {})
    local_files = audio_files_by_source.get("local", {})
    deepgram_files = audio_files_by_source.get("deepgram", {})

    # 如果没有分来源数据，使用旧格式
    if not audio_files_by_source and result.get("audio_files"):
        local_files = result["audio_files"]

    updated_local = 0
    updated_deepgram = 0
    skipped_reviewed = 0  # 跳过已审核的
    backed_up = 0  # 备份的文件数

    # 备份目录
    audio_path = Path(settings.audio_path)
    backup_dir = audio_path / "backup"
    backup_dir.mkdir(exist_ok=True)

    # 获取所有涉及的 sentence_id
    all_sentence_ids = set(local_files.keys()) | set(deepgram_files.keys())

    for sentence_id in all_sentence_ids:
        sentence = db.query(models.Sentence).filter(models.Sentence.id == int(sentence_id)).first()
        if not sentence:
            continue

        sid = int(sentence_id)

        # 跳过已审核通过的章节
        chapter = db.query(models.Chapter).filter(models.Chapter.id == sentence.chapter_id).first()
        if chapter and chapter.audio_ready:
            skipped_reviewed += 1
            continue

        # 跳过已审核的句子（根据 review_progress）
        if sid in reviewed_ids and not options.force_replace:
            skipped_reviewed += 1
            continue

        # 备份旧的切割文件（如果存在）
        for old_filename in [sentence.audio_slice_filename, sentence.audio_slice_dg_filename]:
            if old_filename:
                old_path = audio_path / old_filename
                if old_path.exists():
                    # 备份文件名: 原名_backup_时间戳.mp3
                    from datetime import datetime
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    backup_name = old_path.stem + f"_backup_{timestamp}" + old_path.suffix
                    backup_path = backup_dir / backup_name
                    try:
                        import shutil
                        shutil.copy2(old_path, backup_path)
                        backed_up += 1
                    except Exception:
                        pass

        # 只保存切割文件名，不修改 audio_source（用户在审核时选择）
        if sentence_id in local_files:
            sentence.audio_slice_filename = local_files[sentence_id]
            updated_local += 1

        if sentence_id in deepgram_files:
            sentence.audio_slice_dg_filename = deepgram_files[sentence_id]
            updated_deepgram += 1

        # 注意：不自动修改 audio_source 和 audio_filename
        # 用户需要在音频审核页面手动选择使用哪个版本

    db.commit()

    message_parts = []
    if updated_local > 0:
        message_parts.append(f"本地切割 {updated_local} 句")
    if updated_deepgram > 0:
        message_parts.append(f"Deepgram {updated_deepgram} 句")
    if skipped_reviewed > 0:
        message_parts.append(f"跳过已审核 {skipped_reviewed} 句")
    if backed_up > 0:
        message_parts.append(f"备份 {backed_up} 个旧文件")

    return {
        "success": True,
        "updated_local": updated_local,
        "updated_deepgram": updated_deepgram,
        "updated": updated_local + updated_deepgram,
        "skipped_reviewed": skipped_reviewed,
        "backed_up": backed_up,
        "force_replace": options.force_replace,
        "message": "已保存: " + ", ".join(message_parts) if message_parts else "无更新",
        "source_audio_saved": bool(source_audio_path),
        "note": "切割结果已保存，请到音频审核页面选择使用哪个版本"
    }


@router.get("/preview/{task_id}/{sentence_id}")
async def preview_alignment(task_id: str, sentence_id: int):
    """预览某句话的对齐结果"""
    if task_id not in slice_tasks:
        raise HTTPException(status_code=404, detail="任务不存在")
    
    task = slice_tasks[task_id]
    if not task["result"]:
        raise HTTPException(status_code=400, detail="任务结果不可用")
    
    alignments = task["result"].get("alignments", [])
    for a in alignments:
        if a["sentence_id"] == sentence_id:
            return a
    
    raise HTTPException(status_code=404, detail="未找到该句子的对齐结果")
