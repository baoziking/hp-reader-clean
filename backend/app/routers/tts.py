from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from pathlib import Path
from pydantic import BaseModel
from typing import Optional
from ..database import get_db
from ..config import get_settings
from .. import models
from ..services.elevenlabs import tts_service

router = APIRouter(prefix="/tts", tags=["tts"])
settings = get_settings()


class TTSConfigUpdate(BaseModel):
    api_key: Optional[str] = None
    voice_id: Optional[str] = None
    model_id: Optional[str] = None


def get_active_audio_path(sentence) -> Optional[Path]:
    """根据 audio_source 获取当前激活的音频文件路径"""
    audio_path = Path(settings.audio_path)
    
    # 优先使用新的双版本字段
    if sentence.audio_source == 'tts' and sentence.audio_tts_filename:
        path = audio_path / sentence.audio_tts_filename
        if path.exists():
            return path
    elif sentence.audio_source == 'slice' and sentence.audio_slice_filename:
        path = audio_path / sentence.audio_slice_filename
        if path.exists():
            return path
    
    # 兼容旧字段
    if sentence.audio_generated and sentence.audio_filename:
        path = audio_path / sentence.audio_filename
        if path.exists():
            return path
    
    return None


@router.get("/audio/{sentence_id}")
async def get_audio(sentence_id: int, db: Session = Depends(get_db)):
    """Get audio for a sentence. Returns active version or generates TTS if not exists."""
    sentence = db.query(models.Sentence).filter(models.Sentence.id == sentence_id).first()
    if not sentence:
        raise HTTPException(status_code=404, detail="Sentence not found")
    
    # 检查是否有激活的音频
    active_path = get_active_audio_path(sentence)
    if active_path:
        return FileResponse(
            active_path,
            media_type="audio/mpeg",
            filename=active_path.name
        )
    
    # 没有激活的音频，生成 TTS
    try:
        filename = await tts_service.generate_audio(
            text=sentence.original_text,
            chapter_id=sentence.chapter_id,
            sentence_id=sentence.id
        )
        
        # 更新数据库 - 使用新字段
        sentence.audio_tts_filename = filename
        sentence.audio_source = 'tts'
        # 同时更新旧字段保持兼容
        sentence.audio_filename = filename
        sentence.audio_generated = True
        db.commit()
        
        audio_path = Path(settings.audio_path) / filename
        return FileResponse(
            audio_path,
            media_type="audio/mpeg",
            filename=filename
        )
    except ValueError as e:
        raise HTTPException(status_code=500, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"TTS generation failed: {str(e)}")


@router.post("/generate/{chapter_id}")
async def generate_chapter_audio(chapter_id: int, db: Session = Depends(get_db)):
    """Pre-generate audio for all sentences in a chapter."""
    # 找没有 TTS 音频的句子
    sentences = db.query(models.Sentence).filter(
        models.Sentence.chapter_id == chapter_id
    ).all()
    
    to_generate = [s for s in sentences if not s.audio_tts_filename]
    
    if not to_generate:
        return {"status": "ok", "message": "All TTS audio already generated", "generated": 0}
    
    generated = 0
    errors = []
    
    for sentence in to_generate:
        try:
            filename = await tts_service.generate_audio(
                text=sentence.original_text,
                chapter_id=sentence.chapter_id,
                sentence_id=sentence.id
            )
            sentence.audio_tts_filename = filename
            # 如果没有设置 source，默认设为 tts
            if not sentence.audio_source:
                sentence.audio_source = 'tts'
                sentence.audio_filename = filename
                sentence.audio_generated = True
            generated += 1
        except Exception as e:
            errors.append({"sentence_id": sentence.id, "error": str(e)})
    
    db.commit()
    
    return {
        "status": "ok",
        "generated": generated,
        "errors": errors
    }


@router.get("/voices")
async def get_available_voices():
    """Get list of available ElevenLabs voices."""
    voices = await tts_service.get_voices()
    return {"voices": voices}


@router.get("/config")
async def get_tts_config():
    """获取TTS配置（API Key脱敏显示）"""
    return tts_service.get_config()


