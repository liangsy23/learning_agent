# 队友部署、连接与验收

先区分体验测试和开发联调，二者连接不同的环境。

| 用途 | 连接哪里 | 需要准备什么 |
| --- | --- | --- |
| 体验已发布版本 | 维护者的线上环境 `https://learn.huangzhenghao.xyz` | 该线上环境的账号；浏览器或现有 APK 即可，无需自行部署。 |
| 修改源码、开发联调 | 自己电脑或自有服务器上的独立部署 | 自己部署 Web、Backend、数据库及所需上游服务，配置自己的账号和密钥。 |

登录线上体验环境只获得该账号的应用权限，不包含服务器部署权限。拉取 GitHub 源码、修改本地代码或在自己的电脑重新构建，不会更新维护者服务器上的后端。需要验证自己修改的代码时，浏览器和 APK 都应连接自己的部署。

本地电脑可以作为开发服务器，不必先租公网服务器。只有需要离开该电脑或局域网使用时，才需要可从外部访问的部署。下面第 1、2 步介绍自行部署；只体验线上版本可以直接看第 3 步。

同一套部署内，Web 和 Android 使用同一个账号，共用该后端的聊天、课表、笔记和文件。不同部署的账号与数据各自独立，即使账号名称相同也不自动互通；修改 APK 服务地址不会迁移数据。源码仓库不提供维护者线上环境的数据库、私人资料、密钥或服务器登录凭据。

## 1. 在自己的电脑启动 Web 和后端

Windows 安装 Git 和 [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/)，启动 Docker Desktop，使用 Linux 容器。在普通 PowerShell 运行以下命令。

```powershell
git clone --branch main https://github.com/liangsy23/learning_agent.git
cd learning_agent
.\start-dev.cmd -CoreOnly
```

