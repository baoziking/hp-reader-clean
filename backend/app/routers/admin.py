"""
Admin Router - 管理后台API

提供：
- 原文上传和管理
- 分析内容导入
- 章节状态查看
"""

import re
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session
from sqlalchemy import func
from pydantic import BaseModel

from ..database import get_db
from ..models import Book, Chapter, Sentence, SegmentTask


router = APIRouter(prefix="/admin", tags=["admin"])


# ============== Pydantic Models ==============

class ChapterInfo(BaseModel):
    number: int
    title: str
    title_cn: Optional[str] = None

class OriginalUpload(BaseModel):
    book_id: int
    chapters: List[ChapterInfo]
    content: str  # 整本书的原文，用章节标题分隔

class AnalysisPreview(BaseModel):
    book_id: int
    chapter_num: int
    content: str  # 分析MD内容

class ImportCommit(BaseModel):
    book_id: int
    chapter_num: int
    content: str

class GrammarItem(BaseModel):
    type: str
    target: str
    details: List[str] = []

class VocabItem(BaseModel):
    word: str
    pronunciation: str
    part_of_speech: str
    level: str
    tags: List[str] = []
    definition: str

class SentencePreview(BaseModel):
    paragraph_num: int
    sentence_num: int
    order_index: int
    original_text: str
    translation: Optional[str]
    grammar_analysis: List[GrammarItem]
    vocabulary: List[VocabItem]


# ============== Parser ==============

def parse_analysis_markdown(content: str) -> List[dict]:
    """
    解析分析MD文件，支持：
    - ### P01 (L007) 段落标记
    - > 原文引用（连续的 > 行合并为一个句子）
    - **翻译** / **语法** / **词汇** 区块
    - 嵌套语法详情
    - 多标签词汇
    """
    sentences = []
    current_paragraph = None
    current_sentence = 0
    order_index = 0
    
    lines = content.split('\n')
    i = 0
    
    while i < len(lines):
        line = lines[i].strip()
        
        # 解析段落标记: ### P01 (L007)
        para_match = re.match(r'^###\s+P(\d+)', line)
        if para_match:
            current_paragraph = int(para_match.group(1))
            current_sentence = 0
            i += 1
            continue
        
        # 解析引用块（原文句子）- 合并连续的 > 行
        if line.startswith('> '):
            # 收集所有连续的 > 行
            original_lines = [line[2:].strip()]
            
            # 向前查找更多 > 行
            lookahead = i + 1
            while lookahead < len(lines):
                peek_line = lines[lookahead].strip()
                if peek_line.startswith('> '):
                    original_lines.append(peek_line[2:].strip())
                    lookahead += 1
                elif peek_line == '':
                    # 跳过空行（可能在 > 行之间）
                    lookahead += 1
                else:
                    break
            
            # 合并为一个句子（用换行符连接）
            original_text = '\n'.join(original_lines) if len(original_lines) > 1 else original_lines[0]
            
            current_sentence += 1
            order_index += 1
            
            sentence_data = {
                'paragraph_num': current_paragraph or 1,
                'sentence_num': current_sentence,
                'order_index': order_index,
                'original_text': original_text,
                'translation': None,
                'grammar_analysis': [],
                'vocabulary': []
            }
            
            i = lookahead
            while i < len(lines):
                next_line = lines[i].strip()
                
                # 停止条件
                if next_line.startswith('> ') or next_line.startswith('### ') or next_line == '---':
                    break
                
                # 翻译 - 收集多行翻译内容
                if next_line == '**翻译**':
                    i += 1
                    translation_lines = []
                    while i < len(lines):
                        trans_line = lines[i].strip()
                        # 遇到下一个区块标记时停止
                        if trans_line.startswith('**') or trans_line.startswith('> ') or trans_line.startswith('### ') or trans_line == '---':
                            break
                        if trans_line:  # 非空行
                            translation_lines.append(trans_line)
                        i += 1
                    sentence_data['translation'] = '\n'.join(translation_lines) if translation_lines else None
                    continue  # 继续外层循环，不要再 i += 1
                
                # 语法分析
                elif next_line == '**语法**':
                    i += 1
                    grammar_items = []
                    
                    while i < len(lines):
                        raw_line = lines[i]
                        stripped = raw_line.strip()
                        
                        # 停止条件
                        if stripped.startswith('**') and not stripped.startswith('**['):
                            # 检查是否是 **xxx**: 格式（非标准但需要支持）
                            if not re.match(r'^\*\*[^*\[\]]+\*\*:', stripped):
                                break
                        if stripped.startswith('> ') or stripped.startswith('### ') or stripped == '---':
                            break
                        if stripped == '':
                            i += 1
                            continue
                        
                        # 标准格式: - **[类型]**: target
                        if stripped.startswith('- **['):
                            grammar_match = re.match(r'-\s*\*\*\[([^\]]+)\]\*\*:\s*(.+)', stripped)
                            if grammar_match:
                                current_item = {
                                    'type': grammar_match.group(1),
                                    'target': grammar_match.group(2),
                                    'details': []
                                }
                                grammar_items.append(current_item)
                                i += 1
                                
                                # 收集嵌套详情
                                while i < len(lines):
                                    detail_line = lines[i]
                                    if re.match(r'^  +- ', detail_line):
                                        detail_text = re.sub(r'^  +- ', '', detail_line).strip()
                                        current_item['details'].append(detail_text)
                                        i += 1
                                    else:
                                        break
                                continue
                        
                        # 非标准格式: - **类型**: target (没有中括号)
                        elif stripped.startswith('- **') and '**:' in stripped:
                            # 匹配 - **插入语**: xxx 或 - **倍数表达**: xxx
                            alt_match = re.match(r'-\s*\*\*([^*]+)\*\*:\s*(.+)', stripped)
                            if alt_match:
                                current_item = {
                                    'type': alt_match.group(1),
                                    'target': alt_match.group(2),
                                    'details': []
                                }
                                grammar_items.append(current_item)
                                i += 1
                                
                                # 收集嵌套详情
                                while i < len(lines):
                                    detail_line = lines[i]
                                    if re.match(r'^  +- ', detail_line):
                                        detail_text = re.sub(r'^  +- ', '', detail_line).strip()
                                        current_item['details'].append(detail_text)
                                        i += 1
                                    else:
                                        break
                                continue
                        
                        # 普通注释
                        elif stripped.startswith('- '):
                            note_text = stripped[2:]
                            grammar_items.append({
                                'type': 'note',
                                'target': note_text,
                                'details': []
                            })
                            i += 1
                            continue
                        
                        i += 1
                    
                    sentence_data['grammar_analysis'] = grammar_items
                    continue
                
                # 词汇
                elif next_line == '**词汇**':
                    i += 1
                    vocab_items = []
                    
                    # 跳过空行
                    while i < len(lines) and lines[i].strip() == '':
                        i += 1
                    
                    while i < len(lines) and lines[i].strip().startswith('- '):
                        vocab_line = lines[i].strip()[2:]
                        
                        # 解析: `word` /IPA/ (pos.) [tag1] [tag2] definition
                        vocab_match = re.match(
                            r'`([^`]+)`\s*/([^/]+)/\s*\(([^)]+)\)\s*((?:\[[^\]]+\]\s*)*)(.*)',
                            vocab_line
                        )
                        if vocab_match:
                            word = vocab_match.group(1)
                            pronunciation = vocab_match.group(2)
                            pos = vocab_match.group(3)
                            tags_str = vocab_match.group(4).strip()
                            definition = vocab_match.group(5).strip()
                            
                            # 解析所有标签
                            tags = re.findall(r'\[([^\]]+)\]', tags_str)
                            
                            # 提取CEFR等级
                            level = ''
                            other_tags = []
                            for tag in tags:
                                if tag in ['A1', 'A2', 'B1', 'B2', 'C1', 'C2', 'proper']:
                                    level = tag
                                else:
                                    other_tags.append(tag)
                            
                            vocab_items.append({
                                'word': word,
                                'pronunciation': pronunciation,
                                'part_of_speech': pos,
                                'level': level,
                                'tags': other_tags,
                                'definition': definition
                            })
                        i += 1
                    
                    sentence_data['vocabulary'] = vocab_items
                    continue
                
                i += 1
            
            sentences.append(sentence_data)
            continue
        
        i += 1
    
    return sentences


