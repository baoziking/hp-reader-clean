# FCE 例句质量分析：问题诊断

> 基于用户反馈："这些例句不像我给你的内容那样和 FCE 的话题正相关。造了一堆毫无意义的句子。"

---

## 问题诊断

### 用户文档的特点（Harry Potter 章节分析）

用户的分析具有以下特点：

1. **真实语境**：每个句子都来自真实的文学作品，有故事背景
2. **人物性格**：Dursley 一家的性格特点贯穿始终
3. **情节推进**：每句话都服务于故事发展
4. **语言自然**：符合英式英语的地道表达

**例如**：
> "Mrs Dursley pretended she didn't have a sister, because her sister and her good-for-nothing husband were as unDursleyish as it was possible to be."

这个句子：
- 有明确的人物（Mrs Dursley, her sister）
- 有清晰的动机（装作没有妹妹）
- 有性格刻画（unDursleyish 这个自创词）
- 语言生动有趣

---

### AI 生成例句的问题

**以 "in broad daylight" V2 为例**：

| AI 例句 | 问题分析 |
|---------|----------|
| "Even though the company had advanced cybersecurity, the hackers managed to steal sensitive data **in broad daylight**..." | 语用正确了（犯罪场景），但：<br>• 缺乏具体人物（"the company"太泛化）<br>• 没有情感代入<br>• 读起来像新闻简报 |
| "The accountant was caught embezzling funds from the small business **in broad daylight**..." | 同样问题：<br>• "The accountant"是谁？无名无姓<br>• 为什么会这样做？没有动机<br>• 结果如何？只说被录像 |

**核心问题**：
1. **人物扁平化**：用"the accountant"、"the chef"、"a player"等泛化称呼，没有名字、没有性格
2. **情境碎片化**：只有事件本身，没有前因后果的铺垫
3. **情感缺失**：读者无法产生代入感
4. **话题关联牵强**：为了凑 FCE 话题而硬套场景

---

## 好例句 vs 坏例句对比

### ❌ AI 生成（问题例句）

```
The accountant was caught embezzling funds from the small business
in broad daylight, an act that was recorded by the office security cameras.
```

- 谁是这个会计？为什么要挪用公款？
- 读者：🤷 So what?

### ✅ 应该是这样的

```
When Sarah discovered that Mr. Thompson, the accountant who had
worked for their family business for twenty years, had been
embezzling funds in broad daylight, she couldn't help but feel
both betrayed and furious.
```

- 有具体人物（Sarah, Mr. Thompson）
- 有关系背景（family business, 20 years）
- 有情感反应（betrayed, furious）
- 读者：能产生共鸣

---

## 改进方向

### Prompt 需要强调

1. **人物具体化**：
   - ❌ "A student" → ✅ "Tom, a third-year medical student"
   - ❌ "The manager" → ✅ "Mrs. Chen, the strict but fair branch manager"

2. **情境完整性**：
   - 不只是"发生了什么"
   - 还要"为什么发生"+"结果/感受是什么"

3. **情感代入**：
   - 每个例句应该让读者能感受到人物的情绪
   - 愤怒、惊讶、自豪、失望...

4. **FCE 话题自然融入**：
   - 话题应该是情境的自然组成部分
   - 不是为了凑话题而硬套

---

## 建议的 Prompt 改进

在现有标准基础上，增加：

```
(8) 【人物与情感要求】
    - 人物必须有名字（如 Tom, Sarah, Mrs. Chen），不要用泛化称呼
    - 必须交代人物的身份/背景（如 "a third-year student who..."）
    - 必须包含至少一个情感词（proud, frustrated, shocked, relieved...）
    - 读者应该能感受到"这是一个真实的人在真实的处境中"

    ✗ 坏例子："The employee was caught stealing office supplies."
      （谁？为什么？所以呢？）

    ✓ 好例子："When Mark, who had always been considered the most
       trustworthy member of the team, was caught stealing office
       supplies, his colleagues felt both shocked and deeply disappointed."
      （有名字、有背景、有情感反应）
```

---

## 下一步

是否需要我更新 Prompt 并重新测试？