首次按提示创建本地账号，密码至少 10 个字符。脚本会生成本机 `.env` 和数据库密码。打开终端打印的 Web 地址，默认是 [http://127.0.0.1:8080](http://127.0.0.1:8080)。登录后可先检查课表和文件；`-CoreOnly` 不启动完整的 Agent 与课堂处理链路，需要 AI 对话、学习工具、转写和课堂分析时继续第 2 步。Python、Node.js 和数据库随容器提供。

浏览器必须打开自己部署的 Web 地址。Web 经同源 `/api/` 访问配套 Backend；继续浏览 `learn.huangzhenghao.xyz` 时，使用的仍是维护者发布的 Web 和后端。部署到自己的公网服务器见 [README 的公网部署说明](../README.md#部署自己的公网环境)。

### 已有 Windows 部署

- **已经从源码用 Docker 部署。** 更新源码后，在原仓库目录运行 `start-dev.cmd`，沿用原 `.env`、数据库密码和数据卷。原来用了自定义 Compose 项目名时，用 `-ProjectName` 指定原值。此前用 `start_learning_agent.py` 启动的 Docker 环境也可以这样更新。
- **使用过 `LearningAgent-Windows-x64` 测试包。** 包内的「开始前请读」对应 `start.cmd`、本机 Python 和 PostgreSQL，网页端口为 `8010`。切换时先在旧包终端按 Ctrl+C 停止服务，再按上面的 `main` 步骤部署，并用脚本打印的地址登录。旧账号、课表和上传文件仍可从旧环境访问，首次使用 Docker 版按提示创建账号。

## 2. 配齐模型和转写

复制 [team-api.env.example](../deploy/team-api.env.example) 到仓库外，命名为 `team-api.env`。从自己的供应商账号取密钥，或由团队负责人另行授权提供。登录线上体验环境不会取得它使用的模型或语音密钥。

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

### 已有 APK：在登录页选择环境

现有 APK（0.5.4）和当前源码的初始「服务地址」都是 `https://learn.huangzhenghao.xyz`，这个输入框可以编辑，地址没有锁定。体验线上版本时保留默认值；连接自己部署的环境时，改填自己的地址，使用那套环境创建的账号和密码。仅切换服务地址不需要重新构建 APK。

| 连接场景 | APK 登录页的「服务地址」 | USB 要求 |
| --- | --- | --- |
| 线上体验 | `https://learn.huangzhenghao.xyz` | 日常使用不需要。 |
| 自己的公网部署 | 自己实际可访问的 HTTPS 域名，包含 `https://` | 日常使用不需要。 |
| 手机连接同一局域网的开发电脑 | 启动脚本打印的地址，例如 `http://192.168.1.20:8080` | 日常使用不需要；按下文开启 LAN 访问。 |
| Android 模拟器连接本机默认后端 | `http://10.0.2.2:8010` | 不需要；电脑后端需保持运行。 |
| USB 转发到开发电脑 | 执行 `adb reverse tcp:8010 tcp:8010` 后填 `http://127.0.0.1:8010` | 该转发方式需要保持 USB/ADB 连接。 |

地址填写部署的访问根地址，不附加 `/api`、`/library` 等页面路径。非默认端口需一并填写；若修改了开发后端端口，上表中的 `8010` 也要相应调整。手机上的 `127.0.0.1` 指手机本身，只有建立 ADB 转发后才能按上表访问电脑后端。

登录成功后，App 会保存该服务地址与登录状态。换环境时，先在「更多 → 设置」退出登录，再在登录页修改「服务地址」并登录目标环境。设置中的「服务连接」用于查看当前地址。录音进行中需要先结束录音，再退出账号。当前提供的调试 APK 允许开发环境的明文 HTTP；自己的公网部署使用 HTTPS。

可直接把 APK 发到手机安装，USB 只是一种安装或调试方式。日常连接公网环境不需要运行本地 Docker；连接自己电脑上的后端时，该电脑及其服务需要保持运行。

### 自行构建 APK

首次自行构建时准备本机 Node.js/npm、JDK 17、Android SDK Platform 35 和 Platform-Tools。公式资源依赖 `apps/web/node_modules/katex/dist`，下面的 `npm ci` 按 Web 锁文件安装构建所需资源。在仓库根目录运行以下命令；使用 `adb install` 安装到真机时，连接手机并授权 USB 调试。

```powershell
npm ci --prefix apps/web
cd apps/android
.\gradlew.bat :app:assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
cd ../..
```

当前源码默认包名与已发布 LAN 包一致，均为 `dev.learning.agent.lan`；代码 namespace 仍是 `dev.learning.agent`。历史 `dev.learning.agent` 安装与当前包分别存在，不能互相覆盖。覆盖升级还需要沿用原签名；不同电脑自动生成的调试签名通常不同，个人已有本地录音时应使用原签名打包，或安装团队提供的同签名 APK。

### 可选：Android 自动验收

运行 Android 自动验收时使用独立模拟器/测试设备及自己部署中的测试账号，并先安装主包和测试包：

```powershell
cd apps/android
.\gradlew.bat :app:assembleDebug :app:assembleDebugAndroidTest
adb install -r app/build/outputs/apk/debug/app-debug.apk
adb install -r app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
cd ../..
```

部署验收脚本会从设备上查找目标为 `dev.learning.agent.lan` 的实际 instrumentation runner。测试不会清除其他账号的登录状态；若设备已有个人账号，请换独立测试环境。涉及系统通知、录音和准时提醒时，需要先允许相应权限。

### 本地开发：开启手机局域网访问

电脑和手机连到同一个可信局域网。用 `ipconfig` 查到电脑 IPv4 后替换示例地址。

```powershell
.\start-dev.cmd -LanAddress 192.168.1.20
```

在 Android 登录页填终端打印的 Android 地址，例如 `http://192.168.1.20:8080`，账号和密码与该电脑的 Web 一致。手机也能直接在浏览器测试该地址是否连通。连通后可拔掉 USB。若所在网络隔离设备，可以改用上表中的 USB 转发方式。

## 4. 在自己部署的环境中确认交付可用

1. 确认 Web 与 Android 指向自己的同一套部署，登录该环境的同一账号。上传一份资料或添加一个课次，确认另一端能看到。关闭后重开 Android，确认登录状态恢复。
2. 在 Web 创建一个覆盖当前时间的课次。Android 从「学习 → 本周课表 → 课表选项」刷新课表；从「学习 → 录音」或「对话 → 添加 → 课堂录音」开始，允许麦克风权限，做一段短录音后点「结束」。在录音面板点「查看已录内容」查看上传结果，回 Web 确认课次下出现录音。
3. 在 Web 观察录音自动开始转写和课堂分析。确认状态从等待转写进入完成，能读到带时间戳的转写并回放。需要提醒联调时，再建一堂即将开始的课并允许通知权限。
4. 测一次临时录音。没有匹配课次时先显示「待关联课次」，选择正确课次后才上传。
5. 从「更多 → 课堂建议」查看建议；点击系统建议通知也应进入该页。检查「开始学习」能打开对应资料，「忽略」能同步到后端。对话默认只展示正文，录音/资料定位在对应学习页面检查。

更新已有数据库时需要迁移 `0008`（文件归属）和 `0009`（学期/课程管理与笔记历史）。标准容器启动会执行 `alembic upgrade head`；保留已有数据库和文件卷。

## 常见卡点

- **改了后端代码，App 表现没变。** 确认自己的部署已重新构建并启动，APK「服务地址」已切到自己的环境。若仍填维护者域名，请求会继续发往维护者服务器；浏览器也需打开自己部署的 Web 地址。
- **账号能在线上登录，本地提示密码错误或看不到资料。** 不同环境的账号和数据独立。使用本地创建的账号，确认两端服务地址一致；改地址不会同步线上账号或资料。
- **Docker 启动或拉取失败。** 确认 Docker Desktop 已启动，普通 PowerShell 中 `docker info` 能访问 Linux 引擎。首次下载需要访问镜像仓库和上游 GitHub 仓库。拉取超时时先检查 Docker Desktop 的网络或代理设置。已有可用的本机 HTTP 构建代理时，可在 `.env` 设置 `LEARNING_DOCKER_PROXY`。
- **浏览器可用，手机连不上。** 核对终端打印的 LAN 地址、电脑的 Wi-Fi IPv4、端口和网络隔离。防火墙只在可信网络上开放该 Web 端口。开发 Web 时 Vite 可能使用 5173 等其他端口，日常使用以启动脚本打印的地址为准。
- **有录音，仍未转写。** 先看上传是否完成、`classroom-worker` 是否已启动，并用 `-Verify` 检查语音与模型服务。若页面显示处理失败，可在录音卡片重试。
- **停止或更新服务。** 在同一个仓库目录用 `docker compose stop` 暂停。更新前保留原 `.env` 和数据卷。清除卷会删除本地数据库和资料，保留数据时避免 `docker compose down -v`。

手动启动、上游绑定和公网部署见 [README](../README.md#手动启动-backend-和-web)。
