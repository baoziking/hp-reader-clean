"""
分析任务 API - 用于自动化内容生成流程
支持任务队列：创建任务 → 后台处理 → 实时存储结果
"""

from fastapi import APIRouter, HTTPException, Depends, BackgroundTasks
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sqlalchemy.sql import func
from typing import List, Optional
from datetime import datetime
from pathlib import Path
import json
import asyncio

from ..database import get_db, SessionLocal
from .. import models, schemas

router = APIRouter(prefix="/admin/analysis", tags=["analysis"])

# 全局任务处理状态
_task_processor_running = False


# ============================================================
# 分析任务 API
# ============================================================

@router.post("/task/create", response_model=schemas.AnalysisTask)
async def create_analysis_task(
    request: schemas.AnalysisTaskCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    """
    创建分析任务并加入队列
    任务会在后台按顺序执行，每个句子分析完立即存库
    """
    # 计算句子总数
    total_sentences = 0
    if request.segment_data and "paragraphs" in request.segment_data:
        for p in request.segment_data["paragraphs"]:
            total_sentences += len(p.get("sentences", []))

    if total_sentences == 0:
        raise HTTPException(status_code=400, detail="没有需要分析的句子")

    # 创建任务
    task = models.AnalysisTask(
        book_id=request.book_id,
        chapter_num=request.chapter_num,
        prompt_id=request.prompt_id,
        status="pending",
        segment_data=request.segment_data,
        total_sentences=total_sentences,
        processed_sentences=0,
        logs=[{
            "time": datetime.now().isoformat(),
            "message": f"任务已创建，共 {total_sentences} 个句子待分析",
            "type": "info"
        }]
    )

    db.add(task)
    db.commit()
    db.refresh(task)

    # 启动后台任务处理器（如果没有运行）
    background_tasks.add_task(start_task_processor)

    return task


@router.get("/tasks", response_model=List[schemas.AnalysisTask])
async def get_all_tasks(
    book_id: Optional[int] = None,
    status: Optional[str] = None,
    limit: int = 50,
    db: Session = Depends(get_db)
):
    """获取任务列表"""
    query = db.query(models.AnalysisTask)
    if book_id:
        query = query.filter(models.AnalysisTask.book_id == book_id)
    if status:
        query = query.filter(models.AnalysisTask.status == status)
    tasks = query.order_by(models.AnalysisTask.created_at.desc()).limit(limit).all()
    return tasks


@router.get("/task/{task_id}/results", response_model=List[schemas.AnalysisResult])
async def get_task_results(task_id: int, db: Session = Depends(get_db)):
    """获取任务的分析结果"""
    results = db.query(models.AnalysisResult).filter(
        models.AnalysisResult.task_id == task_id
    ).order_by(
        models.AnalysisResult.paragraph_num,
        models.AnalysisResult.sentence_num
    ).all()
    return results


@router.post("/task/{task_id}/cancel")
async def cancel_task(task_id: int, db: Session = Depends(get_db)):
    """取消任务"""
    task = db.query(models.AnalysisTask).filter(
        models.AnalysisTask.id == task_id
    ).first()

    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    if task.status not in ["pending", "running"]:
        raise HTTPException(status_code=400, detail=f"任务状态 {task.status} 不可取消")

    task.status = "cancelled"
    task.logs = (task.logs or []) + [{
        "time": datetime.now().isoformat(),
        "message": "任务已取消",
        "type": "warning"
    }]
    db.commit()

    return {"success": True, "message": "任务已取消"}


class ImportResultsRequest(BaseModel):
    """导入分析结果请求"""
    book_id: int
    chapter_num: int
    prompt_id: Optional[int] = None
    results: List[dict]  # [{paragraph_num, sentence_num, original_text, raw_response, translation, vocabulary, success}, ...]


@router.post("/import-results")
async def import_analysis_results(
    request: ImportResultsRequest,
    db: Session = Depends(get_db)
):
    """
    导入已有的分析结果到数据库
    用于从 JSON 文件导入之前分析的数据
    """
    # 创建任务记录
    task = models.AnalysisTask(
        book_id=request.book_id,
        chapter_num=request.chapter_num,
        prompt_id=request.prompt_id,
        status="completed",
        total_sentences=len(request.results),
        processed_sentences=len(request.results),
        logs=[{
            "time": datetime.now().isoformat(),
            "message": f"从 JSON 导入 {len(request.results)} 条结果",
            "type": "info"
        }],
        completed_at=datetime.now()
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    # 导入结果
    success_count = 0
    for r in request.results:
        # 从 raw_response 中提取 grammar_data
        grammar_data = []
        if r.get('raw_response'):
            try:
                raw = json.loads(r['raw_response'])
                if 'sentences' in raw:
                    for sent in raw.get('sentences', []):
                        grammar_data.extend(sent.get('grammar', []))
            except:
                pass

        result = models.AnalysisResult(
            task_id=task.id,
            paragraph_num=r.get('paragraph_num', 0),
            sentence_num=r.get('sentence_num', 0),
            original_text=r.get('original_text', ''),
            content_type=r.get('content_type', 'normal'),  # 保留内容类型
            raw_response=r.get('raw_response', ''),
            translation=r.get('translation', ''),
            grammar_data=grammar_data if grammar_data else r.get('grammar_analysis', []),
            vocabulary_data=r.get('vocabulary', []),
            status='completed' if r.get('success') else 'failed'
        )
        db.add(result)
        success_count += 1

    db.commit()

    return {
        "success": True,
        "task_id": task.id,
        "imported_count": success_count
    }


@router.get("/task/pending", response_model=List[schemas.AnalysisTask])
async def get_pending_tasks(db: Session = Depends(get_db)):
    """获取所有待处理任务 - 供 Claude Code 轮询"""
    tasks = db.query(models.AnalysisTask).filter(
        models.AnalysisTask.status == "pending"
    ).order_by(models.AnalysisTask.created_at).all()

    return tasks


@router.get("/task/{task_id}", response_model=schemas.AnalysisTask)
async def get_analysis_task(task_id: int, db: Session = Depends(get_db)):
    """查询任务状态"""
    task = db.query(models.AnalysisTask).filter(
        models.AnalysisTask.id == task_id
    ).first()

    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    return task


@router.post("/task/{task_id}/start")
async def start_analysis_task(task_id: int, db: Session = Depends(get_db)):
    """开始处理任务 - Claude Code 调用"""
    task = db.query(models.AnalysisTask).filter(
        models.AnalysisTask.id == task_id
    ).first()

    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    if task.status != "pending":
        raise HTTPException(status_code=400, detail=f"任务状态不是 pending: {task.status}")

    # 更新状态
    task.status = "running"
    task.started_at = func.now()

    # 添加日志
    logs = task.logs or []
    logs.append({
        "time": datetime.now().isoformat(),
        "message": "开始处理任务",
        "type": "info"
    })
    task.logs = logs

    db.commit()
    db.refresh(task)

    return {
        "success": True,
        "task_id": task.id,
        "segment_data": task.segment_data,
        "total_sentences": task.total_sentences
    }


@router.post("/task/{task_id}/progress")
async def update_task_progress(
    task_id: int,
    processed: int,
    message: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """更新任务进度"""
    task = db.query(models.AnalysisTask).filter(
        models.AnalysisTask.id == task_id
    ).first()

    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    task.processed_sentences = processed

    if message:
        logs = task.logs or []
        logs.append({
            "time": datetime.now().isoformat(),
            "message": message,
            "type": "progress"
        })
        task.logs = logs

    db.commit()

    return {"success": True, "processed": processed}


@router.post("/task/{task_id}/complete")
async def complete_analysis_task(
    task_id: int,
    sentence_ids: List[int] = [],
    md_backup_path: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """完成任务 - Claude Code 处理完成后调用"""
    task = db.query(models.AnalysisTask).filter(
        models.AnalysisTask.id == task_id
    ).first()

    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    task.status = "completed"
    task.completed_at = func.now()
    task.result_summary = {
        "sentence_ids": sentence_ids,
        "md_backup_path": md_backup_path
    }

    logs = task.logs or []
    logs.append({
        "time": datetime.now().isoformat(),
        "message": f"任务完成，已导入 {len(sentence_ids)} 个句子",
        "type": "success"
    })
    task.logs = logs

    db.commit()

    return {
        "success": True,
        "sentence_count": len(sentence_ids),
        "md_backup_path": md_backup_path
    }


@router.post("/task/{task_id}/fail")
async def fail_analysis_task(
    task_id: int,
    error_message: str,
    db: Session = Depends(get_db)
):
    """标记任务失败"""
    task = db.query(models.AnalysisTask).filter(
        models.AnalysisTask.id == task_id
    ).first()

    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")

    task.status = "failed"
    task.completed_at = func.now()
    task.error_message = error_message

    logs = task.logs or []
    logs.append({
        "time": datetime.now().isoformat(),
        "message": f"任务失败: {error_message}",
        "type": "error"
    })
    task.logs = logs

    db.commit()

    return {"success": True}


# ============================================================
# 发布 API
# ============================================================

@router.post("/publish/{book_id}/{chapter_num}")
async def publish_chapter(
    book_id: int,
    chapter_num: int,
    db: Session = Depends(get_db)
):
    """上架章节"""
    chapter = db.query(models.Chapter).filter(
        models.Chapter.book_id == book_id,
        models.Chapter.number == chapter_num
    ).first()

    if not chapter:
        raise HTTPException(status_code=404, detail="章节不存在")

    if chapter.published:
        return {"success": True, "message": "章节已上架", "published_at": chapter.published_at}

    # 检查前置条件
    if chapter.sentence_count == 0:
        raise HTTPException(status_code=400, detail="章节没有导入任何句子")

    chapter.published = True
    chapter.published_at = func.now()

    db.commit()
    db.refresh(chapter)

    return {
        "success": True,
        "message": "章节已上架",
        "published_at": chapter.published_at
    }


@router.post("/unpublish/{book_id}/{chapter_num}")
async def unpublish_chapter(
    book_id: int,
    chapter_num: int,
    db: Session = Depends(get_db)
):
    """撤回上架"""
    chapter = db.query(models.Chapter).filter(
        models.Chapter.book_id == book_id,
        models.Chapter.number == chapter_num
    ).first()

    if not chapter:
        raise HTTPException(status_code=404, detail="章节不存在")

    chapter.published = False
    chapter.published_at = None

    db.commit()

    return {"success": True, "message": "已撤回上架"}


# ============================================================
# MD 备份 API
# ============================================================

@router.post("/backup/save")
async def save_backup(
    book_id: int,
    chapter_num: int,
    content: str,
    db: Session = Depends(get_db)
):
    """保存 MD 备份"""
    # 获取章节标题
    chapter = db.query(models.Chapter).filter(
        models.Chapter.book_id == book_id,
        models.Chapter.number == chapter_num
    ).first()

    title = chapter.title if chapter else f"Chapter_{chapter_num}"
    # 清理标题中的特殊字符
    safe_title = "".join(c if c.isalnum() or c in " _-" else "_" for c in title)
    safe_title = safe_title.replace(" ", "_")

    # 创建备份目录
    backup_dir = Path("/app/data/analysis_backup") / str(book_id)
    backup_dir.mkdir(parents=True, exist_ok=True)

    # 文件名
    filename = f"CH{chapter_num:02d}_{safe_title}.md"
    file_path = backup_dir / filename

    # 写入文件
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(content)

    return {
        "success": True,
        "file_path": str(file_path),
        "filename": filename
    }


@router.get("/backup/{book_id}/{chapter_num}")
async def get_backup(book_id: int, chapter_num: int):
    """读取 MD 备份"""
    backup_dir = Path("/app/data/analysis_backup") / str(book_id)

    # 查找匹配的文件
    pattern = f"CH{chapter_num:02d}_*.md"
    files = list(backup_dir.glob(pattern))

    if not files:
        raise HTTPException(status_code=404, detail="备份不存在")

    file_path = files[0]
    with open(file_path, "r", encoding="utf-8") as f:
        content = f.read()

    return {
        "success": True,
        "file_path": str(file_path),
        "content": content,
        "updated_at": datetime.fromtimestamp(file_path.stat().st_mtime).isoformat()
    }


# ============================================================
# 审核标记 API
# ============================================================

class ReviewMarkRequest(BaseModel):
    """审核标记请求体"""
    sentence_id: int
    mark_type: str  # "original_match" or "content_quality"
    value: bool
    note: Optional[str] = None
    issue_details: Optional[dict] = None  # 问题详情: {types: [], vocab_missing: [], vocab_remove: []}


@router.post("/review/mark")
async def mark_review(
    request: Optional[ReviewMarkRequest] = None,
    sentence_id: Optional[int] = None,
    mark_type: Optional[str] = None,
    value: Optional[bool] = None,
    note: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """标记句子审核状态

    支持两种方式:
    1. 查询参数: ?sentence_id=X&mark_type=original_match&value=true
    2. JSON body: {"sentence_id": X, "mark_type": "original_match", "value": false, "issue_details": {...}}
    """
    # 优先使用 JSON body
    if request:
        sentence_id = request.sentence_id
        mark_type = request.mark_type
        value = request.value
        note = request.note
        issue_details = request.issue_details
    else:
        issue_details = None

    # 验证必要参数
    if sentence_id is None or mark_type is None or value is None:
        raise HTTPException(status_code=400, detail="缺少必要参数: sentence_id, mark_type, value")

    # 验证句子存在
    sentence = db.query(models.Sentence).filter(
        models.Sentence.id == sentence_id
    ).first()

    if not sentence:
        raise HTTPException(status_code=404, detail="句子不存在")

    # 获取章节 ID
    chapter_id = sentence.chapter_id

    # 读取现有的审核进度文件
    review_dir = Path("/app/data/review_marks")
    review_dir.mkdir(parents=True, exist_ok=True)

    review_file = review_dir / f"chapter_{chapter_id}.json"

    if review_file.exists():
        with open(review_file, "r", encoding="utf-8") as f:
            review_data = json.load(f)
    else:
        review_data = {"marks": {}}

    # 更新标记
    if str(sentence_id) not in review_data["marks"]:
        review_data["marks"][str(sentence_id)] = {}

    review_data["marks"][str(sentence_id)][mark_type] = value
    if note:
        review_data["marks"][str(sentence_id)]["note"] = note
    if issue_details:
        review_data["marks"][str(sentence_id)]["issue_details"] = issue_details
    review_data["marks"][str(sentence_id)]["updated_at"] = datetime.now().isoformat()

    # 保存
    with open(review_file, "w", encoding="utf-8") as f:
        json.dump(review_data, f, ensure_ascii=False, indent=2)

    return {"success": True, "sentence_id": sentence_id, "mark_type": mark_type, "value": value}


@router.get("/review/status/{chapter_id}")
async def get_review_status(chapter_id: int, db: Session = Depends(get_db)):
    """获取章节审核状态"""
    # 获取章节所有句子
    sentences = db.query(models.Sentence).filter(
        models.Sentence.chapter_id == chapter_id
    ).order_by(models.Sentence.order_index).all()

    if not sentences:
        raise HTTPException(status_code=404, detail="章节没有句子")

    # 读取审核标记
    review_file = Path("/app/data/review_marks") / f"chapter_{chapter_id}.json"

    if review_file.exists():
        with open(review_file, "r", encoding="utf-8") as f:
            review_data = json.load(f)
    else:
        review_data = {"marks": {}}

    # 构建响应
    result = []
    original_matched = 0
    content_approved = 0

    for s in sentences:
        mark = review_data["marks"].get(str(s.id), {})
        result.append({
            "id": s.id,
            "order_index": s.order_index,
            "original_match": mark.get("original_match"),
            "content_quality": mark.get("content_quality"),
            "note": mark.get("note"),
            "issue_details": mark.get("issue_details"),
            "updated_at": mark.get("updated_at")
        })

        if mark.get("original_match") == True:
            original_matched += 1
        if mark.get("content_quality") == True:
            content_approved += 1

    return {
        "total": len(sentences),
        "original_matched": original_matched,
        "content_approved": content_approved,
        "sentences": result
    }


@router.post("/review/reset/{chapter_id}")
async def reset_chapter_review(chapter_id: int, db: Session = Depends(get_db)):
    """重置章节审核状态（会创建历史备份）"""
    review_dir = Path("/app/data/review_marks")
    history_dir = review_dir / "history"
    history_dir.mkdir(parents=True, exist_ok=True)

    review_file = review_dir / f"chapter_{chapter_id}.json"

    if not review_file.exists():
        return {"success": True, "message": "没有审核数据需要重置"}

    # 读取当前数据
    with open(review_file, "r", encoding="utf-8") as f:
        current_data = json.load(f)

    # 创建历史备份
    backup_time = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_file = history_dir / f"chapter_{chapter_id}_{backup_time}.json"

    # 保存备份（包含元数据）
    backup_data = {
        "backed_up_at": datetime.now().isoformat(),
        "reason": "reset",
        "marks": current_data.get("marks", {})
    }
    with open(backup_file, "w", encoding="utf-8") as f:
        json.dump(backup_data, f, ensure_ascii=False, indent=2)

    # 清空当前审核状态
    new_data = {"marks": {}, "reset_at": datetime.now().isoformat()}
    with open(review_file, "w", encoding="utf-8") as f:
        json.dump(new_data, f, ensure_ascii=False, indent=2)

    return {
        "success": True,
        "message": f"已重置章节审核状态",
        "backup_file": str(backup_file.name),
        "reset_count": len(current_data.get("marks", {}))
    }


@router.get("/review/history/{chapter_id}")
async def get_review_history(chapter_id: int):
    """获取章节审核历史列表"""
    history_dir = Path("/app/data/review_marks/history")

    if not history_dir.exists():
        return {"history": []}

    # 查找该章节的所有历史文件
    pattern = f"chapter_{chapter_id}_*.json"
    history_files = sorted(history_dir.glob(pattern), reverse=True)  # 最新的在前

    result = []
    for f in history_files[:20]:  # 最多返回20条
        try:
            with open(f, "r", encoding="utf-8") as file:
                data = json.load(file)

            result.append({
                "filename": f.name,
                "backed_up_at": data.get("backed_up_at"),
                "reason": data.get("reason", "unknown"),
                "mark_count": len(data.get("marks", {}))
            })
        except Exception:
            continue

    return {"history": result}


@router.post("/review/restore/{chapter_id}")
async def restore_review_history(chapter_id: int, filename: str):
    """恢复到指定历史版本"""
    history_dir = Path("/app/data/review_marks/history")
    review_dir = Path("/app/data/review_marks")

    history_file = history_dir / filename

    if not history_file.exists():
        raise HTTPException(status_code=404, detail="历史文件不存在")

    # 验证文件名属于该章节
    if not filename.startswith(f"chapter_{chapter_id}_"):
        raise HTTPException(status_code=400, detail="文件不属于该章节")

    # 读取历史数据
    with open(history_file, "r", encoding="utf-8") as f:
        history_data = json.load(f)

    # 先备份当前状态
    review_file = review_dir / f"chapter_{chapter_id}.json"
    if review_file.exists():
        with open(review_file, "r", encoding="utf-8") as f:
            current_data = json.load(f)

        backup_time = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_file = history_dir / f"chapter_{chapter_id}_{backup_time}.json"
        backup_data = {
            "backed_up_at": datetime.now().isoformat(),
            "reason": "before_restore",
            "marks": current_data.get("marks", {})
        }
        with open(backup_file, "w", encoding="utf-8") as f:
            json.dump(backup_data, f, ensure_ascii=False, indent=2)

    # 恢复历史数据
    restore_data = {
        "marks": history_data.get("marks", {}),
        "restored_at": datetime.now().isoformat(),
        "restored_from": filename
    }
    with open(review_file, "w", encoding="utf-8") as f:
        json.dump(restore_data, f, ensure_ascii=False, indent=2)

    return {
        "success": True,
        "message": f"已恢复到历史版本",
        "restored_from": filename,
        "mark_count": len(history_data.get("marks", {}))
    }


# ============================================================
# 对照匹配状态 API
# ============================================================

@router.post("/match/save/{chapter_id}")
async def save_match_status(chapter_id: int, qid: int, status: str, para_id: str = None):
    """保存单个句子的匹配状态，可选保存手动关联的段落ID（支持多段落，逗号分隔）"""
    if status not in ('auto', 'manual', 'failed', ''):
        raise HTTPException(status_code=400, detail="无效的匹配状态")

    match_dir = Path("/app/data/match_status")
    match_dir.mkdir(parents=True, exist_ok=True)

    match_file = match_dir / f"chapter_{chapter_id}.json"

    # 读取现有数据
    if match_file.exists():
        with open(match_file, "r", encoding="utf-8") as f:
            match_data = json.load(f)
    else:
        match_data = {"matches": {}}

    # 更新状态
    if status:
        entry = {
            "status": status,
            "updated_at": datetime.now().isoformat()
        }
        # 如果提供了段落ID，保存关联（支持多段落）
        if para_id is not None:
            # 检查是否为多段落（逗号分隔）
            if ',' in para_id:
                entry["para_id"] = [int(p.strip()) for p in para_id.split(',')]
            else:
                entry["para_id"] = int(para_id)
        match_data["matches"][str(qid)] = entry
    else:
        # 空状态表示清除
        match_data["matches"].pop(str(qid), None)

    match_data["last_updated"] = datetime.now().isoformat()

    # 保存
    with open(match_file, "w", encoding="utf-8") as f:
        json.dump(match_data, f, ensure_ascii=False, indent=2)

    return {"success": True, "qid": qid, "status": status}


@router.get("/match/status/{chapter_id}")
async def get_match_status(chapter_id: int):
    """获取章节的匹配状态"""
    match_file = Path("/app/data/match_status") / f"chapter_{chapter_id}.json"

    if not match_file.exists():
        return {"matches": {}}

    with open(match_file, "r", encoding="utf-8") as f:
        match_data = json.load(f)

    return {"matches": match_data.get("matches", {})}


@router.post("/match/reset/{chapter_id}")
async def reset_match_status(chapter_id: int):
    """重置章节的匹配状态"""
    match_file = Path("/app/data/match_status") / f"chapter_{chapter_id}.json"

    if match_file.exists():
        # 读取当前数据用于返回统计
        with open(match_file, "r", encoding="utf-8") as f:
            old_data = json.load(f)
        count = len(old_data.get("matches", {}))

        # 清空
        new_data = {"matches": {}, "reset_at": datetime.now().isoformat()}
        with open(match_file, "w", encoding="utf-8") as f:
            json.dump(new_data, f, ensure_ascii=False, indent=2)

        return {"success": True, "reset_count": count}

    return {"success": True, "reset_count": 0}


@router.get("/chapters/status-summary")
async def get_chapters_status_summary(book_id: int, db: Session = Depends(get_db)):
    """获取书籍所有章节的匹配/审核状态摘要，用于章节下拉框显示"""
    # 获取所有章节
    chapters = db.query(models.Chapter).filter(
        models.Chapter.book_id == book_id
    ).order_by(models.Chapter.number).all()

    result = {}
    match_dir = Path("/app/data/match_status")
    review_dir = Path("/app/data/review_marks")

    for ch in chapters:
        chapter_id = ch.id
        chapter_num = ch.number

        # 获取句子总数
        sentence_count = db.query(models.Sentence).filter(
            models.Sentence.chapter_id == chapter_id
        ).count()

        status = {
            "chapter_id": chapter_id,
            "chapter_num": chapter_num,
            "sentence_count": sentence_count,
            "match_total": 0,
            "match_done": 0,
            "review_done": 0
        }

        if sentence_count == 0:
            result[chapter_num] = status
            continue

        # 读取匹配状态
        match_file = match_dir / f"chapter_{chapter_id}.json"
        if match_file.exists():
            try:
                with open(match_file, "r", encoding="utf-8") as f:
                    match_data = json.load(f)
                matches = match_data.get("matches", {})
                # 统计已匹配数（auto或manual）
                matched = sum(1 for v in matches.values()
                             if v.get("status") in ("auto", "manual"))
                status["match_done"] = matched
                status["match_total"] = sentence_count
            except:
                pass

        # 读取审核状态
        review_file = review_dir / f"chapter_{chapter_id}.json"
        if review_file.exists():
            try:
                with open(review_file, "r", encoding="utf-8") as f:
                    review_data = json.load(f)
                marks = review_data.get("marks", {})
                # 统计已审核通过数（original_match = True）
                reviewed = sum(1 for v in marks.values()
                              if v.get("original_match") == True)
                status["review_done"] = reviewed
            except:
                pass

        result[chapter_num] = status

    return {"chapters": result}


# ============================================================
# DeepSeek 内容分析 API
# ============================================================

import httpx
from ..config import get_settings


class DeepSeekAnalyzeRequest(BaseModel):
    """DeepSeek 分析请求"""
    book_id: int
    chapter_num: int
    sentence_text: str
    paragraph_num: int
    sentence_num: int
    prompt_id: Optional[int] = None  # 可选的 prompt 模板 ID


class DeepSeekAnalyzeResponse(BaseModel):
    """DeepSeek 分析响应"""
    translation: str
    grammar_analysis: list
    vocabulary: list


@router.post("/deepseek/analyze-sentence")
async def analyze_sentence_with_deepseek(
    request: DeepSeekAnalyzeRequest,
    db: Session = Depends(get_db)
):
    """
    使用 DeepSeek 分析单个句子
    返回：翻译、语法分析、词汇
    支持指定 prompt_id 使用自定义模板
    """
    settings = get_settings()

    if not settings.ai_segment_api_key:
        raise HTTPException(status_code=500, detail="DeepSeek API key not configured")

    # 获取 prompt 模板
    prompt_template = None
    if request.prompt_id:
        prompt_template = db.query(models.PromptTemplate).filter(
            models.PromptTemplate.id == request.prompt_id,
            models.PromptTemplate.is_active == True
        ).first()
        if not prompt_template:
            raise HTTPException(status_code=404, detail=f"Prompt template {request.prompt_id} not found")
    else:
        # 使用默认模板
        prompt_template = db.query(models.PromptTemplate).filter(
            models.PromptTemplate.is_default == True,
            models.PromptTemplate.is_active == True
        ).first()

    # 如果有模板，使用模板；否则使用内置默认
    if prompt_template:
        # 替换模板中的占位符
        prompt = prompt_template.prompt_text.replace("{sentence_text}", request.sentence_text)
    else:
        # 内置默认 prompt
        prompt = f"""你是一位专业的英语教师，正在为中国学生分析 Harry Potter 原著中的句子。

请分析以下句子：
"{request.sentence_text}"

请完成以下任务并严格按照 JSON 格式返回：

1. **翻译**: 提供准确、流畅的中文翻译

2. **语法分析**: 找出 1-3 个重要的语法点，每个包含：
   - type: 语法类型名称（如"过去完成时"、"定语从句"等）
   - target: 句中对应的英文部分
   - details: 1-2 条简要说明
   - expansion: 5 个使用相同语法的例句（从 B1 到 C1 难度递增）

3. **词汇**: 找出 2-4 个重点词汇，每个包含：
   - word: 单词
   - pronunciation: 音标
   - pos: 词性缩写 (n./v./adj./adv./prep. 等)
   - level: CEFR 等级 (A2/B1/B2/C1)
   - definition: 中文释义

请严格按照以下 JSON 格式回复（不要包含其他内容）：
{{
    "translation": "中文翻译",
    "grammar_analysis": [
        {{
            "type": "语法类型",
            "target": "句中对应部分",
            "details": ["说明1", "说明2"],
            "expansion": [
                {{"en": "例句1", "cn": "翻译1", "level": "B1"}},
                {{"en": "例句2", "cn": "翻译2", "level": "B1"}},
                {{"en": "例句3", "cn": "翻译3", "level": "B2"}},
                {{"en": "例句4", "cn": "翻译4", "level": "B2"}},
                {{"en": "例句5", "cn": "翻译5", "level": "C1"}}
            ]
        }}
    ],
    "vocabulary": [
        {{
            "word": "单词",
            "pronunciation": "/音标/",
            "pos": "词性",
            "level": "B1",
            "definition": "中文释义"
        }}
    ]
}}"""

    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            response = await client.post(
                f"{settings.ai_segment_base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.ai_segment_api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": settings.ai_segment_model,
                    "messages": [
                        {"role": "user", "content": prompt}
                    ],
                    "temperature": 0.7,
                    "max_tokens": 4000
                }
            )

            if response.status_code != 200:
                raise HTTPException(
                    status_code=response.status_code,
                    detail=f"DeepSeek API error: {response.text}"
                )

            data = response.json()
            content = data["choices"][0]["message"]["content"]

            # 尝试解析 JSON 响应，如果失败则尝试 Markdown 格式
            try:
                json_content = content
                if "```json" in content:
                    json_content = content.split("```json")[1].split("```")[0]
                elif "```" in content:
                    # 可能是其他代码块，尝试提取
                    parts = content.split("```")
                    if len(parts) >= 2:
                        json_content = parts[1].split("```")[0]

                result = json.loads(json_content.strip())

                return {
                    "success": True,
                    "translation": result.get("translation", ""),
                    "grammar_analysis": result.get("grammar_analysis", []),
                    "vocabulary": result.get("vocabulary", []),
                    "raw_response": content
                }
            except json.JSONDecodeError:
                # JSON 解析失败，尝试 Markdown 格式解析
                from app.markdown_parser import parse_markdown_analysis
                try:
                    parsed = parse_markdown_analysis(content)

                    # 保留完整的多句结构
                    sentences_data = []
                    for sent in parsed.get("sentences", []):
                        grammar_items = []
                        for g in sent.get("grammar", []):
                            grammar_items.append({
                                "type": g.get("type", ""),
                                "target": g.get("description", ""),
                                "details": g.get("details", []),
                                "expansion": []  # Markdown 格式没有 expansion
                            })
                        sentences_data.append({
                            "text": sent.get("text", ""),
                            "grammar": grammar_items
                        })

                    # 同时提供合并后的 grammar_analysis（向后兼容）
                    grammar_analysis = []
                    for sent in sentences_data:
                        grammar_analysis.extend(sent.get("grammar", []))

                    vocabulary = []
                    for v in parsed.get("vocabulary", []):
                        vocabulary.append({
                            "word": v.get("word", ""),
                            "pronunciation": v.get("ipa", ""),
                            "pos": v.get("pos", ""),
                            "level": v.get("level", ""),
                            "definition": v.get("def", ""),
                            "tags": v.get("tags", [])
                        })

                    return {
                        "success": True,
                        "translation": parsed.get("translation", ""),
                        "sentences": sentences_data,  # 完整的多句结构
                        "grammar_analysis": grammar_analysis,  # 向后兼容
                        "vocabulary": vocabulary,
                        "phonetics": parsed.get("phonetics", ""),
                        "raw_response": content,
                        "format": "markdown"
                    }
                except Exception as md_error:
                    # Markdown 解析也失败
                    return {
                        "success": False,
                        "error": f"无法解析AI响应 (JSON和Markdown均失败): {str(md_error)}",
                        "translation": "",
                        "grammar_analysis": [],
                        "vocabulary": [],
                        "raw_response": content
                    }

    except json.JSONDecodeError as e:
        raise HTTPException(status_code=500, detail=f"Failed to parse API response: {str(e)}")
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="DeepSeek API timeout")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")


@router.post("/deepseek/batch-analyze")
async def batch_analyze_with_deepseek(
    book_id: int,
    chapter_num: int,
    segment_data: dict,
    db: Session = Depends(get_db)
):
    """
    批量分析分句数据（同步版本，用于测试）
    生产环境应使用 SSE 流式返回
    """
    settings = get_settings()

    if not settings.ai_segment_api_key:
        raise HTTPException(status_code=500, detail="DeepSeek API key not configured")

    # 获取章节信息
    chapter = db.query(models.Chapter).filter(
        models.Chapter.book_id == book_id,
        models.Chapter.number == chapter_num
    ).first()

    if not chapter:
        raise HTTPException(status_code=404, detail="Chapter not found")

    paragraphs = segment_data.get("paragraphs", [])
    results = []
    total_sentences = sum(len(p.get("sentences", [])) for p in paragraphs)
    processed = 0

    for p in paragraphs:
        for s in p.get("sentences", []):
            processed += 1
            try:
                # 调用单句分析
                analysis = await analyze_sentence_with_deepseek(
                    DeepSeekAnalyzeRequest(
                        book_id=book_id,
                        chapter_num=chapter_num,
                        sentence_text=s.get("text", ""),
                        paragraph_num=p.get("paragraph_num", 0),
                        sentence_num=s.get("sentence_num", 0)
                    )
                )

                results.append({
                    "paragraph_num": p.get("paragraph_num"),
                    "sentence_num": s.get("sentence_num"),
                    "original_text": s.get("text"),
                    "translation": analysis.get("translation"),
                    "grammar_analysis": analysis.get("grammar_analysis"),
                    "vocabulary": analysis.get("vocabulary"),
                    "success": True
                })

            except Exception as e:
                results.append({
                    "paragraph_num": p.get("paragraph_num"),
                    "sentence_num": s.get("sentence_num"),
                    "original_text": s.get("text"),
                    "error": str(e),
                    "success": False
                })

    return {
        "success": True,
        "total": total_sentences,
        "processed": processed,
        "results": results
    }


# ============================================================
# 后台任务处理器
# ============================================================

async def start_task_processor():
    """启动任务处理器（如果没有运行）"""
    global _task_processor_running
    if _task_processor_running:
        return

    _task_processor_running = True
    try:
        await process_task_queue()
    finally:
        _task_processor_running = False


async def process_task_queue():
    """处理任务队列 - 按顺序逐个执行"""
    from ..config import get_settings
    settings = get_settings()

    while True:
        db = SessionLocal()
        try:
            # 获取下一个待处理任务
            task = db.query(models.AnalysisTask).filter(
                models.AnalysisTask.status == "pending"
            ).order_by(models.AnalysisTask.created_at).first()

            if not task:
                # 没有待处理任务，退出
                break

            # 开始处理任务
            await process_single_task(task.id, settings)

        finally:
            db.close()

        # 短暂休息，避免过于频繁
        await asyncio.sleep(1)


async def process_single_task(task_id: int, settings):
    """处理单个任务"""
    db = SessionLocal()
    try:
        task = db.query(models.AnalysisTask).filter(
            models.AnalysisTask.id == task_id
        ).first()

        if not task or task.status != "pending":
            return

        # 更新状态为 running
        task.status = "running"
        task.started_at = datetime.now()
        task.logs = (task.logs or []) + [{
            "time": datetime.now().isoformat(),
            "message": "开始处理任务",
            "type": "info"
        }]
        db.commit()

        # 获取 prompt 模板
        prompt_template = None
        if task.prompt_id:
            prompt_template = db.query(models.PromptTemplate).filter(
                models.PromptTemplate.id == task.prompt_id,
                models.PromptTemplate.is_active == True
            ).first()
        if not prompt_template:
            prompt_template = db.query(models.PromptTemplate).filter(
                models.PromptTemplate.is_default == True,
                models.PromptTemplate.is_active == True
            ).first()

        # 处理每个句子
        paragraphs = task.segment_data.get("paragraphs", [])
        success_count = 0
        error_count = 0

        for p in paragraphs:
            for s in p.get("sentences", []):
                # 检查任务是否被取消
                db.refresh(task)
                if task.status == "cancelled":
                    return

                paragraph_num = p.get("paragraph_num", 0)
                sentence_num = s.get("index", 0)  # 注意: 前端用的是 index
                original_text = s.get("text", "")
                content_type = s.get("content_type", "normal")  # 保留内容类型

                # 创建结果记录
                result = models.AnalysisResult(
                    task_id=task_id,
                    paragraph_num=paragraph_num,
                    sentence_num=sentence_num,
                    original_text=original_text,
                    content_type=content_type,
                    status="pending"
                )
                db.add(result)
                db.commit()
                db.refresh(result)

                try:
                    # 调用 DeepSeek API
                    analysis = await call_deepseek_api(
                        original_text,
                        prompt_template,
                        settings
                    )

                    # 解析并保存结果
                    result.raw_response = analysis.get("raw_response", "")
                    result.translation = analysis.get("translation", "")
                    result.vocabulary_data = analysis.get("vocabulary", [])

                    # 从新格式中提取语法数据
                    grammar_data = []
                    if "sentences" in analysis:
                        for sent in analysis.get("sentences", []):
                            grammar_data.extend(sent.get("grammar", []))
                    else:
                        grammar_data = analysis.get("grammar_analysis", [])
                    result.grammar_data = grammar_data

                    result.status = "completed"
                    success_count += 1

                except Exception as e:
                    result.status = "failed"
                    result.error_message = str(e)
                    error_count += 1

                # 更新进度
                task.processed_sentences += 1
                db.commit()

        # 任务完成
        task.status = "completed"
        task.completed_at = datetime.now()
        task.result_summary = {
            "success_count": success_count,
            "error_count": error_count,
            "total": task.total_sentences
        }
        task.logs = (task.logs or []) + [{
            "time": datetime.now().isoformat(),
            "message": f"任务完成: 成功 {success_count}, 失败 {error_count}",
            "type": "success" if error_count == 0 else "warning"
        }]
        db.commit()

    except Exception as e:
        # 任务失败
        if task:
            task.status = "failed"
            task.error_message = str(e)
            task.logs = (task.logs or []) + [{
                "time": datetime.now().isoformat(),
                "message": f"任务失败: {str(e)}",
                "type": "error"
            }]
            db.commit()
    finally:
        db.close()


async def call_deepseek_api(sentence_text: str, prompt_template, settings) -> dict:
    """调用 DeepSeek API 分析单个句子"""
    import httpx

    # 构建 prompt
    if prompt_template:
        prompt = prompt_template.prompt_text.replace("{sentence_text}", sentence_text)
    else:
        prompt = f"请分析以下句子：\n{sentence_text}"

    async with httpx.AsyncClient(timeout=120.0) as client:
        response = await client.post(
            f"{settings.ai_segment_base_url}/chat/completions",
            headers={
                "Authorization": f"Bearer {settings.ai_segment_api_key}",
                "Content-Type": "application/json"
            },
            json={
                "model": settings.ai_segment_model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.7,
                "max_tokens": 4000
            }
        )

        if response.status_code != 200:
            raise Exception(f"DeepSeek API error: {response.status_code}")

        data = response.json()
        content = data["choices"][0]["message"]["content"]

        # 尝试解析 JSON
        try:
            json_content = content
            if "```json" in content:
                json_content = content.split("```json")[1].split("```")[0]
            elif "```" in content:
                parts = content.split("```")
                if len(parts) >= 2:
                    json_content = parts[1]

            result = json.loads(json_content.strip())
            result["raw_response"] = content
            return result
        except json.JSONDecodeError:
            # 返回原始内容
            return {
                "raw_response": content,
                "translation": "",
                "grammar_analysis": [],
                "vocabulary": [],
                "format": "markdown"
            }


# ============================================================
# 语法补充分析 API
# ============================================================

class GrammarSupplementRequest(BaseModel):
    sentence_id: int  # 段落记录的数据库 ID
    sentence_index: int  # 段落内句子的索引 (0-based)
    sentence_text: str  # 句子原文
    issue_description: Optional[str] = None  # 问题说明


@router.post("/supplement-grammar")
async def supplement_grammar(
    request: GrammarSupplementRequest,
    db: Session = Depends(get_db)
):
    """
    补充单个句子的语法分析（追加而不是替换）
    调用 DeepSeek 分析缺失的语法点，并追加到现有语法分析中
    """
    import httpx

    # 查找句子记录
    sentence = db.query(models.Sentence).filter(
        models.Sentence.id == request.sentence_id
    ).first()

    if not sentence:
        raise HTTPException(status_code=404, detail="句子记录不存在")

    # 获取 AI 设置
    from ..config import get_settings
    settings = get_settings()
    if not settings.ai_segment_api_key:
        raise HTTPException(status_code=400, detail="未配置 AI API Key")

    # 获取现有语法分析
    grammar_analysis = sentence.grammar_analysis or {}
    existing_grammar = []
    if isinstance(grammar_analysis, dict) and "sentences" in grammar_analysis:
        sentences_list = grammar_analysis.get("sentences", [])
        if request.sentence_index < len(sentences_list):
            existing_grammar = sentences_list[request.sentence_index].get("grammar", [])

    # 构建现有语法描述
    existing_grammar_desc = ""
    if existing_grammar:
        existing_grammar_desc = "\n\n【已有的语法分析（请不要重复这些内容）】:\n"
        for idx, g in enumerate(existing_grammar, 1):
            existing_grammar_desc += f"{idx}. [{g.get('type', '语法点')}] {g.get('description', '')}\n"

    # 构建 prompt - 根据是否有现有语法分析来调整
    if existing_grammar:
        # 有现有分析时，只补充缺失的
        prompt = f"""请分析以下英语句子中**缺失的**语法点，以 JSON 格式返回。

句子：
{request.sentence_text}
{existing_grammar_desc}
{"用户反馈：" + request.issue_description if request.issue_description else ""}

**重要**：请只返回需要**补充**的语法点，不要重复已有的分析内容。

请返回以下 JSON 格式：
```json
{{
  "grammar": [
    {{
      "type": "语法类型（如：定语从句、虚拟语气、非谓语动词等）",
      "description": "语法点的描述",
      "details": ["详细说明1", "详细说明2"]
    }}
  ]
}}
```

要求：
1. 只分析缺失的语法结构，不要重复已有内容
2. 解释清楚每个语法点的作用
3. 使用中文描述
"""
    else:
        # 没有现有分析时，全面分析
        prompt = f"""请全面分析以下英语句子的语法结构，以 JSON 格式返回。

句子：
{request.sentence_text}
{"用户反馈：" + request.issue_description if request.issue_description else ""}

请分析句子中值得学习者注意的语法点，包括但不限于：
- 句型结构（如强调句、倒装句、there be句型等）
- 从句（定语从句、状语从句、宾语从句等）
- 非谓语动词（不定式、动名词、分词）
- 固定搭配和习惯用法
- 特殊词汇用法

请返回以下 JSON 格式：
```json
{{
  "grammar": [
    {{
      "type": "语法类型",
      "description": "语法点的描述",
      "details": ["详细说明1", "详细说明2"]
    }}
  ]
}}
```

要求：
1. 找出所有值得学习者注意的语法点
2. 解释清楚每个语法点的作用和用法
3. 使用中文描述
4. 即使是简单句子也要分析其结构特点
"""

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{settings.ai_segment_base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.ai_segment_api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": settings.ai_segment_model,
                    "messages": [
                        {"role": "system", "content": "你是一位专业的英语语法分析专家，擅长分析各种复杂句型结构。"},
                        {"role": "user", "content": prompt}
                    ],
                    "temperature": 0.3,
                    "max_tokens": 2000
                }
            )

            response.raise_for_status()
            data = response.json()

            if "choices" not in data or not data["choices"]:
                raise HTTPException(status_code=500, detail="AI 返回数据格式错误")

            content = data["choices"][0]["message"]["content"]

            # 解析 JSON
            grammar_data = []
            try:
                json_content = content
                if "```json" in content:
                    json_content = content.split("```json")[1].split("```")[0]
                elif "```" in content:
                    parts = content.split("```")
                    if len(parts) >= 2:
                        json_content = parts[1]

                parsed = json.loads(json_content.strip())
                grammar_data = parsed.get("grammar", [])
            except json.JSONDecodeError:
                # 如果解析失败，尝试基本提取
                grammar_data = [{
                    "type": "语法分析",
                    "description": content[:500] if len(content) > 500 else content,
                    "details": []
                }]

            # 更新数据库中的语法分析
            grammar_analysis = sentence.grammar_analysis or {}

            # 确保 sentences 数组存在
            if not isinstance(grammar_analysis, dict):
                grammar_analysis = {"sentences": []}
            if "sentences" not in grammar_analysis:
                grammar_analysis["sentences"] = []

            # 扩展数组以容纳索引
            while len(grammar_analysis["sentences"]) <= request.sentence_index:
                grammar_analysis["sentences"].append({"text": "", "grammar": []})

            # 保存旧语法用于历史记录
            old_grammar = grammar_analysis["sentences"][request.sentence_index].get("grammar", [])

            # 追加新语法到现有语法（而不是替换）
            combined_grammar = old_grammar + grammar_data
            grammar_analysis["sentences"][request.sentence_index]["grammar"] = combined_grammar
            if request.sentence_text:
                grammar_analysis["sentences"][request.sentence_index]["text"] = request.sentence_text

            # 重新赋值并标记为已修改（SQLAlchemy JSON 字段需要这样处理）
            from sqlalchemy.orm.attributes import flag_modified
            sentence.grammar_analysis = grammar_analysis
            flag_modified(sentence, "grammar_analysis")
            db.commit()

            # 保存历史记录
            save_refine_history(request.sentence_id, "supplement_grammar",
                {"sentence_index": request.sentence_index, "old_grammar": old_grammar},
                {"sentence_index": request.sentence_index, "new_grammar": grammar_data, "combined_grammar": combined_grammar})

            return {
                "success": True,
                "sentence_id": request.sentence_id,
                "sentence_index": request.sentence_index,
                "grammar": grammar_data,
                "combined_grammar": combined_grammar  # 返回合并后的完整语法列表
            }

    except httpx.HTTPStatusError as e:
        raise HTTPException(status_code=500, detail=f"AI API 调用失败: {e.response.status_code}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"分析失败: {str(e)}")


# ============================================================
# 精修 API - 语法/音标/词汇编辑
# ============================================================

class RefineRequest(BaseModel):
    """精修请求"""
    sentence_id: int
    action: str  # delete_grammar, update_phonetics, add_vocab, update_vocab, delete_vocab, generate_vocab_examples, add_vocab_example, delete_vocab_example
    data: dict  # 操作相关数据


def save_refine_history(sentence_id: int, action: str, before_data: dict, after_data: dict):
    """保存精修历史记录"""
    history_dir = Path("/app/data/refine_history")
    history_dir.mkdir(parents=True, exist_ok=True)

    history_file = history_dir / f"sentence_{sentence_id}.json"

    if history_file.exists():
        with open(history_file, "r", encoding="utf-8") as f:
            history = json.load(f)
    else:
        history = {"records": []}

    history["records"].append({
        "id": len(history["records"]) + 1,
        "time": datetime.now().isoformat(),
        "action": action,
        "before": before_data,
        "after": after_data
    })

    # 只保留最近 50 条记录
    if len(history["records"]) > 50:
        history["records"] = history["records"][-50:]

    with open(history_file, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=2)


@router.get("/sentence/{sentence_id}")
async def get_sentence(sentence_id: int, db: Session = Depends(get_db)):
    """获取单个句子的完整数据"""
    sentence = db.query(models.Sentence).filter(
        models.Sentence.id == sentence_id
    ).first()

    if not sentence:
        raise HTTPException(status_code=404, detail="句子不存在")

    return {
        "id": sentence.id,
        "chapter_id": sentence.chapter_id,
        "paragraph_num": sentence.paragraph_num,
        "order_index": sentence.order_index,
        "original_text": sentence.original_text,
        "translation": sentence.translation,
        "grammar_analysis": sentence.grammar_analysis,
        "vocabulary": sentence.vocabulary,
        "content_type": sentence.content_type,
        "audio_tts_filename": sentence.audio_tts_filename,
        "audio_slice_filename": sentence.audio_slice_filename,
        "audio_slice_dg_filename": sentence.audio_slice_dg_filename,
        "audio_manual_filename": sentence.audio_manual_filename,
        "audio_source": sentence.audio_source
    }


@router.post("/refine")
async def refine_sentence(request: RefineRequest, db: Session = Depends(get_db)):
    """
    精修句子内容 - 支持多种操作
    """
    from sqlalchemy.orm.attributes import flag_modified

    sentence = db.query(models.Sentence).filter(
        models.Sentence.id == request.sentence_id
    ).first()

    if not sentence:
        raise HTTPException(status_code=404, detail="句子不存在")

    # 保存修改前的状态
    before_grammar = dict(sentence.grammar_analysis) if sentence.grammar_analysis else {}
    before_vocab = list(sentence.vocabulary) if sentence.vocabulary else []

    action = request.action
    data = request.data

    try:
        if action == "delete_grammar":
            # 删除指定语法点
            sentence_index = data.get("sentence_index", 0)
            grammar_index = data.get("grammar_index", 0)

            grammar_analysis = sentence.grammar_analysis or {}
            sentences = grammar_analysis.get("sentences", [])

            if sentence_index < len(sentences):
                grammar_list = sentences[sentence_index].get("grammar", [])
                if grammar_index < len(grammar_list):
                    deleted = grammar_list.pop(grammar_index)
                    sentences[sentence_index]["grammar"] = grammar_list
                    grammar_analysis["sentences"] = sentences
                    sentence.grammar_analysis = grammar_analysis
                    flag_modified(sentence, "grammar_analysis")

                    save_refine_history(request.sentence_id, action,
                        {"deleted_grammar": deleted},
                        {"sentence_index": sentence_index, "grammar_index": grammar_index})

        elif action == "reorder_grammar":
            # 重排语法点顺序
            sentence_index = data.get("sentence_index", 0)
            new_order = data.get("new_order", [])  # 新顺序的索引数组，如 [2, 0, 1]

            grammar_analysis = sentence.grammar_analysis or {}
            sentences = grammar_analysis.get("sentences", [])

            if sentence_index < len(sentences):
                grammar_list = sentences[sentence_index].get("grammar", [])
                old_order = list(range(len(grammar_list)))

                # 根据新顺序重排
                if len(new_order) == len(grammar_list):
                    new_grammar_list = [grammar_list[i] for i in new_order]
                    sentences[sentence_index]["grammar"] = new_grammar_list
                    grammar_analysis["sentences"] = sentences
                    sentence.grammar_analysis = grammar_analysis
                    flag_modified(sentence, "grammar_analysis")
                    db.commit()

                    save_refine_history(request.sentence_id, action,
                        {"sentence_index": sentence_index, "old_order": old_order},
                        {"sentence_index": sentence_index, "new_order": new_order})

                    return {"success": True, "new_order": new_order}

        elif action == "merge_subsentences":
            # 合并语法分析中的多个子句
            sentence_indices = data.get("sentence_indices", [])  # 要合并的子句索引列表
            separator = data.get("separator", " ")  # 文本连接分隔符

            if len(sentence_indices) < 2:
                raise HTTPException(status_code=400, detail="至少需要选择2个子句进行合并")

            # 验证索引连续性
            sorted_indices = sorted(sentence_indices)
            for i in range(1, len(sorted_indices)):
                if sorted_indices[i] - sorted_indices[i-1] != 1:
                    raise HTTPException(status_code=400, detail="只能合并相邻的子句")

            grammar_analysis = sentence.grammar_analysis or {}
            sentences = grammar_analysis.get("sentences", [])

            # 验证索引有效性
            if sorted_indices[-1] >= len(sentences):
                raise HTTPException(status_code=400, detail="子句索引超出范围")

            # 保存合并前的状态
            before_sentences = [dict(s) for s in sentences]

            # 收集要合并的子句
            target_index = sorted_indices[0]  # 合并到第一个位置
            texts_to_merge = []
            grammars_to_merge = []

            for idx in sorted_indices:
                sub = sentences[idx]
                texts_to_merge.append(sub.get("text", ""))
                grammars_to_merge.extend(sub.get("grammar", []))

            # 创建合并后的子句
            merged_sentence = {
                "text": separator.join(texts_to_merge),
                "grammar": grammars_to_merge
            }

            # 替换第一个子句，删除其余
            sentences[target_index] = merged_sentence
            # 从后往前删除，避免索引错位
            for idx in reversed(sorted_indices[1:]):
                sentences.pop(idx)

            grammar_analysis["sentences"] = sentences
            sentence.grammar_analysis = grammar_analysis
            flag_modified(sentence, "grammar_analysis")
            db.commit()

            save_refine_history(request.sentence_id, action,
                {"merged_indices": sorted_indices, "before_sentences": before_sentences},
                {"merged_to_index": target_index, "merged_text": merged_sentence["text"]})

            return {
                "success": True,
                "merged_index": target_index,
                "merged_text": merged_sentence["text"],
                "grammar_count": len(grammars_to_merge),
                "new_sentence_count": len(sentences)
            }

        elif action == "update_phonetics":
            # 更新音标
            new_phonetics = data.get("phonetics", "")
            grammar_analysis = sentence.grammar_analysis or {}
            old_phonetics = grammar_analysis.get("phonetics", "")
            grammar_analysis["phonetics"] = new_phonetics
            sentence.grammar_analysis = grammar_analysis
            flag_modified(sentence, "grammar_analysis")

            save_refine_history(request.sentence_id, action,
                {"phonetics": old_phonetics},
                {"phonetics": new_phonetics})

        elif action == "add_vocab":
            # 添加词汇
            vocab = sentence.vocabulary or []
            new_vocab = data.get("vocab", {})
            vocab.append(new_vocab)
            sentence.vocabulary = vocab
            flag_modified(sentence, "vocabulary")

            save_refine_history(request.sentence_id, action,
                {},
                {"added_vocab": new_vocab})

        elif action == "update_vocab":
            # 更新词汇
            vocab_index = data.get("vocab_index", 0)
            new_vocab = data.get("vocab", {})
            vocab = sentence.vocabulary or []

            if vocab_index < len(vocab):
                old_vocab = vocab[vocab_index]
                vocab[vocab_index] = new_vocab
                sentence.vocabulary = vocab
                flag_modified(sentence, "vocabulary")

                save_refine_history(request.sentence_id, action,
                    {"vocab_index": vocab_index, "old_vocab": old_vocab},
                    {"vocab_index": vocab_index, "new_vocab": new_vocab})

        elif action == "delete_vocab":
            # 删除词汇
            vocab_index = data.get("vocab_index", 0)
            vocab = sentence.vocabulary or []

            if vocab_index < len(vocab):
                deleted = vocab.pop(vocab_index)
                sentence.vocabulary = vocab
                flag_modified(sentence, "vocabulary")

                save_refine_history(request.sentence_id, action,
                    {"deleted_vocab": deleted, "vocab_index": vocab_index},
                    {})

        elif action == "generate_vocab_examples":
            # AI 生成词汇例句
            vocab_index = data.get("vocab_index", 0)
            count = data.get("count", 3)
            rejected_examples = data.get("rejected_examples", [])  # 用户删除过的例句
            vocab = sentence.vocabulary or []

            if vocab_index >= len(vocab):
                raise HTTPException(status_code=400, detail="词汇索引无效")

            word_info = vocab[vocab_index]
            # 获取现有例句，传给 AI 避免生成重复内容
            existing_examples = vocab[vocab_index].get("examples", [])
            examples = await generate_vocab_examples_ai(word_info, count, existing_examples, rejected_examples)

            vocab[vocab_index]["examples"] = existing_examples + examples
            sentence.vocabulary = vocab
            flag_modified(sentence, "vocabulary")

            save_refine_history(request.sentence_id, action,
                {"vocab_index": vocab_index},
                {"generated_examples": examples})

            return {"success": True, "examples": examples}

        elif action == "add_vocab_example":
            # 手动添加例句
            vocab_index = data.get("vocab_index", 0)
            example = data.get("example", {})
            vocab = sentence.vocabulary or []

            if vocab_index < len(vocab):
                if "examples" not in vocab[vocab_index]:
                    vocab[vocab_index]["examples"] = []
                vocab[vocab_index]["examples"].append(example)
                sentence.vocabulary = vocab
                flag_modified(sentence, "vocabulary")

                save_refine_history(request.sentence_id, action,
                    {"vocab_index": vocab_index},
                    {"added_example": example})

        elif action == "delete_vocab_example":
            # 删除例句
            vocab_index = data.get("vocab_index", 0)
            example_index = data.get("example_index", 0)
            vocab = sentence.vocabulary or []

            if vocab_index < len(vocab):
                examples = vocab[vocab_index].get("examples", [])
                if example_index < len(examples):
                    deleted = examples.pop(example_index)
                    vocab[vocab_index]["examples"] = examples
                    sentence.vocabulary = vocab
                    flag_modified(sentence, "vocabulary")

                    save_refine_history(request.sentence_id, action,
                        {"deleted_example": deleted},
                        {"vocab_index": vocab_index, "example_index": example_index})

        elif action == "add_phonetics_word":
            # AI 生成单词音标并添加到 phonetics
            word = data.get("word", "").strip()
            sentence_text = data.get("sentence_text", "")

            if not word:
                raise HTTPException(status_code=400, detail="请提供单词")

            # 调用 AI 生成音标
            ipa = await generate_word_ipa_ai(word)

            # 更新 phonetics 字段
            grammar_analysis = sentence.grammar_analysis or {}
            old_phonetics = grammar_analysis.get("phonetics", "")

            # 解析当前 phonetics 为单词列表
            phonetics_words = parse_phonetics_to_words(old_phonetics)

            # 添加新单词（按原句位置排序）
            word_position = sentence_text.lower().find(word.lower())
            new_word_entry = {"word": word, "ipa": ipa, "position": word_position}
            phonetics_words.append(new_word_entry)

            # 按位置排序
            phonetics_words.sort(key=lambda x: x.get("position", 9999))

            # 重新生成 phonetics 字符串
            new_phonetics = "    ".join([f"{w['word']} {w['ipa']}" for w in phonetics_words])
            grammar_analysis["phonetics"] = new_phonetics
            grammar_analysis["_phonetics_words"] = phonetics_words  # 保存结构化数据
            sentence.grammar_analysis = grammar_analysis
            flag_modified(sentence, "grammar_analysis")
            db.commit()

            save_refine_history(request.sentence_id, action,
                {"phonetics": old_phonetics},
                {"word": word, "ipa": ipa, "phonetics": new_phonetics})

            return {"success": True, "word": word, "ipa": ipa, "phonetics": new_phonetics}

        elif action == "delete_phonetics_word":
            # 删除指定的音标单词
            word_to_delete = data.get("word", "").strip().lower()

            grammar_analysis = sentence.grammar_analysis or {}
            old_phonetics = grammar_analysis.get("phonetics", "")
            phonetics_words = grammar_analysis.get("_phonetics_words", [])

            if not phonetics_words:
                phonetics_words = parse_phonetics_to_words(old_phonetics)

            # 找到并删除
            deleted_word = None
            new_words = []
            for w in phonetics_words:
                if w.get("word", "").lower() == word_to_delete:
                    deleted_word = w
                else:
                    new_words.append(w)

            if deleted_word:
                new_phonetics = "    ".join([f"{w['word']} {w['ipa']}" for w in new_words])
                grammar_analysis["phonetics"] = new_phonetics
                grammar_analysis["_phonetics_words"] = new_words
                sentence.grammar_analysis = grammar_analysis
                flag_modified(sentence, "grammar_analysis")
                db.commit()

                save_refine_history(request.sentence_id, action,
                    {"deleted_word": deleted_word, "phonetics": old_phonetics},
                    {"phonetics": new_phonetics})

                return {"success": True, "word": word_to_delete, "phonetics": new_phonetics}

        elif action == "add_vocab_ai":
            # AI 生成词汇解析
            word = data.get("word", "").strip()
            sentence_text = data.get("sentence_text", "")

            if not word:
                raise HTTPException(status_code=400, detail="请提供词汇")

            # 调用 AI 生成词汇解析
            vocab_info = await generate_vocab_info_ai(word, sentence_text)

            # 计算词汇在句子中的位置
            word_position = sentence_text.lower().find(word.lower())
            vocab_info["position"] = word_position

            # 添加到词汇列表
            vocab = sentence.vocabulary or []
            vocab.append(vocab_info)

            # 按位置排序
            vocab.sort(key=lambda x: x.get("position", 9999))
            sentence.vocabulary = vocab
            flag_modified(sentence, "vocabulary")
            db.commit()

            save_refine_history(request.sentence_id, action,
                {},
                {"added_vocab": vocab_info})

            return {"success": True, "vocab": vocab_info}

        else:
            raise HTTPException(status_code=400, detail=f"未知操作: {action}")

        db.commit()

        return {
            "success": True,
            "action": action,
            "sentence_id": request.sentence_id
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"操作失败: {str(e)}")


def parse_phonetics_to_words(phonetics_str: str) -> list:
    """解析 phonetics 字符串为单词列表，支持多词短语如 'For a second'"""
    import re
    words = []
    if not phonetics_str:
        return words

    # 先规范化格式:
    # 1. 确保每个 /ipa/ 后面有4个空格作为分隔符
    # 2. 确保 word 和 /ipa/ 之间只有1个空格
    normalized = re.sub(r'/\s+', '/    ', phonetics_str)  # /后面的空格统一为4个
    normalized = re.sub(r'\s+/', ' /', normalized)         # /前面的空格统一为1个

    # 格式: word1 /ipa1/    word2 /ipa2/ (用多个空格分隔词条)
    # 按2个或更多空格分割词条
    parts = re.split(r'\s{2,}', normalized)

    for i, part in enumerate(parts):
        # 匹配: 词（可包含空格） + 空格 + /音标/
        match = re.match(r'(.+)\s+(/[^/]+/)', part.strip())
        if match:
            words.append({
                "word": match.group(1).strip(),
                "ipa": match.group(2),
                "position": i * 100  # 默认位置
            })

    return words


async def generate_word_ipa_ai(word: str) -> str:
    """使用 AI 生成单词音标"""
    import httpx
    from ..config import get_settings

    settings = get_settings()
    if not settings.ai_segment_api_key:
        raise HTTPException(status_code=400, detail="未配置 AI API Key")

    prompt = f"""请提供英语单词 "{word}" 的国际音标 (IPA)。

只返回音标，格式如 /ˈwɜːd/，不需要其他解释。
使用英式发音。"""

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{settings.ai_segment_base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.ai_segment_api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": settings.ai_segment_model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.1,
                    "max_tokens": 100
                }
            )

            response.raise_for_status()
            data = response.json()
            content = data["choices"][0]["message"]["content"].strip()

            # 提取 /.../ 格式的音标
            import re
            match = re.search(r'/[^/]+/', content)
            if match:
                return match.group(0)
            return f"/{content}/"

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"生成音标失败: {str(e)}")


async def generate_vocab_info_ai(word: str, sentence_context: str) -> dict:
    """使用 AI 生成词汇详细信息"""
    import httpx
    from ..config import get_settings

    settings = get_settings()
    if not settings.ai_segment_api_key:
        raise HTTPException(status_code=400, detail="未配置 AI API Key")

    prompt = f"""请分析以下单词在给定句子中的用法，并返回词汇信息。

单词: {word}
句子上下文: {sentence_context}

请严格按照以下 JSON 格式返回：
```json
{{
  "word": "{word}",
  "ipa": "/音标/",
  "pos": "词性缩写，如 n./v./adj./adv.",
  "level": "CEFR等级，如 B1/B2/C1",
  "def": "中文释义（在此句子语境下的含义）",
  "tags": ["可选标签，如 formal/informal/literary"]
}}
```

要求：
1. 音标使用英式发音
2. 释义要结合句子语境
3. 等级评估要准确"""

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{settings.ai_segment_base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.ai_segment_api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": settings.ai_segment_model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.3,
                    "max_tokens": 500
                }
            )

            response.raise_for_status()
            data = response.json()
            content = data["choices"][0]["message"]["content"]

            # 解析 JSON
            json_content = content
            if "```json" in content:
                json_content = content.split("```json")[1].split("```")[0]
            elif "```" in content:
                parts = content.split("```")
                if len(parts) >= 2:
                    json_content = parts[1]

            vocab = json.loads(json_content.strip())
            # 确保必要字段存在
            vocab.setdefault("word", word)
            vocab.setdefault("ipa", "")
            vocab.setdefault("pos", "")
            vocab.setdefault("level", "B1")
            vocab.setdefault("def", "")
            vocab.setdefault("tags", [])
            vocab.setdefault("examples", [])

            return vocab

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"生成词汇信息失败: {str(e)}")


