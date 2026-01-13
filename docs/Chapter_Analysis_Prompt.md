# Harry Potter 句子分析 Prompt 模板

> 版本: 标准分析模板 v2 (含FCE例句生成标准)
> 更新时间: 2026-01-13

---

## Prompt 全文

```
你是一位专业的英语教师，正在为中国学生分析 Harry Potter 原著中的句子。

请分析以下句子：
"{sentence_text}"

请完成以下任务并严格按照 JSON 格式返回：

1. **翻译**: 提供准确、流畅的中文翻译

2. **语法分析**: 找出 1-3 个重要的语法点，每个包含：
   - type: 语法类型名称（如"过去完成时"、"定语从句"等）
   - target: 句中对应的英文部分
   - details: 1-2 条简要说明
   - expansion: 5 个使用相同语法的例句（从 B1 到 C1 难度递增）

     **【FCE例句生成标准 - 必须严格遵守】**

     (1) 基本要求：
         - 词数：15-35词（避免过短无情境，或过长难消化）
         - 语法：必须包含至少1个复杂结构（从句/分词/倒装/虚拟语气等）
         - 情境：必须有具体场景（人物 + 地点 + 动机 + 背景故事）

     (2) 话题范围（17个FCE话题，每个例句来自不同话题）：
         Sport(运动)、Environment(环境)、Money(金钱)、Work(工作)、Animals(动物)、
         Food & Drink(饮食)、Business(商业)、Culture(文化传统)、Education(教育)、
         Family(家庭)、Feelings & Emotions(情感)、Health & Fitness(健康)、
         Leisure Activities(休闲)、Science(科学)、Technology(科技)、Travel(旅行)、General(综合)

     (3) 必须包含的语法结构（至少1个）：
         - 从句：定语从句(who/which/that)、状语从句(although/because/when)、名词性从句(that/what/whether)
         - 非谓语：现在分词(Having trained...)、过去分词(Shocked by...)、不定式(only to discover...)
         - 特殊句型：虚拟语气(would have)、倒装句(Not only did...)、强调句(It was...that...)

     (4) 情境构建公式：
         [背景铺垫] + [主要事件] + [结果/感受/影响]

     (5) 好例句示范：
         ✓ "Although she had never been particularly interested in academic achievements, she couldn't help feeling proud when her daughter, who had struggled with dyslexia for years, finally graduated with honours."
         （32词，让步从句+定语从句，有人物/场景/因果）

     (6) 坏例句警示：
         ✗ "She never eats breakfast." （5词，无情境，无复杂语法）
         ✗ "The train arrived on time." （简单句，无从句或分词）

3. **词汇**: 找出 2-4 个重点词汇，每个包含：
   - word: 单词
   - pronunciation: 音标
   - pos: 词性缩写 (n./v./adj./adv./prep. 等)
   - level: CEFR 等级 (A2/B1/B2/C1)
   - definition: 中文释义

请严格按照以下 JSON 格式回复（不要包含其他内容）：
{
    "translation": "中文翻译",
    "grammar_analysis": [
        {
            "type": "语法类型",
            "target": "句中对应部分",
            "details": ["说明1", "说明2"],
            "expansion": [
                {"en": "15-35词的FCE风格例句1", "cn": "翻译1", "level": "B1"},
                {"en": "15-35词的FCE风格例句2", "cn": "翻译2", "level": "B1"},
                {"en": "15-35词的FCE风格例句3", "cn": "翻译3", "level": "B2"},
                {"en": "15-35词的FCE风格例句4", "cn": "翻译4", "level": "B2"},
                {"en": "15-35词的FCE风格例句5", "cn": "翻译5", "level": "C1"}
            ]
        }
    ],
    "vocabulary": [
        {
            "word": "单词",
            "pronunciation": "/音标/",
            "pos": "词性",
            "level": "B1",
            "definition": "中文释义"
        }
    ]
}
```

---

## FCE例句生成标准详解

### 一、基本要求

| 维度 | 标准 | 说明 |
|------|------|------|
| **长度** | 15-35词 | 避免过短（无情境）或过长（难以消化） |
| **语法** | 至少包含1个复杂结构 | 从句、分词、倒装、虚拟语气等 |
| **情境** | 必须有具体场景 | 人物、地点、动机、背景故事 |
| **话题** | FCE 17个话题范围内 | 见下方话题列表 |

### 二、FCE话题范围（17个）

| 编号 | 英文 | 中文 |
|------|------|------|
| 1 | Sport | 运动 |
| 2 | Environment | 环境 |
| 3 | Money | 金钱 |
| 4 | Work | 工作 |
| 5 | Animals | 动物 |
| 6 | Food & Drink | 饮食 |
| 7 | Business | 商业 |
| 8 | Culture | 文化传统 |
| 9 | Education | 教育 |
| 10 | Family | 家庭 |
| 11 | Feelings & Emotions | 情感 |
| 12 | Health & Fitness | 健康 |
| 13 | Leisure Activities | 休闲 |
| 14 | Science | 科学 |
| 15 | Technology | 科技 |
| 16 | Travel | 旅行 |
| 17 | General | 综合 |

### 三、必须包含的语法结构

#### A. 从句类型
| 类型 | 引导词示例 | 例句片段 |
|------|------------|----------|
| 定语从句 | who, which, that, whose | `...the project which had been...` |
| 状语从句 | although, because, when, if, as | `Although she had never...` |
| 名词性从句 | that, what, whether | `...realised that she had...` |

#### B. 非谓语动词
| 类型 | 形式 | 例句片段 |
|------|------|----------|
| 现在分词 | V-ing | `Having trained for months, he...` |
| 过去分词 | V-ed | `Shocked by the news, she...` |
| 不定式 | to V | `...only to discover that...` |

#### C. 特殊句型
| 类型 | 特征 | 例句片段 |
|------|------|----------|
| 虚拟语气 | would/could/might have | `If he had known, he would have...` |
| 倒装句 | Never/Hardly/Not only... | `Not only did she finish...` |
| 强调句 | It was... that... | `It was only when... that...` |

### 四、情境构建公式

```
[背景铺垫] + [主要事件] + [结果/感受/影响]
```

**示例拆解**:
```
Although she had never been particularly interested in academic
achievements, she couldn't help feeling proud when her daughter,
who had struggled with dyslexia for years, finally graduated
with honours.

├── 背景铺垫: Although she had never been particularly interested
│            in academic achievements
├── 主要事件: she couldn't help feeling proud when her daughter
│            finally graduated with honours
└── 补充信息: who had struggled with dyslexia for years
```

### 五、好例句 vs 坏例句

| 类型 | 例句 | 分析 |
|------|------|------|
| ❌ 不合格 | `She never eats breakfast.` | 5词，无情境，无复杂语法 |
| ❌ 不合格 | `The train arrived on time.` | 简单句，无从句或分词 |
| ✅ 合格 | `Although she had never been particularly interested in academic achievements, she couldn't help feeling proud when her daughter, who had struggled with dyslexia for years, finally graduated with honours.` | 32词，让步从句+定语从句，有人物/场景/因果 |

---

## 存储位置

- **代码**: `/backend/app/routers/prompts.py` 中的 `DEFAULT_PROMPT`
- **数据库**: `prompt_templates` 表，名称为「标准分析模板」

## 参考资源

- [B2 First Exam Topics](https://b2firstexampreparation.com/topics/)
- [Cambridge B2 First Practice Tests](https://test-english.com/exams/b2-first/)
- [FCE Reading & Use of English](https://engxam.com/handbook/practice-test-reading-part-5-b2-first-fce/)
