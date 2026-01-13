# CLAUDE.md - HP Reader Clean 分支

> **重要**: 这是 Clean 分支（基于 DeepSeek 代码，重构 AI Prompt），部署到 **Unraid 36/37 环境**。
>
> **禁止操作**: 不要向 34/35、32/33 或 38/39 环境部署任何代码！

本文档为 Claude Code 提供项目上下文，帮助 AI 理解代码库并进行有效协作。

## 项目概述

HP Reader Clean 是基于 hp-reader-deepseek 的重构版本，保留全部功能代码，仅重构三个 AI Prompt：

1. **AI 分句 Prompt** - 采用 C+D 策略（Combine + Threshold）
2. **整章分析 Prompt** - 采用四层递进法（主干→从句→特殊语法→修辞）
3. **例句生成 Prompt** - 保留 V3 版本（FCE 标准）

主要功能：
- 逐句 TTS 朗读（ElevenLabs 英式男声）
- 翻译显示/隐藏
- 语法分析（DeepSeek AI 驱动，层次化分析）
- 生词收集
- 多用户学习进度追踪
- 有声书音频切割与审核
- AI 分句校对（C+D 策略）
- 分析内容精修系统

## 技术栈

| 组件 | 技术 |
|------|------|
| 后端 | FastAPI 0.109 + SQLAlchemy 2.0 |
| 数据库 | PostgreSQL 15 (Alpine) |
| 前端 | 原生 HTML/CSS/JS（静态文件） |
| TTS | ElevenLabs API |
| AI 分析 | DeepSeek API (OpenAI 兼容) |
| 部署 | Docker Compose (Unraid) |

## 项目结构

```
hp-reader-clean/
├── docker-compose.unraid-clean.yml   # Docker 编排 (唯一部署配置)
├── .env.example              # 环境变量模板
├── .env                      # 实际配置 (已 gitignore)
├── README.md                 # 用户文档
├── CLAUDE.md                 # AI 协作文档
│
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   └── app/
│       ├── main.py         # FastAPI 入口，路由注册，静态文件服务
│       ├── config.py       # Pydantic Settings 配置
│       ├── database.py     # SQLAlchemy 引擎和会话
│       ├── models.py       # ORM 模型
│       ├── schemas.py      # Pydantic 请求/响应模型
│       ├── markdown_parser.py    # Markdown 解析器
│       ├── sentence_splitter.py  # 句子分割逻辑
│       ├── warning_detector.py   # 分句警告检测
│       │
│       ├── routers/
│       │   ├── admin.py          # 管理后台 API (含 AI 分句 Prompt)
│       │   ├── analysis.py       # 分析内容精修 API
│       │   ├── audio_review.py   # 音频审核 API
│       │   ├── audio_slicer.py   # 音频切割 API
│       │   ├── audio_slicer_router.py  # 音频切割路由
│       │   ├── books.py          # 书籍/章节 CRUD
│       │   ├── content.py        # 句子内容 API
│       │   ├── import_content.py # 分析内容导入
│       │   ├── progress.py       # 用户进度 API
│       │   ├── prompts.py        # Prompt 模板管理 (含整章分析 Prompt)
│       │   ├── tts.py            # TTS 生成 API
│       │   ├── users.py          # 用户管理 API
│       │   └── vocabulary.py     # 生词本 API
│       │
│       └── services/
│           ├── audio_slicer.py   # 音频切割服务
│           └── elevenlabs.py     # ElevenLabs TTS 服务
│
├── frontend/
│   └── src/
│       ├── index.html          # 主阅读界面
│       ├── checker.html        # 分析内容精修检查器
│       ├── segment.html        # AI 分句校对
│       ├── settings.html       # 设置页面
│       ├── audio_slicer.html   # 音频切割界面
│       └── audio_review.html   # 音频审核界面
│
├── tools/
│   └── import_content.py   # 命令行内容导入脚本
│
├── docs/
│   └── session_*.md        # 会话记录
│
└── data/                   # 运行时数据 (已 gitignore)
    ├── audio/              # 生成的音频文件
    └── postgres/           # PostgreSQL 数据文件
```

## 唯一部署环境：Unraid Clean (36/37)

| 配置项 | 值 |
|--------|-----|
| 配置文件 | `docker-compose.unraid-clean.yml` |
| 数据目录 | `/mnt/user/appdata/hp-reader-clean/` |
| 网络 | `br0` (外部) |
| **服务器 IP** | **192.168.99.36:8000** |
| **数据库 IP** | **192.168.99.37:5432** |
| 容器名 | `hp-reader-server-clean`, `hp-reader-db-clean` |

## 远程连接

```bash
# 连接 Unraid (root 权限)
ssh unraid
```

## 部署命令

```bash
# ========== 代码同步 (本地 → Unraid) ==========
rsync -avz --delete \
  --exclude='.git' \
  --exclude='data' \
  --exclude='__pycache__' \
  --exclude='.env' \
  /Users/duoduo/Documents/hp-reader-clean/ \
  unraid:/mnt/user/appdata/hp-reader-clean/

# ========== Unraid 部署 ==========
# SSH 连接
ssh unraid

# 进入项目目录
cd /mnt/user/appdata/hp-reader-clean

# 启动服务
docker-compose -f docker-compose.unraid-clean.yml up -d

# 查看日志
docker logs hp-reader-server-clean -f

# 重启服务
docker-compose -f docker-compose.unraid-clean.yml restart hp-reader

# 停止服务
docker-compose -f docker-compose.unraid-clean.yml down

# 进入容器
docker exec -it hp-reader-server-clean bash
```

