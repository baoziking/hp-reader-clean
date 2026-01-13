#!/usr/bin/env python3
"""
MLX Whisper Transcription Service for Apple Silicon Mac
在 Mac M1/M2/M3/M4 上运行的远程转录服务，使用 Apple MLX 框架加速

安装:
    pip3 install mlx-whisper fastapi uvicorn python-multipart

运行:
    python3 whisper_server.py --host 0.0.0.0 --port 8001

模型会自动从 Hugging Face 下载，首次运行需要网络
"""

import os
import sys
import json
import hashlib
import tempfile
import argparse
from pathlib import Path
from datetime import datetime
from typing import Optional, List, Dict

# FastAPI
from fastapi import FastAPI, File, UploadFile, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import uvicorn

# MLX Whisper
import mlx_whisper

# 模型映射：用户友好名称 -> Hugging Face 模型路径
MODEL_MAP = {
    "tiny": "mlx-community/whisper-tiny",
    "base": "mlx-community/whisper-base",
    "small": "mlx-community/whisper-small",
    "medium": "mlx-community/whisper-medium",
    "large": "mlx-community/whisper-large-v3",
    "large-v2": "mlx-community/whisper-large-v2-mlx",
    "large-v3": "mlx-community/whisper-large-v3",
    "turbo": "mlx-community/whisper-large-v3-turbo",
}

app = FastAPI(
    title="MLX Whisper Transcription Service",
    description="Remote transcription service for HP Reader (Apple Silicon optimized)",
    version="2.0.0"
)

# CORS - 允许跨域
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 缓存目录
CACHE_DIR = Path.home() / ".mlx_whisper_cache"
CACHE_DIR.mkdir(exist_ok=True)

# 已预加载的模型（mlx-whisper 内部有缓存，这里只记录状态）
preloaded_models = set()


def get_model_path(model_name: str) -> str:
    """获取 Hugging Face 模型路径"""
    return MODEL_MAP.get(model_name, model_name)


def get_cache_path(file_hash: str, model_name: str) -> Path:
    """获取缓存文件路径"""
    return CACHE_DIR / f"{file_hash}_{model_name}.json"


def compute_file_hash(file_path: Path) -> str:
    """计算文件 hash"""
    hasher = hashlib.md5()
    with open(file_path, 'rb') as f:
        for chunk in iter(lambda: f.read(8192), b''):
            hasher.update(chunk)
    return hasher.hexdigest()


@app.get("/")
async def root():
    """服务状态"""
    return {
        "service": "MLX Whisper Transcription Service",
        "version": "2.0.0",
        "engine": "mlx-whisper (Apple Silicon GPU)",
        "status": "running",
        "cache_dir": str(CACHE_DIR),
        "preloaded_models": list(preloaded_models),
        "available_models": list(MODEL_MAP.keys())
    }


@app.get("/health")
async def health():
    """健康检查"""
    return {"status": "ok", "engine": "mlx-whisper"}


@app.post("/transcribe")
async def transcribe(
    file: UploadFile = File(...),
    model: str = Form(default="base"),
    language: str = Form(default="en"),
    word_timestamps: bool = Form(default=True)
):
    """
    转录音频文件

    - file: 音频文件 (MP3, WAV, M4A, etc.)
    - model: Whisper 模型 (tiny, base, small, medium, large, turbo)
    - language: 语言代码 (en, zh, etc.)
    - word_timestamps: 是否返回词级时间戳 (默认 True)
    """
    start_time = datetime.now()
    print(f"\n[{start_time.strftime('%H:%M:%S')}] === New transcription request ===")
    print(f"  File: {file.filename}")
    print(f"  Model: {model}")
    print(f"  Language: {language}")
    print(f"  Word timestamps: {word_timestamps}")

    # 获取模型路径
    model_path = get_model_path(model)
    print(f"  Model path: {model_path}")

    # 保存上传的文件到临时目录
    suffix = Path(file.filename).suffix if file.filename else ".mp3"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        content = await file.read()
        tmp.write(content)
        tmp_path = Path(tmp.name)

    try:
        # 计算文件 hash
        file_hash = compute_file_hash(tmp_path)
        file_size_mb = tmp_path.stat().st_size / 1024 / 1024
        print(f"  File hash: {file_hash}")
        print(f"  File size: {file_size_mb:.2f} MB")

        # 检查缓存
        cache_path = get_cache_path(file_hash, model)
        if cache_path.exists():
            print(f"  Cache HIT! Loading from {cache_path}")
            with open(cache_path, 'r', encoding='utf-8') as f:
                cached_result = json.load(f)

            elapsed = (datetime.now() - start_time).total_seconds()
            print(f"[{datetime.now().strftime('%H:%M:%S')}] Completed in {elapsed:.1f}s (cached)")

            return JSONResponse({
                "success": True,
                "cached": True,
                "file_hash": file_hash,
                "model": model,
                "language": language,
                "segments": cached_result["segments"],
                "words": cached_result.get("words", []),
                "elapsed_seconds": elapsed
            })

        print(f"  Cache MISS. Starting transcription with MLX...")

        # 转录
        transcribe_start = datetime.now()
        print(f"[{transcribe_start.strftime('%H:%M:%S')}] Transcribing with mlx-whisper...")

        result = mlx_whisper.transcribe(
            str(tmp_path),
            path_or_hf_repo=model_path,
            language=language,
            word_timestamps=word_timestamps,
            verbose=False
        )

        transcribe_elapsed = (datetime.now() - transcribe_start).total_seconds()
        print(f"[{datetime.now().strftime('%H:%M:%S')}] Transcription done in {transcribe_elapsed:.1f}s")

        # 提取 segments
        segments = []
        all_words = []

        for seg in result.get("segments", []):
            seg_data = {
                "text": seg["text"].strip(),
                "start": round(seg["start"], 3),
                "end": round(seg["end"], 3)
            }
            segments.append(seg_data)

            # 提取词级时间戳
            if word_timestamps and "words" in seg:
                for word in seg["words"]:
                    all_words.append({
                        "word": word.get("word", "").strip(),
                        "start": round(word.get("start", 0), 3),
                        "end": round(word.get("end", 0), 3)
                    })

        print(f"  Segments: {len(segments)}")
        print(f"  Words: {len(all_words)}")

        # 保存缓存
        cache_data = {
            "file_hash": file_hash,
            "model": model,
            "language": language,
            "segments": segments,
            "words": all_words,
            "created_at": datetime.now().isoformat()
        }
        with open(cache_path, 'w', encoding='utf-8') as f:
            json.dump(cache_data, f, ensure_ascii=False, indent=2)
        print(f"  Cached to {cache_path}")

        elapsed = (datetime.now() - start_time).total_seconds()
        speed_ratio = (file_size_mb * 60) / transcribe_elapsed if transcribe_elapsed > 0 else 0
        print(f"[{datetime.now().strftime('%H:%M:%S')}] === Completed in {elapsed:.1f}s (≈{speed_ratio:.1f}x realtime) ===\n")

        return JSONResponse({
            "success": True,
            "cached": False,
            "file_hash": file_hash,
            "model": model,
            "language": language,
            "segments": segments,
            "words": all_words,
            "elapsed_seconds": round(elapsed, 2),
            "transcribe_seconds": round(transcribe_elapsed, 2)
        })

    except Exception as e:
        import traceback
        print(f"  ERROR: {str(e)}")
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))

    finally:
        # 清理临时文件
        if tmp_path.exists():
            tmp_path.unlink()


