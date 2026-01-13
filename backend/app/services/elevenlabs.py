import httpx
import os
import json
import hashlib
from pathlib import Path
from ..config import get_settings

settings = get_settings()


class ElevenLabsService:
    BASE_URL = "https://api.elevenlabs.io/v1"
    CONFIG_FILE = "/app/data/tts_config.json"
    
    def __init__(self):
        self.audio_path = Path(settings.audio_path)
        self.audio_path.mkdir(parents=True, exist_ok=True)
        self._load_config()
    
    def _load_config(self):
        """从配置文件加载，如果不存在则使用默认配置"""
        config_path = Path(self.CONFIG_FILE)
        print(f"[TTS] Loading config from: {config_path}")

        # 默认例句语音配置
        self.vocab_voices = []
        # 词汇发音配置 (英音/美音)
        self.vocab_word_voices = {'uk': '', 'us': ''}

        if config_path.exists():
            try:
                with open(config_path, 'r') as f:
                    config = json.load(f)
                    self.api_key = config.get('api_key', '') or settings.elevenlabs_api_key
                    self.voice_id = config.get('voice_id', '') or settings.elevenlabs_voice_id
                    self.model_id = config.get('model_id', '') or settings.elevenlabs_model_id
                    self.vocab_voices = config.get('vocab_voices', [])
                    self.vocab_word_voices = config.get('vocab_word_voices', {'uk': '', 'us': ''})
                    print(f"[TTS] Loaded from file: voice_id={self.voice_id}, vocab_voices={len(self.vocab_voices)}, word_voices={self.vocab_word_voices}")
                    return
            except Exception as e:
                print(f"[TTS] Load config failed: {e}")

        # 使用环境变量/默认配置
        self.api_key = settings.elevenlabs_api_key
        self.voice_id = settings.elevenlabs_voice_id
        self.model_id = settings.elevenlabs_model_id
        print(f"[TTS] Using defaults: voice_id={self.voice_id}")
    
    def _save_config(self) -> bool:
        """保存配置到文件，返回是否成功"""
        config_path = Path(self.CONFIG_FILE)
        try:
            config_path.parent.mkdir(parents=True, exist_ok=True)
            config_data = {
                'api_key': self.api_key,
                'voice_id': self.voice_id,
                'model_id': self.model_id,
                'vocab_voices': self.vocab_voices,
                'vocab_word_voices': self.vocab_word_voices
            }
            with open(config_path, 'w') as f:
                json.dump(config_data, f, indent=2)
            print(f"[TTS] Config saved: voice_id={self.voice_id}, vocab_voices={len(self.vocab_voices)}")
            
            # 验证保存是否成功
            with open(config_path, 'r') as f:
                saved = json.load(f)
                if saved.get('voice_id') != self.voice_id:
                    print(f"[TTS] WARNING: Saved voice_id mismatch!")
                    return False
            return True
        except Exception as e:
            print(f"[TTS] Save config FAILED: {e}")
            return False
    
    def update_config(self, api_key: str = None, voice_id: str = None, model_id: str = None) -> dict:
        """动态更新配置（无需重启），返回结果"""
        old_voice = self.voice_id
        
        if api_key is not None and api_key.strip():
            self.api_key = api_key.strip()
        if voice_id is not None and voice_id.strip():
            self.voice_id = voice_id.strip()
        if model_id is not None and model_id.strip():
            self.model_id = model_id.strip()
        
        success = self._save_config()
        
        # 重新加载确认
        self._load_config()
        
        return {
            'success': success,
            'old_voice_id': old_voice,
            'new_voice_id': self.voice_id,
            'saved': success
        }
    
    def get_config(self) -> dict:
        """获取当前配置"""
        # 每次获取时重新从文件加载，确保最新
        self._load_config()
        return {
            'api_key': self.api_key[:8] + '...' if self.api_key and len(self.api_key) > 8 else '',
            'api_key_configured': bool(self.api_key),
            'voice_id': self.voice_id,
            'model_id': self.model_id,
            'vocab_voices': self.vocab_voices
        }

    def get_vocab_voices(self) -> list:
        """获取例句语音配置"""
        self._load_config()
        return self.vocab_voices

    def update_vocab_voices(self, voices: list) -> bool:
        """更新例句语音配置"""
        self._load_config()
        self.vocab_voices = voices
        return self._save_config()

    def get_vocab_word_voices(self) -> dict:
        """获取词汇发音配置 (英音/美音)"""
        self._load_config()
        return self.vocab_word_voices

    def update_vocab_word_voices(self, voices: dict) -> bool:
        """更新词汇发音配置"""
        self._load_config()
        self.vocab_word_voices = voices
        return self._save_config()

    async def generate_audio_bytes_with_voice(self, text: str, voice_id: str, retry_count: int = 2) -> bytes:
        """
        使用指定语音生成音频并返回 bytes
        支持自动重试
        """
        self._load_config()

        if not self.api_key:
            raise ValueError("ElevenLabs API key not configured")

        url = f"{self.BASE_URL}/text-to-speech/{voice_id}"

        headers = {
            "Accept": "audio/mpeg",
            "Content-Type": "application/json",
            "xi-api-key": self.api_key
        }

        data = {
            "text": text,
            "model_id": self.model_id,
            "voice_settings": {
                "stability": 0.5,
                "similarity_boost": 0.75,
                "style": 0.0,
                "use_speaker_boost": True
            }
        }

        last_error = None
        for attempt in range(retry_count + 1):
            try:
                async with httpx.AsyncClient(timeout=60.0) as client:
                    response = await client.post(url, json=data, headers=headers)

                    if response.status_code == 200:
                        return response.content

                    error_detail = response.text
                    last_error = f"ElevenLabs API error: {response.status_code} - {error_detail}"
                    print(f"[TTS] ERROR (attempt {attempt + 1}/{retry_count + 1}): {last_error[:200]}")

                    # 429 Too Many Requests - 等待后重试
                    if response.status_code == 429 and attempt < retry_count:
                        import asyncio
                        wait_time = 2 ** attempt  # 指数退避: 1s, 2s
                        print(f"[TTS] Rate limited, waiting {wait_time}s before retry...")
                        await asyncio.sleep(wait_time)
                        continue

                    # 其他错误不重试
                    if response.status_code != 429:
                        break

            except httpx.TimeoutException as e:
                last_error = f"Request timeout: {str(e)}"
                print(f"[TTS] TIMEOUT (attempt {attempt + 1}/{retry_count + 1}): {last_error}")
                if attempt < retry_count:
                    import asyncio
                    await asyncio.sleep(1)
                    continue
            except Exception as e:
                last_error = f"Request failed: {str(e)}"
                print(f"[TTS] EXCEPTION (attempt {attempt + 1}/{retry_count + 1}): {last_error}")
                break

        raise Exception(last_error or "Unknown TTS error")
    
    def _get_audio_filename(self, text: str, chapter_id: int, sentence_id: int) -> str:
        """Generate a unique filename for the audio."""
        # 包含 voice_id 在 hash 中，这样换声音会生成新文件
        hash_input = f"{text}_{self.voice_id}"
        text_hash = hashlib.md5(hash_input.encode()).hexdigest()[:8]
        return f"ch{chapter_id}_s{sentence_id}_{text_hash}.mp3"
    
    def _get_audio_path(self, filename: str) -> Path:
        """Get full path for audio file."""
        return self.audio_path / filename
    
    def audio_exists(self, filename: str) -> bool:
        """Check if audio file already exists."""
        return self._get_audio_path(filename).exists()
    
    async def generate_audio(
        self, 
        text: str, 
        chapter_id: int, 
        sentence_id: int,
        force_regenerate: bool = False
    ) -> str:
        """
        Generate audio for text using ElevenLabs API.
        Returns the filename of the generated audio.
        """
        # 每次生成前重新加载配置，确保使用最新声音
        self._load_config()
        
        filename = self._get_audio_filename(text, chapter_id, sentence_id)
        filepath = self._get_audio_path(filename)
        
        # Return cached audio if exists
        if not force_regenerate and filepath.exists():
            return filename
        
        if not self.api_key:
            raise ValueError("ElevenLabs API key not configured")
        
        print(f"[TTS] Generating audio with voice_id={self.voice_id}")
        
        # Make API request
        url = f"{self.BASE_URL}/text-to-speech/{self.voice_id}"
        
        headers = {
            "Accept": "audio/mpeg",
            "Content-Type": "application/json",
            "xi-api-key": self.api_key
        }
        
        data = {
            "text": text,
            "model_id": self.model_id,
            "voice_settings": {
                "stability": 0.5,
                "similarity_boost": 0.75,
                "style": 0.0,
                "use_speaker_boost": True
            }
        }
        
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(url, json=data, headers=headers)
            
            if response.status_code != 200:
                error_detail = response.text
                raise Exception(f"ElevenLabs API error: {response.status_code} - {error_detail}")
            
            # Save audio file
            with open(filepath, "wb") as f:
                f.write(response.content)
        
        return filename
    
    async def generate_audio_bytes(self, text: str) -> bytes:
        """
        Generate audio for text and return as bytes (without saving to file).
        Used for dynamic content like grammar expansion examples.
        复用 generate_audio_bytes_with_voice 以获得重试和错误日志功能
        """
        self._load_config()
        return await self.generate_audio_bytes_with_voice(text, self.voice_id)

    async def get_voices(self, include_premade: bool = False) -> list:
        """Get list of available voices.

        Args:
            include_premade: 是否包含 ElevenLabs 官方预设声音，默认 False 只显示用户自己的声音
        """
        if not self.api_key:
            return []

        url = f"{self.BASE_URL}/voices"
        headers = {"xi-api-key": self.api_key}

        async with httpx.AsyncClient() as client:
            response = await client.get(url, headers=headers)

            if response.status_code != 200:
                return []

            data = response.json()
            voices = []
            for v in data.get("voices", []):
                category = v.get("category", "")
                sharing = v.get("sharing")  # 社区声音有 sharing 信息
                print(f"[TTS] Voice: {v['name']}, category={category}, sharing={sharing is not None}")

                # 只保留有 sharing 信息的声音（从 Voice Library 添加的社区声音）
                if not include_premade:
                    # 社区声音有 sharing 字段
                    if sharing is None:
                        continue

                voices.append({
                    "voice_id": v["voice_id"],
                    "name": v["name"],
                    "category": category,
                    "labels": v.get("labels", {}),
                    "preview_url": v.get("preview_url", "")
                })
            return voices
    
    async def test_connection(self) -> dict:
        """测试API连接"""
        if not self.api_key:
            return {"success": False, "error": "API Key 未配置"}
        
        try:
            voices = await self.get_voices()
            if voices:
                return {"success": True, "voice_count": len(voices)}
            else:
                return {"success": False, "error": "无法获取声音列表，请检查API Key"}
        except Exception as e:
            return {"success": False, "error": str(e)}


# Singleton instance
tts_service = ElevenLabsService()
