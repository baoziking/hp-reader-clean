# Session 2026-01-11: Phonetics 格式修复 + 自定义确认框

## 问题概述

### 问题1: Phonetics 显示异常
- **现象**: CH1 P09 开始的 Phonetics 显示格式奇怪，无法删除
- **影响范围**: 7个章节共 1238 条记录

### 问题2: 浏览器确认框位置不便
- **现象**: 使用浏览器原生 `confirm()` 确认框显示在页面顶部，需要移动鼠标到顶部点击

## 根本原因分析

### Phonetics 问题根因
AI 生成的 Markdown 使用 **TAB 字符 (0x09)** 来对齐 Phonetics 内容，而非空格。

**异常数据示例:**
```
cloaks<TAB>/kləʊks/<TAB>uneasy<TAB>/ʌnˈiːzi/
```

当代码用 `split(/\s{2,}/)` 分割时，单个 TAB 会把 word 和 ipa 错误分开，导致:
- 显示格式混乱
- 删除功能失效（无法匹配到正确的词条）

### 受影响章节统计
| 章节 | 受影响记录数 |
|------|-------------|
| CH1  | 107 |
| CH2  | 99 |
| CH3  | 125 |
| CH4  | 149 |
| CH5  | 285 |
| CH6  | 286 |
| CH7  | 187 |
| **总计** | **1238** |

## 修复方案

### 1. 数据库修复
```sql
-- 修复所有包含 TAB 的 phonetics 数据
UPDATE sentences
SET grammar_analysis = (
    jsonb_set(
        grammar_analysis::jsonb,
        '{phonetics}',
        to_jsonb(
            regexp_replace(
                regexp_replace(
                    grammar_analysis->>'phonetics',
                    '/' || chr(9),  -- /后跟TAB
                    '/    ',        -- 替换为/后跟4个空格
                    'g'
                ),
                chr(9) || '/',      -- TAB后跟/
                ' /',               -- 替换为单个空格后跟/
                'g'
            )
        )
    )
)::json
WHERE grammar_analysis->>'phonetics' LIKE '%' || chr(9) || '%';
```

### 2. 代码修复（三层防护）

#### 导入层 - `markdown_parser.py`
新增 `_normalize_phonetics()` 函数，在导入时自动规范化:
```python
def _normalize_phonetics(phonetics: str) -> str:
    if not phonetics:
        return ""
    # 1. 将所有 TAB 替换为4个空格
    normalized = phonetics.replace('\t', '    ')
    # 2. /后面的空格统一为4个 (词条分隔)
    normalized = re.sub(r'/\s+', '/    ', normalized)
    # 3. /前面的空格统一为1个 (word和ipa之间)
    normalized = re.sub(r'\s+/', ' /', normalized)
    return normalized.strip()
```

#### 后端解析层 - `analysis.py`
`parse_phonetics_to_words()` 函数添加相同的规范化逻辑

#### 前端渲染层 - `checker.html`
`renderPhonetics()` 和 `rerenderPhoneticsItems()` 函数添加规范化逻辑

### 3. 自定义确认框

替换浏览器原生 `confirm()` 为自定义模态框:
- 显示在页面中央
- 支持 ESC 取消、Enter 确认
- 适配深色主题
- 共替换 16 处调用

## 修改文件清单

| 文件 | 修改内容 |
|------|----------|
| `backend/app/markdown_parser.py` | 添加 `_normalize_phonetics()` 函数 |
| `backend/app/routers/analysis.py` | `parse_phonetics_to_words()` 添加规范化 |
| `frontend/src/checker.html` | Phonetics 规范化 + 自定义确认框 |

## 验证结果

| 检查项 | 修复前 | 修复后 |
|--------|--------|--------|
| TAB 残留记录 | 1238 | 0 |
| P09 Phonetics 显示 | 异常 | 正常 |
| Phonetics 删除功能 | 失效 | 正常 |
| 确认框位置 | 顶部 | 中央 |

## 预防措施

三层防护确保今后 AI 输出任何格式（TAB、多空格、混合）都会被自动规范化为标准格式:
```
word /ipa/    word2 /ipa2/    word3 /ipa3/
     ↑    ↑         ↑
   1空格  4空格    4空格
```