async def generate_vocab_examples_ai(word_info: dict, count: int, existing_examples: list = None, rejected_examples: list = None) -> list:
    """使用 AI 生成词汇例句（避免与现有例句和已拒绝例句重复）"""
    import httpx
    import random
    from ..config import get_settings

    settings = get_settings()
    if not settings.ai_segment_api_key:
        raise HTTPException(status_code=400, detail="未配置 AI API Key")

    word = word_info.get("word", "")
    pos = word_info.get("pos", "")
    definition = word_info.get("def", word_info.get("definition", ""))

    # 构建已有例句描述
    existing_desc = ""
    if existing_examples and len(existing_examples) > 0:
        existing_desc = "\n\n【已有例句（请避免雷同）】:\n"
        for idx, ex in enumerate(existing_examples, 1):
            existing_desc += f"{idx}. {ex.get('en', '')}\n"

    # 构建已拒绝例句描述（用户删除过的）
    rejected_desc = ""
    if rejected_examples and len(rejected_examples) > 0:
        rejected_desc = "\n\n【禁止生成的例句（用户已拒绝，请完全避开这些句子及其变体）】:\n"
        for idx, ex in enumerate(rejected_examples, 1):
            rejected_desc += f"❌ {ex}\n"

    # FCE 17个话题
    fce_topics = [
        "Sport(运动)", "Environment(环境)", "Money(金钱)", "Work(工作)",
        "Animals(动物)", "Food & Drink(饮食)", "Business(商业)", "Culture(文化传统)",
        "Education(教育)", "Family(家庭)", "Feelings & Emotions(情感)",
        "Health & Fitness(健康)", "Leisure Activities(休闲)", "Science(科学)",
        "Technology(科技)", "Travel(旅行)", "General(综合)"
    ]
    # 随机选择几个话题作为建议
    suggested_topics = ", ".join(random.sample(fce_topics, min(5, len(fce_topics))))

    prompt = f"""请为以下英语单词生成【恰好 {count} 个】符合 FCE 考试风格的例句。

单词: {word}
词性: {pos}
释义: {definition}
{existing_desc}{rejected_desc}

**【FCE例句生成标准 - 必须严格遵守】**

(1) 基本要求：
    - 词数：15-35词（避免过短无情境，或过长难消化）
    - 语法：必须包含至少1个复杂结构（从句/分词/倒装/虚拟语气等）
    - 情境：必须有具体场景（人物 + 地点 + 动机 + 背景故事）

(2) 话题范围（每个例句来自不同话题）：
    建议从这些话题选择：{suggested_topics}

(3) 必须包含的语法结构（至少1个）：
    - 从句：定语从句(who/which/that)、状语从句(although/because/when)、名词性从句
    - 非谓语：现在分词(Having V-ed...)、过去分词(V-ed by...)、不定式(only to...)
    - 特殊句型：虚拟语气、倒装句(Not only did...)、强调句(It was...that...)

(4) 情境构建公式：
    [背景铺垫] + [主要事件] + [结果/感受/影响]

(5) 好例句示范：
    ✓ "Although she had never been particularly interested in academic achievements, she couldn't help feeling proud when her daughter, who had struggled with dyslexia for years, finally graduated with honours."
    （32词，让步从句+定语从句，有人物/场景/因果）

(6) 坏例句警示：
    ✗ "She never eats breakfast." （5词，无情境，无复杂语法）
    ✗ "The train arrived on time." （简单句，无从句或分词）

(7) 【重要】习语/短语的语用限制：
    如果目标词汇是习语或短语，必须理解其**语用语境**，不能仅追求语法正确而忽视语义合理性。

    示例 - "in broad daylight"（光天化日之下）：
    ✗ 错误用法："Tom does yoga in the park in broad daylight."
      （做瑜伽是正常行为，不需要强调"光天化日"）
    ✓ 正确用法："The thieves robbed the jewelry store in broad daylight, which shocked the entire neighborhood."
      （犯罪行为公然发生，符合该短语的强调语境：不该发生的事公开发生）

    生成例句前，请先思考：这个词/短语通常在什么语境下使用？带有什么感情色彩或隐含意义？

(8) 【人物与情感要求 - 让例句有灵魂】
    - 人物必须有名字（如 Tom, Sarah, Mrs. Chen），禁止使用泛化称呼（如 "the student", "a man"）
    - 必须交代人物身份/背景（如 "Tom, a third-year medical student who had always dreamed of..."）
    - 必须包含至少一个情感词或情感反应（proud, frustrated, shocked, relieved, couldn't help but feel...）
    - 读者应该能感受到"这是一个真实的人在真实的处境中"

    ✗ 坏例子："The employee was caught stealing office supplies."
      （问题：谁？为什么？读者毫无代入感）

    ✓ 好例子："When Mark, who had always been considered the most trustworthy member of the team, was caught stealing office supplies, his colleagues felt both shocked and deeply disappointed."
      （优点：有名字、有背景铺垫、有情感反应、读者能产生共鸣）

请严格按照以下 JSON 格式返回（必须恰好 {count} 个例句，不多不少）：
```json
{{
  "examples": [
    {{"en": "15-35词的FCE风格例句", "cn": "中文翻译", "level": "B1/B2/C1"}}
  ]
}}
```
"""

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{settings.ai_segment_base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.ai_segment_api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": settings.ai_segment_model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": 0.95,  # 高温度以获得更多样化的结果
                    "max_tokens": 2000
                }
            )

            response.raise_for_status()
            data = response.json()
            content = data["choices"][0]["message"]["content"]

            # 解析 JSON
            json_content = content
            if "```json" in content:
                json_content = content.split("```json")[1].split("```")[0]
            elif "```" in content:
                parts = content.split("```")
                if len(parts) >= 2:
                    json_content = parts[1]

            parsed = json.loads(json_content.strip())
            examples = parsed.get("examples", [])
            # 确保返回数量不超过请求的 count
            return examples[:count]

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"生成例句失败: {str(e)}")


