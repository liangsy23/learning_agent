# 学习助手

在 Web 或 Android 登录后打开「学习助手」。两个客户端使用同一账号可以接续对话。「我最近一节课是什么？录音保存了吗？」可用已有课表和录音状态回答。「我标了哪些疑问？」可关联学生主动标记的转写片段。展开回答的出处可查看原句、播放对应时间的录音，已有课件关联时可打开或保存该课件。

## 在已有 Phase 2 环境启用

1. 沿用原来的数据库和文件卷，更新 Backend、Web 和 Android。课堂数据继续使用 Phase 2 表结构。
2. 按根目录 README 的独立上游部署步骤，为账号绑定专属 QwenPaw 工作空间和工具票据。重建 QwenPaw 镜像；新入口在 HTTP 服务启动前为 default 工作空间设置学习助手提示词、工具范围和 ReMe。更新项目插件并配置支持工具调用的模型。旧版探测插件可用同一安装命令更新。各学生独立部署 Runtime、卷和票据。
3. 在 Web 打开「学习偏好」，例如保存「先举例再给公式」。设置保存在该账号的 ReMe digest 目录，并进入后续提问的模型上下文。Android 可在同一个入口修改。ReMe 每累计五轮用户对话触发一次后台记忆处理，是否生成摘要取决于模型和会话内容。

## 数据与访问

- Backend 从登录态和账号绑定确定 Runtime、用户与会话。QwenPaw 负责持久化对话和流式执行，两端通过 Backend 读取同一份历史。切换客户端时可用「刷新对话」读取另一端的最新内容。
- 工具插件使用专属票据回调 Backend。课程列表支持最近或未来课次、课程名筛选和分页。课次详情返回录音状态、带时间戳的转写、教学进度证据和课件页码。个人疑问单独查询。客户端账号令牌和服务票据各自只在对应端点生效。
- 可点击的录音出处来自本轮工具返回的录音 ID 和转写片段。无法核对的编号标为「出处待核实」。打开录音和课件时仍需通过 Phase 2 的文件所有者检查。对话或记忆不会更新课堂证据和学生掌握程度。
- HTTP 接口包括 `GET /api/assistant/history`、`POST /api/assistant/chat`、`GET /api/assistant/preference` 和 `PUT /api/assistant/preference`。对话请求正文为 `{"text":"我的课堂疑问有哪些？"}`。响应是换行分隔的 JSON，先接收 delta，完成时用 done 中的消息和出处替换临时文本。断线可刷新历史，重复并发提问会收到 409。

## 开发验证

用一次性 PostgreSQL 和 Backend，按 Phase 1 文档配置 `DATABASE_URL`、`FILE_ROOT`、`TEST_BACKEND` 后，在 `services/backend` 运行 `python -m pytest -q`。测试覆盖账号和票据隔离、无绑定、身份参数校验、出处核对与前两阶段回归。

项目根目录下可运行下面的独立集成检查。它需要本机可执行的 Backend Python 环境、固定版本的 QwenPaw 仓库和已安装其依赖的 Python。测试会在指定的开发数据库和文件卷创建测试账号、课次、附件和合成录音。

```sh
export LAB_UPSTREAM=/path/to/integration-upstream
export LAB_QP_PYTHON=/path/to/qwenpaw-venv/bin/python
python deploy/verify_learning_chat.py --backend http://127.0.0.1:8010
```

集成检查实际启动 QwenPaw、加载项目插件、生成独立票据、读取 PostgreSQL 课次并测试多轮流式问答。固定脚本提供模型输出。15 秒合成 WAV、测试转写和示例课件用于检验 12.5 秒的片段定位及材料回读。

加 `--web http://127.0.0.1:8080` 可在 Chromium 验证对话和出处，需 Playwright，可用 `CHROMIUM_PATH` 指定浏览器。加 `--device SERIAL --android-origin http://127.0.0.1:8010` 可在 Android 读取刚才的 Web 回答并继续提问。需先安装调试 APK、androidTest APK、设置对应的 adb reverse，并通过 `ADB` 或 PATH 提供 adb。生产模型的回答和摘要质量、真实课堂 ASR 及课件识别留到项目统一验收。

本次开发验证通过 9 项后端测试、Web 生产构建和 Android 调试包构建。Chromium 和 API 28 模拟器实际完成同一账号的跨端提问。独立 Runtime 的学习工具回调、录音出处、课件下载、学习偏好进入模型上下文，以及五轮对话后的 ReMe 摘要写入和回读，均用脚本模型验证通过。
