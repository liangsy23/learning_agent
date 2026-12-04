# 队友本地部署与验收

每个人在自己的电脑启动一套阿蓝（Learning Agent）。Web 和 Android 用这套环境的同一个账号，聊天、课表和资料会从同一个后端读取。

## 1. 先启动 Web

Windows 安装 Git 和 [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/)，启动 Docker Desktop，使用 Linux 容器。在普通 PowerShell 运行以下命令。

```powershell
git clone --branch main https://github.com/liangsy23/learning_agent.git
cd learning_agent
.\start-dev.cmd -CoreOnly
```

首次按提示创建本地账号，密码至少 10 个字符。脚本会生成本机 `.env` 和数据库密码。打开终端打印的 Web 地址，默认是 [http://127.0.0.1:8080](http://127.0.0.1:8080)。登录后可先检查课表和文件。Python、Node.js 和数据库随容器提供。

### 已有 Windows 部署

- **已经从源码用 Docker 部署。** 更新源码后，在原仓库目录运行 `start-dev.cmd`，沿用原 `.env`、数据库密码和数据卷。原来用了自定义 Compose 项目名时，用 `-ProjectName` 指定原值。此前用 `start_learning_agent.py` 启动的 Docker 环境也可以这样更新。
- **使用过 `LearningAgent-Windows-x64` 测试包。** 包内的「开始前请读」对应 `start.cmd`、本机 Python 和 PostgreSQL，网页端口为 `8010`。切换时先在旧包终端按 Ctrl+C 停止服务，再按上面的 `main` 步骤部署，并用脚本打印的地址登录。旧账号、课表和上传文件仍可从旧环境访问，首次使用 Docker 版按提示创建账号。

## 2. 配齐模型和转写

复制 [team-api.env.example](../deploy/team-api.env.example) 到仓库外，命名为 `team-api.env`。从自己的供应商账号取密钥，或由团队负责人私下发一份填好的配置。

| 字段 | 填写内容 |
| --- | --- |
| `CLASS_MODEL_KEY` | DeepSeek API Key。用于 Agent 模型配置及转写后的课堂分析。 |
| `CLASS_MODEL_NAME` | 模型名，默认 `deepseek-chat`。 |
| `SPEECH_API_KEY` | 火山引擎语音识别 API Key。 |
| `SPEECH_RESOURCE_ID` | 已开通的语音服务资源 ID，示例是 `volc.seedasr.sauc.duration`。 |

真实密钥留在私下发放的文件和本机 `.env` 中。数据库密码和内部工具票据由每套环境独立生成。Cloudflare 隧道凭据用于公网部署。

```powershell
.\start-dev.cmd -ApiConfig 'C:\private\team-api.env' -Verify
```

将路径换成实际位置。DeepSeek 密钥可启用 QwenPaw 和 DeepTutor 的模型配置，课堂转写和分析需要同时提供两家密钥。脚本会拉取固定版本的上游源码，并为本地账号配置集成。按提示输入第 1 步设置的账号密码。验收会发送少量真实模型请求，用合成语音验证转写，并写入一条测试笔记本及 Agent 调用记录。日常启动可直接双击 `start-dev.cmd` 复用配置和数据卷。

## 3. 安装 Android 并连接

首次自行构建时安装 JDK 17、Android SDK Platform 35 和 Platform-Tools。连接手机并授权 USB 调试，在仓库根目录运行以下命令。

```powershell
cd apps/android
.\gradlew.bat :app:assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
cd ../..
```

当前源码默认包名与已发布 LAN 包一致，均为 `dev.learning.agent.lan`；代码 namespace 仍是 `dev.learning.agent`。历史 `dev.learning.agent` 安装与当前包分别存在，不能互相覆盖。覆盖升级还需要沿用原签名；不同电脑自动生成的调试签名通常不同，个人已有本地录音时应使用原签名打包，或安装团队提供的同签名 APK。

运行 Android 自动验收时使用独立模拟器/测试设备及测试账号，并先安装主包和测试包：

```powershell
cd apps/android
.\gradlew.bat :app:assembleDebug :app:assembleDebugAndroidTest
adb install -r app/build/outputs/apk/debug/app-debug.apk
adb install -r app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
cd ../..
```

部署验收脚本会从设备上查找目标为 `dev.learning.agent.lan` 的实际 instrumentation runner。测试不会清除其他账号的登录状态；若设备已有个人账号，请换独立测试环境。涉及系统通知、录音和准时提醒时，需要先允许相应权限。Android 构建中的公式资源依赖 `apps/web/node_modules/katex/dist`，先按 Web 锁文件安装前端依赖。

电脑和手机连到同一个可信局域网。用 `ipconfig` 查到电脑 IPv4 后替换示例地址。

```powershell
.\start-dev.cmd -LanAddress 192.168.1.20
```

在 Android 登录页填终端打印的 Android 地址，例如 `http://192.168.1.20:8080`，账号和密码与该电脑的 Web 一致。手机也能直接在浏览器测试该地址是否连通。连通后可拔掉 USB。若所在网络隔离设备，保留 USB，运行 `adb reverse tcp:8010 tcp:8010`，App 地址填 `http://127.0.0.1:8010`。这里的 8010 对应默认后端宿主机端口。

## 4. 确认交付可用

1. 在 Web 和 Android 登录同一账号。上传一份资料或添加一个课次，确认另一端能看到。关闭后重开 Android，确认登录状态恢复。
2. 在 Web 创建一个覆盖当前时间的课次。Android 从「学习 → 本周课表 → 课表选项」刷新课表；从「学习 → 录音」或「对话 → 添加 → 课堂录音」开始，允许麦克风权限，做一段短录音后点「结束」。在录音面板点「查看已录内容」查看上传结果，回 Web 确认课次下出现录音。
3. 在 Web 观察录音自动开始转写和课堂分析。确认状态从等待转写进入完成，能读到带时间戳的转写并回放。需要提醒联调时，再建一堂即将开始的课并允许通知权限。
4. 测一次临时录音。没有匹配课次时先显示「待关联课次」，选择正确课次后才上传。
5. 从「更多 → 课堂建议」查看建议；点击系统建议通知也应进入该页。检查「开始学习」能打开对应资料，「忽略」能同步到后端。对话默认只展示正文，录音/资料定位在对应学习页面检查。

更新已有数据库时需要迁移 `0008`（文件归属）和 `0009`（学期/课程管理与笔记历史）。标准容器启动会执行 `alembic upgrade head`；保留已有数据库和文件卷。

## 常见卡点

- **Docker 启动或拉取失败。** 确认 Docker Desktop 已启动，普通 PowerShell 中 `docker info` 能访问 Linux 引擎。首次下载需要访问镜像仓库和上游 GitHub 仓库。拉取超时时先检查 Docker Desktop 的网络或代理设置。已有可用的本机 HTTP 构建代理时，可在 `.env` 设置 `LEARNING_DOCKER_PROXY`。
- **浏览器可用，手机连不上。** 核对终端打印的 LAN 地址、电脑的 Wi-Fi IPv4、端口和网络隔离。防火墙只在可信网络上开放该 Web 端口。开发 Web 时 Vite 可能使用 5173 等其他端口，日常使用以启动脚本打印的地址为准。
- **有录音，仍未转写。** 先看上传是否完成、`classroom-worker` 是否已启动，并用 `-Verify` 检查语音与模型服务。若页面显示处理失败，可在录音卡片重试。
- **停止或更新服务。** 在同一个仓库目录用 `docker compose stop` 暂停。更新前保留原 `.env` 和数据卷。清除卷会删除本地数据库和资料，保留数据时避免 `docker compose down -v`。

手动启动、上游绑定和公网部署见 [README](../README.md#手动启动-backend-和-web)。