@router.get("/refine/history/{sentence_id}")
async def get_refine_history(sentence_id: int):
    """获取精修历史记录"""
    history_file = Path("/app/data/refine_history") / f"sentence_{sentence_id}.json"

    if not history_file.exists():
        return {"records": []}

    with open(history_file, "r", encoding="utf-8") as f:
        return json.load(f)


@router.post("/refine/revert/{sentence_id}/{history_id}")
async def revert_to_history(
    sentence_id: int,
    history_id: int,
    db: Session = Depends(get_db)
):
    """回滚到指定历史版本"""
    from sqlalchemy.orm.attributes import flag_modified

    history_file = Path("/app/data/refine_history") / f"sentence_{sentence_id}.json"

    if not history_file.exists():
        raise HTTPException(status_code=404, detail="历史记录不存在")

    with open(history_file, "r", encoding="utf-8") as f:
        history = json.load(f)

    # 找到指定的历史记录
    target_record = None
    for record in history["records"]:
        if record["id"] == history_id:
            target_record = record
            break

    if not target_record:
        raise HTTPException(status_code=404, detail="历史记录不存在")

    sentence = db.query(models.Sentence).filter(
        models.Sentence.id == sentence_id
    ).first()

    if not sentence:
        raise HTTPException(status_code=404, detail="句子不存在")

    # 根据操作类型执行回滚
    action = target_record["action"]
    before = target_record["before"]

    try:
        if action == "delete_grammar":
            # 恢复被删除的语法点
            deleted_grammar = before.get("deleted_grammar")
            if deleted_grammar:
                grammar_analysis = sentence.grammar_analysis or {}
                # 需要重新插入，简化处理：添加到末尾
                sentences = grammar_analysis.get("sentences", [])
                if sentences:
                    sentences[0]["grammar"] = sentences[0].get("grammar", []) + [deleted_grammar]
                    grammar_analysis["sentences"] = sentences
                    sentence.grammar_analysis = grammar_analysis
                    flag_modified(sentence, "grammar_analysis")

        elif action == "supplement_grammar":
            # 恢复补充语法前的状态
            sentence_index = before.get("sentence_index", 0)
            old_grammar = before.get("old_grammar", [])
            grammar_analysis = sentence.grammar_analysis or {}
            sentences = grammar_analysis.get("sentences", [])
            if sentence_index < len(sentences):
                sentences[sentence_index]["grammar"] = old_grammar
                grammar_analysis["sentences"] = sentences
                sentence.grammar_analysis = grammar_analysis
                flag_modified(sentence, "grammar_analysis")

        elif action == "reorder_grammar":
            # 恢复排序前的顺序
            sentence_index = before.get("sentence_index", 0)
            old_order = before.get("old_order", [])
            grammar_analysis = sentence.grammar_analysis or {}
            sentences = grammar_analysis.get("sentences", [])
            if sentence_index < len(sentences):
                grammar_list = sentences[sentence_index].get("grammar", [])
                if len(old_order) == len(grammar_list):
                    # 计算逆映射
                    current_order = target_record.get("after", {}).get("new_order", [])
                    if current_order:
                        inverse_order = [0] * len(current_order)
                        for new_idx, old_idx in enumerate(current_order):
                            inverse_order[old_idx] = new_idx
                        new_grammar_list = [grammar_list[i] for i in inverse_order]
                        sentences[sentence_index]["grammar"] = new_grammar_list
                        grammar_analysis["sentences"] = sentences
                        sentence.grammar_analysis = grammar_analysis
                        flag_modified(sentence, "grammar_analysis")

        elif action == "update_phonetics":
            old_phonetics = before.get("phonetics", "")
            grammar_analysis = sentence.grammar_analysis or {}
            grammar_analysis["phonetics"] = old_phonetics
            sentence.grammar_analysis = grammar_analysis
            flag_modified(sentence, "grammar_analysis")

        elif action == "add_vocab":
            # 删除最后添加的词汇
            vocab = sentence.vocabulary or []
            if vocab:
                vocab.pop()
                sentence.vocabulary = vocab
                flag_modified(sentence, "vocabulary")

        elif action == "update_vocab":
            vocab_index = before.get("vocab_index", 0)
            old_vocab = before.get("old_vocab")
            vocab = sentence.vocabulary or []
            if old_vocab and vocab_index < len(vocab):
                vocab[vocab_index] = old_vocab
                sentence.vocabulary = vocab
                flag_modified(sentence, "vocabulary")

        elif action == "delete_vocab":
            deleted_vocab = before.get("deleted_vocab")
            vocab_index = before.get("vocab_index", 0)
            vocab = sentence.vocabulary or []
            if deleted_vocab:
                vocab.insert(vocab_index, deleted_vocab)
                sentence.vocabulary = vocab
                flag_modified(sentence, "vocabulary")

        elif action == "add_phonetics_word":
            # 恢复添加音标前的状态
            old_phonetics = before.get("phonetics", "")
            grammar_analysis = sentence.grammar_analysis or {}
            grammar_analysis["phonetics"] = old_phonetics
            # 清除结构化数据
            if "_phonetics_words" in grammar_analysis:
                del grammar_analysis["_phonetics_words"]
            sentence.grammar_analysis = grammar_analysis
            flag_modified(sentence, "grammar_analysis")

        elif action == "delete_phonetics_word":
            # 恢复被删除的音标单词
            old_phonetics = before.get("phonetics", "")
            grammar_analysis = sentence.grammar_analysis or {}
            grammar_analysis["phonetics"] = old_phonetics
            if "_phonetics_words" in grammar_analysis:
                del grammar_analysis["_phonetics_words"]
            sentence.grammar_analysis = grammar_analysis
            flag_modified(sentence, "grammar_analysis")

        elif action == "add_vocab_ai":
            # 删除 AI 添加的词汇
            added_vocab = target_record.get("after", {}).get("added_vocab")
            if added_vocab:
                vocab = sentence.vocabulary or []
                # 查找并移除添加的词汇
                vocab = [v for v in vocab if v.get("word") != added_vocab.get("word")]
                sentence.vocabulary = vocab
                flag_modified(sentence, "vocabulary")

        db.commit()

        return {"success": True, "reverted_action": action}

    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"回滚失败: {str(e)}")