def parse_original_text(content: str, chapter_titles: List[str]) -> dict:
    """
    解析原文，按章节分割
    返回 {chapter_num: original_text}
    """
    chapters = {}
    current_chapter = None
    current_lines = []
    
    lines = content.split('\n')
    
    for line in lines:
        # 检查是否是章节标题
        for idx, title in enumerate(chapter_titles):
            if title.lower() in line.lower() or f"chapter {idx+1}" in line.lower():
                if current_chapter is not None:
                    chapters[current_chapter] = '\n'.join(current_lines).strip()
                current_chapter = idx + 1
                current_lines = [line]
                break
        else:
            if current_chapter is not None:
                current_lines.append(line)
    
    # 保存最后一章
    if current_chapter is not None:
        chapters[current_chapter] = '\n'.join(current_lines).strip()
    
    return chapters


# ============== API Endpoints ==============

@router.get("/", response_class=HTMLResponse)
async def admin_home():
    """管理后台首页"""
    return """
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <title>HP Reader Admin</title>
        <style>
            body { font-family: system-ui; max-width: 800px; margin: 50px auto; padding: 20px; }
            h1 { color: #1a1a2e; }
            .nav { display: flex; gap: 20px; margin: 30px 0; }
            .nav a { 
                padding: 15px 30px; 
                background: #0f3460; 
                color: white; 
                text-decoration: none; 
                border-radius: 8px;
                font-size: 1.1em;
            }
            .nav a:hover { background: #16213e; }
        </style>
    </head>
    <body>
        <h1>📚 HP Reader 管理后台</h1>
        <div class="nav">
            <a href="/admin/originals">📄 原文管理</a>
            <a href="/admin/import">📥 导入分析</a>
            <a href="/admin/status">📊 导入状态</a>
        </div>
    </body>
    </html>
    """


@router.get("/status")
async def get_import_status(book_id: int = 1, db: Session = Depends(get_db)):
    """获取各章节的导入状态"""
    chapters = db.query(Chapter).filter(Chapter.book_id == book_id).order_by(Chapter.number).all()
    
    result = []
    for ch in chapters:
        sentence_count = db.query(Sentence).filter(Sentence.chapter_id == ch.id).count()
        result.append({
            "chapter_num": ch.number,
            "title": ch.title,
            "title_cn": ch.title_cn,
            "has_original": bool(ch.original_text),
            "sentence_count": sentence_count,
            "import_status": ch.import_status or "pending",
            "audio_ready": ch.audio_ready if hasattr(ch, 'audio_ready') else False,
            "published": ch.published if hasattr(ch, 'published') else False,
            "published_at": ch.published_at.isoformat() if hasattr(ch, 'published_at') and ch.published_at else None
        })
    
    return {"book_id": book_id, "chapters": result}


@router.post("/originals/upload")
async def upload_originals(
    book_id: int = Form(...),
    chapter_num: int = Form(None),
    title: str = Form(None),
    content: str = Form(None),
    file: UploadFile = File(None),
    db: Session = Depends(get_db)
):
    """
    上传单章原文
    可以通过 content 字段直接提交文本，或通过 file 上传文件
    如果上传文件，会从文件名自动解析章节号和标题
    文件名格式: 01_The_Boy_Who_Lived.md
    """
    text_content = None
    auto_chapter_num = None
    auto_title = None
    
    # 获取内容
    if file and file.filename:
        text_content = (await file.read()).decode('utf-8')
        
        # 从文件名解析章节号和标题
        # 格式: 01_The_Boy_Who_Lived.md
        filename = file.filename
        match = re.match(r'^(\d+)_(.+)\.(md|txt)$', filename)
        if match:
            auto_chapter_num = int(match.group(1))
            # 把下划线替换为空格作为标题
            auto_title = match.group(2).replace('_', ' ')
    elif content:
        text_content = content
    else:
        raise HTTPException(status_code=400, detail="请提供原文内容")
    
    # 确定章节号（优先用传入的，否则用自动解析的）
    final_chapter_num = chapter_num if chapter_num else auto_chapter_num
    if not final_chapter_num:
        raise HTTPException(status_code=400, detail="请提供章节号或使用正确格式的文件名（如 01_The_Boy_Who_Lived.md）")
    
    # 确定标题（优先用传入的，否则用自动解析的）
    final_title = title if title else auto_title
    if not final_title:
        final_title = f"Chapter {final_chapter_num}"
    
    # 查找或创建章节
    chapter = db.query(Chapter).filter(
        Chapter.book_id == book_id,
        Chapter.number == final_chapter_num
    ).first()
    
    if chapter:
        chapter.original_text = text_content
        # 只有当传入了新标题时才更新
        if title or auto_title:
            chapter.title = final_title
    else:
        chapter = Chapter(
            book_id=book_id,
            number=final_chapter_num,
            title=final_title,
            original_text=text_content,
            import_status="pending"
        )
        db.add(chapter)
    
    db.commit()
    
    return {
        "success": True,
        "message": f"已保存第 {final_chapter_num} 章原文: {final_title}",
        "chapter_num": final_chapter_num,
        "title": final_title,
        "content_length": len(text_content)
    }


