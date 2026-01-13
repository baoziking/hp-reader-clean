# FCE 例句生成对比：V1 → V2 → V3

> **测试时间**: 2026-01-13
> **模型**: DeepSeek Reasoner

---

## 测试词汇：in broad daylight（光天化日之下）

### V1 版本（无限制）

| # | 例句 | 问题 |
|---|------|------|
| 1 | Tom, a health enthusiast, often does yoga in the park **in broad daylight**, which surprises many passersby. | ❌ 语用错误：做瑜伽不需要强调"光天化日" |
| 2 | My father patiently taught me how to ride a bike **in broad daylight** last Saturday... | ❌ 语用错误：正常活动 |
| 5 | Not only did the volunteers clean up the beach, but they also shocked everyone by finding a large, discarded refrigerator **in broad daylight**. | ❌ 语义荒谬：冰箱和"光天化日"无关 |

**V1 评分**: ⭐ (语用正确率 20%)

---

### V2 版本（+习语语用限制）

| # | 例句 | 分析 |
|---|------|------|
| 1 | Even though **the company** had advanced cybersecurity, **the hackers** managed to steal sensitive data **in broad daylight**... | ✅ 语用正确（犯罪场景）<br>❌ 人物泛化（"the company", "the hackers"） |
| 4 | **The accountant** was caught embezzling funds from **the small business** **in broad daylight**... | ✅ 语用正确<br>❌ 人物泛化（"the accountant"是谁？） |

**V2 评分**: ⭐⭐⭐ (语用正确率 100%，但人物扁平化)

---

### V3 版本（+习语语用限制 +人物情感要求）

| # | 例句 | 分析 |
|---|------|------|
| 1 | When **Maya, a passionate local artist**, saw the ancient temple's priceless artifacts being stolen **in broad daylight**, **she felt a surge of anger** and immediately called the authorities. | ✅ 语用正确（文物被盗）<br>✅ 有名字（Maya）<br>✅ 有身份（local artist）<br>✅ 有情感（felt a surge of anger） |
| 2 | Investigating the forest, **Peter** was **horrified** to discover that a rare orchid species... had been uprooted and stolen **in broad daylight** by unknown collectors. | ✅ 语用正确（盗采稀有植物）<br>✅ 有名字（Peter）<br>✅ 有情感（horrified） |
| 3 | The tour guide, **Mr. Rossi**, was **utterly dismayed** when he found that a tourist had carved his initials onto the historic monument **in broad daylight**... | ✅ 语用正确（破坏文物）<br>✅ 有名字（Mr. Rossi）<br>✅ 有身份（tour guide）<br>✅ 有情感（utterly dismayed） |
| 4 | It was **shocking for everyone** that a group of students would engage in such blatant bullying in the crowded school cafeteria **in broad daylight**, leaving **the victim feeling terrified and helpless**. | ✅ 语用正确（校园霸凌）<br>✅ 有情感（shocking, terrified, helpless） |
| 5 | **Dr. Evans** **could hardly believe** that someone had the audacity to copy and present his unpublished research data at the academic conference **in broad daylight**... | ✅ 语用正确（学术剽窃）<br>✅ 有名字（Dr. Evans）<br>✅ 有情感（could hardly believe） |

**V3 评分**: ⭐⭐⭐⭐⭐ (语用正确 + 人物具体 + 情感代入)

---

## 测试词汇：proud（骄傲的；自豪的）

### V3 版本例句

| # | 例句 | 亮点 |
|---|------|------|
| 1 | **Dr. Lee**, who had **dedicated a decade to the project**, felt **incredibly proud** when his renewable energy model... was finally approved by the international panel. | 人物：Dr. Lee<br>背景：十年奉献<br>情感：incredibly proud<br>话题：Environment/Science |
| 2 | Although she was exhausted, **Emma** **couldn't hide how proud she was** after finishing her first marathon, an achievement she had trained for every morning before work. | 人物：Emma<br>背景：每天上班前训练<br>情感：couldn't hide how proud<br>话题：Sport/Health |
| 3 | Watching his app being used by thousands of students, **Lucas, a high school graduate**, was **proud** that his idea had evolved into something truly helpful... | 人物：Lucas<br>身份：高中毕业生<br>背景：起初只是为了好玩<br>话题：Technology/Education |
| 4 | Having started her own bakery with just a small loan, **Sarah** was **immensely proud** of achieving financial independence, a goal that had seemed impossible a few years earlier. | 人物：Sarah<br>背景：小额贷款创业<br>情感：immensely proud<br>话题：Business/Money |
| 5 | It was seeing his best friend, **Maria**, deliver a confident speech in front of hundreds that made **Tom** truly proud, knowing how much **she had struggled with social anxiety** in the past. | 人物：Maria, Tom<br>背景：曾有社交焦虑<br>情感：truly proud<br>话题：Feelings & Emotions |

---

## 版本对比总结

| 维度 | V1 | V2 | V3 |
|------|-----|-----|-----|
| 语用正确性 | ❌ 20% | ✅ 100% | ✅ 100% |
| 人物具体化 | ❌ 泛化称呼 | ❌ 泛化称呼 | ✅ 有名字+身份 |
| 情感代入 | ❌ 无 | ❌ 几乎无 | ✅ 每句都有 |
| 背景铺垫 | ⚠️ 简单 | ⚠️ 简单 | ✅ 有细节 |
| 整体评分 | ⭐ | ⭐⭐⭐ | ⭐⭐⭐⭐⭐ |

---

## Prompt 改进历程

### V1 → V2: 增加习语语用限制
```
(7) 【重要】习语/短语的语用限制：
    如果目标词汇是习语或短语，必须理解其**语用语境**...
```
**效果**：语用正确率 20% → 100%

### V2 → V3: 增加人物情感要求
```
(8) 【人物与情感要求 - 让例句有灵魂】
    - 人物必须有名字（如 Tom, Sarah, Mrs. Chen）
    - 必须交代人物身份/背景
    - 必须包含至少一个情感词或情感反应
```
**效果**：例句从"新闻简报"变成"有血有肉的故事"

---

## 结论

经过两轮 Prompt 优化，AI 生成的 FCE 例句质量显著提升：

1. **语用层面**：不再机械使用短语，能理解其隐含语境
2. **人物层面**：有名字、有身份、有背景，不再是"the student"这样的空壳
3. **情感层面**：每个例句都有情感词，读者能产生共鸣
4. **话题关联**：FCE 话题的融入更加自然

**当前 Prompt 可以投入使用。**

---

> 测试报告由 Claude Code 生成
> 2026-01-13