@app.post("/preload")
async def preload_model(model: str = Form(default="base")):
    """预加载模型（首次下载可能需要时间）"""
    try:
        model_path = get_model_path(model)
        print(f"[{datetime.now().strftime('%H:%M:%S')}] Preloading model: {model} ({model_path})")

        # 用一个短音频来触发模型加载
        # mlx-whisper 会自动下载和缓存模型
        import numpy as np
        import tempfile
        import wave

        # 创建 1 秒的静音音频
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            sample_rate = 16000
            duration = 1
            samples = np.zeros(sample_rate * duration, dtype=np.int16)

            with wave.open(tmp.name, 'wb') as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(sample_rate)
                wav.writeframes(samples.tobytes())

            # 运行转录以加载模型
            mlx_whisper.transcribe(
                tmp.name,
                path_or_hf_repo=model_path,
                language="en",
                word_timestamps=False
            )

            Path(tmp.name).unlink()

        preloaded_models.add(model)
        print(f"[{datetime.now().strftime('%H:%M:%S')}] Model {model} preloaded successfully")

        return {"success": True, "model": model, "model_path": model_path, "message": "Model loaded"}
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/cache/stats")
async def cache_stats():
    """缓存统计"""
    files = list(CACHE_DIR.glob("*.json"))
    total_size = sum(f.stat().st_size for f in files)
    return {
        "cache_dir": str(CACHE_DIR),
        "file_count": len(files),
        "total_size_mb": round(total_size / 1024 / 1024, 2)
    }


@app.delete("/cache/clear")
async def clear_cache():
    """清空缓存"""
    files = list(CACHE_DIR.glob("*.json"))
    for f in files:
        f.unlink()
    return {"success": True, "deleted": len(files)}


def main():
    parser = argparse.ArgumentParser(description="MLX Whisper Transcription Service")
    parser.add_argument("--host", default="0.0.0.0", help="Host to bind (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8001, help="Port to listen (default: 8001)")
    parser.add_argument("--preload", default="", help="Preload model on startup (e.g., base, medium, large)")

    args = parser.parse_args()

    print("=" * 60)
    print("  MLX Whisper Transcription Service")
    print("  Optimized for Apple Silicon (M1/M2/M3/M4)")
    print("=" * 60)
    print(f"  Host: {args.host}")
    print(f"  Port: {args.port}")
    print(f"  Cache: {CACHE_DIR}")
    print(f"  Available models: {', '.join(MODEL_MAP.keys())}")
    print("=" * 60)

    # 预加载模型（如果指定）
    if args.preload:
        print(f"\nPreloading model: {args.preload}")
        try:
            import asyncio
            asyncio.get_event_loop().run_until_complete(
                preload_model(args.preload)
            )
            print("Model ready!\n")
        except Exception as e:
            print(f"Warning: Failed to preload model: {e}")
            print("Model will be loaded on first request.\n")

    print(f"\nServer starting at http://{args.host}:{args.port}")
    print("Press Ctrl+C to stop\n")

    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