# ============================================================
# 句子更新、重新分析、合并 API
# ============================================================

class SentenceUpdateRequest(BaseModel):
    """句子更新请求"""
    original_text: Optional[str] = None
    translation: Optional[str] = None
    content_type: Optional[str] = None  # normal | song | letter | poem | list | dialogue
    grammar_analysis: Optional[dict] = None
    vocabulary: Optional[list] = None


@router.post("/sentence/{sentence_id}/update")
async def update_sentence(
    sentence_id: int,
    request: SentenceUpdateRequest,
    db: Session = Depends(get_db)
):
    """
    更新句子内容
    可更新: original_text, translation, content_type, grammar_analysis, vocabulary
    """
    from sqlalchemy.orm.attributes import flag_modified

    sentence = db.query(models.Sentence).filter(
        models.Sentence.id == sentence_id
    ).first()

    if not sentence:
        raise HTTPException(status_code=404, detail="句子不存在")

    # 记录修改前的状态（完整记录所有可能被修改的字段）
    before_data = {
        "original_text": sentence.original_text,
        "translation": sentence.translation,
        "content_type": getattr(sentence, 'content_type', 'normal'),
        "grammar_analysis": sentence.grammar_analysis,
        "vocabulary": sentence.vocabulary
    }

    updated_fields = []

    # 更新各字段
    if request.original_text is not None:
        sentence.original_text = request.original_text
        updated_fields.append("original_text")

    if request.translation is not None:
        sentence.translation = request.translation
        updated_fields.append("translation")

    if request.content_type is not None:
        if request.content_type not in ('normal', 'song', 'letter', 'poem', 'list', 'dialogue'):
            raise HTTPException(status_code=400, detail="无效的 content_type")
        sentence.content_type = request.content_type
        updated_fields.append("content_type")

    if request.grammar_analysis is not None:
        sentence.grammar_analysis = request.grammar_analysis
        flag_modified(sentence, "grammar_analysis")
        updated_fields.append("grammar_analysis")

    if request.vocabulary is not None:
        sentence.vocabulary = request.vocabulary
        flag_modified(sentence, "vocabulary")
        updated_fields.append("vocabulary")

    if not updated_fields:
        return {"success": True, "message": "没有需要更新的字段"}

    db.commit()

    # 保存历史记录
    after_data = {field: getattr(sentence, field) for field in updated_fields}
    save_refine_history(sentence_id, "update_sentence", before_data, after_data)

    return {
        "success": True,
        "sentence_id": sentence_id,
        "updated_fields": updated_fields
    }


