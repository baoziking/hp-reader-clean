from pydantic import BaseModel
from typing import Optional, List, Any
from datetime import datetime


# User schemas
class UserBase(BaseModel):
    name: str
    avatar: str = "👤"
    role: str = "learner"


class UserCreate(UserBase):
    pass


class User(UserBase):
    id: int
    created_at: datetime
    
    class Config:
        from_attributes = True


# Book schemas
class BookBase(BaseModel):
    title: str
    title_cn: Optional[str] = None
    author: Optional[str] = None
    description: Optional[str] = None
    cover_emoji: str = "📖"
    cover_image: Optional[str] = None
    cover_color: str = "#0f3460"
    sort_order: int = 0


class BookCreate(BaseModel):
    title: str
    title_cn: Optional[str] = None
    author: Optional[str] = None
    description: Optional[str] = None
    cover_emoji: str = "📖"


class BookUpdate(BaseModel):
    title: Optional[str] = None
    title_cn: Optional[str] = None
    author: Optional[str] = None
    description: Optional[str] = None
    cover_emoji: Optional[str] = None
    cover_image: Optional[str] = None
    cover_color: Optional[str] = None
    sort_order: Optional[int] = None


class Book(BookBase):
    id: int
    created_at: datetime
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class BookWithChapters(Book):
    chapters: List["ChapterBrief"] = []


# Chapter schemas
class ChapterBase(BaseModel):
    number: int
    title: str
    title_cn: Optional[str] = None
    description: Optional[str] = None


class ChapterCreate(ChapterBase):
    book_id: int


class ChapterUpdate(BaseModel):
    title: Optional[str] = None
    title_cn: Optional[str] = None
    description: Optional[str] = None
    cover_image: Optional[str] = None


class ChapterBrief(BaseModel):
    id: int
    number: int
    title: str
    title_cn: Optional[str] = None
    cover_image: Optional[str] = None

    class Config:
        from_attributes = True


class Chapter(ChapterBase):
    id: int
    book_id: int
    cover_image: Optional[str] = None
    import_status: str = "pending"
    sentence_count: int = 0
    audio_ready: bool = False
    published: bool = False
    published_at: Optional[datetime] = None
    created_at: datetime

    class Config:
        from_attributes = True


# Sentence schemas
class SentenceBase(BaseModel):
    paragraph_num: int
    sentence_num: int
    original_text: str
    translation: Optional[str] = None
    grammar_analysis: Optional[Any] = None
    vocabulary: Optional[Any] = None
    content_type: Optional[str] = "normal"  # normal | song | letter | poem | list


class SentenceCreate(SentenceBase):
    chapter_id: int
    order_index: int


class Sentence(SentenceBase):
    id: int
    chapter_id: int
    order_index: int
    audio_filename: Optional[str] = None
    audio_generated: bool = False
    # 多版本音频支持
    audio_slice_filename: Optional[str] = None
    audio_slice_dg_filename: Optional[str] = None
    audio_manual_filename: Optional[str] = None
    audio_tts_filename: Optional[str] = None
    audio_source: Optional[str] = None  # 'slice' / 'slice_dg' / 'manual' / 'tts'
    # 音频审核状态
    audio_issue: bool = False
    audio_issue_note: Optional[str] = None

    class Config:
        from_attributes = True


class SentenceWithProgress(Sentence):
    listened: bool = False
    listen_count: int = 0
    mastered: bool = False


# Progress schemas
class ProgressUpdate(BaseModel):
    listened: Optional[bool] = None
    mastered: Optional[bool] = None


class Progress(BaseModel):
    id: int
    user_id: int
    sentence_id: int
    listened: bool
    listen_count: int
    mastered: bool
    last_played_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True


# Vocabulary schemas
class VocabularyBase(BaseModel):
    word: str
    pronunciation: Optional[str] = None
    part_of_speech: Optional[str] = None
    definition: Optional[str] = None


class VocabularyCreate(VocabularyBase):
    pass


class Vocabulary(VocabularyBase):
    id: int
    user_id: int
    mastered: bool
    review_count: int
    example_sentences: Optional[List[int]] = None
    created_at: datetime
    
    class Config:
        from_attributes = True


# Chapter with sentences for learning view
class ChapterLearning(Chapter):
    book_title: str
    sentences: List[SentenceWithProgress] = []
    total_sentences: int = 0
    listened_count: int = 0
    mastered_count: int = 0


# AnalysisTask schemas
class AnalysisTaskCreate(BaseModel):
    book_id: int
    chapter_num: int
    segment_data: Any  # 分句数据
    prompt_id: Optional[int] = None  # 使用的 Prompt 模板


class AnalysisTaskUpdate(BaseModel):
    status: Optional[str] = None
    processed_sentences: Optional[int] = None
    logs: Optional[List[Any]] = None
    result_summary: Optional[Any] = None
    error_message: Optional[str] = None


class AnalysisTask(BaseModel):
    id: int
    book_id: int
    chapter_num: int
    prompt_id: Optional[int] = None
    status: str = "pending"
    segment_data: Optional[Any] = None
    total_sentences: int = 0
    processed_sentences: int = 0
    logs: Optional[List[Any]] = None
    result_summary: Optional[Any] = None
    error_message: Optional[str] = None
    created_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# AnalysisResult schemas
class AnalysisResultBase(BaseModel):
    paragraph_num: int
    sentence_num: int
    original_text: str
    content_type: Optional[str] = "normal"  # normal | song | letter | poem | list
    raw_response: Optional[str] = None
    translation: Optional[str] = None
    grammar_data: Optional[List[Any]] = None
    vocabulary_data: Optional[List[Any]] = None
    status: str = "pending"
    error_message: Optional[str] = None


class AnalysisResult(AnalysisResultBase):
    id: int
    task_id: int
    created_at: datetime

    class Config:
        from_attributes = True


class AnalysisTaskWithResults(AnalysisTask):
    results: List[AnalysisResult] = []


# Update forward references
BookWithChapters.model_rebuild()
