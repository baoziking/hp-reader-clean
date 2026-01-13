# HP Reader DeepSeek - 待办事项

> 本文件用于新会话时快速恢复上下文，请在启动 Claude Code 后让 AI 读取此文件。

## 项目状态

- **仓库**: github.com/baoziking/hp-reader-deepseek (Private)
- **分支**: feature/deepseek-driven
- **部署环境**: Unraid 38/39 (唯一环境)
- **最后更新**: 2026-01-11

## 已完成功能

### Checker 精修系统 (checker.html)
- [x] 精修 API (`/api/analysis/refine`) - 12 种操作
- [x] 语法点编辑与拖拽排序
- [x] 音标编辑模态框
- [x] 词汇编辑模态框 (95vw × 90vh)
- [x] 词汇例句 AI 生成 (增量追加)
- [x] 精修历史记录与回滚
- [x] 聚焦模式 (全宽编辑)
- [x] 防误关闭 (词汇模态框)
- [x] Phonetics TAB字符修复 + 格式规范化 (2026-01-11)
- [x] 自定义确认框替代浏览器原生 confirm (2026-01-11)
- [x] 简单句显示优化："✓ 简单句结构" (2026-01-11)
- [x] 上架前审核验证 (2026-01-11)
  - 句子音频源检查
  - UK/US 词汇发音检查
  - 例句音频保存检查
  - 简单句二次确认

### Audio-Review 与 Checker 同步 (2026-01-11)
- [x] BroadcastChannel 跨页面通信
  - 音频源切换实时同步
  - 问题标记实时同步
  - 精切保存后 Checker 自动显示"✓精切"按钮
- [x] 精切版本支持
  - Checker 页面可播放精切版本音频
  - 精切标记按钮动态显示
- [x] 编号统一
  - Audio-Review 改用 P编号（与 Checker 一致）
  - 合并后自动重排编号（paragraph_num 和 order_index）
  - 消除跳号问题
- [x] 音频位置估算优化
  - 使用实际选定的音频源计算时长（manual > slice_dg > slice > tts）
  - 累加前面所有句子的播放时长定位
- [x] content_type 支持 dialogue（对话类型）

### AI 分句系统 (segment.html)
- [x] DeepSeek 智能分句
- [x] Prompt 模板管理
- [x] 会话日志记录
- [x] 任务队列系统

### 项目拆分
- [x] 独立 GitHub 仓库
- [x] CLAUDE.md 只保留 38/39 环境
- [x] PAT token 授权

## 待完成任务

### 高优先级
- [ ] (用户可在此添加)

### 中优先级 - 读者端功能
- [ ] 音频播放状态追踪 (index.html)
  - 记录用户是否播放过每个词汇的 UK/US 发音
  - 记录用户是否播放过每个例句音频
  - 可用于学习进度统计和复习提醒
  - 建议存储在用户 Progress 表或 localStorage

### 中优先级
- [ ] Checker 页面：批量导入/导出功能
- [ ] Checker 页面：翻译编辑功能
- [ ] Segment 页面：分句结果预览优化

### 低优先级
- [ ] 单元测试覆盖
- [ ] API 文档完善

## 快速命令

### 部署到 38/39
```bash
# 同步代码
rsync -avz --delete \
  --exclude='.git' \
  --exclude='data' \
  --exclude='__pycache__' \
  --exclude='.env' \
  /Users/duoduo/Documents/hp-reader-deepseek/ \
  unraid:/mnt/user/appdata/hp-reader-deepseek/

# 重启服务
ssh unraid "cd /mnt/user/appdata/hp-reader-deepseek && docker-compose -f docker-compose.unraid-deepseek.yml restart hp-reader"
```

### 查看日志
```bash
ssh unraid "docker logs hp-reader-server-deepseek -f --tail 100"
```

### 访问页面
- 主页: http://192.168.99.38:8000/
- Checker: http://192.168.99.38:8000/admin/checker
- Segment: http://192.168.99.38:8000/admin/segment

## 注意事项

1. **环境隔离**: 只操作 38/39，禁止操作 34/35 或 32/33
2. **Git 分支**: 始终在 `feature/deepseek-driven` 分支
3. **敏感信息**: .env 不提交，包含 DeepSeek API Key