@router.post("/sentence/{sentence_id}/reanalyze")
async def reanalyze_sentence(
    sentence_id: int,
    prompt_id: Optional[int] = None,
    db: Session = Depends(get_db)
):
    """
    重新调用 AI 分析此句子
    使用当前的 original_text 重新生成 translation, grammar_analysis, vocabulary
    支持指定 prompt_id 使用不同的分析模板（如歌词专用模板）
    """
    from sqlalchemy.orm.attributes import flag_modified

    sentence = db.query(models.Sentence).filter(
        models.Sentence.id == sentence_id
    ).first()

    if not sentence:
        raise HTTPException(status_code=404, detail="句子不存在")

    # 获取章节信息
    chapter = db.query(models.Chapter).filter(
        models.Chapter.id == sentence.chapter_id
    ).first()

    if not chapter:
        raise HTTPException(status_code=404, detail="章节不存在")

    # 记录修改前的状态
    before_data = {
        "translation": sentence.translation,
        "grammar_analysis": sentence.grammar_analysis,
        "vocabulary": sentence.vocabulary
    }

    # 调用 DeepSeek 分析
    try:
        analysis_request = DeepSeekAnalyzeRequest(
            book_id=chapter.book_id,
            chapter_num=chapter.number,
            sentence_text=sentence.original_text,
            paragraph_num=sentence.paragraph_num,
            sentence_num=sentence.sentence_num,
            prompt_id=prompt_id
        )

        result = await analyze_sentence_with_deepseek(analysis_request, db)

        if not result.get("success"):
            raise HTTPException(status_code=500, detail="AI 分析失败")

        # 更新句子
        sentence.translation = result.get("translation", "")

        # 处理语法分析 - 优先使用多句结构
        old_grammar = sentence.grammar_analysis if isinstance(sentence.grammar_analysis, dict) else {}
        old_phonetics = old_grammar.get("phonetics", "")
        new_phonetics = result.get("phonetics", "") or old_phonetics

        # 如果 AI 返回了多句结构（Markdown 格式），使用它
        if result.get("sentences"):
            sentence.grammar_analysis = {
                "sentences": result.get("sentences"),
                "phonetics": new_phonetics
            }
        else:
            # 否则使用传统的单句结构
            grammar_data = result.get("grammar_analysis", [])
            sentence.grammar_analysis = {
                "sentences": [{
                    "text": sentence.original_text,
                    "grammar": grammar_data
                }],
                "phonetics": new_phonetics
            }
        flag_modified(sentence, "grammar_analysis")

        # 处理词汇
        sentence.vocabulary = result.get("vocabulary", [])
        flag_modified(sentence, "vocabulary")

        db.commit()

        # 保存历史记录
        after_data = {
            "translation": sentence.translation,
            "grammar_analysis": sentence.grammar_analysis,
            "vocabulary": sentence.vocabulary
        }
        save_refine_history(sentence_id, "reanalyze_sentence", before_data, after_data)

        return {
            "success": True,
            "sentence_id": sentence_id,
            "translation": sentence.translation,
            "grammar_analysis": sentence.grammar_analysis,
            "vocabulary": sentence.vocabulary
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"重新分析失败: {str(e)}")


