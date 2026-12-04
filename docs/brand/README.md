# 阿蓝品牌素材 · v1

2026-12-04 用户确定软件名称为“阿蓝”，并选定本目录 `alan-approved-v1.png` 作为正式形象：蓝黑短发、安静读书的女性角色。

- 选定原图来自本次 imagegen 生成方案 A；本目录保存的是用户确认的附件原文件，SHA-256 `e083dbe7018b1e7a4e7d29b54fb5d05e554aea0da9c37d76411558f6367515d8`。
- 生成使用 imagegen 内置工具，选定方案的提示词见 [prompt-v1.txt](prompt-v1.txt)，后续平台导出不重新生成或修改人物。
- Web 图标和头像位于 `apps/web/public/brand/`，并提供浏览器图标、Apple 主屏图标及 Web manifest。
- Android 图标与头像位于 `apps/android/app/src/main/res/`；使用平台自适应图标并保留密度资源，通知和单色主题图标使用简洁的书本轮廓。
- 各平台的彩色派生图片仅缩放原图，没有重画或替换人物。聊天标题栏、登录页、桌面侧栏共用同一形象，消息气泡继续保持简洁。
- Android 应用名改为阿蓝；包名 `dev.learning.agent.lan`、签名与持久化身份不变。后端域名、账号及内部服务名保持原有配置。
- 对话身份在 `integrations/qwenpaw/learning_runtime.py` 中配置为阿蓝，产品名不作为学习工具的能力保证。