@router.post("/config")
async def update_tts_config(config: TTSConfigUpdate):
    """更新TTS配置（无需重启）"""
    result = tts_service.update_config(
        api_key=config.api_key,
        voice_id=config.voice_id,
        model_id=config.model_id
    )
    return {
        "success": result['success'],
        "message": f"Voice 已从 {result['old_voice_id'][:8]}... 更改为 {result['new_voice_id']}" if result['success'] else "保存失败",
        "config": tts_service.get_config(),
        "debug": result
    }


@router.post("/test")
async def test_tts_connection():
    """测试TTS API连接"""
    result = await tts_service.test_connection()
    return result


@router.get("/status")
async def get_tts_status():
    """Check TTS service status."""
    config = tts_service.get_config()
    return {
        "configured": config['api_key_configured'],
        "voice_id": config['voice_id'],
        "model_id": config['model_id']
    }


class SpeakRequest(BaseModel):
    """直接朗读文本的请求"""
    text: str


class VocabExampleSaveRequest(BaseModel):
    """保存词汇例句音频的请求"""
    text: str
    audio_data: str  # base64 encoded audio
    voice_id: Optional[str] = None  # 指定语音ID


class VocabVoicesUpdateRequest(BaseModel):
    """更新例句语音配置的请求"""
    voices: list  # [{voice_id, name, display_name}, ...]


class VocabWordVoicesUpdateRequest(BaseModel):
    """更新词汇发音配置的请求"""
    uk: str  # 英音声音ID
    us: str  # 美音声音ID


class VocabWordGenerateRequest(BaseModel):
    """生成词汇发音的请求"""
    word: str
    accent: str  # 'uk' or 'us'
    force: bool = False  # 强制重新生成，忽略缓存


class VocabWordBatchGenerateRequest(BaseModel):
    """批量生成词汇发音的请求"""
    words: list[str]
    accent: str  # 'uk' or 'us'


class VocabExampleGenerateRequest(BaseModel):
    """生成词汇例句音频的请求"""
    text: str
    voice_id: Optional[str] = None  # 指定语音ID


def get_vocab_audio_filename(text: str, voice_id: str = None) -> str:
    """生成词汇例句音频的文件名（基于文本hash和语音ID）"""
    import hashlib
    if voice_id:
        # 包含 voice_id 在文件名中，不同语音生成不同文件
        hash_input = f"{text.strip()}_{voice_id}"
        text_hash = hashlib.md5(hash_input.encode()).hexdigest()[:10]
        voice_hash = hashlib.md5(voice_id.encode()).hexdigest()[:4]
        return f"vocab_ex_{text_hash}_{voice_hash}.mp3"
    else:
        text_hash = hashlib.md5(text.strip().encode()).hexdigest()[:12]
        return f"vocab_ex_{text_hash}.mp3"


def get_vocab_word_filename(word: str, accent: str) -> str:
    """生成词汇发音的文件名（基于单词和口音）"""
    import hashlib
    # 单词小写，去除空格
    clean_word = word.strip().lower()
    word_hash = hashlib.md5(clean_word.encode()).hexdigest()[:8]
    return f"vocab_word_{accent}_{word_hash}.mp3"


@router.get("/vocab-voices")
async def get_vocab_voices():
    """获取例句语音配置"""
    voices = tts_service.get_vocab_voices()
    return {"voices": voices}


@router.post("/vocab-voices")
async def update_vocab_voices(request: VocabVoicesUpdateRequest):
    """更新例句语音配置"""
    success = tts_service.update_vocab_voices(request.voices)
    return {
        "success": success,
        "voices": tts_service.get_vocab_voices()
    }


# ========== 词汇发音 API ==========

@router.get("/vocab-word-voices")
async def get_vocab_word_voices():
    """获取词汇发音配置（英音/美音）"""
    voices = tts_service.get_vocab_word_voices()
    return {"voices": voices}


@router.post("/vocab-word-voices")
async def update_vocab_word_voices(request: VocabWordVoicesUpdateRequest):
    """更新词汇发音配置"""
    success = tts_service.update_vocab_word_voices({'uk': request.uk, 'us': request.us})
    return {
        "success": success,
        "voices": tts_service.get_vocab_word_voices()
    }