@router.post("/originals/upload-batch")
async def upload_originals_batch(
    book_id: int = Form(...),
    files: List[UploadFile] = File(...),
    db: Session = Depends(get_db)
):
    """
    批量上传原文文件
    文件名格式: 01_The_Boy_Who_Lived.md
    """
    results = []
    
    for file in files:
        if not file.filename:
            continue
            
        # 从文件名解析章节号和标题
        match = re.match(r'^(\d+)_(.+)\.(md|txt)$', file.filename)
        if not match:
            results.append({
                "filename": file.filename,
                "success": False,
                "error": "文件名格式不正确，应为: 01_The_Boy_Who_Lived.md"
            })
            continue
        
        chapter_num = int(match.group(1))
        title = match.group(2).replace('_', ' ')
        text_content = (await file.read()).decode('utf-8')
        
        # 查找或创建章节
        chapter = db.query(Chapter).filter(
            Chapter.book_id == book_id,
            Chapter.number == chapter_num
        ).first()
        
        if chapter:
            chapter.original_text = text_content
            chapter.title = title
        else:
            chapter = Chapter(
                book_id=book_id,
                number=chapter_num,
                title=title,
                original_text=text_content,
                import_status="pending"
            )
            db.add(chapter)
        
        results.append({
            "filename": file.filename,
            "success": True,
            "chapter_num": chapter_num,
            "title": title
        })
    
    db.commit()
    
    success_count = sum(1 for r in results if r.get("success"))
    return {
        "success": True,
        "message": f"已上传 {success_count}/{len(results)} 个文件",
        "results": results
    }


@router.get("/originals/{book_id}/chapter/{chapter_num}")
async def get_chapter_original(book_id: int, chapter_num: int, db: Session = Depends(get_db)):
    """获取某章节的原文"""
    chapter = db.query(Chapter).filter(
        Chapter.book_id == book_id,
        Chapter.number == chapter_num
    ).first()
    
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapter not found")
    
    return {
        "chapter_num": chapter.number,
        "title": chapter.title,
        "title_cn": chapter.title_cn,
        "original_text": chapter.original_text or "",
        "import_status": chapter.import_status
    }


@router.post("/import/preview")
async def preview_import(data: AnalysisPreview, db: Session = Depends(get_db)):
    """
    预览解析结果
    返回解析后的句子列表，不写入数据库
    """
    sentences = parse_analysis_markdown(data.content)
    
    # 获取章节原文用于核对
    chapter = db.query(Chapter).filter(
        Chapter.book_id == data.book_id,
        Chapter.number == data.chapter_num
    ).first()
    
    original_text = chapter.original_text if chapter else None
    
    # 计算段落范围
    para_nums = set(s['paragraph_num'] for s in sentences) if sentences else set()
    
    # 获取该章节已有的句子数量
    existing_count = 0
    existing_paras = set()
    if chapter:
        existing_sentences = db.query(Sentence).filter(Sentence.chapter_id == chapter.id).all()
        existing_count = len(existing_sentences)
        existing_paras = set(s.paragraph_num for s in existing_sentences)
    
    return {
        "success": True,
        "sentence_count": len(sentences),
        "sentences": sentences,
        "original_text": original_text,
        "chapter_title": chapter.title if chapter else None,
        "paragraph_range": f"P{min(para_nums)}-P{max(para_nums)}" if para_nums else "",
        "paragraph_nums": sorted(para_nums),
        "existing_count": existing_count,
        "existing_paras": sorted(existing_paras)
    }


@router.post("/import/commit")
async def commit_import(data: ImportCommit, db: Session = Depends(get_db)):
    """
    确认导入分析内容到数据库
    智能合并模式：只更新涉及的段落，保留其他段落
    """
    sentences = parse_analysis_markdown(data.content)
    
    if not sentences:
        raise HTTPException(status_code=400, detail="No sentences parsed")
    
    # 获取或创建章节
    chapter = db.query(Chapter).filter(
        Chapter.book_id == data.book_id,
        Chapter.number == data.chapter_num
    ).first()
    
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapter not found")
    
    # 获取新内容涉及的段落号范围
    new_para_nums = set(s['paragraph_num'] for s in sentences)
    
    # 只删除涉及段落的旧句子（智能合并）
    deleted_count = db.query(Sentence).filter(
        Sentence.chapter_id == chapter.id,
        Sentence.paragraph_num.in_(new_para_nums)
    ).delete(synchronize_session=False)
    
    # 获取当前最大 order_index
    max_order = db.query(Sentence).filter(
        Sentence.chapter_id == chapter.id
    ).with_entities(func.max(Sentence.order_index)).scalar() or 0
    
    # 插入新句子，调整 order_index
    for s in sentences:
        sentence = Sentence(
            chapter_id=chapter.id,
            paragraph_num=s['paragraph_num'],
            sentence_num=s['sentence_num'],
            order_index=s['order_index'],  # 保持原有顺序
            original_text=s['original_text'],
            translation=s['translation'],
            grammar_analysis=s['grammar_analysis'],
            vocabulary=s['vocabulary']
        )
        db.add(sentence)
    
    db.flush()
    
    # 重新计算所有句子的 order_index（按段落号和句子号排序）
    all_sentences = db.query(Sentence).filter(
        Sentence.chapter_id == chapter.id
    ).order_by(Sentence.paragraph_num, Sentence.sentence_num).all()
    
    for idx, sent in enumerate(all_sentences, 1):
        sent.order_index = idx
    
    # 更新章节状态
    chapter.sentence_count = len(all_sentences)
    chapter.import_status = "complete"
    
    db.commit()
    
    return {
        "success": True,
        "message": f"已导入 {len(sentences)} 个句子（段落 P{min(new_para_nums)}-P{max(new_para_nums)}），替换了 {deleted_count} 个旧句子，章节共 {len(all_sentences)} 句",
        "chapter_id": chapter.id,
        "sentence_count": len(all_sentences),
        "imported_count": len(sentences),
        "deleted_count": deleted_count,
        "paragraph_range": f"P{min(new_para_nums)}-P{max(new_para_nums)}"
    }


