from sqlalchemy import Column, Integer, String, Text, Boolean, DateTime, ForeignKey, JSON
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from .database import Base


class User(Base):
    __tablename__ = "users"
    
    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(50), nullable=False)
    password = Column(String(100), nullable=False, default="1234")  # 简单密码
    avatar = Column(String(10), default="👤")  # Emoji avatar
    role = Column(String(20), default="learner")  # parent / learner
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationships
    progress = relationship("Progress", back_populates="user")
    vocabulary = relationship("Vocabulary", back_populates="user")


class Book(Base):
    __tablename__ = "books"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(200), nullable=False)
    title_cn = Column(String(200))  # 中文书名
    author = Column(String(100))
    description = Column(Text)  # 书籍简介

    # 封面系统
    cover_emoji = Column(String(10), default="📖")  # Emoji fallback
    cover_image = Column(String(300))  # 封面图片路径
    cover_color = Column(String(20), default="#0f3460")  # 主题色

    # 排序
    sort_order = Column(Integer, default=0)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    # Relationships
    chapters = relationship("Chapter", back_populates="book", order_by="Chapter.number")


class Chapter(Base):
    __tablename__ = "chapters"

    id = Column(Integer, primary_key=True, index=True)
    book_id = Column(Integer, ForeignKey("books.id"), nullable=False)
    number = Column(Integer, nullable=False)
    title = Column(String(200), nullable=False)
    title_cn = Column(String(200))  # 中文标题
    description = Column(Text)  # 章节简介
    original_text = Column(Text)  # 原文内容

    # 封面
    cover_image = Column(String(300))  # 章节封面图片

    # 状态
    import_status = Column(String(20), default="pending")  # pending / partial / complete
    sentence_count = Column(Integer, default=0)  # 已导入句子数
    audio_ready = Column(Boolean, default=False)  # 音频是否审核完成，对孩子可见
    source_audio_filename = Column(String(300))  # 原始章节音频文件

    # 发布状态
    published = Column(Boolean, default=False)  # 是否已上架发布
    published_at = Column(DateTime(timezone=True))  # 发布时间

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    
    # Relationships
    book = relationship("Book", back_populates="chapters")
    sentences = relationship("Sentence", back_populates="chapter", order_by="Sentence.order_index")


class Sentence(Base):
    __tablename__ = "sentences"

    id = Column(Integer, primary_key=True, index=True)
    chapter_id = Column(Integer, ForeignKey("chapters.id"), nullable=False)
    paragraph_num = Column(Integer, nullable=False)  # P01, P02...
    sentence_num = Column(Integer, nullable=False)   # Within paragraph
    order_index = Column(Integer, nullable=False)    # Global order in chapter

    original_text = Column(Text, nullable=False)
    translation = Column(Text)
    grammar_analysis = Column(JSON)  # Structured grammar data
    vocabulary = Column(JSON)        # Word list with definitions

    # 内容类型标记：normal | song | letter | poem | list
    content_type = Column(String(20), default="normal")
    
    # 多版本音频支持
    audio_slice_filename = Column(String(200))      # 本地 Whisper 切割
    audio_slice_dg_filename = Column(String(200))   # Deepgram 切割
    audio_manual_filename = Column(String(200))     # 精细手工切割
    audio_tts_filename = Column(String(200))        # TTS 版音频
    audio_source = Column(String(20))               # 当前使用版本: 'slice' / 'slice_dg' / 'manual' / 'tts'
    
    # 兼容旧字段（逐步废弃）
    audio_filename = Column(String(200))  # Generated audio file
    audio_generated = Column(Boolean, default=False)

    # 音频审核状态
    audio_issue = Column(Boolean, default=False)  # 是否有音频问题需要修正
    audio_issue_note = Column(String(500))  # 问题说明
    
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationships
    chapter = relationship("Chapter", back_populates="sentences")
    progress = relationship("Progress", back_populates="sentence")


class Progress(Base):
    __tablename__ = "progress"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    sentence_id = Column(Integer, ForeignKey("sentences.id"), nullable=False)
    
    listened = Column(Boolean, default=False)
    listen_count = Column(Integer, default=0)
    mastered = Column(Boolean, default=False)
    last_played_at = Column(DateTime(timezone=True))
    
    # Relationships
    user = relationship("User", back_populates="progress")
    sentence = relationship("Sentence", back_populates="progress")


