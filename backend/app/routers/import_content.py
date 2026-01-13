"""
Content Import API Router

Provides endpoints for:
- Parsing analysis markdown files
- Validating coverage against original text
- Importing analyzed content to database
"""

import re
from typing import Optional, List
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from ..database import SessionLocal
from ..models import Chapter, Sentence
from ..markdown_parser import parse_markdown_analysis as parse_markdown_v3

router = APIRouter(prefix="/import", tags=["import"])


class ParseRequest(BaseModel):
    content: str  # Markdown content


class ImportRequest(BaseModel):
    content: str
    book_id: int
    chapter_num: int
    chapter_title: str


class ValidateRequest(BaseModel):
    original_text: str
    analysis_content: str


class ParsedSentence(BaseModel):
    paragraph_num: int
    sentence_num: int
    order_index: int
    original_text: str
    translation: Optional[str]
    grammar_analysis: list
    vocabulary: list


def parse_markdown_analysis(content: str) -> list:
    """Parse markdown analysis file into structured sentences."""
    sentences = []
    current_paragraph = None
    current_sentence = 0
    order_index = 0
    
    lines = content.split('\n')
    i = 0
    
    while i < len(lines):
        line = lines[i].strip()
        
        # Parse paragraph header: ### P01 (L007)
        para_match = re.match(r'^###\s+P(\d+)', line)
        if para_match:
            current_paragraph = int(para_match.group(1))
            current_sentence = 0
            i += 1
            continue
        
        # Parse quote block (original sentence)
        if line.startswith('> '):
            # Collect all consecutive > lines as one multi-line sentence
            original_lines = [line[2:].strip()]
            
            # Look ahead for more > lines
            lookahead = i + 1
            while lookahead < len(lines):
                peek_line = lines[lookahead].strip()
                if peek_line.startswith('> '):
                    original_lines.append(peek_line[2:].strip())
                    lookahead += 1
                elif peek_line == '':
                    # Skip empty lines between > lines
                    lookahead += 1
                else:
                    break
            
            # Join with newline for multi-line sentences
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
                
                if next_line.startswith('> ') or next_line.startswith('### ') or next_line == '---':
                    break
                
                # Translation - 收集多行翻译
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
                    continue  # 继续外层循环
                
                # Grammar
                elif next_line == '**语法**':
                    i += 1
                    grammar_items = []
                    
                    while i < len(lines):
                        raw_line = lines[i]
                        stripped = raw_line.strip()
                        
                        if stripped.startswith('**') and not stripped.startswith('**[') and not stripped.startswith('- **'):
                            break
                        if stripped.startswith('> ') or stripped.startswith('### ') or stripped == '---':
                            break
                        if stripped == '':
                            i += 1
                            continue
                        
                        # Main grammar item - two formats
                        if stripped.startswith('- **'):
                            current_item = None

                            # Format 1: - **[类型]**: target
                            grammar_match = re.match(r'-\s*\*\*\[([^\]]+)\]\*\*:\s*(.+)', stripped)
                            if grammar_match:
                                current_item = {
                                    'type': grammar_match.group(1),
                                    'target': grammar_match.group(2),
                                    'details': [],
                                    'expansion': None
                                }
                            else:
                                # Format 2: - **类型**: target
                                grammar_match2 = re.match(r'-\s*\*\*([^*\[]+)\*\*:\s*(.+)', stripped)
                                if grammar_match2:
                                    current_item = {
                                        'type': grammar_match2.group(1),
                                        'target': grammar_match2.group(2),
                                        'details': [],
                                        'expansion': None
                                    }

                            if current_item:
                                grammar_items.append(current_item)
                                i += 1

                                while i < len(lines):
                                    detail_line = lines[i]
                                    detail_stripped = detail_line.strip()

                                    # Check for detail line (indented with -)
                                    if re.match(r'^  +- ', detail_line):
                                        detail_text = re.sub(r'^  +- ', '', detail_line).strip()

                                        # Check if it's an expansion header: **拓展**: 说明
                                        # Match any **XXX**: pattern where XXX contains '拓' or '展'
                                        is_expansion = detail_text.startswith('**') and ('拓' in detail_text or '展' in detail_text or '\u62d3' in detail_text)
                                        expansion_match = None
                                        if is_expansion:
                                            expansion_match = re.match(r'\*\*[^*]+\*\*:\s*(.+)', detail_text)
                                        if expansion_match:
                                            expansion_explanation = expansion_match.group(1)
                                            current_item['expansion'] = {
                                                'explanation': expansion_explanation,
                                                'examples': []
                                            }
                                            i += 1

                                            # Parse expansion examples
                                            while i < len(lines):
                                                example_line = lines[i]
                                                # Examples are indented with 4+ spaces: - *English* Chinese [Level] {highlight}
                                                if re.match(r'^ {4,}- ', example_line):
                                                    example_text = re.sub(r'^ {4,}- ', '', example_line).strip()
                                                    # Format: *English sentence* 中文翻译 [B1] {highlight phrase}
                                                    example_match = re.match(
                                                        r'\*([^*]+)\*\s+([^[\]{}]+?)\s*\[([A-C][12])\]\s*\{([^}]+)\}',
                                                        example_text
                                                    )
                                                    if example_match:
                                                        current_item['expansion']['examples'].append({
                                                            'english': example_match.group(1).strip(),
                                                            'chinese': example_match.group(2).strip(),
                                                            'level': example_match.group(3),
                                                            'highlight': example_match.group(4).strip()
                                                        })
                                                    i += 1
                                                else:
                                                    break
                                            continue
                                        else:
                                            # Regular detail line
                                            current_item['details'].append(detail_text)
                                            i += 1
                                    else:
                                        break
                                continue
                            else:
                                i += 1
                                continue
                        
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
                
                # Vocabulary
                elif next_line == '**词汇**':
                    i += 1
                    vocab_items = []
                    
                    while i < len(lines) and lines[i].strip().startswith('- '):
                        vocab_line = lines[i].strip()[2:]
                        
                        vocab_match = re.match(
                            r'`([^`]+)`\s*/([^/]+)/\s*\(([^)]+)\)\s*((?:\[[^\]]+\]\s*)*)(.*)',
                            vocab_line
                        )
                        if vocab_match:
                            tags = re.findall(r'\[([^\]]+)\]', vocab_match.group(4))
                            level = ''
                            other_tags = []
                            for tag in tags:
                                if tag in ['A1', 'A2', 'B1', 'B2', 'C1', 'C2', 'proper']:
                                    level = tag
                                else:
                                    other_tags.append(tag)
                            
                            vocab_items.append({
                                'word': vocab_match.group(1),
                                'pronunciation': vocab_match.group(2),
                                'part_of_speech': vocab_match.group(3),
                                'level': level,
                                'tags': other_tags,
                                'definition': vocab_match.group(5).strip()
                            })
                        i += 1
                    
                    sentence_data['vocabulary'] = vocab_items
                    continue
                
                i += 1
            
            sentences.append(sentence_data)
            continue
        
        i += 1
    
    return sentences