@router.delete("/import/{book_id}/chapter/{chapter_num}")
async def delete_chapter_sentences(book_id: int, chapter_num: int, db: Session = Depends(get_db)):
    """删除某章节的所有句子"""
    chapter = db.query(Chapter).filter(
        Chapter.book_id == book_id,
        Chapter.number == chapter_num
    ).first()
    
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapter not found")
    
    count = db.query(Sentence).filter(Sentence.chapter_id == chapter.id).delete()
    chapter.sentence_count = 0
    chapter.import_status = "pending"
    
    db.commit()
    
    return {"success": True, "deleted": count}


@router.delete("/originals/{book_id}/chapter/{chapter_num}")
async def delete_chapter_original(book_id: int, chapter_num: int, db: Session = Depends(get_db)):
    """删除某章节的原文"""
    chapter = db.query(Chapter).filter(
        Chapter.book_id == book_id,
        Chapter.number == chapter_num
    ).first()
    
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapter not found")
    
    chapter.original_text = None
    db.commit()
    
    return {"success": True, "message": f"已删除第 {chapter_num} 章原文"}


@router.delete("/chapters/{book_id}/chapter/{chapter_num}")
async def delete_chapter(book_id: int, chapter_num: int, db: Session = Depends(get_db)):
    """删除整个章节（包括原文和句子）"""
    chapter = db.query(Chapter).filter(
        Chapter.book_id == book_id,
        Chapter.number == chapter_num
    ).first()
    
    if not chapter:
        raise HTTPException(status_code=404, detail="Chapter not found")
    
    # 先删除句子
    db.query(Sentence).filter(Sentence.chapter_id == chapter.id).delete()
    # 再删除章节
    db.delete(chapter)
    db.commit()
    
    return {"success": True, "message": f"已删除第 {chapter_num} 章"}


@router.get("/sentences/{book_id}/chapter/{chapter_num}")
async def get_chapter_sentences(book_id: int, chapter_num: int, db: Session = Depends(get_db)):
    """获取某章节已导入的句子（用于checker页面查看已有内容）"""
    chapter = db.query(Chapter).filter(
        Chapter.book_id == book_id,
        Chapter.number == chapter_num
    ).first()

    if not chapter:
        return {"sentences": [], "count": 0}

    sentences = db.query(Sentence).filter(
        Sentence.chapter_id == chapter.id
    ).order_by(Sentence.order_index).all()

    result = []
    for s in sentences:
        result.append({
            "id": s.id,
            "chapter_id": chapter.id,  # 添加 chapter_id 用于审核功能
            "paragraph_num": s.paragraph_num,
            "sentence_num": s.sentence_num,
            "order_index": s.order_index,
            "original_text": s.original_text,
            "translation": s.translation,
            "grammar_analysis": s.grammar_analysis,
            "vocabulary": s.vocabulary,
            "content_type": getattr(s, 'content_type', 'normal'),  # 内容类型
            # 音频字段
            "audio_slice_filename": s.audio_slice_filename,
            "audio_slice_dg_filename": getattr(s, 'audio_slice_dg_filename', None),
            "audio_manual_filename": getattr(s, 'audio_manual_filename', None),
            "audio_tts_filename": getattr(s, 'audio_tts_filename', None),
            "audio_source": s.audio_source,
            "audio_issue": getattr(s, 'audio_issue', False),
            "audio_issue_note": getattr(s, 'audio_issue_note', None),
            # 便捷标志
            "has_slice": bool(s.audio_slice_filename),
            "has_slice_dg": bool(getattr(s, 'audio_slice_dg_filename', None)),
            "has_manual": bool(getattr(s, 'audio_manual_filename', None)),
            "has_tts": bool(getattr(s, 'audio_tts_filename', None) or s.audio_generated),
        })

    return {"sentences": result, "count": len(result), "chapter_id": chapter.id}


# ============== 分句校对 API ==============

class SegmentRequest(BaseModel):
    text: str
    mode: str = "rule"  # "rule" | "ai" | "paragraph"

class RecalculateWarningsRequest(BaseModel):
    sentences: List[dict]


def _split_into_paragraphs(text: str) -> List[dict]:
    """将文本分割成段落

    重要：保留原文中除换行外的所有字符，确保逐字符匹配。
    段落内的多行用单个空格连接（保留原文空格数量）。
    """
    paragraphs = []
    current_lines = []
    para_num = 0

    for line in text.split('\n'):
        stripped = line.strip()

        # 跳过章节标题
        if re.match(r'^—?\s*CHAPTER\s+', stripped, re.IGNORECASE):
            continue
        if stripped.startswith('#'):
            continue

        # 空行或分隔符表示段落结束
        if not stripped or stripped == '*':
            if current_lines:
                # 重要：用单个空格连接，但不规范化原文中的空格
                para_text = ' '.join(current_lines)
                if para_text:
                    para_num += 1
                    paragraphs.append({
                        "paragraph_num": para_num,
                        "text": para_text
                    })
                current_lines = []
        else:
            # 保留原行内容（已去除首尾空白）
            current_lines.append(stripped)

    # 处理最后一个段落
    if current_lines:
        para_text = ' '.join(current_lines)
        if para_text:
            para_num += 1
            paragraphs.append({
                "paragraph_num": para_num,
                "text": para_text
            })
    
    return paragraphs


def _add_warnings_to_paragraphs(paragraphs: List[dict]) -> int:
    """为段落中的句子添加警告"""
    from ..warning_detector import add_warnings
    
    # 收集所有句子
    all_sentences = []
    for para in paragraphs:
        for sent in para.get("sentences", []):
            all_sentences.append(sent)
    
    if not all_sentences:
        return 0
    
    try:
        sentences_with_warnings, warning_count = add_warnings(all_sentences)
        
        # 更新段落中的句子
        idx = 0
        for para in paragraphs:
            for i, sent in enumerate(para["sentences"]):
                if idx < len(sentences_with_warnings):
                    para["sentences"][i] = sentences_with_warnings[idx]
                idx += 1
        
        return warning_count
    except Exception as e:
        print(f"Warning detection failed: {e}")
        return 0