class MergeSentencesRequest(BaseModel):
    """合并句子请求"""
    sentence_ids: List[int]  # 要合并的句子 ID 列表（按顺序）
    content_type: str = "normal"  # 合并后的内容类型
    separator: str = "\n"  # 合并时的分隔符


@router.post("/sentences/merge")
async def merge_sentences(
    request: MergeSentencesRequest,
    db: Session = Depends(get_db)
):
    """
    合并多个句子为一个
    - 将多个句子的 original_text 合并（用指定分隔符连接）
    - 保留第一个句子，删除其余句子
    - 更新 content_type
    - 清空分析数据（需要重新分析）
    """
    from sqlalchemy.orm.attributes import flag_modified

    if len(request.sentence_ids) < 2:
        raise HTTPException(status_code=400, detail="至少需要选择两个句子进行合并")

    # 验证 content_type
    if request.content_type not in ('normal', 'song', 'letter', 'poem', 'list', 'dialogue'):
        raise HTTPException(status_code=400, detail="无效的 content_type")

    # 获取所有句子
    sentences = db.query(models.Sentence).filter(
        models.Sentence.id.in_(request.sentence_ids)
    ).order_by(models.Sentence.order_index).all()

    if len(sentences) != len(request.sentence_ids):
        raise HTTPException(status_code=404, detail="部分句子不存在")

    # 验证句子属于同一章节
    chapter_ids = set(s.chapter_id for s in sentences)
    if len(chapter_ids) > 1:
        raise HTTPException(status_code=400, detail="只能合并同一章节的句子")

    # 第一个句子作为目标
    target_sentence = sentences[0]
    sentences_to_delete = sentences[1:]

    # 合并原文
    merged_text = request.separator.join(s.original_text for s in sentences)

    # 记录修改前的状态
    before_data = {
        "sentence_ids": request.sentence_ids,
        "original_texts": [s.original_text for s in sentences],
        "target_sentence_id": target_sentence.id
    }

    # 更新目标句子
    target_sentence.original_text = merged_text
    target_sentence.content_type = request.content_type
    target_sentence.translation = None  # 清空，需要重新分析
    target_sentence.grammar_analysis = None
    target_sentence.vocabulary = None
    # 清空音频数据（合并后需要重新切割）
    target_sentence.audio_slice_filename = None
    target_sentence.audio_slice_dg_filename = None
    target_sentence.audio_manual_filename = None
    target_sentence.audio_tts_filename = None
    target_sentence.audio_source = None

    # 删除其余句子（先删除关联的 Progress）
    delete_ids = [s.id for s in sentences_to_delete]
    if delete_ids:
        db.query(models.Progress).filter(
            models.Progress.sentence_id.in_(delete_ids)
        ).delete(synchronize_session=False)

        db.query(models.Sentence).filter(
            models.Sentence.id.in_(delete_ids)
        ).delete(synchronize_session=False)

    # 更新章节句子数
    chapter = db.query(models.Chapter).filter(
        models.Chapter.id == target_sentence.chapter_id
    ).first()
    if chapter:
        remaining_count = db.query(models.Sentence).filter(
            models.Sentence.chapter_id == chapter.id
        ).count()
        chapter.sentence_count = remaining_count

    # 重新排列章节内所有句子的编号（保持连续）
    all_sentences = db.query(models.Sentence).filter(
        models.Sentence.chapter_id == target_sentence.chapter_id
    ).order_by(models.Sentence.order_index).all()
    for i, s in enumerate(all_sentences, start=1):
        s.paragraph_num = i
        s.order_index = i

    db.commit()

    # 保存历史记录
    after_data = {
        "merged_sentence_id": target_sentence.id,
        "merged_text": merged_text,
        "content_type": request.content_type,
        "deleted_count": len(sentences_to_delete)
    }
    save_refine_history(target_sentence.id, "merge_sentences", before_data, after_data)

    return {
        "success": True,
        "merged_sentence_id": target_sentence.id,
        "merged_text": merged_text,
        "content_type": request.content_type,
        "deleted_count": len(sentences_to_delete)
    }


