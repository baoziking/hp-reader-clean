"""
语法拓展学习 API
使用 DeepSeek API 根据语法点生成 FCE 水平的例句
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List, Optional
import httpx
import json

from ..config import get_settings

router = APIRouter(prefix="/grammar", tags=["grammar"])

settings = get_settings()


class GrammarExpandRequest(BaseModel):
    """语法拓展请求"""
    grammar_type: str  # 语法类型，如 "介词短语"
    grammar_target: str  # 语法目标，如 "of number four, Privet Drive"
    original_sentence: Optional[str] = None  # 原句（可选，提供上下文）


class ExampleSentence(BaseModel):
    """例句"""
    english: str  # 英文句子
    chinese: str  # 中文翻译
    level: str  # 难度等级 B1/B2/C1
    highlight: str  # 高亮的语法部分


class GrammarExpandResponse(BaseModel):
    """语法拓展响应"""
    grammar_type: str
    grammar_target: str
    explanation: str  # 语法点简要说明
    sentences: List[ExampleSentence]


@router.post("/expand", response_model=GrammarExpandResponse)
async def expand_grammar(request: GrammarExpandRequest):
    """
    根据语法点生成拓展例句

    - 使用 DeepSeek API 实时生成
    - 生成 5 个不同难度的例句 (B1, B2, C1)
    - 例句符合 FCE 考试水平
    """

    if not settings.ai_segment_api_key:
        raise HTTPException(status_code=500, detail="AI API key not configured")

    # 构建 prompt
    prompt = f"""你是一位专业的英语教师，专门帮助学生准备 FCE (First Certificate in English) 考试。

学生正在学习以下语法点：
- 语法类型: {request.grammar_type}
- 语法示例: {request.grammar_target}
{f'- 原句上下文: {request.original_sentence}' if request.original_sentence else ''}

请完成以下任务：

1. 用1-2句话简要解释这个语法点的用法和含义

2. 造5个使用相同语法结构的例句，要求：
   - 难度分布：1个B1级别，2个B2级别，2个C1级别
   - 主题多样：可涉及日常生活、学校、工作、旅行、科技等
   - 符合FCE考试风格
   - 每个句子都要标注难度级别

请严格按照以下 JSON 格式回复（不要包含其他内容）：
{{
    "explanation": "语法点的简要说明",
    "sentences": [
        {{
            "english": "英文例句",
            "chinese": "中文翻译",
            "level": "B1",
            "highlight": "句中使用该语法的部分"
        }},
        {{
            "english": "英文例句",
            "chinese": "中文翻译",
            "level": "B2",
            "highlight": "句中使用该语法的部分"
        }}
    ]
}}"""

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{settings.ai_segment_base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.ai_segment_api_key}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": settings.ai_segment_model,
                    "messages": [
                        {"role": "user", "content": prompt}
                    ],
                    "temperature": 0.7,
                    "max_tokens": 2000
                }
            )

            if response.status_code != 200:
                raise HTTPException(
                    status_code=response.status_code,
                    detail=f"AI API error: {response.text}"
                )

            data = response.json()
            content = data["choices"][0]["message"]["content"]

            # 解析 JSON 响应
            # 尝试提取 JSON 部分（可能包含 markdown 代码块）
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0]
            elif "```" in content:
                content = content.split("```")[1].split("```")[0]

            result = json.loads(content.strip())

            return GrammarExpandResponse(
                grammar_type=request.grammar_type,
                grammar_target=request.grammar_target,
                explanation=result.get("explanation", ""),
                sentences=[
                    ExampleSentence(
                        english=s.get("english", ""),
                        chinese=s.get("chinese", ""),
                        level=s.get("level", "B2"),
                        highlight=s.get("highlight", "")
                    )
                    for s in result.get("sentences", [])
                ]
            )

    except json.JSONDecodeError as e:
        raise HTTPException(status_code=500, detail=f"Failed to parse AI response: {str(e)}")
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="AI API timeout")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error: {str(e)}")
