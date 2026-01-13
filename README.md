# HP Reader DeepSeek - AI 驱动的英语学习平台

> **DeepSeek 分支专用** - 部署环境: Unraid 192.168.99.38/39

基于 Harry Potter 原著的英语学习平台，使用 DeepSeek API 进行 AI 内容分析。

## 功能特性

- 📖 **阅读学习模式**: 逐句显示原文，干净界面
- 🔊 **TTS播放**: ElevenLabs 英式男声，单句点击 / 自动连播
- 👁️ **翻译切换**: 默认隐藏，点击或按 T 键显示
- 📝 **语法分析**: 展开/折叠，按 G 键切换
- ⭐ **生词收集**: 点击单词加入生词本
- 📊 **进度追踪**: 记录哪些句子听过/已掌握
- 👨‍👩‍👧 **多账号**: 2个用户（家长/孩子），头像选择切换
- 🤖 **AI 分句**: DeepSeek 智能分句校对
- ✏️ **精修系统**: 语法/词汇编辑、拖拽排序、历史回滚

## 部署环境

| 服务 | IP | 端口 | 说明 |
|------|-----|------|------|
| hp-reader-server-deepseek | 192.168.99.38 | 8000 | Web界面 + API |
| hp-reader-db-deepseek | 192.168.99.39 | 5432 | PostgreSQL |

## 快速部署

### 1. 同步代码到 Unraid

```bash
rsync -avz --delete \
  --exclude='.git' \
  --exclude='data' \
  --exclude='__pycache__' \
  --exclude='.env' \
  /Users/duoduo/Documents/hp-reader-deepseek/ \
  unraid:/mnt/user/appdata/hp-reader-deepseek/
```

### 2. 配置环境变量

```bash
ssh unraid
cd /mnt/user/appdata/hp-reader-deepseek
cp .env.example .env
nano .env  # 填入 DeepSeek API Key 和 ElevenLabs API Key
```

### 3. 启动服务

```bash
docker-compose -f docker-compose.unraid-deepseek.yml up -d
```

### 4. 访问

- **Web界面**: http://192.168.99.38:8000
- **管理后台**: http://192.168.99.38:8000/admin
- **Checker**: http://192.168.99.38:8000/admin/checker
- **AI分句**: http://192.168.99.38:8000/admin/segment

## 管理命令

```bash
# 查看日志
docker logs hp-reader-server-deepseek -f

# 重启服务
docker-compose -f docker-compose.unraid-deepseek.yml restart hp-reader

# 停止服务
docker-compose -f docker-compose.unraid-deepseek.yml down

# 进入容器
docker exec -it hp-reader-server-deepseek bash
```

## 快捷键

| 按键 | 功能 |
|------|------|
| ↑ / ↓ | 上一句 / 下一句 |
| 空格 | 播放当前句 |
| T | 切换翻译显示 |
| G | 切换语法显示 |

## 项目结构

```
hp-reader-deepseek/
├── docker-compose.unraid-deepseek.yml  # Docker 编排 (唯一配置)
├── .env.example                        # 环境变量模板
├── backend/
│   └── app/
│       ├── main.py                     # FastAPI 主应用
│       ├── routers/
│       │   ├── analysis.py             # 精修 API (DeepSeek)
│       │   ├── prompts.py              # Prompt 模板管理
│       │   └── ...
│       └── services/
├── frontend/
│   └── src/
│       ├── checker.html                # 精修检查器
│       ├── segment.html                # AI 分句
│       └── ...
└── tools/
    └── import_content.py               # 内容导入脚本
```

## License

MIT