@router.post("/sentence/create")
async def create_sentence(
    chapter_id: int,
    paragraph_num: int,
    sentence_num: int,
    original_text: str,
    content_type: str = "normal",
    db: Session = Depends(get_db)
):
    """
    创建新句子
    用于手动添加新的内容块（如完整歌词）
    """
    # 验证 content_type
    if content_type not in ('normal', 'song', 'letter', 'poem', 'list', 'dialogue'):
        raise HTTPException(status_code=400, detail="无效的 content_type")

    # 验证章节存在
    chapter = db.query(models.Chapter).filter(
        models.Chapter.id == chapter_id
    ).first()

    if not chapter:
        raise HTTPException(status_code=404, detail="章节不存在")

    # 计算 order_index
    max_order = db.query(models.Sentence).filter(
        models.Sentence.chapter_id == chapter_id
    ).order_by(models.Sentence.order_index.desc()).first()

    order_index = (max_order.order_index + 1) if max_order else 1

    # 创建句子
    new_sentence = models.Sentence(
        chapter_id=chapter_id,
        paragraph_num=paragraph_num,
        sentence_num=sentence_num,
        order_index=order_index,
        original_text=original_text,
        content_type=content_type
    )

    db.add(new_sentence)

    # 更新章节句子数
    chapter.sentence_count = (chapter.sentence_count or 0) + 1

    db.commit()
    db.refresh(new_sentence)

    return {
        "success": True,
        "sentence_id": new_sentence.id,
        "order_index": order_index
    }