@router.post("/segment")
async def segment_text(request: SegmentRequest):
    """对原文进行分句（规则分句或按段落）"""
    from ..sentence_splitter import SentenceSplitter
    
    text = request.text
    mode = request.mode
    
    if not text or not text.strip():
        return {"paragraphs": [], "total_sentences": 0, "warning_count": 0}
    
    # 分割段落
    paragraphs = _split_into_paragraphs(text)
    
    if mode == "paragraph":
        # 按段落模式：每段作为一个句子
        total = 0
        for para in paragraphs:
            total += 1
            para["sentences"] = [{
                "text": para["text"],
                "index": 1,
                "global_index": total
            }]
    else:
        # 规则分句模式
        splitter = SentenceSplitter()
        total = 0
        
        for para in paragraphs:
            sentences = splitter._split_paragraph(para["text"])
            para["sentences"] = []
            for i, s in enumerate(sentences):
                total += 1
                para["sentences"].append({
                    "text": s["text"],
                    "index": i + 1,
                    "global_index": total
                })
    
    # 添加警告
    warning_count = _add_warnings_to_paragraphs(paragraphs)
    
    return {
        "paragraphs": paragraphs,
        "total_sentences": total,
        "warning_count": warning_count
    }


@router.post("/segment/ai")
async def segment_text_ai(request: SegmentRequest):
    """使用AI进行智能分句"""
    import httpx
    import json
    import time
    from ..config import get_settings
    from ..sentence_splitter import SentenceSplitter
    
    text = request.text
    if not text or not text.strip():
        return {"paragraphs": [], "total_sentences": 0, "warning_count": 0, "method": "ai"}
    
    settings = get_settings()
    
    # 检查API配置
    if not settings.ai_segment_api_key:
        # 回退到规则分句
        return await segment_text(SegmentRequest(text=text, mode="rule"))
    
    # 分割段落
    paragraphs = _split_into_paragraphs(text)
    
    # AI分句提示词
    prompt = """将这篇英文小说文本分句，用于英语学习。请严格遵循以下规则：

## 核心原则

**每个句子应该是一个可独立学习的语法单元**，理想长度为 15-50 个词。

## 分句规则

### 1. 叙述文本
- 按句号、问号、感叹号分句
- 每个完整句子单独成句
- 例如：`He was tall.` 和 `He was thin.` 应分成两句

### 2. 对话处理（重要）

**基本对话**：引语 + 引导词 = 一句
```
'Hello,' said Harry.  → 一句
'What?' Harry asked.  → 一句
```

**引导词后有新动作**：必须分句
```
'Little tyke,' chortled Mr Dursley as he left the house. He got into his car.
→ 第一句：'Little tyke,' chortled Mr Dursley as he left the house.
→ 第二句：He got into his car.
```

**连续对话**（同一说话者无引导词中断）：合并
```
'Most mysterious. And now, over to Jim.'
→ 可以是一句（同一播报员连续说话）
```

**对话交替**：必须分句
```
'Hello,' said Harry. 'Hi,' said Ron.
→ 分成两句
```

### 3. 长段落处理

如果一个引语块超过 80 个词，考虑在自然停顿处分句：
- 句号处
- 话题转换处
- 时间/地点变化处

### 4. 不要合并的情况

❌ 不要把对话和后续叙述动作合并成超长句
❌ 不要把多个角色的对话合并
❌ 不要把内心独白和外部动作合并

## 输出格式

只输出 JSON 数组，每个段落一个对象：
```json
[
  {"para": 1, "sentences": ["第一句", "第二句"]},
  {"para": 2, "sentences": ["..."]}
]
```

## 原文（共 """ + str(len(paragraphs)) + """ 段）

"""
    
    # 添加段落文本
    for para in paragraphs:
        prompt += f"\n### P{para['paragraph_num']:02d}\n{para['text']}\n"
    
    start_time = time.time()
    
    try:
        # 动态超时
        text_len = len(text)
        base_timeout = 120
        extra_timeout = (text_len // 5000) * 30
        timeout_seconds = min(base_timeout + extra_timeout, 300)
        
        request_json = {
            "model": settings.ai_segment_model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": settings.ai_segment_max_tokens,
            "temperature": settings.ai_segment_temperature
        }
        
        async with httpx.AsyncClient(timeout=httpx.Timeout(float(timeout_seconds))) as client:
            response = await client.post(
                f"{settings.ai_segment_base_url}/chat/completions",
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {settings.ai_segment_api_key}"
                },
                json=request_json
            )
            
            elapsed = time.time() - start_time
            
            if response.status_code != 200:
                print(f"AI分句API错误: {response.status_code}")
                # 回退到规则分句
                return await segment_text(SegmentRequest(text=text, mode="rule"))
            
            data = response.json()
            content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
            
            # 去除 markdown 代码块
            content = content.strip()
            if content.startswith('```json'):
                content = content[7:]
            elif content.startswith('```'):
                content = content[3:]
            if content.endswith('```'):
                content = content[:-3]
            content = content.strip()
            
            # 提取JSON
            json_match = re.search(r'\[[\s\S]*\]', content)
            if json_match:
                try:
                    ai_result = json.loads(json_match.group())
                    
                    # 解析AI结果并更新段落
                    total = 0
                    for ai_para in ai_result:
                        para_num = ai_para.get("para", 0)
                        sentences = ai_para.get("sentences", [])
                        
                        # 找到对应的段落
                        for para in paragraphs:
                            if para["paragraph_num"] == para_num:
                                para["sentences"] = []
                                for i, sent_text in enumerate(sentences):
                                    total += 1
                                    para["sentences"].append({
                                        "text": sent_text.strip(),
                                        "index": i + 1,
                                        "global_index": total
                                    })
                                break
                    
                    # 确保所有段落都有sentences
                    for para in paragraphs:
                        if "sentences" not in para or not para["sentences"]:
                            total += 1
                            para["sentences"] = [{
                                "text": para["text"],
                                "index": 1,
                                "global_index": total
                            }]
                    
                    # 添加警告
                    warning_count = _add_warnings_to_paragraphs(paragraphs)
                    
                    return {
                        "paragraphs": paragraphs,
                        "total_sentences": total,
                        "warning_count": warning_count,
                        "method": "ai",
                        "elapsed": round(elapsed, 1)
                    }
                    
                except json.JSONDecodeError as e:
                    print(f"AI分句JSON解析失败: {e}")
            
            # 解析失败，回退到规则分句
            return await segment_text(SegmentRequest(text=text, mode="rule"))
            
    except httpx.TimeoutException:
        print("AI分句超时")
        return await segment_text(SegmentRequest(text=text, mode="rule"))
    except Exception as e:
        print(f"AI分句失败: {e}")
        return await segment_text(SegmentRequest(text=text, mode="rule"))


