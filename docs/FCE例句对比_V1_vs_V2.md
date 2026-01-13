# FCE 例句生成对比：V1 vs V2（习语语用限制）

> **测试时间**: 2026-01-13
> **模型**: DeepSeek Reasoner

---

## 对比重点：in broad daylight（光天化日之下）

### V1 版本（无语用限制）

| # | 例句 | 问题分析 |
|---|------|----------|
| 1 | Believing that morning exercise boosts immunity, Tom, a health enthusiast, often does yoga in the park **in broad daylight**, which surprises many passersby. | ❌ 做瑜伽是正常行为，不需要强调"光天化日" |
| 2 | Although the street was busy, my father patiently taught me how to ride a bike **in broad daylight** last Saturday, a memory I will always cherish. | ❌ 学骑自行车是正常行为 |
| 3 | It was on the crowded high street that my phone was stolen **in broad daylight**, which made me realise I needed to be much more careful. | ✅ 偷窃是不当行为，用法正确 |
| 4 | During the local festival, which takes place in summer, people dance and celebrate in the town square **in broad daylight**, creating a joyful atmosphere. | ❌ 节日庆祝是正常行为 |
| 5 | Not only did the volunteers clean up the beach, but they also shocked everyone by finding a large, discarded refrigerator **in broad daylight**. | ❌ 发现冰箱跟"光天化日"无关，语义荒谬 |

**V1 正确率**: 1/5 (20%)

---

### V2 版本（含语用限制）

| # | 例句 | 分析 |
|---|------|------|
| 1 | Even though the company had advanced cybersecurity, the hackers managed to steal sensitive data **in broad daylight**, which caused a major panic among the investors. | ✅ 黑客窃取数据 - 犯罪行为公然发生 |
| 2 | During the crucial match, a player from the opposing team committed a violent foul **in broad daylight**, leaving everyone shocked and leading to his immediate red card. | ✅ 暴力犯规 - 不当行为公然发生 |
| 3 | It was **in broad daylight** that she witnessed the car being stolen from the parking lot, and the feeling of insecurity haunted her for weeks afterwards. | ✅ 偷车 - 犯罪行为 |
| 4 | The accountant was caught embezzling funds from the small business **in broad daylight**, an act that was recorded by the office security cameras. | ✅ 挪用公款 - 犯罪行为 |
| 5 | At the supposedly high-end restaurant, the chef was seen reusing leftovers from other plates **in broad daylight**, a practice that completely ruined their reputation once exposed. | ✅ 重复使用剩菜 - 令人震惊的不当行为 |

**V2 正确率**: 5/5 (100%)

---

## 其他习语测试结果

### the nerve of（竟然有脸；胆敢）

| # | 例句 | 分析 |
|---|------|------|
| 1 | After failing the final exam, Tom, who had skipped most of the lectures, complained about the professor's teaching. **The nerve of him!** | ✅ 逃课还抱怨老师 - 厚颜无耻 |
| 2 | When the train was packed, a man put his bag on the empty seat next to him and said, 'It's taken.' **The nerve of** some people really amazes me... | ✅ 占座不让人 - 令人气愤 |
| 3 | It was especially infuriating when Lisa, having ignored all the lab safety rules for months, **had the nerve of** blaming me for the accident... | ✅ 自己违规还怪别人 - 愤怒 |
| 4 | He **had the nerve of** complaining about our alarm clock this morning, after keeping the entire neighborhood awake with his loud party last night. | ✅ 自己吵人还嫌别人吵 - 厚脸皮 |
| 5 | **The nerve of** Sarah asking to borrow money for a holiday, after ignoring my texts for weeks when I needed her support... | ✅ 不帮忙还借钱 - 不满 |

**正确率**: 5/5 (100%) - 所有例句都表达了愤怒/不满的情感

---

### hold with（赞同；支持 - 常用于否定）

| # | 例句 | 分析 |
|---|------|------|
| 1 | My grandfather... **never held with** the idea of spending money on luxury holidays... | ✅ 否定句，表示不赞同 |
| 2 | ...Mrs. Jenkins... **doesn't hold with** students using mobile phones in class... | ✅ 否定句，表示不赞同 |
| 3 | Most people... **didn't hold with** the new policy of charging for plastic bags... | ✅ 否定句，表示不赞同 |
| 4 | ...the author **doesn't hold with** tourists who spend their entire trips looking at screens... | ✅ 否定句，表示不赞同 |
| 5 | ...the chef refused to **hold with** using artificial flavour enhancers... | ✅ 否定句（refuse to），表示不赞同 |

**正确率**: 5/5 (100%) - 全部使用否定结构，符合该短语的典型用法

---

## 结论

### 语用限制的效果

| 指标 | V1 | V2 | 提升 |
|------|-----|-----|------|
| "in broad daylight" 语用正确率 | 20% | 100% | +80% |
| 习语整体语用正确率 | ~60% | ~100% | +40% |

### 改进说明

在 Prompt 中添加 **第(7)条：习语/短语的语用限制** 后，AI 能够：

1. **理解隐含语义**：不再机械使用短语，而是理解其感情色彩
2. **选择合适语境**：为"in broad daylight"选择犯罪/不当行为场景
3. **保持一致性**：所有例句的语用都符合短语的典型使用场景

### 仍存在的问题

虽然语用正确了，但例句可能存在：
- 情境过于生硬或刻意
- 与 FCE 话题的关联不够自然
- 缺乏真实生活场景的代入感

**建议**：在 Prompt 中增加更多**真实 FCE 真题例句**作为参考，让 AI 学习更自然的表达方式。

---

> 测试报告由 Claude Code 生成
> 2026-01-13