class Vocabulary(Base):
    __tablename__ = "vocabulary"
    
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    
    word = Column(String(100), nullable=False)
    pronunciation = Column(String(100))  # IPA
    part_of_speech = Column(String(20))
    definition = Column(Text)
    example_sentences = Column(JSON)  # List of sentence IDs
    
    mastered = Column(Boolean, default=False)
    review_count = Column(Integer, default=0)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationships
    user = relationship("User", back_populates="vocabulary")


class SegmentTask(Base):
    """AI分句任务 - 用于跟踪异步分句进度"""
    __tablename__ = "segment_tasks"

    id = Column(Integer, primary_key=True, index=True)
    book_id = Column(Integer, ForeignKey("books.id"), nullable=False)
    chapter_num = Column(Integer, nullable=False)

    # 任务状态: pending / running / completed / failed / cancelled
    status = Column(String(20), default="pending")

    # 进度信息
    total_paragraphs = Column(Integer, default=0)
    processed_paragraphs = Column(Integer, default=0)
    total_sentences = Column(Integer, default=0)
    warning_count = Column(Integer, default=0)

    # 日志和结果
    logs = Column(JSON, default=list)  # [{time, message, type}, ...]
    result = Column(JSON)  # 最终分句结果
    error_message = Column(Text)

    # 时间戳
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    started_at = Column(DateTime(timezone=True))
    completed_at = Column(DateTime(timezone=True))


class AnalysisTask(Base):
    """分析生成任务 - 用于 DeepSeek 分析内容的队列任务"""
    __tablename__ = "analysis_tasks"

    id = Column(Integer, primary_key=True, index=True)
    book_id = Column(Integer, ForeignKey("books.id"), nullable=False)
    chapter_num = Column(Integer, nullable=False)
    prompt_id = Column(Integer, ForeignKey("prompt_templates.id"))  # 使用的 Prompt 模板

    # 任务状态: pending / running / completed / failed / cancelled
    status = Column(String(20), default="pending")

    # 输入数据：分句结果
    segment_data = Column(JSON)  # 来自 segment.html 的分句数据

    # 进度信息
    total_sentences = Column(Integer, default=0)
    processed_sentences = Column(Integer, default=0)

    # 日志和结果
    logs = Column(JSON, default=list)  # [{time, message, type}, ...]
    result_summary = Column(JSON)  # {success_count, error_count, ...}
    error_message = Column(Text)

    # 时间戳
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    started_at = Column(DateTime(timezone=True))
    completed_at = Column(DateTime(timezone=True))

    # Relationships
    results = relationship("AnalysisResult", back_populates="task", cascade="all, delete-orphan")


class AnalysisResult(Base):
    """分析结果 - 存储每个句子的 DeepSeek 分析结果"""
    __tablename__ = "analysis_results"

    id = Column(Integer, primary_key=True, index=True)
    task_id = Column(Integer, ForeignKey("analysis_tasks.id"), nullable=False)

    # 句子定位
    paragraph_num = Column(Integer, nullable=False)
    sentence_num = Column(Integer, nullable=False)
    original_text = Column(Text, nullable=False)
    content_type = Column(String(20), default="normal")  # normal | song | letter | poem | list

    # 分析结果
    raw_response = Column(Text)  # DeepSeek 返回的原始响应
    translation = Column(Text)  # 提取的翻译
    grammar_data = Column(JSON)  # 提取的语法分析 [{type, target, note}, ...]
    vocabulary_data = Column(JSON)  # 提取的词汇 [{word, ipa, pos, level, tags, def}, ...]

    # 状态
    status = Column(String(20), default="pending")  # pending / completed / failed
    error_message = Column(Text)

    # 时间戳
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    task = relationship("AnalysisTask", back_populates="results")


class PromptTemplate(Base):
    """Prompt 模板 - 用于 DeepSeek 内容分析"""
    __tablename__ = "prompt_templates"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)  # 模板名称
    description = Column(Text)  # 模板描述
    prompt_text = Column(Text, nullable=False)  # Prompt 内容

    # 输出格式说明（用于前端展示）
    output_format = Column(JSON)  # {"translation": true, "grammar": true, "vocabulary": true}

    # 状态
    is_active = Column(Boolean, default=True)  # 是否启用
    is_default = Column(Boolean, default=False)  # 是否为默认模板

    # 时间戳
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