@router.post("/segment/recalculate-warnings")
async def recalculate_warnings(request: RecalculateWarningsRequest):
    """重新计算警告"""
    from ..warning_detector import add_warnings
    
    sentences = request.sentences
    if not sentences:
        return {"sentences": [], "warning_count": 0}
    
    # 确保每个句子有index
    for i, sent in enumerate(sentences):
        sent["index"] = i + 1
    
    try:
        sentences_with_warnings, warning_count = add_warnings(sentences)
        return {
            "sentences": sentences_with_warnings,
            "warning_count": warning_count
        }
    except Exception as e:
        print(f"重新计算警告失败: {e}")
        return {"sentences": sentences, "warning_count": 0}


@router.post("/segment/format")
async def format_segments(paragraphs: List[dict]):
    """将分句结果格式化为可复制的文本"""
    lines = []
    
    for para in paragraphs:
        para_num = para.get("paragraph_num", 0)
        sentences = para.get("sentences", [])
        
        lines.append(f"### P{para_num:02d}")
        lines.append("")
        
        for i, sent in enumerate(sentences, 1):
            text = sent.get("text", "")
            lines.append(f"> {text}")
            lines.append("")
        
        lines.append("---")
        lines.append("")
    
    return {"formatted_text": "\n".join(lines)}


# ============== 异步AI分句任务 ==============

class CreateTaskRequest(BaseModel):
    book_id: int
    chapter_num: int

# 全局任务存储（简化实现，生产环境应使用数据库）
_running_tasks = {}