@router.get("/vocab-word/check")
async def check_vocab_word_audio(word: str, accent: str):
    """检查词汇发音是否存在"""
    if not word or not word.strip():
        raise HTTPException(status_code=400, detail="Word is required")
    if accent not in ['uk', 'us']:
        raise HTTPException(status_code=400, detail="Accent must be 'uk' or 'us'")

    filename = get_vocab_word_filename(word, accent)
    audio_path = Path(settings.audio_path) / filename

    if audio_path.exists():
        return {
            "exists": True,
            "url": f"/api/tts/vocab-word/audio/{filename}"
        }
    return {"exists": False}


@router.get("/vocab-word/audio/{filename}")
async def get_vocab_word_audio(filename: str):
    """获取词汇发音音频文件"""
    audio_path = Path(settings.audio_path) / filename
    if not audio_path.exists():
        raise HTTPException(status_code=404, detail="Audio not found")
    return FileResponse(audio_path, media_type="audio/mpeg", filename=filename)


@router.post("/vocab-word/generate")
async def generate_vocab_word_audio(request: VocabWordGenerateRequest):
    """生成词汇发音（不保存）"""
    if not request.word or not request.word.strip():
        raise HTTPException(status_code=400, detail="Word is required")
    if request.accent not in ['uk', 'us']:
        raise HTTPException(status_code=400, detail="Accent must be 'uk' or 'us'")

    # 获取对应口音的声音ID
    word_voices = tts_service.get_vocab_word_voices()
    voice_id = word_voices.get(request.accent)
    if not voice_id:
        raise HTTPException(status_code=400, detail=f"No voice configured for {request.accent}")

    # 检查是否已存在
    filename = get_vocab_word_filename(request.word, request.accent)
    audio_path = Path(settings.audio_path) / filename

    # 强制重新生成时删除已有文件
    if request.force and audio_path.exists():
        audio_path.unlink()

    if audio_path.exists():
        # 已存在，直接返回
        import base64
        with open(audio_path, 'rb') as f:
            audio_data = base64.b64encode(f.read()).decode()
        return {
            "audio_base64": audio_data,
            "saved": True,
            "url": f"/api/tts/vocab-word/audio/{filename}"
        }

    try:
        # 生成音频
        audio_bytes = await tts_service.generate_audio_bytes_with_voice(request.word.strip(), voice_id)
        import base64
        audio_base64 = base64.b64encode(audio_bytes).decode()
        return {
            "audio_base64": audio_base64,
            "saved": False
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/vocab-word/save")
async def save_vocab_word_audio(request: VocabWordGenerateRequest):
    """生成并保存词汇发音"""
    if not request.word or not request.word.strip():
        raise HTTPException(status_code=400, detail="Word is required")
    if request.accent not in ['uk', 'us']:
        raise HTTPException(status_code=400, detail="Accent must be 'uk' or 'us'")

    # 获取对应口音的声音ID
    word_voices = tts_service.get_vocab_word_voices()
    voice_id = word_voices.get(request.accent)
    if not voice_id:
        raise HTTPException(status_code=400, detail=f"No voice configured for {request.accent}")

    filename = get_vocab_word_filename(request.word, request.accent)
    audio_path = Path(settings.audio_path) / filename

    # 强制重新生成时删除已有文件
    if request.force and audio_path.exists():
        audio_path.unlink()

    # 检查是否已存在
    if audio_path.exists():
        return {
            "success": True,
            "message": "Already exists",
            "url": f"/api/tts/vocab-word/audio/{filename}"
        }

    try:
        # 生成并保存
        audio_bytes = await tts_service.generate_audio_bytes_with_voice(request.word.strip(), voice_id)
        with open(audio_path, 'wb') as f:
            f.write(audio_bytes)
        return {
            "success": True,
            "url": f"/api/tts/vocab-word/audio/{filename}"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/vocab-word/batch-save")
async def batch_save_vocab_word_audio(request: VocabWordBatchGenerateRequest):
    """批量生成并保存词汇发音"""
    if not request.words:
        raise HTTPException(status_code=400, detail="Words list is required")
    if request.accent not in ['uk', 'us']:
        raise HTTPException(status_code=400, detail="Accent must be 'uk' or 'us'")

    # 获取对应口音的声音ID
    word_voices = tts_service.get_vocab_word_voices()
    voice_id = word_voices.get(request.accent)
    if not voice_id:
        raise HTTPException(status_code=400, detail=f"No voice configured for {request.accent}")

    results = []
    for word in request.words:
        if not word or not word.strip():
            continue

        filename = get_vocab_word_filename(word, request.accent)
        audio_path = Path(settings.audio_path) / filename

        if audio_path.exists():
            results.append({
                "word": word,
                "success": True,
                "message": "Already exists"
            })
            continue

        try:
            audio_bytes = await tts_service.generate_audio_bytes_with_voice(word.strip(), voice_id)
            with open(audio_path, 'wb') as f:
                f.write(audio_bytes)
            results.append({
                "word": word,
                "success": True,
                "message": "Generated"
            })
        except Exception as e:
            results.append({
                "word": word,
                "success": False,
                "message": str(e)
            })

    success_count = sum(1 for r in results if r['success'])
    return {
        "total": len(results),
        "success": success_count,
        "failed": len(results) - success_count,
        "results": results
    }


class VocabWordBatchCheckRequest(BaseModel):
    words: list[str]
    accent: str

@router.post("/vocab-word/batch-check")
async def batch_check_vocab_word_audio(request: VocabWordBatchCheckRequest):
    """批量检查词汇发音是否存在"""
    if request.accent not in ['uk', 'us']:
        raise HTTPException(status_code=400, detail="Accent must be 'uk' or 'us'")

    results = {}
    for word in request.words:
        if not word or not word.strip():
            continue
        filename = get_vocab_word_filename(word, request.accent)
        audio_path = Path(settings.audio_path) / filename
        results[word.strip().lower()] = audio_path.exists()

    return {"results": results, "accent": request.accent}


@router.get("/vocab-example/check")
async def check_vocab_example_audio(text: str, voice_id: Optional[str] = None):
    """
    检查词汇例句是否已有保存的音频
    """
    if not text or not text.strip():
        raise HTTPException(status_code=400, detail="Text is required")

    filename = get_vocab_audio_filename(text.strip(), voice_id)
    audio_path = Path(settings.audio_path) / filename

    if audio_path.exists():
        return {
            "exists": True,
            "filename": filename,
            "url": f"/api/tts/vocab-example/audio/{filename}",
            "voice_id": voice_id
        }

    return {"exists": False, "filename": filename, "voice_id": voice_id}


class BatchCheckRequest(BaseModel):
    """批量检查词汇例句音频的请求"""
    texts: list[str]
    voice_id: Optional[str] = None


class BatchCheckMultiVoiceRequest(BaseModel):
    """批量检查多语音例句音频的请求"""
    texts: list[str]
    voice_ids: list[str]  # 要检查的语音ID列表


@router.post("/vocab-example/batch-check")
async def batch_check_vocab_example_audio(request: BatchCheckRequest):
    """
    批量检查多个词汇例句是否已有保存的音频
    返回已保存的文本列表
    """
    saved_texts = []
    voice_id = request.voice_id

    for text in request.texts:
        if not text or not text.strip():
            continue
        filename = get_vocab_audio_filename(text.strip(), voice_id)
        audio_path = Path(settings.audio_path) / filename
        if audio_path.exists():
            saved_texts.append(text.strip())

    return {"saved_texts": saved_texts, "voice_id": voice_id}


@router.post("/vocab-example/batch-check-multi")
async def batch_check_multi_voice_audio(request: BatchCheckMultiVoiceRequest):
    """
    批量检查多个语音的例句音频
    返回每个语音已保存的文本列表
    """
    result = {}

    for voice_id in request.voice_ids:
        saved_texts = []
        for text in request.texts:
            if not text or not text.strip():
                continue
            filename = get_vocab_audio_filename(text.strip(), voice_id)
            audio_path = Path(settings.audio_path) / filename
            if audio_path.exists():
                saved_texts.append(text.strip())
        result[voice_id] = saved_texts

    return {"saved_by_voice": result}


@router.get("/vocab-example/audio/{filename}")
async def get_vocab_example_audio(filename: str):
    """
    获取已保存的词汇例句音频
    """
    audio_path = Path(settings.audio_path) / filename

    if not audio_path.exists():
        raise HTTPException(status_code=404, detail="Audio not found")

    return FileResponse(
        audio_path,
        media_type="audio/mpeg",
        filename=filename
    )


@router.post("/vocab-example/generate")
async def generate_vocab_example_audio(request: VocabExampleGenerateRequest):
    """
    为词汇例句生成TTS音频（临时，不保存）
    返回base64编码的音频数据
    支持指定 voice_id 使用不同语音
    """
    if not request.text or not request.text.strip():
        raise HTTPException(status_code=400, detail="Text is required")

    text = request.text.strip()
    voice_id = request.voice_id
    filename = get_vocab_audio_filename(text, voice_id)
    audio_path = Path(settings.audio_path) / filename

    # 如果已有保存的音频，直接返回
    if audio_path.exists():
        with open(audio_path, 'rb') as f:
            audio_data = f.read()
        import base64
        return {
            "success": True,
            "saved": True,
            "audio_base64": base64.b64encode(audio_data).decode(),
            "filename": filename,
            "voice_id": voice_id
        }

    # 生成新音频
    try:
        if voice_id:
            audio_data = await tts_service.generate_audio_bytes_with_voice(text, voice_id)
        else:
            audio_data = await tts_service.generate_audio_bytes(text)
        import base64
        return {
            "success": True,
            "saved": False,
            "audio_base64": base64.b64encode(audio_data).decode(),
            "filename": filename,
            "voice_id": voice_id
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"TTS generation failed: {str(e)}")


@router.post("/vocab-example/save")
async def save_vocab_example_audio(request: VocabExampleSaveRequest):
    """
    保存词汇例句的音频到服务器
    支持指定 voice_id
    """
    if not request.text or not request.text.strip():
        raise HTTPException(status_code=400, detail="Text is required")
    if not request.audio_data:
        raise HTTPException(status_code=400, detail="Audio data is required")

    text = request.text.strip()
    voice_id = request.voice_id
    filename = get_vocab_audio_filename(text, voice_id)
    audio_path = Path(settings.audio_path) / filename

    try:
        import base64
        audio_bytes = base64.b64decode(request.audio_data)

        with open(audio_path, 'wb') as f:
            f.write(audio_bytes)

        return {
            "success": True,
            "filename": filename,
            "url": f"/api/tts/vocab-example/audio/{filename}",
            "voice_id": voice_id
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Save failed: {str(e)}")


class VocabExampleDeleteRequest(BaseModel):
    text: str
    voice_id: Optional[str] = None


@router.post("/vocab-example/delete")
async def delete_vocab_example_audio(request: VocabExampleDeleteRequest):
    """
    删除词汇例句的音频文件
    如果指定了 voice_id，只删除对应的文件
    如果没有指定，删除该例句的所有音频版本
    """
    if not request.text or not request.text.strip():
        raise HTTPException(status_code=400, detail="Text is required")

    text = request.text.strip()
    audio_dir = Path(settings.audio_path)
    deleted_files = []

    if request.voice_id:
        # 删除指定 voice_id 的文件
        filename = get_vocab_audio_filename(text, request.voice_id)
        audio_path = audio_dir / filename
        if audio_path.exists():
            audio_path.unlink()
            deleted_files.append(filename)
    else:
        # 删除该例句的所有音频版本
        import hashlib
        text_hash_10 = hashlib.md5(text.encode()).hexdigest()[:10]
        text_hash_12 = hashlib.md5(text.encode()).hexdigest()[:12]

        for f in audio_dir.glob("vocab_ex_*.mp3"):
            fname = f.name
            # 匹配新格式 vocab_ex_{text_hash}_{voice_hash}.mp3
            # 或旧格式 vocab_ex_{text_hash}.mp3
            if fname.startswith(f"vocab_ex_{text_hash_10}_") or fname == f"vocab_ex_{text_hash_12}.mp3":
                f.unlink()
                deleted_files.append(fname)

    return {
        "success": True,
        "deleted_files": deleted_files,
        "count": len(deleted_files)
    }


@router.post("/speak")
async def speak_text(request: SpeakRequest):
    """
    直接为任意文本生成语音并返回音频
    用于语法拓展例句等动态生成的内容
    """
    if not request.text or not request.text.strip():
        raise HTTPException(status_code=400, detail="Text is required")

    try:
        # 生成临时音频（不保存到数据库）
        audio_data = await tts_service.generate_audio_bytes(request.text.strip())

        from fastapi.responses import Response
        return Response(
            content=audio_data,
            media_type="audio/mpeg",
            headers={"Content-Disposition": "inline; filename=speak.mp3"}
        )
    except ValueError as e:
        raise HTTPException(status_code=500, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"TTS generation failed: {str(e)}")


@router.post("/clear-cache")
async def clear_audio_cache(db: Session = Depends(get_db)):
    """清除所有 TTS 音频缓存，换声音后使用"""
    import shutil
    
    # 获取所有有 TTS 音频的句子
    sentences = db.query(models.Sentence).filter(
        models.Sentence.audio_tts_filename != None
    ).all()
    
    file_count = 0
    audio_path = Path(settings.audio_path)
    
    for sentence in sentences:
        # 删除 TTS 文件
        if sentence.audio_tts_filename:
            tts_file = audio_path / sentence.audio_tts_filename
            if tts_file.exists():
                tts_file.unlink()
                file_count += 1
        
        # 清除 TTS 字段
        sentence.audio_tts_filename = None
        
        # 如果当前使用的是 TTS，切换到切割版（如果有）
        if sentence.audio_source == 'tts':
            if sentence.audio_slice_filename:
                sentence.audio_source = 'slice'
                sentence.audio_filename = sentence.audio_slice_filename
            else:
                sentence.audio_source = None
                sentence.audio_filename = None
                sentence.audio_generated = False
    
    db.commit()

    return {
        "success": True,
        "cleared_records": len(sentences),
        "deleted_files": file_count
    }


@router.post("/generate-expansion/{chapter_id}")
async def generate_expansion_audio(chapter_id: int, db: Session = Depends(get_db)):
    """
    为章节的拓展例句批量生成 TTS 音频
    音频存储在: /app/data/audio/exp_{chapter_id}_{sentence_order}_{grammar_idx}_{example_idx}.mp3
    """
    import json

    # 获取章节的所有句子
    sentences = db.query(models.Sentence).filter(
        models.Sentence.chapter_id == chapter_id
    ).order_by(models.Sentence.order_index).all()

    if not sentences:
        raise HTTPException(status_code=404, detail="章节没有句子")

    audio_path = Path(settings.audio_path)
    generated_count = 0
    skipped_count = 0
    errors = []

    for sentence in sentences:
        if not sentence.grammar_analysis:
            continue

        grammar_list = sentence.grammar_analysis
        if not isinstance(grammar_list, list):
            continue

        updated = False

        for g_idx, grammar_item in enumerate(grammar_list):
            if not isinstance(grammar_item, dict):
                continue

            expansion = grammar_item.get('expansion')
            if not expansion or not isinstance(expansion, dict):
                continue

            examples = expansion.get('examples')
            if not examples or not isinstance(examples, list):
                continue

            for ex_idx, example in enumerate(examples):
                if not isinstance(example, dict):
                    continue

                english = example.get('english')
                if not english:
                    continue

                # 检查是否已有音频
                if example.get('audio_filename'):
                    existing_file = audio_path / example['audio_filename']
                    if existing_file.exists():
                        skipped_count += 1
                        continue

                # 生成音频文件名
                filename = f"exp_{chapter_id}_{sentence.order_index}_{g_idx}_{ex_idx}.mp3"
                file_path = audio_path / filename

                try:
                    # 生成音频
                    audio_data = await tts_service.generate_audio_bytes(english)

                    # 保存文件
                    with open(file_path, 'wb') as f:
                        f.write(audio_data)

                    # 更新 JSON
                    example['audio_filename'] = filename
                    updated = True
                    generated_count += 1

                except Exception as e:
                    errors.append(f"Sentence {sentence.id}, grammar {g_idx}, example {ex_idx}: {str(e)}")

        if updated:
            # 需要触发 SQLAlchemy 更新 JSON 字段
            sentence.grammar_analysis = grammar_list
            db.add(sentence)

    db.commit()

    return {
        "success": True,
        "chapter_id": chapter_id,
        "generated_count": generated_count,
        "skipped_count": skipped_count,
        "errors": errors[:10] if errors else []  # 只返回前10个错误
    }