def extract_sentences_from_original(text: str) -> list:
    """Extract sentences from original text for validation."""
    # Remove markdown formatting
    text = re.sub(r'^#+\s+.*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\*\*.*\*\*\s*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'^---+\s*$', '', text, flags=re.MULTILINE)
    
    # Split into paragraphs
    paragraphs = [p.strip() for p in text.split('\n\n') if p.strip()]
    
    sentences = []
    for para in paragraphs:
        para = ' '.join(para.split())
        
        # Split sentences (handle dialogue and abbreviations)
        parts = re.split(r'(?<=[.!?])\s+(?=[A-Z"\'])', para)
        for part in parts:
            part = part.strip()
            if part and len(part) > 5:
                sentences.append(part)
    
    return sentences


def normalize_text(text: str) -> str:
    """Normalize text for comparison."""
    text = text.lower()
    text = re.sub(r'[''`]', "'", text)
    text = re.sub(r'["""]', '"', text)
    text = re.sub(r'[—–]', '-', text)
    text = re.sub(r'…', '...', text)
    text = re.sub(r'\s+', ' ', text)
    text = re.sub(r'[*_]', '', text)
    return text.strip()


def find_sentence_in_analysis(sentence: str, analysis_sentences: list) -> dict:
    """Find if a sentence exists in analysis."""
    norm_sentence = normalize_text(sentence)
    
    for idx, a in enumerate(analysis_sentences):
        norm_analysis = normalize_text(a['original_text'])
        
        # Exact match
        if norm_sentence == norm_analysis:
            return {'found': True, 'confidence': 1.0, 'match_idx': idx}
        
        # Partial matches
        if norm_sentence in norm_analysis or norm_analysis in norm_sentence:
            return {'found': True, 'confidence': 0.9, 'match_idx': idx}
        
        # Start match
        if len(norm_sentence) > 20 and norm_analysis.startswith(norm_sentence[:20]):
            return {'found': True, 'confidence': 0.8, 'match_idx': idx}
    
    return {'found': False, 'confidence': 0.0, 'match_idx': -1}


@router.post("/parse")
async def parse_analysis(request: ParseRequest):
    """Parse markdown analysis content."""
    sentences = parse_markdown_analysis(request.content)
    return {
        'success': True,
        'count': len(sentences),
        'sentences': sentences
    }


@router.post("/validate")
async def validate_coverage(request: ValidateRequest):
    """Validate analysis coverage against original text."""
    original_sentences = extract_sentences_from_original(request.original_text)
    analysis_sentences = parse_markdown_analysis(request.analysis_content)
    
    results = []
    found_count = 0
    partial_count = 0
    missing_count = 0
    
    for idx, sentence in enumerate(original_sentences):
        match_result = find_sentence_in_analysis(sentence, analysis_sentences)
        
        status = 'missing'
        if match_result['found'] and match_result['confidence'] >= 0.75:
            status = 'found'
            found_count += 1
        elif match_result['found'] and match_result['confidence'] >= 0.5:
            status = 'partial'
            partial_count += 1
        else:
            missing_count += 1
        
        results.append({
            'index': idx + 1,
            'sentence': sentence[:100] + ('...' if len(sentence) > 100 else ''),
            'status': status,
            'confidence': match_result['confidence']
        })
    
    total = len(original_sentences)
    coverage = (found_count + partial_count * 0.5) / total * 100 if total > 0 else 0
    
    return {
        'success': True,
        'total_original': total,
        'total_analysis': len(analysis_sentences),
        'found': found_count,
        'partial': partial_count,
        'missing': missing_count,
        'coverage': round(coverage, 1),
        'results': results
    }


@router.post("/import")
async def import_content(request: ImportRequest):
    """Import parsed content to database."""
    sentences = parse_markdown_analysis(request.content)
    
    if not sentences:
        raise HTTPException(status_code=400, detail="No sentences found in content")
    
    db = SessionLocal()
    try:
        # Find or create chapter
        chapter = db.query(Chapter).filter(
            Chapter.book_id == request.book_id,
            Chapter.number == request.chapter_num
        ).first()
        
        if not chapter:
            chapter = Chapter(
                book_id=request.book_id,
                number=request.chapter_num,
                title=request.chapter_title
            )
            db.add(chapter)
            db.commit()
            db.refresh(chapter)
        
        # Import sentences
        imported = 0
        skipped = 0
        
        for s in sentences:
            # Check if sentence already exists
            existing = db.query(Sentence).filter(
                Sentence.chapter_id == chapter.id,
                Sentence.paragraph_num == s['paragraph_num'],
                Sentence.sentence_num == s['sentence_num']
            ).first()
            
            if existing:
                # Update existing
                existing.original_text = s['original_text']
                existing.translation = s['translation']
                existing.grammar_analysis = s['grammar_analysis']
                existing.vocabulary = s['vocabulary']
                skipped += 1
            else:
                # Create new
                new_sentence = Sentence(
                    chapter_id=chapter.id,
                    paragraph_num=s['paragraph_num'],
                    sentence_num=s['sentence_num'],
                    order_index=s['order_index'],
                    original_text=s['original_text'],
                    translation=s['translation'],
                    grammar_analysis=s['grammar_analysis'],
                    vocabulary=s['vocabulary']
                )
                db.add(new_sentence)
                imported += 1
        
        db.commit()
        
        return {
            'success': True,
            'chapter_id': chapter.id,
            'imported': imported,
            'updated': skipped,
            'total': len(sentences)
        }
    
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        db.close()


class AnalysisSentence(BaseModel):
    paragraph_num: int
    sentence_num: int
    order_index: int
    original_text: str
    translation: Optional[str] = None
    grammar_analysis: Optional[list] = None
    vocabulary: Optional[list] = None


class ImportFromAnalysisRequest(BaseModel):
    book_id: int
    chapter_num: int
    sentences: list  # List of AnalysisSentence


@router.post("/from-analysis")
async def import_from_analysis(request: ImportFromAnalysisRequest):
    """
    从分析结果导入句子到数据库
    用于将 DeepSeek 分析的结果写入 sentences 表

    注意：此 API 会先删除该章节的所有旧句子数据，然后重新导入
    这确保数据一致性，避免旧数据残留
    """
    from ..models import Progress

    if not request.sentences:
        raise HTTPException(status_code=400, detail="No sentences to import")

    db = SessionLocal()
    try:
        # 查找章节
        chapter = db.query(Chapter).filter(
            Chapter.book_id == request.book_id,
            Chapter.number == request.chapter_num
        ).first()

        if not chapter:
            raise HTTPException(status_code=404, detail=f"Chapter {request.chapter_num} not found")

        # 获取该章节所有旧句子的 ID
        old_sentence_ids = [s.id for s in db.query(Sentence.id).filter(
            Sentence.chapter_id == chapter.id
        ).all()]

        deleted_sentences = len(old_sentence_ids)
        deleted_progress = 0

        if old_sentence_ids:
            # 先删除关联的 Progress 记录（外键约束）
            deleted_progress = db.query(Progress).filter(
                Progress.sentence_id.in_(old_sentence_ids)
            ).delete(synchronize_session=False)

            # 再删除旧的 Sentence 记录
            db.query(Sentence).filter(
                Sentence.chapter_id == chapter.id
            ).delete(synchronize_session=False)

        # 创建新记录
        imported = 0
        for s in request.sentences:
            new_sentence = Sentence(
                chapter_id=chapter.id,
                paragraph_num=s.get('paragraph_num'),
                sentence_num=s.get('sentence_num'),
                order_index=s.get('order_index', 0),
                original_text=s.get('original_text', ''),
                translation=s.get('translation'),
                grammar_analysis=s.get('grammar_analysis'),
                vocabulary=s.get('vocabulary'),
                content_type=s.get('content_type', 'normal')  # 支持内容类型
            )
            db.add(new_sentence)
            imported += 1

        # 更新章节句子数
        chapter.sentence_count = imported
        chapter.import_status = "complete"

        db.commit()

        return {
            'success': True,
            'chapter_id': chapter.id,
            'imported': imported,
            'deleted_sentences': deleted_sentences,
            'deleted_progress': deleted_progress,
            'total': len(request.sentences)
        }

    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        db.close()


class ParseMarkdownV3Request(BaseModel):
    content: str
    paragraph_num: int = 1


@router.post("/parse-markdown-v3")
async def parse_markdown_v3_endpoint(request: ParseMarkdownV3Request):
    """
    解析 Markdown v3 格式的分析结果

    输入格式示例:
    [Original]
    原文...

    [Phonetics]
    word /ipa/    word2 /ipa2/

    [Translation]
    翻译...

    [Sentence Analysis]
    Sentence 1: 原句1
    Grammar
    - [类型]: 描述
      - 详细说明
    ---

    [Key Vocabulary]
    - word /ipa/ (pos) [level] [tag] 释义
    """
    try:
        parsed = parse_markdown_v3(request.content)

        # 转换为导入格式
        sentences = []
        for i, sent in enumerate(parsed.get("sentences", [])):
            sentences.append({
                "paragraph_num": request.paragraph_num,
                "sentence_num": sent.get("index", i + 1),
                "order_index": i + 1,
                "original_text": sent.get("text", ""),
                "translation": parsed.get("translation", ""),
                "grammar_analysis": sent.get("grammar", []),
                "vocabulary": parsed.get("vocabulary", []) if i == 0 else [],
                "phonetics": parsed.get("phonetics", "") if i == 0 else ""
            })

        return {
            "success": True,
            "original": parsed.get("original", ""),
            "phonetics": parsed.get("phonetics", ""),
            "translation": parsed.get("translation", ""),
            "sentence_count": len(sentences),
            "vocabulary_count": len(parsed.get("vocabulary", [])),
            "vocabulary": parsed.get("vocabulary", []),  # 段落级词汇
            "sentences": sentences
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"解析失败: {str(e)}")