@router.delete("/sentence/{sentence_id}")
async def delete_sentence(
    sentence_id: int,
    db: Session = Depends(get_db)
):
    """
    删除句子
    """
    sentence = db.query(models.Sentence).filter(
        models.Sentence.id == sentence_id
    ).first()

    if not sentence:
        raise HTTPException(status_code=404, detail="句子不存在")

    chapter_id = sentence.chapter_id

    # 删除关联的 Progress
    db.query(models.Progress).filter(
        models.Progress.sentence_id == sentence_id
    ).delete(synchronize_session=False)

    # 删除句子
    db.delete(sentence)

    # 更新章节句子数
    chapter = db.query(models.Chapter).filter(
        models.Chapter.id == chapter_id
    ).first()
    if chapter:
        chapter.sentence_count = max(0, (chapter.sentence_count or 1) - 1)

    db.commit()

    return {"success": True, "deleted_sentence_id": sentence_id}


@router.post("/sentence/{sentence_id}/split")
async def split_sentence(
    sentence_id: int,
    request: dict,
    db: Session = Depends(get_db)
):
    """
    拆分句子为多个部分
    """
    parts = request.get("parts", [])
    if len(parts) < 2:
        raise HTTPException(status_code=400, detail="至少需要拆分成2个部分")

    # 获取原句子
    sentence = db.query(models.Sentence).filter(
        models.Sentence.id == sentence_id
    ).first()

    if not sentence:
        raise HTTPException(status_code=404, detail="句子不存在")

    chapter_id = sentence.chapter_id
    paragraph_num = sentence.paragraph_num
    original_sentence_num = sentence.sentence_num
    original_order_index = sentence.order_index

    shift = len(parts) - 1

    # 获取章节内 order_index 大于当前句子的所有句子，调整 order_index
    following_by_order = db.query(models.Sentence).filter(
        models.Sentence.chapter_id == chapter_id,
        models.Sentence.order_index > original_order_index
    ).all()
    for s in following_by_order:
        s.order_index += shift

    # 获取 paragraph_num 大于当前句子的所有句子，调整 paragraph_num
    following_by_para = db.query(models.Sentence).filter(
        models.Sentence.chapter_id == chapter_id,
        models.Sentence.paragraph_num > paragraph_num
    ).all()
    for s in following_by_para:
        s.paragraph_num += shift

    # 更新原句子为第一部分，清空分析和音频数据
    sentence.original_text = parts[0].strip()
    sentence.translation = None
    sentence.grammar_analysis = None
    sentence.vocabulary = None
    sentence.audio_slice_filename = None
    sentence.audio_slice_dg_filename = None
    sentence.audio_manual_filename = None
    sentence.audio_tts_filename = None
    sentence.audio_source = None

    new_sentence_ids = [sentence_id]

    # 创建新句子，每个新句子递增 paragraph_num
    for i, part_text in enumerate(parts[1:], start=1):
        new_sentence = models.Sentence(
            chapter_id=chapter_id,
            paragraph_num=paragraph_num + i,  # 递增段落号
            sentence_num=1,  # 每个新段落的第一句
            order_index=original_order_index + i,
            original_text=part_text.strip(),
            content_type='normal',
        )
        db.add(new_sentence)
        db.flush()
        new_sentence_ids.append(new_sentence.id)

    # 更新章节句子数
    chapter = db.query(models.Chapter).filter(
        models.Chapter.id == chapter_id
    ).first()
    if chapter:
        chapter.sentence_count = (chapter.sentence_count or 1) + shift

    db.commit()

    return {
        "success": True,
        "original_sentence_id": sentence_id,
        "new_sentence_ids": new_sentence_ids,
        "parts_count": len(parts)
    }
