"""
Audio Slicer Service
支持多种转录服务：
1. MLX Whisper - 本地 Mac 运行
2. Deepgram - 云服务（推荐，速度快、词级时间戳精确）

使用转录结果与分析句子对齐后切割成独立音频片段
"""

import os
import json
import subprocess
import tempfile
import hashlib
import httpx
import asyncio
import wave
import struct
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from dataclasses import dataclass, field
import difflib
import re


@dataclass
class TranscriptWord:
    """转录单词（词级时间戳）"""
    word: str
    start: float
    end: float
    confidence: float = 1.0


@dataclass
class TranscriptSegment:
    """转录片段"""
    text: str
    start: float  # 秒
    end: float    # 秒
    words: List[TranscriptWord] = field(default_factory=list)


@dataclass
class AlignedSentence:
    """对齐后的句子"""
    sentence_id: int
    sentence_text: str
    matched_text: str
    start: float
    end: float
    confidence: float  # 匹配置信度 0-1
    source: str = "local"  # 转录来源: local, deepgram


class AudioSlicerService:
    """音频切割服务"""

    # 配置文件路径
    CONFIG_FILE = "/app/data/transcribe_config.json"

    def __init__(self, audio_path: str = "/app/data/audio", cache_path: str = "/app/data/transcripts"):
        self.audio_path = Path(audio_path)
        self.cache_path = Path(cache_path)
        self.audio_path.mkdir(parents=True, exist_ok=True)
        self.cache_path.mkdir(parents=True, exist_ok=True)
        self._load_config()

    def _load_config(self):
        """加载转录服务配置"""
        config_path = Path(self.CONFIG_FILE)

        # 默认配置
        self.local_whisper_url = None  # MLX Whisper 服务地址
        self.deepgram_api_key = None   # Deepgram API Key

        if config_path.exists():
            try:
                with open(config_path, 'r') as f:
                    config = json.load(f)
                    # 兼容旧配置
                    self.local_whisper_url = config.get('local_whisper_url') or config.get('remote_url', '').strip() or None
                    self.deepgram_api_key = config.get('deepgram_api_key', '').strip() or None
            except Exception as e:
                print(f"[AudioSlicer] Load config failed: {e}")

    def _save_config(self):
        """保存配置"""
        config_path = Path(self.CONFIG_FILE)
        config_path.parent.mkdir(parents=True, exist_ok=True)
        with open(config_path, 'w') as f:
            json.dump({
                'local_whisper_url': self.local_whisper_url or '',
                'deepgram_api_key': self.deepgram_api_key or '',
                # 兼容旧版
                'remote_url': self.local_whisper_url or ''
            }, f, indent=2)

    def set_local_whisper_url(self, url: str):
        """设置本地 MLX Whisper 服务地址"""
        self.local_whisper_url = url.strip() if url else None
        self._save_config()

    def set_deepgram_api_key(self, api_key: str):
        """设置 Deepgram API Key"""
        if api_key and api_key.strip().startswith('***'):
            # 忽略脱敏值，不覆盖原有配置
            return
        self.deepgram_api_key = api_key.strip() if api_key else None
        self._save_config()

    # 兼容旧接口
    def set_remote_url(self, url: str):
        """设置远程转录服务地址（兼容旧接口）"""
        self.set_local_whisper_url(url)

    def get_config(self) -> dict:
        """获取当前配置"""
        self._load_config()
        return {
            'local_whisper_url': self.local_whisper_url,
            'deepgram_api_key': '***' + self.deepgram_api_key[-4:] if self.deepgram_api_key and len(self.deepgram_api_key) > 4 else None,
            'deepgram_configured': bool(self.deepgram_api_key),
            'local_whisper_configured': bool(self.local_whisper_url),
            # 兼容旧版
            'remote_url': self.local_whisper_url,
            'use_remote': bool(self.local_whisper_url)
        }

    def _normalize_text(self, text: str, keep_hyphens: bool = False) -> str:
        """标准化文本用于匹配

        Args:
            text: 原始文本
            keep_hyphens: 是否保留连字符（用于后续展开连字符词）
        """
        text = text.lower()
        text = re.sub(r'[''`]', "'", text)
        text = re.sub(r'[""«»]', '"', text)
        text = re.sub(r'\s+', ' ', text)
        if keep_hyphens:
            # 保留连字符，只移除其他标点
            text_no_punct = re.sub(r'[^\w\s\-]', '', text)
        else:
            text_no_punct = re.sub(r'[^\w\s]', '', text)
        return text_no_punct.strip()

    def _get_transcript_cache_path(self, audio_file: str, source: str = "local") -> Path:
        """获取转录缓存文件路径"""
        file_path = Path(audio_file)
        file_size = file_path.stat().st_size if file_path.exists() else 0
        cache_key = hashlib.md5(f"{file_path.name}_{file_size}_{source}".encode()).hexdigest()
        return self.cache_path / f"{cache_key}.json"

    async def transcribe_audio(
        self,
        audio_file: str,
        language: str = "en",
        model: str = "medium",
        source: str = "auto",  # auto, local, deepgram
        progress_callback=None
    ) -> Tuple[List[TranscriptSegment], str]:
        """
        转录音频

        Args:
            audio_file: 音频文件路径
            language: 语言代码
            model: Whisper 模型名称（仅本地）
            source: 转录服务来源
            progress_callback: 进度回调

        Returns:
            (转录片段列表, 实际使用的来源)
        """
        self._load_config()

        # 自动选择来源
        if source == "auto":
            if self.deepgram_api_key:
                source = "deepgram"
            elif self.local_whisper_url:
                source = "local"
            else:
                raise Exception("未配置任何转录服务。请配置 Deepgram API Key 或本地 Whisper 服务地址。")

        # 检查缓存
        cache_file = self._get_transcript_cache_path(audio_file, source)
        if cache_file.exists():
            if progress_callback:
                progress_callback("loading_cache", f"正在加载缓存的转录结果 ({source})...")
            with open(cache_file, 'r', encoding='utf-8') as f:
                cached = json.load(f)
                segments = []
                for seg in cached['segments']:
                    words = [TranscriptWord(**w) for w in seg.get('words', [])]
                    segments.append(TranscriptSegment(
                        text=seg['text'],
                        start=seg['start'],
                        end=seg['end'],
                        words=words
                    ))
                return segments, source

        # 执行转录
        if source == "deepgram":
            if not self.deepgram_api_key:
                raise Exception("Deepgram API Key 未配置")
            segments = await self._transcribe_deepgram(audio_file, language, cache_file, progress_callback)
        elif source == "local":
            if not self.local_whisper_url:
                raise Exception("本地 Whisper 服务地址未配置")
            segments = await self._transcribe_local_whisper(audio_file, language, model, cache_file, progress_callback)
        else:
            raise Exception(f"未知的转录来源: {source}")

        return segments, source

    async def _transcribe_deepgram(
        self,
        audio_file: str,
        language: str,
        cache_file: Path,
        progress_callback=None
    ) -> List[TranscriptSegment]:
        """使用 Deepgram API 转录"""
        if progress_callback:
            progress_callback("transcribing", "正在使用 Deepgram Nova-3 转录...")

        file_path = Path(audio_file)

        try:
            async with httpx.AsyncClient(timeout=300.0) as client:  # 5分钟超时
                # 读取音频文件
                with open(file_path, 'rb') as f:
                    audio_data = f.read()

                if progress_callback:
                    progress_callback("transcribing", f"正在上传到 Deepgram ({len(audio_data) / 1024 / 1024:.1f} MB)...")

                # Deepgram API 调用
                headers = {
                    "Authorization": f"Token {self.deepgram_api_key}",
                    "Content-Type": "audio/mpeg"
                }

                # 使用 Nova-3 模型，启用词级时间戳
                params = {
                    "model": "nova-3",
                    "language": language,
                    "punctuate": "true",
                    "utterances": "true",
                    "smart_format": "true"
                }

                response = await client.post(
                    "https://api.deepgram.com/v1/listen",
                    headers=headers,
                    params=params,
                    content=audio_data
                )

                if response.status_code != 200:
                    error_detail = response.text
                    raise Exception(f"Deepgram API 错误 ({response.status_code}): {error_detail}")

                result = response.json()

        except httpx.ConnectError:
            raise Exception("无法连接到 Deepgram API")
        except httpx.TimeoutException:
            raise Exception("Deepgram API 超时")

        # 解析结果
        segments = []

        # Deepgram 返回结构: results.channels[0].alternatives[0]
        try:
            channel = result.get("results", {}).get("channels", [{}])[0]
            alternative = channel.get("alternatives", [{}])[0]

            # 提取词级时间戳
            all_words = []
            for word_info in alternative.get("words", []):
                all_words.append(TranscriptWord(
                    word=word_info.get("punctuated_word", word_info.get("word", "")),
                    start=word_info.get("start", 0),
                    end=word_info.get("end", 0),
                    confidence=word_info.get("confidence", 1.0)
                ))

            # 使用 utterances 作为段落（如果有）
            utterances = result.get("results", {}).get("utterances", [])
            if utterances:
                for utt in utterances:
                    seg_start = utt.get("start", 0)
                    seg_end = utt.get("end", 0)
                    seg_text = utt.get("transcript", "")

                    # 找到这个 utterance 包含的词
                    seg_words = [w for w in all_words if w.start >= seg_start and w.end <= seg_end + 0.1]

                    segments.append(TranscriptSegment(
                        text=seg_text.strip(),
                        start=seg_start,
                        end=seg_end,
                        words=seg_words
                    ))
            else:
                # 没有 utterances，用整个转录作为一个段落
                full_transcript = alternative.get("transcript", "")
                if full_transcript and all_words:
                    segments.append(TranscriptSegment(
                        text=full_transcript.strip(),
                        start=all_words[0].start if all_words else 0,
                        end=all_words[-1].end if all_words else 0,
                        words=all_words
                    ))

        except Exception as e:
            raise Exception(f"解析 Deepgram 响应失败: {e}")

        # 保存缓存
        cache_data = {
            'audio_file': audio_file,
            'source': 'deepgram',
            'language': language,
            'segments': [
                {
                    'text': s.text,
                    'start': s.start,
                    'end': s.end,
                    'words': [{'word': w.word, 'start': w.start, 'end': w.end, 'confidence': w.confidence} for w in s.words]
                }
                for s in segments
            ]
        }
        with open(cache_file, 'w', encoding='utf-8') as f:
            json.dump(cache_data, f, ensure_ascii=False, indent=2)

        if progress_callback:
            word_count = sum(len(s.words) for s in segments)
            progress_callback("transcribed", f"Deepgram 转录完成: {len(segments)} 段, {word_count} 词")

        return segments

    async def _transcribe_local_whisper(
        self,
        audio_file: str,
        language: str,
        model: str,
        cache_file: Path,
        progress_callback=None
    ) -> List[TranscriptSegment]:
        """使用本地 MLX Whisper 服务转录"""
        if progress_callback:
            progress_callback("transcribing", f"正在发送到本地 Whisper 服务 ({self.local_whisper_url})...")

        file_path = Path(audio_file)

        try:
            async with httpx.AsyncClient(timeout=1800.0) as client:  # 30分钟超时
                with open(file_path, 'rb') as f:
                    files = {'file': (file_path.name, f, 'audio/mpeg')}
                    data = {
                        'model': model,
                        'language': language,
                        'word_timestamps': 'true'
                    }

                    response = await client.post(
                        f"{self.local_whisper_url}/transcribe",
                        files=files,
                        data=data
                    )

                if response.status_code != 200:
                    raise Exception(f"本地 Whisper 服务错误: {response.text}")

                result = response.json()

                if not result.get('success'):
                    raise Exception(result.get('detail', 'Unknown error'))

        except httpx.ConnectError:
            raise Exception(f"无法连接到本地 Whisper 服务: {self.local_whisper_url}")
        except httpx.TimeoutException:
            raise Exception("本地 Whisper 服务超时（超过30分钟）")

        # 解析结果
        segments = []

        # 新版 MLX Whisper 服务返回 words 数组
        all_words = [
            TranscriptWord(
                word=w.get('word', ''),
                start=w.get('start', 0),
                end=w.get('end', 0),
                confidence=1.0
            )
            for w in result.get('words', [])
        ]

        for seg in result.get('segments', []):
            seg_start = seg.get('start', 0)
            seg_end = seg.get('end', 0)

            # 找到这个 segment 包含的词
            seg_words = [w for w in all_words if w.start >= seg_start - 0.1 and w.end <= seg_end + 0.1]

            segments.append(TranscriptSegment(
                text=seg['text'].strip(),
                start=seg_start,
                end=seg_end,
                words=seg_words
            ))

        # 保存缓存
        cache_data = {
            'audio_file': audio_file,
            'source': 'local',
            'model': model,
            'language': language,
            'segments': [
                {
                    'text': s.text,
                    'start': s.start,
                    'end': s.end,
                    'words': [{'word': w.word, 'start': w.start, 'end': w.end, 'confidence': w.confidence} for w in s.words]
                }
                for s in segments
            ]
        }
        with open(cache_file, 'w', encoding='utf-8') as f:
            json.dump(cache_data, f, ensure_ascii=False, indent=2)

        if progress_callback:
            word_count = sum(len(s.words) for s in segments)
            cached_note = " (已缓存)" if result.get('cached') else ""
            progress_callback("transcribed", f"本地转录完成: {len(segments)} 段, {word_count} 词{cached_note}")

        return segments

    async def test_deepgram_connection(self) -> dict:
        """测试 Deepgram API 连接"""
        self._load_config()

        if not self.deepgram_api_key:
            return {"success": False, "error": "Deepgram API Key 未配置"}

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                # 检查 API Key 有效性（获取项目信息）
                headers = {"Authorization": f"Token {self.deepgram_api_key}"}
                response = await client.get(
                    "https://api.deepgram.com/v1/projects",
                    headers=headers
                )

                if response.status_code == 200:
                    projects = response.json().get("projects", [])
                    return {
                        "success": True,
                        "service": "Deepgram Nova-3",
                        "projects": len(projects)
                    }
                elif response.status_code == 401:
                    return {"success": False, "error": "API Key 无效"}
                else:
                    return {"success": False, "error": f"API 返回状态码: {response.status_code}"}

        except Exception as e:
            return {"success": False, "error": str(e)}

    async def test_local_whisper_connection(self) -> dict:
        """测试本地 Whisper 服务连接"""
        self._load_config()

        if not self.local_whisper_url:
            return {"success": False, "error": "本地 Whisper 服务地址未配置"}

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(f"{self.local_whisper_url}/health")
                if response.status_code == 200:
                    info_resp = await client.get(f"{self.local_whisper_url}/")
                    info = info_resp.json() if info_resp.status_code == 200 else {}
                    return {
                        "success": True,
                        "url": self.local_whisper_url,
                        "engine": info.get("engine", "unknown"),
                        "preloaded_models": info.get("preloaded_models", []),
                        "available_models": info.get("available_models", [])
                    }
                else:
                    return {"success": False, "error": f"服务返回状态码: {response.status_code}"}
        except httpx.ConnectError:
            return {"success": False, "error": f"无法连接到 {self.local_whisper_url}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # 兼容旧接口
    async def test_remote_connection(self) -> dict:
        """测试远程转录服务连接（兼容旧接口）"""
        return await self.test_local_whisper_connection()

    def align_sentences_with_words(
        self,
        segments: List[TranscriptSegment],
        sentences: List[Dict],
        progress_callback=None
    ) -> List[AlignedSentence]:
        """
        使用词级时间戳对齐句子（精确词边界版本）

        策略：
        1. 对每个句子，提取其首词和尾词
        2. 在转录词序列中精确匹配首词位置
        3. 从首词开始，按词数找到尾词位置
        4. 使用首词的 start 和尾词的 end 作为时间戳
        """
        if progress_callback:
            progress_callback("aligning", "正在使用精确词边界对齐...")

        # 收集所有词
        all_words = []
        for seg in segments:
            all_words.extend(seg.words)

        if not all_words:
            return self.align_sentences(segments, sentences, progress_callback)

        # 构建词文本序列（标准化）
        word_texts = [self._normalize_text(w.word) for w in all_words]

        aligned = []
        last_word_idx = 0

        for i, sent in enumerate(sentences):
            sent_text = sent['original_text']
            # 保留连字符用于后续展开
            sent_norm = self._normalize_text(sent_text, keep_hyphens=True)
            # 展开连字符词（Harry-hunting -> Harry hunting）
            # 因为转录服务通常会将连字符词拆分
            sent_words = []
            for w in sent_norm.split():
                if '-' in w and len(w) > 1:
                    # 拆分连字符词
                    parts = [p for p in w.split('-') if p]
                    sent_words.extend(parts)
                else:
                    sent_words.append(w)

            if not sent_words:
                aligned.append(AlignedSentence(
                    sentence_id=sent['id'],
                    sentence_text=sent_text,
                    matched_text="",
                    start=0,
                    end=0,
                    confidence=0
                ))
                continue

            # 精确匹配：找首词，然后按词数确定尾词
            match_result = self._find_exact_word_boundaries(
                word_texts,
                all_words,
                sent_words,
                start_from=last_word_idx
            )

            if match_result:
                start_idx, end_idx, confidence, matched_words = match_result

                # 获取精确时间戳
                start_time = all_words[start_idx].start
                end_time = all_words[end_idx].end

                matched_text = ' '.join(matched_words)

                aligned.append(AlignedSentence(
                    sentence_id=sent['id'],
                    sentence_text=sent_text,
                    matched_text=matched_text,
                    start=start_time,
                    end=end_time,
                    confidence=confidence
                ))

                # 下一句从当前句结束后开始搜索
                last_word_idx = end_idx + 1
            else:
                aligned.append(AlignedSentence(
                    sentence_id=sent['id'],
                    sentence_text=sent_text,
                    matched_text="",
                    start=0,
                    end=0,
                    confidence=0
                ))

            if progress_callback and (i + 1) % 10 == 0:
                progress_callback("aligning", f"已对齐 {i+1}/{len(sentences)} 句")

        if progress_callback:
            matched = sum(1 for a in aligned if a.confidence > 0.5)
            progress_callback("aligned", f"精确词边界对齐完成: {matched}/{len(aligned)} 句成功")

        return aligned

    # 数字到英文的映射
    NUMBER_WORDS = {
        '0': 'zero', '1': 'one', '2': 'two', '3': 'three', '4': 'four',
        '5': 'five', '6': 'six', '7': 'seven', '8': 'eight', '9': 'nine',
        '10': 'ten', '11': 'eleven', '12': 'twelve', '13': 'thirteen',
        '14': 'fourteen', '15': 'fifteen', '16': 'sixteen', '17': 'seventeen',
        '18': 'eighteen', '19': 'nineteen', '20': 'twenty', '21': 'twentyone',
        '22': 'twentytwo', '23': 'twentythree', '24': 'twentyfour',
        '25': 'twentyfive', '30': 'thirty', '40': 'forty', '50': 'fifty',
    }

    def _normalize_number(self, word: str) -> str:
        """将数字或英文数字统一为标准形式"""
        word = word.lower().replace('-', '').replace(' ', '')
        # 如果是数字，转为英文
        if word in self.NUMBER_WORDS:
            return self.NUMBER_WORDS[word]
        # 如果是英文数字，保持原样
        return word

    def _word_match_score(self, w1: str, w2: str) -> float:
        """计算两个词的匹配分数"""
        if w1 == w2:
            return 1.0

        # 处理常见变体：缩写、所有格等
        w1_clean = w1.replace("'", "").replace("'", "")
        w2_clean = w2.replace("'", "").replace("'", "")
        if w1_clean == w2_clean:
            return 0.95

        # 数字匹配（24 == twenty-four）
        w1_num = self._normalize_number(w1)
        w2_num = self._normalize_number(w2)
        if w1_num == w2_num and w1_num != w1.lower():
            return 0.95

        # 连字符词匹配（Harry-hunting vs Harry 或 hunting）
        # 如果 w2 是 w1 的连字符部分之一，给予部分分数
        if '-' in w1:
            parts = w1.lower().split('-')
            if w2.lower() in parts:
                return 0.85  # 部分匹配

        # 前缀匹配（处理词尾变化）
        min_len = min(len(w1), len(w2))
        if min_len >= 3 and w1[:min_len-1] == w2[:min_len-1]:
            return 0.8

        return 0.0

    def _find_exact_word_boundaries(
        self,
        word_texts: List[str],
        all_words: List[TranscriptWord],
        sent_words: List[str],
        start_from: int = 0
    ) -> Optional[Tuple[int, int, float, List[str]]]:
        """
        精确查找句子在转录中的词边界

        返回: (start_idx, end_idx, confidence, matched_words) 或 None
        """
        if not sent_words or not word_texts:
            return None

        # 尝试多种匹配策略
        # 策略1: 从首词开始匹配
        # 策略2: 跳过首词，从第二词开始（处理 "'Er – yes" 被转录为 "Yes" 的情况）
        # 策略3: 跳过前两词
        for skip_count in [0, 1, 2]:
            if skip_count >= len(sent_words) - 1:
                continue

            result = self._try_match_from_word(
                word_texts, all_words, sent_words,
                start_from, skip_first=skip_count
            )
            if result:
                return result

        return None

    def _try_match_from_word(
        self,
        word_texts: List[str],
        all_words: List[TranscriptWord],
        sent_words: List[str],
        start_from: int,
        skip_first: int = 0
    ) -> Optional[Tuple[int, int, float, List[str]]]:
        """尝试从指定位置开始匹配"""
        if skip_first >= len(sent_words):
            return None

        # 调整句子词列表
        effective_words = sent_words[skip_first:]
        sent_len = len(effective_words)
        first_word = effective_words[0]
        last_word = effective_words[-1]

        # 搜索范围
        search_start = max(0, start_from - 5)
        search_end = min(len(word_texts), start_from + 200)

        best_match = None
        best_score = 0.0

        for i in range(search_start, search_end):
            first_score = self._word_match_score(word_texts[i], first_word)
            if first_score < 0.8:
                continue

            # 检查是否有足够的词
            end_idx = i + sent_len - 1
            if end_idx >= len(word_texts):
                continue

            # 检查尾词匹配
            last_score = self._word_match_score(word_texts[end_idx], last_word)
            if last_score < 0.8:
                # 允许 ±2 词的偏移
                found_end = False
                for offset in [-2, -1, 1, 2]:
                    alt_end = end_idx + offset
                    if 0 <= alt_end < len(word_texts):
                        alt_score = self._word_match_score(word_texts[alt_end], last_word)
                        if alt_score >= 0.8:
                            end_idx = alt_end
                            last_score = alt_score
                            found_end = True
                            break
                if not found_end:
                    continue

            # 验证中间词
            matched_count = 2
            total_check = min(5, sent_len - 2)

            if sent_len > 2 and total_check > 0:
                check_indices = [int(j * (sent_len - 2) / total_check) + 1 for j in range(total_check)]
                for j in check_indices:
                    if j < sent_len:
                        trans_idx = i + j
                        if trans_idx < len(word_texts):
                            if self._word_match_score(word_texts[trans_idx], effective_words[j]) >= 0.8:
                                matched_count += 1

                match_ratio = matched_count / (total_check + 2)
            else:
                match_ratio = 1.0

            # 计算总分（跳过词会有惩罚）
            skip_penalty = 1.0 - (skip_first * 0.05)  # 每跳过一词扣5%
            total_score = (first_score + last_score) / 2 * match_ratio * skip_penalty

            if total_score > best_score:
                best_score = total_score
                matched_words = [all_words[j].word for j in range(i, end_idx + 1)]
                best_match = (i, end_idx, total_score, matched_words)

        if best_match and best_match[2] > 0.6:
            return best_match

        return None

    def align_sentences(
        self,
        transcript_segments: List[TranscriptSegment],
        sentences: List[Dict],
        progress_callback=None
    ) -> List[AlignedSentence]:
        """
        将转录片段与句子对齐（基于文本匹配）
        """
        if progress_callback:
            progress_callback("aligning", "正在对齐句子...")

        # 如果有词级时间戳，使用更精确的对齐
        has_words = any(seg.words for seg in transcript_segments)
        if has_words:
            return self.align_sentences_with_words(transcript_segments, sentences, progress_callback)

        # 基于段落的对齐（原有逻辑）
        full_transcript = ""
        char_to_time = []

        for seg in transcript_segments:
            start_char = len(full_transcript)
            full_transcript += seg.text + " "

            duration = seg.end - seg.start
            text_len = len(seg.text) + 1
            for i in range(text_len):
                t = seg.start + (duration * i / text_len)
                char_to_time.append(t)

        full_transcript_norm = self._normalize_text(full_transcript)

        aligned = []
        last_end_pos = 0

        for i, sent in enumerate(sentences):
            sent_text = sent['original_text']
            sent_norm = self._normalize_text(sent_text)

            if not sent_norm:
                continue

            best_match = self._find_best_match(
                full_transcript_norm,
                sent_norm,
                start_from=max(0, last_end_pos - 50)
            )

            if best_match:
                start_pos, end_pos, confidence = best_match

                orig_start = self._norm_pos_to_orig(full_transcript, full_transcript_norm, start_pos)
                orig_end = self._norm_pos_to_orig(full_transcript, full_transcript_norm, end_pos)

                start_time = char_to_time[min(orig_start, len(char_to_time)-1)]
                end_time = char_to_time[min(orig_end, len(char_to_time)-1)]

                matched_text = full_transcript[orig_start:orig_end].strip()

                aligned.append(AlignedSentence(
                    sentence_id=sent['id'],
                    sentence_text=sent_text,
                    matched_text=matched_text,
                    start=start_time,
                    end=end_time,
                    confidence=confidence
                ))

                last_end_pos = end_pos

                if progress_callback and (i + 1) % 10 == 0:
                    progress_callback("aligning", f"已对齐 {i+1}/{len(sentences)} 句")
            else:
                aligned.append(AlignedSentence(
                    sentence_id=sent['id'],
                    sentence_text=sent_text,
                    matched_text="",
                    start=0,
                    end=0,
                    confidence=0
                ))

        if progress_callback:
            matched = sum(1 for a in aligned if a.confidence > 0.5)
            progress_callback("aligned", f"对齐完成: {matched}/{len(aligned)} 句成功匹配")

        return aligned

    def _find_best_match(self, haystack: str, needle: str, start_from: int = 0) -> Optional[Tuple[int, int, float]]:
        """在 haystack 中查找 needle 的最佳匹配位置"""
        if len(needle) < 3:
            return None

        haystack_search = haystack[start_from:]

        exact_pos = haystack_search.find(needle)
        if exact_pos >= 0:
            return (start_from + exact_pos, start_from + exact_pos + len(needle), 1.0)

        needle_words = needle.split()[:5]
        if len(needle_words) >= 2:
            prefix = ' '.join(needle_words)
            prefix_pos = haystack_search.find(prefix)
            if prefix_pos >= 0:
                estimated_end = prefix_pos + len(needle)
                actual_end = min(estimated_end + 20, len(haystack_search))
                candidate = haystack_search[prefix_pos:actual_end]
                similarity = difflib.SequenceMatcher(None, needle, candidate).ratio()
                if similarity > 0.6:
                    return (start_from + prefix_pos, start_from + prefix_pos + len(needle), similarity)

        window_size = len(needle)
        best_score = 0
        best_pos = -1
        search_limit = min(len(haystack_search), len(needle) * 10)

        for i in range(0, search_limit - window_size + 1, max(1, window_size // 10)):
            candidate = haystack_search[i:i + window_size]
            score = difflib.SequenceMatcher(None, needle, candidate).ratio()
            if score > best_score:
                best_score = score
                best_pos = i

        if best_score > 0.65:
            return (start_from + best_pos, start_from + best_pos + len(needle), best_score)

        return None

    def _norm_pos_to_orig(self, original: str, normalized: str, norm_pos: int) -> int:
        """将标准化文本中的位置映射回原始文本位置"""
        norm_idx = 0
        for orig_idx, char in enumerate(original.lower()):
            if norm_idx >= norm_pos:
                return orig_idx
            if char.isalnum() or char.isspace():
                norm_idx += 1
        return len(original)

    def _load_wav_energy(self, wav_path: str, window_ms: int = 10) -> Tuple[List[float], int]:
        """
        加载 WAV 文件并计算短时能量曲线

        Args:
            wav_path: WAV 文件路径
            window_ms: 能量计算窗口大小（毫秒）

        Returns:
            (能量列表, 采样率) - 每个元素代表一个窗口的 RMS 能量
        """
        with wave.open(wav_path, 'rb') as wf:
            sample_rate = wf.getframerate()
            n_channels = wf.getnchannels()
            sample_width = wf.getsampwidth()
            n_frames = wf.getnframes()

            # 读取所有采样
            raw_data = wf.readframes(n_frames)

        # 解析采样数据（假设 16-bit signed）
        if sample_width == 2:
            fmt = f"<{n_frames * n_channels}h"
            samples = struct.unpack(fmt, raw_data)
        else:
            # 8-bit unsigned
            samples = [s - 128 for s in raw_data]

        # 如果是立体声，转为单声道（取平均）
        if n_channels == 2:
            samples = [(samples[i] + samples[i+1]) // 2 for i in range(0, len(samples), 2)]

        # 计算每个窗口的 RMS 能量
        window_samples = int(sample_rate * window_ms / 1000)
        energy = []

        for i in range(0, len(samples), window_samples):
            window = samples[i:i + window_samples]
            if window:
                # RMS = sqrt(mean(x^2))
                rms = (sum(s * s for s in window) / len(window)) ** 0.5
                energy.append(rms)

        return energy, sample_rate

    def _find_silence_point(
        self,
        energy: List[float],
        target_time: float,
        sample_rate: int,
        window_ms: int = 10,
        search_range_ms: int = 100,
        is_end: bool = False,
        avg_energy: float = None
    ) -> float:
        """
        基于能量阈值的智能静音点检测

        策略：
        1. 如果目标位置能量已经较低（接近静音），在附近找最精确的静音点
        2. 如果目标位置能量较高（在发音中间），保持原始时间戳
        3. 对于句尾，额外向后搜索确保不截断

        Args:
            energy: 能量曲线
            target_time: 目标时间（秒）
            sample_rate: 采样率
            window_ms: 能量窗口大小
            search_range_ms: 搜索范围（毫秒）
            is_end: 是否是句子结束位置
            avg_energy: 平均能量（用于计算阈值）

        Returns:
            微调后的时间点（秒）
        """
        windows_per_sec = 1000 / window_ms
        target_idx = int(target_time * windows_per_sec)
        search_range = int(search_range_ms / window_ms)

        if target_idx >= len(energy) or target_idx < 0:
            return target_time

        # 计算静音阈值（平均能量的 30%）
        if avg_energy is None:
            avg_energy = sum(energy) / len(energy) if energy else 1
        silence_threshold = avg_energy * 0.3

        current_energy = energy[target_idx]

        # 如果当前位置能量较高（在发音中间），不微调
        if current_energy > avg_energy * 0.5:
            # 但对于句尾，还是尝试向后找静音点
            if is_end:
                # 只向后搜索 50ms
                for i in range(target_idx, min(len(energy), target_idx + 10)):
                    if energy[i] < silence_threshold:
                        return i * window_ms / 1000
            return target_time

        # 当前位置能量已经较低，在附近找最佳静音点
        start_idx = max(0, target_idx - search_range)
        end_idx = min(len(energy), target_idx + search_range + 1)

        # 对于句尾，搜索范围向后扩展
        if is_end:
            end_idx = min(len(energy), target_idx + search_range * 2)

        min_energy = float('inf')
        min_idx = target_idx

        for i in range(start_idx, end_idx):
            if energy[i] < min_energy:
                min_energy = energy[i]
                min_idx = i

        return min_idx * window_ms / 1000

    def _refine_timestamps_with_silence(
        self,
        wav_path: str,
        aligned_sentences: List['AlignedSentence'],
        progress_callback=None
    ) -> List['AlignedSentence']:
        """
        使用静音检测微调时间戳

        在每个句子的开始和结束时间点附近，找到能量最低的点，
        将切割点微调到词与词之间的自然间隙。
        """
        if progress_callback:
            progress_callback("refining", "正在分析音频能量，微调切割点...")

        try:
            # 加载能量曲线
            energy, sample_rate = self._load_wav_energy(wav_path, window_ms=5)  # 5ms 精度

            # 计算平均能量（用于阈值判断）
            avg_energy = sum(energy) / len(energy) if energy else 1

            refined = []
            for aligned in aligned_sentences:
                if aligned.confidence < 0.5:
                    refined.append(aligned)
                    continue

                # 微调开始时间
                new_start = self._find_silence_point(
                    energy, aligned.start, sample_rate,
                    window_ms=5, search_range_ms=60,
                    is_end=False, avg_energy=avg_energy
                )

                # 微调结束时间（对句尾额外保护）
                new_end = self._find_silence_point(
                    energy, aligned.end, sample_rate,
                    window_ms=5, search_range_ms=60,
                    is_end=True, avg_energy=avg_energy
                )

                # 确保 end > start
                if new_end <= new_start:
                    new_end = aligned.end

                # 创建微调后的对齐结果
                refined.append(AlignedSentence(
                    sentence_id=aligned.sentence_id,
                    sentence_text=aligned.sentence_text,
                    matched_text=aligned.matched_text,
                    start=new_start,
                    end=new_end,
                    confidence=aligned.confidence,
                    source=aligned.source
                ))

            if progress_callback:
                # 统计微调幅度
                adjustments = []
                for orig, ref in zip(aligned_sentences, refined):
                    if orig.confidence >= 0.5:
                        adjustments.append(abs(orig.start - ref.start))
                        adjustments.append(abs(orig.end - ref.end))
                avg_adj = sum(adjustments) / len(adjustments) * 1000 if adjustments else 0
                progress_callback("refined", f"静音检测完成，平均微调 {avg_adj:.1f}ms")

            return refined

        except Exception as e:
            print(f"静音检测失败: {e}，使用原始时间戳")
            return aligned_sentences

    async def slice_audio(
        self,
        audio_file: str,
        aligned_sentences: List[AlignedSentence],
        chapter_id: int,
        output_dir: str = None,
        source: str = "local",
        progress_callback=None
    ) -> Dict[int, str]:
        """
        根据对齐结果切割音频（最高精度版本）

        策略：先解码为 WAV，再精确切割，最后编码为 MP3
        这样只需解码一次，切割在 PCM 级别进行，精度达到采样级（0.023ms）
        """
        if output_dir is None:
            output_dir = self.audio_path
        else:
            output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        results = {}
        valid_sentences = [a for a in aligned_sentences if a.confidence > 0.5]
        total = len(valid_sentences)

        if total == 0:
            return results

        # 根据来源确定文件名后缀
        suffix = "slice_dg" if source == "deepgram" else "slice"

        # Step 1: 一次性解码整个音频为 WAV（PCM 格式）
        if progress_callback:
            progress_callback("slicing", "正在解码音频为无损格式...")

        with tempfile.NamedTemporaryFile(suffix='.wav', delete=False) as tmp_wav:
            wav_path = tmp_wav.name

        try:
            # 解码为 WAV：44.1kHz, 16-bit, mono（节省空间，语音不需要立体声）
            decode_cmd = [
                "ffmpeg", "-y",
                "-i", audio_file,
                "-ar", "44100",
                "-ac", "1",
                "-sample_fmt", "s16",
                wav_path
            ]

            process = await asyncio.create_subprocess_exec(
                *decode_cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            await asyncio.wait_for(process.communicate(), timeout=300)

            if process.returncode != 0 or not os.path.exists(wav_path):
                raise Exception("音频解码失败")

            # Step 2: 使用静音检测微调时间戳
            refined_sentences = self._refine_timestamps_with_silence(
                wav_path, valid_sentences, progress_callback
            )

            if progress_callback:
                progress_callback("slicing", f"开始精确切割 {total} 句...")

            # Step 3: 对 WAV 进行精确切割并编码为 MP3
            processed = 0
            for aligned in refined_sentences:
                # 静音检测已微调时间戳，只需极小 padding 防止截断
                start = max(0, aligned.start - 0.02)  # 20ms 前 padding
                end = aligned.end + 0.03  # 30ms 后 padding
                duration = end - start

                output_filename = f"ch{chapter_id}_s{aligned.sentence_id}_{suffix}.mp3"
                output_path = output_dir / output_filename

                # WAV 切割 + MP3 编码
                # 对 WAV 文件，-ss 定位是精确到采样级的（无帧边界问题）
                cmd = [
                    "ffmpeg", "-y",
                    "-ss", f"{start:.6f}",  # 对 WAV 输入，输入定位也是精确的
                    "-i", wav_path,
                    "-t", f"{duration:.6f}",
                    "-acodec", "libmp3lame",
                    "-q:a", "2",
                    str(output_path)
                ]

                try:
                    process = await asyncio.create_subprocess_exec(
                        *cmd,
                        stdout=asyncio.subprocess.PIPE,
                        stderr=asyncio.subprocess.PIPE
                    )
                    stdout, stderr = await asyncio.wait_for(
                        process.communicate(),
                        timeout=30
                    )
                    if process.returncode == 0 and output_path.exists():
                        results[aligned.sentence_id] = output_filename
                        processed += 1
                        if progress_callback and processed % 10 == 0:
                            progress_callback("slicing", f"已切割 {processed}/{total} 句")
                except asyncio.TimeoutError:
                    process.kill()
                    print(f"切割超时: sentence {aligned.sentence_id}")
                except Exception as e:
                    print(f"切割失败: sentence {aligned.sentence_id}, error: {e}")

        finally:
            # 清理临时 WAV 文件
            if os.path.exists(wav_path):
                os.unlink(wav_path)

        if progress_callback:
            progress_callback("completed", f"切割完成: {len(results)}/{len(aligned_sentences)} 句")

        return results

    def check_dependencies(self) -> Dict[str, bool]:
        """检查依赖是否可用"""
        self._load_config()

        results = {}

        # 检查 ffmpeg
        try:
            subprocess.run(["ffmpeg", "-version"], capture_output=True, timeout=5)
            results['ffmpeg'] = True
        except:
            results['ffmpeg'] = False

        # 检查配置
        results['deepgram_configured'] = bool(self.deepgram_api_key)
        results['local_whisper_configured'] = bool(self.local_whisper_url)

        # 兼容旧版
        results['remote_configured'] = bool(self.local_whisper_url)

        return results


# 单例
audio_slicer = AudioSlicerService()
