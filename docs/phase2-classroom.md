# Phase 2 课堂采集

Web 中录入学期、课程、起止时间和连续周数。每一周生成独立课次，可以单独改期或取消。可从「我的文件」上传课件，再在课次选择该资料。手机登录同一账号，在「同步并查看课表」中查看最近一次课。

Android 会按已同步的课表安排本地通知。学生点击通知、确认并授予麦克风权限后才启动前台录音服务。在应用或常驻通知中点「停止并保存」。离线时音频留在应用私有目录；联网后以 1 MiB 分段续传。后端校验整份 SHA-256 后，手机才移除已上传副本。登录过期时重新登录原账号、原服务地址即可继续上传。若卸载应用或清除应用数据，本机待上传音频也会被清除。

Android 13 及以上需允许通知；Android 12 及以上可在应用中点「允许准时提醒」授予精确闹钟权限，未授权时系统可能延后提醒。课表变更在同步后生效。Android 使用系统 AlarmManager 和 JobScheduler，周期同步受设备节电策略影响。WAV 格式为 16 kHz、单声道、16 位 PCM，每小时约 110 MiB；单次录音上限 512 MiB。

## 启动

按根目录 README 配置数据库并创建账号。在既有环境升级时沿用原来的环境文件和数据卷。执行以下命令后 Backend 自动运行 Alembic 迁移；独立工作进程从 PostgreSQL 取任务。

```sh
docker compose up -d --build db backend classroom-worker web
docker compose ps
```

浏览器默认使用本机 8080 端口。Android 模拟器可通过 `adb reverse tcp:8010 tcp:8010` 访问宿主机，在登录页输入 `http://127.0.0.1:8010`。按 README 的 Android 步骤构建调试 APK。局域网及生产环境需使用手机可达的服务地址。

在服务端向 classroom-worker 提供 `SPEECH_API_KEY`、`SPEECH_RESOURCE_ID`、`CLASS_MODEL_KEY`；可用 `CLASS_MODEL_NAME` 选择可用模型。实际值仅放在受保护的运行环境。语音端点为 `wss://openspeech.bytedance.com/api/v3/sauc/bigmodel_async`，模型端点为 `https://api.deepseek.com/chat/completions`。两者均需从工作进程所在环境出站访问。

## 转写、课件和个人证据

在对应课次点「提交语音转写和课堂分析」，工作进程将录音发给火山引擎，将转写和课件文本交给 DeepSeek。可刷新查看结果。60 秒音频分段的时间戳会换算成整段录音时间。转写成功后单独持久化，后续模型调用失败可保留转写并重试。

每条教学进度关联转写中的原句和时间段；点击出处可定位播放。课件匹配要求引用文本能在对应页面找到。当前支持文字 PDF 的前 40 页、每页前 1800 字符，以及 TXT、Markdown 的前 8000 字节。扫描件或缺少引用时显示待核对。同一转写片段可被学生主动标记为「我的疑问」，按账号独立保存。授课记录不会生成个人掌握结论。

## 开发环境验证

- 从空 PostgreSQL 执行迁移；Web、Backend、数据库和处理进程均使用独立开发栈启动。经 HTTP 访问 Web 返回 200，后端就绪检查通过。带旧账号和文件元数据的 Phase 1 数据库经过升级、回退和再次升级后仍可读取原记录。
- Chromium 通过 Vite 和 Nginx 两个入口实际登录、上传课件、创建两周课次、修改第一节并取消第二节。
- API 28 和 API 35 Android 模拟器均按调度收到通知，分别通过同一项设备测试。打开通知后、确认前无录音服务；确认后启动前台服务，熄屏录音，停止后完成上传。服务端回读了 16 kHz 单声道 WAV。API 35 的纯软件模拟器首次冷启动触发系统进程启动超时；预编译测试包并在临时模拟器关闭进程启动等待检查后复测通过。
- 运行后端测试共 7 项。覆盖 Phase 1 身份和文件、跨账号隔离、18,700,000 字节断点续传与逐字节回读、校验失败重传、个人疑问来源和幂等性。跨段时间戳与模型出处筛选两项使用合成响应。
- 用附件中的配置和本地合成语音连接火山引擎，出站代理在 WebSocket 握手前返回 403；DeepSeek 独立示例调用也遇到代理错误。供应商鉴权、真实中文课堂转写质量、真实教学进度和课件匹配效果均待验证。

后端测试沿用 Phase 1 的一次性 PostgreSQL 和 HTTP 服务，在 `services/backend` 中运行 `python -m pytest -q`。Android 验证用例为 `dev.learning.agent.ClassroomTest`，按 Phase 1 的 instrumentation 步骤指定 `class`、`origin`、`account` 和 `password`，使用一次性账号、预先授予麦克风权限并允许通知及准时提醒。
