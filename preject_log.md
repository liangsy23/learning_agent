# 项目日志

## 0.3.0 · 2026-12-03 · GPT

以 daily-use-2 对应工作区合入 Gemini Personal Agent 重构，整合分支 integration/personal-agent-0.3.0。合并前两份源码快照保存在 .local/merge-0.3.0。

- Web 保留新版对话、伴学画布、记忆及跟进目标，接回课程资料归属入口，公式复用已有 KaTeX。
- Android 保留新版底部导航、录音疑点及对话卡片，接回周课表、课程文件、多文件上传重试。LAN 包名 dev.learning.agent.lan，versionCode 3，版本 0.3.0，默认服务器 https://learn.huangzhenghao.xyz。
- Backend 保留自动转写、供应商重试、文件上传幂等及 0008 归属迁移，合入记忆、目标、疑点和工具回执。对话保留工具调用前言过滤，并在流关闭时释放连接。
- Web 构建、Android 主包及仪器测试包构建通过。独立 PostgreSQL 首轮 23 项通过，1 项因新增工具事件需更新旧断言，更新后对应 2 项复测通过。增加了录音疑点自动对齐及目标设置保留和账号隔离检查。
- Chromium 已验证测试环境登录、画布、课程文件、记忆入口及 390px 手机布局，无页面异常。测试账号未绑定模型，真实上游由部署后检查覆盖。
- 已部署 https://learn.huangzhenghao.xyz，Web、Backend、课堂及建议 Worker 镜像标签均为 0.3.0。上游沿用现有镜像和数据。
- 部署前备份 /srv/learning-agent-main-state/backups/pre-0.3.0-20261203-195059，包含旧源码、部署覆盖文件、PostgreSQL dump、上传卷和 QwenPaw/DeepTutor 数据卷。
- 线上账号登录、文件、课表、记忆、目标及历史接口全部 200，真实模型连通性提问完成。该验收在现有账号会话新增了一条“连接正常”测试问答。
- Android 模拟器验证 0.2 → 0.3.0 覆盖安装、应用私有文件保留及启动。APK 签名 SHA-256 与旧 LAN 包一致，尚未在用户真机验证。
- APK 位于工作区根目录 LearningAgent-LAN-0.3.0.apk。Windows 便携包此次未更新。