@router.post("/segment/task/create")
async def create_segment_task(
    request: CreateTaskRequest,
    db: Session = Depends(get_db)
):
    """创建AI分句任务"""
    from ..models import SegmentTask, Chapter
    from datetime import datetime
    import asyncio
    
    # 获取章节原文
    chapter = db.query(Chapter).filter(
        Chapter.book_id == request.book_id,
        Chapter.number == request.chapter_num
    ).first()
    
    if not chapter or not chapter.original_text:
        raise HTTPException(status_code=404, detail="章节或原文不存在")
    
    # 检查是否已有运行中的任务
    existing = db.query(SegmentTask).filter(
        SegmentTask.book_id == request.book_id,
        SegmentTask.chapter_num == request.chapter_num,
        SegmentTask.status.in_(["pending", "running"])
    ).first()
    
    if existing:
        return {"task_id": existing.id, "status": existing.status, "message": "任务已存在"}
    
    # 分割段落计算总数
    paragraphs = _split_into_paragraphs(chapter.original_text)
    
    # 创建任务记录
    task = SegmentTask(
        book_id=request.book_id,
        chapter_num=request.chapter_num,
        status="pending",
        total_paragraphs=len(paragraphs),
        processed_paragraphs=0,
        logs=[{"time": datetime.now().isoformat(), "message": "任务已创建", "type": "info"}]
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    
    # 启动后台任务
    asyncio.create_task(_run_ai_segment_task(task.id, chapter.original_text, paragraphs))
    
    return {
        "task_id": task.id,
        "status": "pending",
        "total_paragraphs": len(paragraphs),
        "message": "任务已创建，正在后台处理"
    }


async def _run_ai_segment_task(task_id: int, text: str, paragraphs: list):
    """后台执行AI分句任务"""
    import httpx
    import json
    import time
    from datetime import datetime
    from ..config import get_settings
    from ..database import SessionLocal
    
    db = SessionLocal()
    
    try:
        task = db.query(SegmentTask).filter(SegmentTask.id == task_id).first()
        if not task:
            return
        
        # 更新状态为运行中
        task.status = "running"
        task.started_at = datetime.now()
        _add_task_log(task, "开始AI分句处理", "info")
        _add_task_log(task, f"原文共 {len(paragraphs)} 段, {len(text)} 字符", "info")
        db.commit()
        
        settings = get_settings()
        
        # 检查API配置
        if not settings.ai_segment_api_key:
            _add_task_log(task, "未配置AI API Key，将使用规则分句", "warning")
            task.status = "completed"
            task.completed_at = datetime.now()
            # 使用规则分句作为回退
            from ..sentence_splitter import SentenceSplitter
            splitter = SentenceSplitter()
            total = 0
            for para in paragraphs:
                sentences = splitter._split_paragraph(para["text"])
                para["sentences"] = []
                for i, s in enumerate(sentences):
                    total += 1
                    para["sentences"].append({
                        "text": s["text"],
                        "index": i + 1,
                        "global_index": total
                    })
            task.result = {"paragraphs": paragraphs, "total_sentences": total, "method": "rule"}
            task.total_sentences = total
            db.commit()
            return
        
        _add_task_log(task, f"使用模型: {settings.ai_segment_model}", "info")
        _add_task_log(task, "正在构建AI请求...", "info")
        db.commit()
        
        # 构建prompt
        prompt = _build_ai_segment_prompt(paragraphs)
        
        _add_task_log(task, "发送请求到AI服务器...", "info")
        task.processed_paragraphs = 0
        db.commit()
        
        start_time = time.time()
        
        # 动态超时
        text_len = len(text)
        base_timeout = 120
        extra_timeout = (text_len // 5000) * 30
        timeout_seconds = min(base_timeout + extra_timeout, 300)
        
        _add_task_log(task, f"超时设置: {timeout_seconds}秒", "info")
        db.commit()
        
        request_json = {
            "model": settings.ai_segment_model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": settings.ai_segment_max_tokens,
            "temperature": settings.ai_segment_temperature
        }
        
        async with httpx.AsyncClient(timeout=httpx.Timeout(float(timeout_seconds))) as client:
            _add_task_log(task, "等待AI响应中...", "info")
            db.commit()
            
            response = await client.post(
                f"{settings.ai_segment_base_url}/chat/completions",
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {settings.ai_segment_api_key}"
                },
                json=request_json
            )
            
            elapsed = time.time() - start_time
            
            if response.status_code != 200:
                _add_task_log(task, f"API错误: {response.status_code}", "error")
                _add_task_log(task, "回退到规则分句...", "warning")
                task.status = "completed"
                task.completed_at = datetime.now()
                # 回退到规则分句
                from ..sentence_splitter import SentenceSplitter
                splitter = SentenceSplitter()
                total = 0
                for para in paragraphs:
                    sentences = splitter._split_paragraph(para["text"])
                    para["sentences"] = []
                    for i, s in enumerate(sentences):
                        total += 1
                        para["sentences"].append({"text": s["text"], "index": i + 1, "global_index": total})
                task.result = {"paragraphs": paragraphs, "total_sentences": total, "method": "rule_fallback"}
                task.total_sentences = total
                db.commit()
                return
            
            _add_task_log(task, f"收到AI响应，耗时 {elapsed:.1f}秒", "success")
            db.commit()
            
            data = response.json()
            content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
            
            _add_task_log(task, "正在解析AI响应...", "info")
            db.commit()
            
            # 去除 markdown 代码块
            content = content.strip()
            if content.startswith('```json'):
                content = content[7:]
            elif content.startswith('```'):
                content = content[3:]
            if content.endswith('```'):
                content = content[:-3]
            content = content.strip()
            
            # 提取JSON
            json_match = re.search(r'\[[\s\S]*\]', content)
            if json_match:
                try:
                    ai_result = json.loads(json_match.group())
                    
                    _add_task_log(task, f"成功解析 {len(ai_result)} 个段落", "success")
                    db.commit()
                    
                    # 解析AI结果并更新段落
                    total = 0
                    for ai_para in ai_result:
                        para_num = ai_para.get("para", 0)
                        sentences = ai_para.get("sentences", [])
                        
                        for para in paragraphs:
                            if para["paragraph_num"] == para_num:
                                para["sentences"] = []
                                for i, sent_text in enumerate(sentences):
                                    total += 1
                                    para["sentences"].append({
                                        "text": sent_text.strip(),
                                        "index": i + 1,
                                        "global_index": total
                                    })
                                task.processed_paragraphs = para_num
                                break
                    
                    # 确保所有段落都有sentences
                    for para in paragraphs:
                        if "sentences" not in para or not para["sentences"]:
                            total += 1
                            para["sentences"] = [{
                                "text": para["text"],
                                "index": 1,
                                "global_index": total
                            }]
                    
                    # 添加警告
                    warning_count = _add_warnings_to_paragraphs(paragraphs)
                    
                    task.status = "completed"
                    task.completed_at = datetime.now()
                    task.total_sentences = total
                    task.warning_count = warning_count
                    task.processed_paragraphs = len(paragraphs)
                    task.result = {
                        "paragraphs": paragraphs,
                        "total_sentences": total,
                        "warning_count": warning_count,
                        "method": "ai",
                        "elapsed": round(elapsed, 1)
                    }
                    _add_task_log(task, f"AI分句完成! 共 {total} 句, {warning_count} 个警告", "success")
                    db.commit()
                    return
                    
                except json.JSONDecodeError as e:
                    _add_task_log(task, f"JSON解析失败: {str(e)[:100]}", "error")
            else:
                _add_task_log(task, "未找到有效的JSON响应", "error")
            
            # 解析失败，回退到规则分句
            _add_task_log(task, "回退到规则分句...", "warning")
            from ..sentence_splitter import SentenceSplitter
            splitter = SentenceSplitter()
            total = 0
            for para in paragraphs:
                sentences = splitter._split_paragraph(para["text"])
                para["sentences"] = []
                for i, s in enumerate(sentences):
                    total += 1
                    para["sentences"].append({"text": s["text"], "index": i + 1, "global_index": total})
            
            warning_count = _add_warnings_to_paragraphs(paragraphs)
            task.status = "completed"
            task.completed_at = datetime.now()
            task.total_sentences = total
            task.warning_count = warning_count
            task.result = {"paragraphs": paragraphs, "total_sentences": total, "method": "rule_fallback", "warning_count": warning_count}
            _add_task_log(task, f"规则分句完成: {total} 句", "success")
            db.commit()
            
    except httpx.TimeoutException:
        _add_task_log(task, f"AI请求超时", "error")
        task.status = "failed"
        task.error_message = "AI请求超时"
        task.completed_at = datetime.now()
        db.commit()
    except Exception as e:
        _add_task_log(task, f"任务失败: {str(e)[:200]}", "error")
        task.status = "failed"
        task.error_message = str(e)[:500]
        task.completed_at = datetime.now()
        db.commit()
    finally:
        db.close()


def _add_task_log(task, message: str, log_type: str = "info"):
    """添加任务日志"""
    from datetime import datetime
    if task.logs is None:
        task.logs = []
    logs = list(task.logs)
    logs.append({
        "time": datetime.now().isoformat(),
        "message": message,
        "type": log_type
    })
    task.logs = logs


def _build_ai_segment_prompt(paragraphs: list) -> str:
    """构建AI分句提示词 - 基于 C+D 策略

    C (Combine): 合并相关句子 - 减少分析单元数量
    D (Threshold): 设定分析门槛 - 只深入分析复杂句
    """
    prompt = """# 英语学习分句任务

你是一位英语教学专家，正在为中国学生准备 Harry Potter 阅读材料。
请将文本分成适合学习的句子单元，遵循 **C+D 策略**。

---

## C 策略：合并 (Combine)

**目的**：将简单内容合并，减少分析单元数量，聚焦重点。

### 应合并的情况

1. **连续简单对话**：同一说话者的多句简单对话
   ```
   ❌ 'Bye, Mum.'  |  'Bye, Dad.'
   ✅ 'Bye, Mum.' 'Bye, Dad.'  → 合并为一句
   ```

2. **动作序列**：连续的简单动作句（均无复杂语法）
   ```
   ❌ He stood up. | He walked to the door. | He opened it.
   ✅ He stood up, walked to the door and opened it. → 合并为一句
   ```

3. **短描写段落**：相关的简短描写（各句 < 15 词且无复杂语法）
   ```
   ❌ The cat was gray. | It had yellow eyes.
   ✅ The cat was gray with yellow eyes. → 合并为一句
   ```

### 不应合并的情况

- 任何包含从句的句子
- 任何包含分词结构的句子
- 任何包含倒装的句子
- 不同说话者的对话
- 句子超过 25 词

---

## D 策略：门槛 (Threshold)

**目的**：识别需要深入分析的复杂句子。

### 必须单独保留（值得深入分析）的句子

满足以下**任一条件**即需单独保留：

1. **从句结构**：定语从句、状语从句、名词性从句
2. **分词结构**：现在分词、过去分词作定语/状语
3. **特殊语法**：倒装、强调、虚拟语气
4. **习语/短语动词**：take place, look forward to 等
5. **长度超过 20 词**
6. **高级词汇**：包含 B2+ 词汇（正式用语、文学词汇）

### 可合并（基础学习）的句子

同时满足以下**所有条件**：

1. 句子结构为 SVO / SVC 基本句型
2. 词汇均为 A1-B1 常见词
3. 长度少于 15 词
4. 无从句、分词、倒装等复杂结构

---

## 对话处理规则

### 基本规则
- **引语 + 引导词** = 一个句子单元
  ```
  'I don't think so,' said Mrs Dursley. → 一句
  ```

### 引导词后续动作
- 引导词后如有**新的独立动作**，必须分句
  ```
  'Little tyke,' chortled Mr Dursley. He got into his car.
  → 分成两句（第二句是新动作）
  ```

### 对话交替
- 不同说话者的对话**必须分句**
- 同一说话者的简单对话可考虑合并

---

## 输出格式

只输出 JSON 数组，不要任何解释：
```json
[
  {"para": 1, "sentences": ["句子1", "句子2"]},
  {"para": 2, "sentences": ["句子1"]}
]
```

---

## 原文（共 """ + str(len(paragraphs)) + """ 段）

"""

    for para in paragraphs:
        prompt += f"\n### P{para['paragraph_num']:02d}\n{para['text']}\n"

    return prompt


@router.get("/segment/task/{task_id}")
async def get_segment_task(task_id: int, db: Session = Depends(get_db)):
    """查询分句任务状态"""
    from ..models import SegmentTask
    
    task = db.query(SegmentTask).filter(SegmentTask.id == task_id).first()
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    
    return {
        "task_id": task.id,
        "status": task.status,
        "total_paragraphs": task.total_paragraphs,
        "processed_paragraphs": task.processed_paragraphs,
        "total_sentences": task.total_sentences,
        "warning_count": task.warning_count,
        "logs": task.logs or [],
        "result": task.result,
        "error_message": task.error_message,
        "created_at": task.created_at.isoformat() if task.created_at else None,
        "started_at": task.started_at.isoformat() if task.started_at else None,
        "completed_at": task.completed_at.isoformat() if task.completed_at else None
    }


@router.get("/segment/task/latest/{book_id}/{chapter_num}")
async def get_latest_segment_task(book_id: int, chapter_num: int, db: Session = Depends(get_db)):
    """获取最新的分句任务"""
    from ..models import SegmentTask
    
    task = db.query(SegmentTask).filter(
        SegmentTask.book_id == book_id,
        SegmentTask.chapter_num == chapter_num
    ).order_by(SegmentTask.id.desc()).first()
    
    if not task:
        return {"task_id": None, "status": "none"}
    
    return {
        "task_id": task.id,
        "status": task.status,
        "total_paragraphs": task.total_paragraphs,
        "processed_paragraphs": task.processed_paragraphs,
        "total_sentences": task.total_sentences,
        "warning_count": task.warning_count,
        "logs": task.logs or [],
        "result": task.result,
        "created_at": task.created_at.isoformat() if task.created_at else None,
        "completed_at": task.completed_at.isoformat() if task.completed_at else None
    }


# ============== 句子更新 API ==============

class UpdateGrammarRequest(BaseModel):
    grammar_analysis: List[dict]


@router.put("/sentences/{sentence_id}/grammar")
async def update_sentence_grammar(
    sentence_id: int,
    request: UpdateGrammarRequest,
    db: Session = Depends(get_db)
):
    """更新句子的语法分析数据"""
    sentence = db.query(Sentence).filter(Sentence.id == sentence_id).first()

    if not sentence:
        raise HTTPException(status_code=404, detail="Sentence not found")

    sentence.grammar_analysis = request.grammar_analysis
    db.commit()

    return {"success": True, "message": f"Updated sentence {sentence_id}"}


# ============== Claude Code 分句 API ==============

import os
import json as json_module
from pathlib import Path

CLAUDE_CODE_SEGMENTS_DIR = Path("/app/data/claude_code_segments")


def get_claude_code_file_path(book_id: int, chapter_num: int) -> Path:
    """获取 Claude Code 分句结果文件路径"""
    return CLAUDE_CODE_SEGMENTS_DIR / f"book{book_id}_ch{chapter_num}.json"


@router.get("/segment/claude-code/{book_id}/{chapter_num}")
async def get_claude_code_segment(book_id: int, chapter_num: int):
    """获取 Claude Code 分句结果"""
    file_path = get_claude_code_file_path(book_id, chapter_num)

    if not file_path.exists():
        return {"exists": False, "result": None}

    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            data = json_module.load(f)
        return {
            "exists": True,
            "total_paragraphs": data.get("total_paragraphs", 0),
            "total_sentences": data.get("total_sentences", 0),
            "warning_count": data.get("warning_count", 0),
            "result": {"paragraphs": data.get("paragraphs", [])},
            "updated_at": data.get("updated_at")
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"读取文件失败: {str(e)}")


class ClaudeCodeSegmentRequest(BaseModel):
    paragraphs: List[dict]
    total_sentences: Optional[int] = None
    warning_count: Optional[int] = None


@router.post("/segment/claude-code/{book_id}/{chapter_num}")
async def save_claude_code_segment(
    book_id: int,
    chapter_num: int,
    request: ClaudeCodeSegmentRequest
):
    """保存 Claude Code 分句结果"""
    from datetime import datetime

    # 确保目录存在
    CLAUDE_CODE_SEGMENTS_DIR.mkdir(parents=True, exist_ok=True)

    file_path = get_claude_code_file_path(book_id, chapter_num)

    # 计算统计信息
    total_sentences = request.total_sentences or sum(
        len(p.get("sentences", [])) for p in request.paragraphs
    )
    warning_count = request.warning_count or sum(
        1 for p in request.paragraphs
        for s in p.get("sentences", [])
        if s.get("warning")
    )

    data = {
        "book_id": book_id,
        "chapter_num": chapter_num,
        "total_paragraphs": len(request.paragraphs),
        "total_sentences": total_sentences,
        "warning_count": warning_count,
        "paragraphs": request.paragraphs,
        "updated_at": datetime.now().isoformat()
    }

    try:
        with open(file_path, 'w', encoding='utf-8') as f:
            json_module.dump(data, f, ensure_ascii=False, indent=2)
        return {
            "success": True,
            "message": f"已保存 {total_sentences} 个句子",
            "file_path": str(file_path)
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"保存文件失败: {str(e)}")
