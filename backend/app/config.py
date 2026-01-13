from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # Database
    database_url: str = "postgresql://hpreader:hpreader123@localhost:5432/hpreader"
    
    # ElevenLabs TTS
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = "pNInz6obpgDQGcFmaJgB"  # Adam - British male
    elevenlabs_model_id: str = "eleven_multilingual_v2"
    
    # Audio storage
    audio_path: str = "/app/data/audio"
    
    # Content path
    content_path: str = "/app/content"
    
    # AI Segment API (DeepSeek / OpenAI compatible)
    ai_segment_api_key: str = ""
    ai_segment_base_url: str = "https://api.deepseek.com"
    ai_segment_model: str = "deepseek-chat"
    ai_segment_temperature: float = 0.7
    ai_segment_max_tokens: int = 8192
    
    class Config:
        env_file = ".env"


@lru_cache()
def get_settings():
    return Settings()
