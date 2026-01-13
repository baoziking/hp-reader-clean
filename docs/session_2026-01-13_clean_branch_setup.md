# Session 2026-01-13: HP Reader Clean 分支建立

## 会话目标

基于 hp-reader-deepseek (38/39) 创建 hp-reader-clean (36/37) 分支，只重构三个 AI Prompt，保留所有其他功能代码。

## 核心理念

**不是重建，而是重构** - 保留 hp-reader-deepseek 的所有功能和代码，只修改三个 AI 逻辑。

---

## 完成的工作

### 1. 项目复制与初始化

```bash
# 删除错误创建的简化版本
rm -rf /workspace/hp-reader-clean

# 从 deepseek 分支完整复制
cp -r /workspace/hp-reader-deepseek /workspace/hp-reader-clean

# 初始化全新的 Git 仓库
cd /workspace/hp-reader-clean
rm -rf .git
git init
```

### 2. AI 分句 Prompt 重构 (C+D 策略)

**文件**: `backend/app/routers/admin.py` → `_build_ai_segment_prompt()`

#### C 策略 (Combine) - 合并简单内容

| 合并场景 | 示例 |
|---------|------|
| 连续简单对话 | `'Bye, Mum.' 'Bye, Dad.'` → 合并为一句 |
| 动作序列 | `He stood up. He walked to the door.` → 合并 |
| 短描写段落 | 各句 < 15 词且无复杂语法 → 合并 |

#### D 策略 (Threshold) - 设定分析门槛

**必须单独保留的句子**（满足任一条件）：
- 从句结构（定语/状语/名词性从句）
- 分词结构（现在分词/过去分词）
- 特殊语法（倒装/强调/虚拟语气）
- 习语/短语动词
- 长度超过 20 词
- 包含 B2+ 词汇

### 3. 整章分析 Prompt 重构 (四层递进法)

**文件**: `backend/app/routers/prompts.py` → `DEFAULT_PROMPT`

#### 分析层次

| 层级 | 内容 | 必须性 |
|-----|------|-------|
| 第一层 | 句子主干 (S+V+O/C) | 必须 |
| 第二层 | 从句与修饰成分 | 必须 |
| 第三层 | 特殊语法点 | 如有 |
| 第四层 | 修辞与叙事技巧 | 如有 |

#### 词汇选择优先级

1. B2-C1 高级词汇（最优先）
2. 习语/短语动词
3. 一词多义
4. 文化负载词
5. B1 基础词（仅当以上都没有时）

#### FCE 例句标准

- 词数：15-35 词
- 语法：从句/分词/倒装/虚拟语气
- 情境：人物姓名 + 地点 + 动机 + 情感反应
- 话题：FCE 17 大话题

### 4. 例句生成 Prompt (保留 V3)

**文件**: `backend/app/routers/analysis.py` → `generate_vocab_examples_ai()`

保留现有 V3 版本，已符合 FCE 标准。

### 5. Docker 配置更新

**文件**: `docker-compose.unraid-clean.yml`

| 配置项 | 旧值 (deepseek) | 新值 (clean) |
|-------|----------------|--------------|
| 服务器 IP | 192.168.99.38 | 192.168.99.36 |
| 数据库 IP | 192.168.99.39 | 192.168.99.37 |
| 容器名 | hp-reader-server-deepseek | hp-reader-server-clean |
| 数据库名 | hpreader | hpreader_clean |

### 6. 部署验证

```bash
# API 测试
curl http://192.168.99.36:8000/api
# 返回: {"name":"HP Reader API","version":"1.0.0","status":"running"}
```

---

## 部署命令参考

```bash
# 同步代码到 Unraid
rsync -avz --delete \
  --exclude='.git' \
  --exclude='data' \
  --exclude='__pycache__' \
  --exclude='.env' \
  /workspace/hp-reader-clean/ \
  unraid:/mnt/user/appdata/hp-reader-clean/

# 启动服务
ssh unraid "cd /mnt/user/appdata/hp-reader-clean && docker-compose -f docker-compose.unraid-clean.yml up -d"

# 查看日志
ssh unraid "docker logs hp-reader-server-clean -f"
```

---

## 访问地址

| 页面 | URL |
|-----|-----|
| 主页 | http://192.168.99.36:8000/ |
| AI 分句 | http://192.168.99.36:8000/admin/segment |
| 分析检查 | http://192.168.99.36:8000/admin/checker |
| 设置 | http://192.168.99.36:8000/admin/settings |

---

## 关键文件清单

| 文件 | 修改内容 |
|-----|---------|
| `backend/app/routers/admin.py` | AI 分句 Prompt (C+D 策略) |
| `backend/app/routers/prompts.py` | 整章分析 Prompt (四层递进法) |
| `docker-compose.unraid-clean.yml` | 新建，IP 36/37 |
| `CLAUDE.md` | 更新为 Clean 分支文档 |

---

## 遗留问题

1. ElevenLabs API Key 未配置（TTS 功能暂不可用）
2. 数据库为空，需要导入内容后测试 AI 分句和分析功能

---

## 下一步计划

1. 测试 AI 分句功能 (segment.html)
2. 测试整章分析功能 (checker.html)
3. 根据测试结果微调 Prompt
