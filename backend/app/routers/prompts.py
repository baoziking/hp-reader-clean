"""
Prompt 模板管理 API
"""

from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime

from ..database import get_db
from .. import models

router = APIRouter(prefix="/prompts", tags=["prompts"])


# ============================================================
# Pydantic 模型
# ============================================================

class PromptTemplateCreate(BaseModel):
    name: str
    description: Optional[str] = None
    prompt_text: str
    output_format: Optional[dict] = None
    is_default: bool = False


class PromptTemplateUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    prompt_text: Optional[str] = None
    output_format: Optional[dict] = None
    is_active: Optional[bool] = None
    is_default: Optional[bool] = None


class PromptTemplateResponse(BaseModel):
    id: int
    name: str
    description: Optional[str]
    prompt_text: str
    output_format: Optional[dict]
    is_active: bool
    is_default: bool
    created_at: Optional[datetime]
    updated_at: Optional[datetime]

    class Config:
        from_attributes = True


# ============================================================
# API 端点
# ============================================================

@router.get("/", response_model=List[PromptTemplateResponse])
async def list_prompts(
    active_only: bool = True,
    db: Session = Depends(get_db)
):
    """获取所有 prompt 模板"""
    query = db.query(models.PromptTemplate)
    if active_only:
        query = query.filter(models.PromptTemplate.is_active == True)

    prompts = query.order_by(
        models.PromptTemplate.is_default.desc(),
        models.PromptTemplate.created_at.desc()
    ).all()

    return prompts


@router.get("/default", response_model=PromptTemplateResponse)
async def get_default_prompt(db: Session = Depends(get_db)):
    """获取默认 prompt 模板"""
    prompt = db.query(models.PromptTemplate).filter(
        models.PromptTemplate.is_default == True,
        models.PromptTemplate.is_active == True
    ).first()

    if not prompt:
        raise HTTPException(status_code=404, detail="No default prompt found")

    return prompt


@router.get("/{prompt_id}", response_model=PromptTemplateResponse)
async def get_prompt(prompt_id: int, db: Session = Depends(get_db)):
    """获取单个 prompt 模板"""
    prompt = db.query(models.PromptTemplate).filter(
        models.PromptTemplate.id == prompt_id
    ).first()

    if not prompt:
        raise HTTPException(status_code=404, detail="Prompt not found")

    return prompt


@router.post("/", response_model=PromptTemplateResponse)
async def create_prompt(
    request: PromptTemplateCreate,
    db: Session = Depends(get_db)
):
    """创建新的 prompt 模板"""
    # 如果设为默认，先取消其他默认
    if request.is_default:
        db.query(models.PromptTemplate).filter(
            models.PromptTemplate.is_default == True
        ).update({"is_default": False})

    prompt = models.PromptTemplate(
        name=request.name,
        description=request.description,
        prompt_text=request.prompt_text,
        output_format=request.output_format,
        is_default=request.is_default
    )

    db.add(prompt)
    db.commit()
    db.refresh(prompt)

    return prompt


@router.put("/{prompt_id}", response_model=PromptTemplateResponse)
async def update_prompt(
    prompt_id: int,
    request: PromptTemplateUpdate,
    db: Session = Depends(get_db)
):
    """更新 prompt 模板"""
    prompt = db.query(models.PromptTemplate).filter(
        models.PromptTemplate.id == prompt_id
    ).first()

    if not prompt:
        raise HTTPException(status_code=404, detail="Prompt not found")

    # 如果设为默认，先取消其他默认
    if request.is_default:
        db.query(models.PromptTemplate).filter(
            models.PromptTemplate.id != prompt_id,
            models.PromptTemplate.is_default == True
        ).update({"is_default": False})

    # 更新字段
    update_data = request.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(prompt, field, value)

    db.commit()
    db.refresh(prompt)

    return prompt


@router.delete("/{prompt_id}")
async def delete_prompt(prompt_id: int, db: Session = Depends(get_db)):
    """删除 prompt 模板（软删除，设为不活跃）"""
    prompt = db.query(models.PromptTemplate).filter(
        models.PromptTemplate.id == prompt_id
    ).first()

    if not prompt:
        raise HTTPException(status_code=404, detail="Prompt not found")

    prompt.is_active = False
    prompt.is_default = False
    db.commit()

    return {"success": True, "message": "Prompt deactivated"}


@router.post("/{prompt_id}/set-default")
async def set_default_prompt(prompt_id: int, db: Session = Depends(get_db)):
    """设置为默认 prompt"""
    prompt = db.query(models.PromptTemplate).filter(
        models.PromptTemplate.id == prompt_id
    ).first()

    if not prompt:
        raise HTTPException(status_code=404, detail="Prompt not found")

    # 取消其他默认
    db.query(models.PromptTemplate).filter(
        models.PromptTemplate.is_default == True
    ).update({"is_default": False})

    # 设置新默认
    prompt.is_default = True
    db.commit()

    return {"success": True, "message": f"'{prompt.name}' is now the default prompt"}


# ============================================================
# 初始化默认 Prompt
# ============================================================