## 环境变量

```bash
# DeepSeek AI (必填)
AI_SEGMENT_API_KEY=sk-xxx
AI_SEGMENT_BASE_URL=https://api.deepseek.com
AI_SEGMENT_MODEL=deepseek-chat
AI_SEGMENT_TEMPERATURE=0.7
AI_SEGMENT_MAX_TOKENS=8192

# ElevenLabs TTS
ELEVENLABS_API_KEY=         # 必填
ELEVENLABS_VOICE_ID=        # 默认: pNInz6obpgDQGcFmaJgB (Adam)

# 数据库 (固定 37)
DATABASE_URL=postgresql://hpreader:hpreader123@192.168.99.37:5432/hpreader

# 存储路径
AUDIO_PATH=/app/data/audio
```

## 重构的 AI Prompt

### 1. AI 分句 Prompt（C+D 策略）

**文件**: `backend/app/routers/admin.py` → `_build_ai_segment_prompt()`

**C (Combine) 策略**：
- 合并连续简单对话（同一说话者）
- 合并动作序列（无复杂语法）
- 合并短描写段落（<15词）

**D (Threshold) 策略**：
- 从句结构 → 单独保留
- 分词结构 → 单独保留
- 特殊语法（倒装/强调/虚拟）→ 单独保留
- 长度 >20 词 → 单独保留
- B2+ 词汇 → 单独保留

### 2. 整章分析 Prompt（四层递进法）

**文件**: `backend/app/routers/prompts.py` → `DEFAULT_PROMPT`

**分析层次**：
1. **第一层**：句子主干（必须）- S+V+O/C
2. **第二层**：从句与修饰成分（必须）- 定语/状语/名词性从句
3. **第三层**：特殊语法点（如有）- 倒装/强调/虚拟/省略
4. **第四层**：修辞与叙事技巧（如有）- 比喻/对比/氛围

**词汇选择优先级**：
B2-C1 高级词汇 > 习语短语 > 一词多义 > 文化负载词 > B1 基础词

### 3. 例句生成 Prompt（V3 版本）

**文件**: `backend/app/routers/analysis.py` → `generate_vocab_examples_ai()`

保留现有 V3 版本，FCE 标准：
- 词数：15-35 词
- 语法：从句/分词/倒装/虚拟语气
- 情境：人物姓名 + 地点 + 动机 + 情感反应
- 话题：FCE 17 大话题

## API 路由结构

所有 API 路由前缀: `/api`

| 路由 | 功能 |
|------|------|
| `/api/users/` | 用户管理 |
| `/api/books/` | 书籍/章节 CRUD |
| `/api/content/` | 句子内容查询 |
| `/api/progress/` | 学习进度 |
| `/api/tts/` | TTS 生成 |
| `/api/vocabulary/` | 生词本 |
| `/api/import/` | 内容导入 |
| `/api/admin/` | 管理后台 |
| `/api/analysis/` | 分析内容精修 |
| `/api/prompts/` | Prompt 模板管理 |
| `/api/audio-slicer/` | 音频切割 |
| `/api/audio-review/` | 音频审核 |
| `/api/audio/` | 静态音频文件服务 |

## 页面路由

| 路径 | 页面 |
|------|------|
| `/` | 主阅读界面 |
| `/admin` | 管理后台首页 |
| `/admin/originals` | 原文管理 |
| `/admin/import` | 分析导入 |
| `/admin/checker` | 分析精修检查器 |
| `/admin/segment` | AI 分句（C+D 策略） |
| `/admin/settings` | 设置 |
| `/admin/audio-slicer` | 音频切割 |
| `/admin/audio-review` | 音频审核 |

## 数据同步策略

> **重要原则**：
> - **主分支 34/35 → Clean 36/37**：允许。可以从主分支同步基础数据
> - **Clean 36/37 → 主分支**：禁止。Clean 分支数据不回流

### 从主分支同步数据

```bash
# 导出主分支数据库
ssh unraid "docker exec hp-reader-db-test pg_dump -U hpreader -d hpreader" > backup.sql

# 导入到 Clean 环境
cat backup.sql | ssh unraid "docker exec -i hp-reader-db-clean psql -U hpreader -d hpreader"

# 同步音频文件
ssh unraid 'tar -czf - -C /mnt/user/appdata/hp-reader/data audio' | \
  ssh unraid 'tar -xzf - -C /mnt/user/appdata/hp-reader-clean/data/'
```

## 编码规范

- Python: 遵循 PEP 8
- 使用 Pydantic 进行数据验证
- 使用 SQLAlchemy ORM（非原生 SQL）
- 前端使用原生 JS，无框架依赖
- 中文注释用于业务逻辑说明

## 注意事项

1. **环境隔离**: 本项目只操作 36/37 环境，绝不操作其他环境
2. **敏感信息**: `.env` 包含 API Keys，绝不能提交
3. **数据目录**: `data/` 包含 PostgreSQL 数据和音频，已 gitignore
4. **默认用户**: Parent (parent123) 和 Kid (kid123)
5. **Git 仓库**: 这是全新的 Git 仓库，与 hp-reader-deepseek 完全独立