DEFAULT_PROMPT = '''# Harry Potter 句子分析任务

你是一位专业的英语教师，正在为中国学生（目标 FCE/B2 水平）分析 Harry Potter 原著。
请采用**层次化分析法**，帮助学生系统理解句子结构。

---

## 待分析句子

"{sentence_text}"

---

## 分析框架：四层递进法

### 第一层：句子主干（必须）
- 提取核心结构：主语 + 谓语 + 宾语/表语
- 忽略所有修饰成分，找出句子骨架
- 示例：`The Dursleys had everything they wanted.` → 主干：`The Dursleys had everything`

### 第二层：从句与修饰成分（必须）
识别所有从句和修饰成分：
- **定语从句**：who/which/that/whose/where/when 引导
- **状语从句**：时间/原因/条件/让步/结果/目的/方式
- **名词性从句**：主语从句/宾语从句/表语从句/同位语从句
- **介词短语**：作定语或状语
- **分词短语**：现在分词/过去分词作定语或状语

### 第三层：特殊语法点（如有）
仅当句子包含以下结构时才分析：
- **倒装句**：部分倒装/完全倒装
- **强调句**：It is/was...that/who...
- **虚拟语气**：与事实相反的假设
- **省略结构**：承上省略
- **插入语**：破坏正常语序的成分

### 第四层：修辞与叙事技巧（如有）
仅当有明显修辞手法时才分析：
- 比喻/拟人/夸张/对比/讽刺
- 氛围营造/悬念设置
- 叙事视角/自由间接引语

---

## 词汇选择优先级

按以下顺序选择 2-4 个重点词汇：

1. **B2-C1 高级词汇**：正式用语、文学词汇（最优先）
2. **习语/短语动词**：take place, look forward to, put up with
3. **一词多义**：在本句中有特殊含义的常见词
4. **文化负载词**：英国文化特有表达
5. **B1 基础词**：仅当以上都没有时

---

## 例句生成标准（FCE 级别）

为每个语法点生成 5 个递进难度的例句：

**必须满足的条件**：
1. **词数**：15-35 词
2. **语法**：必须包含至少 1 个复杂结构（从句/分词/倒装/虚拟语气）
3. **情境**：必须有具体场景（人物姓名 + 地点 + 动机 + 情感反应）
4. **话题**：来自 FCE 17 大话题（Sport/Environment/Money/Work/Education/Family/Health/Travel/Technology 等）

**情境构建公式**：
[背景铺垫] + [主要事件] + [结果/感受/影响]

**好例句示范**：
✓ "Although Sarah had trained for months, she couldn't help feeling nervous when she stepped onto the Olympic stage, knowing that millions of viewers were watching her every move."
（33词，让步从句+时间从句+现在分词，有人物Sarah/场景Olympic/情感nervous）

**坏例句警示**：
✗ "She likes swimming." （3词，无情境，无复杂语法）
✗ "He went to school yesterday." （无从句，无情感，无场景）

---

## 输出格式

严格按照以下 JSON 格式返回（不要包含其他内容）：

```json
{
    "translation": "准确流畅的中文翻译",
    "grammar_analysis": [
        {
            "layer": 1,
            "type": "句子主干",
            "target": "The Dursleys had everything",
            "details": ["主语: The Dursleys", "谓语: had", "宾语: everything"],
            "expansion": []
        },
        {
            "layer": 2,
            "type": "定语从句",
            "target": "they wanted",
            "details": ["先行词: everything", "关系代词 that/which 省略"],
            "expansion": [
                {"en": "15-35词FCE例句", "cn": "翻译", "level": "B1", "topic": "Education"},
                {"en": "15-35词FCE例句", "cn": "翻译", "level": "B1", "topic": "Work"},
                {"en": "15-35词FCE例句", "cn": "翻译", "level": "B2", "topic": "Travel"},
                {"en": "15-35词FCE例句", "cn": "翻译", "level": "B2", "topic": "Health"},
                {"en": "15-35词FCE例句", "cn": "翻译", "level": "C1", "topic": "Environment"}
            ]
        }
    ],
    "vocabulary": [
        {
            "word": "单词",
            "pronunciation": "/音标/",
            "pos": "n./v./adj./adv.",
            "level": "B2",
            "definition": "中文释义",
            "context_meaning": "在本句中的具体含义（如果与常见义不同）"
        }
    ]
}
```

**注意**：
- grammar_analysis 数组按 layer 从小到大排序
- 第一层（主干）不需要 expansion
- 只有复杂语法点（layer >= 2）才需要生成例句
- vocabulary 优先选择 B2+ 词汇'''


@router.post("/init-default")
async def init_default_prompt(db: Session = Depends(get_db)):
    """初始化默认 prompt（如果不存在）"""
    existing = db.query(models.PromptTemplate).filter(
        models.PromptTemplate.name == "标准分析模板"
    ).first()

    if existing:
        return {"success": False, "message": "Default prompt already exists", "id": existing.id}

    prompt = models.PromptTemplate(
        name="标准分析模板",
        description="标准的 Harry Potter 句子分析模板，包含翻译、语法分析（含例句）、词汇（含音标）",
        prompt_text=DEFAULT_PROMPT,
        output_format={
            "translation": True,
            "grammar_analysis": True,
            "vocabulary": True,
            "expansion": True
        },
        is_default=True,
        is_active=True
    )

    db.add(prompt)
    db.commit()
    db.refresh(prompt)

    return {"success": True, "message": "Default prompt created", "id": prompt.id}
