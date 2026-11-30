# Learning Agent

Android 和 Web 通过 Learning Backend 共用账号与文件。Backend 负责身份、授权、服务绑定和持久化。QwenPaw 负责执行 Agent 任务，DeepTutor 提供独立工作空间。本阶段可用笔记本创建和回读来验证 DeepTutor 连接。

Android 支持课表通知、手动录音及上传。匹配到唯一在上课的课次时，录音停止后自动上传。临时录音先保存在本机，关联课次后上传。Web 支持 CSV 课表导入、单双周排课、课堂播放和分析。教师、上课地点和教学周可同步到 Android。[Phase 2 启动与验收记录](docs/phase2-classroom.md)

Web 和 Android 提供「学习助手」入口，支持接续同一段对话并查阅课堂出处。[Phase 3 配置与验证](docs/phase3-assistant.md)

登录后可在「学习建议」查看基于本人课堂证据的课前预习和课后巩固建议，并设置免打扰时段及提醒频率。[Phase 4 启动与验证](docs/phase4-proactive.md)

个人工作空间可以从课堂建议定位到录音和课件，跨端编辑笔记与批注，并开展基于出处的练习、讨论和知识梳理。[Phase 5 部署与验证](docs/phase5-workspace.md)

## Windows 本地开发

第一次接手请从[队友本地部署与验收](docs/team-handoff.md)开始，里面有克隆命令、密钥清单、Android 安装和交付验收。

1. 安装 Git 和带 Linux 引擎的 [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/)，打开 Docker Desktop 并等引擎启动。
2. 克隆仓库，双击根目录的 `start-dev.cmd`。首次运行可以输入私下收到的 `team-api.env` 文件路径，或直接回车先体验登录、课表和文件功能。按提示创建本机账号。
3. 用脚本打印的 Web 地址和本机账号登录。再次启动会复用 `.env`、账号和 Docker 数据卷。宿主机只运行批处理和 PowerShell，Python 随容器提供。

团队配置可参照 [team-api.env.example](deploy/team-api.env.example) 填写并私下发放。导入时脚本只读取两家供应商相关字段。DeepSeek 可启用 QwenPaw 和 DeepTutor 的模型配置，课堂转写和分析需要同时提供 DeepSeek 和火山引擎的配置。密钥保存在本地忽略的 `.env` 中。把填好的团队配置放在仓库之外。

在仓库目录的 PowerShell 中也可运行以下命令。将示例地址换成 `ipconfig` 显示的当前 Wi-Fi IPv4。

```powershell
.\start-dev.cmd -ApiConfig 'C:\private\team-api.env'
.\start-dev.cmd -LanAddress 192.168.1.20
.\start-dev.cmd -Verify
```

`-Verify` 使用合成语音检查配置好的转写接口，并用一次测试笔记本和 Agent 任务验证完整集成。它会调用真实 API 并产生测试数据，日常启动可以直接双击。Docker 拉取超时时，先检查 Docker Desktop 的网络或代理设置。已有本机 HTTP 构建代理时，可在 `.env` 设置 `LEARNING_DOCKER_PROXY`。

需要手动部署或交给自己的 AI 协助时，按下方「手动启动 Backend 和 Web」「接入独立的 QwenPaw 和 DeepTutor」和 [课堂处理配置](docs/phase2-classroom.md) 顺序执行。验收时检查 Web 登录、手机 Wi-Fi 连接、DeepSeek 回复、火山引擎返回转写片段，以及两个上游服务的连通结果。使用已有数据卷时请保留原 Compose 项目名和数据库密码。

## 手动启动 Backend 和 Web

需要带 BuildKit 的 Docker Engine 和 Docker Compose。以下命令使用 Bash 和 OpenSSL，从仓库根目录运行。已有 `.env` 时直接执行 `docker compose`，沿用原有配置。

```sh
cp .env.example .env
chmod 600 .env
sed -i "s/^POSTGRES_PASSWORD=$/POSTGRES_PASSWORD=$(openssl rand -hex 32)/" .env
docker compose up -d --build db backend advice-worker web
curl --fail http://127.0.0.1:8010/health/ready
docker compose exec backend python -m learning.admin create-user alice
```

在提示符输入至少 10 个字符的密码，保存返回的用户 UUID。用该账号登录 `http://127.0.0.1:8080`。Web 和 Backend 默认仅绑定宿主机回环地址。开发环境通过 HTTP 访问时使用示例中的 `COOKIE_SECURE=false`。团队部署使用 HTTPS 反向代理并设置 `COOKIE_SECURE=true`。发布给客户端的入口只需代理 Web 的 `/` 和 `/api/`。两家 API 配置好后，执行 `docker compose up -d classroom-worker` 启用课堂处理。

PostgreSQL 16 保存用户、会话摘要、文件元数据和外部服务绑定，文件内容写入独立的 Docker 卷。Backend 启动时运行 Alembic 迁移。命名卷在 `docker compose stop` 和 `docker compose down` 后保留。备份时需同时保留数据库和文件卷。日志可用 `docker compose logs backend` 查看，客户端可用响应头 `X-Request-ID` 对应请求。

## 将 Web 部署到 learn.lsyuan.bond

公网部署使用专属的 Cloudflare Tunnel，将 HTTPS 请求转发到项目内的 Nginx。运行 Compose 的主机需要持久化磁盘，并能向 Cloudflare 的 Tunnel 端点建立出站连接（TCP 或 UDP 7844）。数据库、Backend 和 Web 均通过容器网络通信。

1. 在域名所属 Cloudflare 账户中检查 `learn.lsyuan.bond` 的 DNS 和现有绑定。确认主机名空闲后，为本项目创建独立的远程管理隧道。只配置该主机名，目标服务为 `http://web:8080`，末条回退规则为 `http_status:404`。
2. 从密钥管理器向部署进程提供此隧道专用的 `LEARNING_TUNNEL_TOKEN`，并按上文准备数据库密码。Cloudflare 管理 API Token 只供配置 DNS 和隧道时使用。首次部署使用新项目卷；更新时沿用相同的 Compose 项目名和卷。
3. 在主机运行以下命令。连接器变为 Healthy 后，为 `learn.lsyuan.bond` 新建启用代理的 CNAME，目标为该专属隧道的 `<UUID>.cfargotunnel.com`。若主机名已有记录或其他项目的绑定，先确认归属。

   ```sh
   docker compose -p learning-agent-public -f compose.yaml -f deploy/cloudflare.compose.yaml up -d --build
   ```

4. 公网检查应覆盖 HTTP 到 HTTPS 的跳转、证书有效性、首页及未登录访问 `/api/me` 返回 401。通过 Backend 管理命令创建验证账号，设置 `WEB_ORIGIN=https://learn.lsyuan.bond`，按[浏览器验证说明](docs/phase1-validation.md)执行登录、文件上传、下载和退出。

Codex 临时演示的启动、备份和恢复步骤见[演示源站恢复说明](docs/demo-recovery.md)。

## Android

需要 JDK 17、Android SDK Platform 35、Android SDK Build Tools 和 API 26 以上模拟器或设备。设置 `ANDROID_HOME`，或通过 Android Studio 打开 `apps/android`。命令行方式如下。

```sh
cd apps/android
./gradlew :app:assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
adb shell am start -n dev.learning.agent/.MainActivity
```

Android 模拟器默认 Backend 地址是 `http://10.0.2.2:8010`。模拟器没有虚拟网络路由或使用 USB 真机时，可运行 `adb reverse tcp:8010 tcp:8010` 并在登录页填写 `http://127.0.0.1:8010`。同一账号可以查看 Web 上传的文件，点击文件可用系统文件选择器保存副本。Android 使用 Android Keystore 保护本机保存的登录令牌，重新打开 App 时自动恢复会话。主动退出会在服务端撤销令牌。升级前的会话需要重新登录一次。明文 HTTP 仅在 debug 构建开启。

### Android 真机局域网调试

在可信的同一个局域网连接手机和电脑。在项目的 `.env` 中设置 `LAN_WEB_BIND_ADDRESS` 为电脑的局域网 IPv4 地址，再从仓库根目录运行：

    docker compose -f compose.yaml -f deploy/lan.compose.yaml up -d --build --wait backend web

如 Windows 防火墙拦截连接，在当前可信网络上允许局域网设备访问 Web 端口 8080。手机 App 的服务地址填写电脑局域网的 HTTP 地址和 Web 端口。访客网络或校园网的设备隔离可能阻断同一 Wi-Fi 下的设备互访。

## 接入独立的 QwenPaw 和 DeepTutor

下面的 Compose 覆盖文件服务于一个指定账号。其他账号仍可使用核心服务，要使用集成能力，需要各自独立的上游实例、地址、存储和回调密钥。客户端只访问 Backend。上游容器没有发布宿主机端口，也没有 Backend 数据库凭据。

1. 把两个上游仓库克隆到同一个父目录，并检出已验证版本。构建上下文使用独立检出目录。

   ```sh
   mkdir -p ../integration-upstream
   git clone https://github.com/HKUDS/DeepTutor ../integration-upstream/DeepTutor
   git -C ../integration-upstream/DeepTutor checkout --detach 122cd9846e692fe8e5637815a626e906d4f7dc9c
   git clone https://github.com/agentscope-ai/QwenPaw ../integration-upstream/QwenPaw
   git -C ../integration-upstream/QwenPaw checkout --detach 0853f0cad2ad76e7b96bb87ec9afe4e2a77e727b
   ```

2. 在 `.env` 中，将 `UPSTREAM_DIR` 设为该父目录的绝对路径，`DEPLOY_DIR` 设为本仓库 `deploy` 的绝对路径。将 `LEARNING_SUBJECT` 设为创建账号时输出的 UUID，将 `TOOL_TICKET` 设为本实例专用的随机密钥，可通过 `openssl rand -hex 32` 生成。

3. 启动服务、绑定账号，并在 QwenPaw 中安装本项目的学习查询和连接验证工具。绑定命令会提示输入同一份 `TOOL_TICKET`。

   ```sh
   stack() { docker compose -f compose.yaml -f deploy/upstreams.compose.yaml "$@"; }
   stack up -d --build qwenpaw deeptutor
   stack exec backend python -m learning.admin bind alice http://qwenpaw:8088 http://deeptutor:8001
   stack exec qwenpaw python -c "import httpx; r=httpx.post('http://127.0.0.1:8088/api/plugins/install',json={'source':'/opt/foundation-probe','force':True},timeout=60); r.raise_for_status(); print(r.json()['status'])"
   ```

   待 QwenPaw 启动后执行安装，预期状态为 `active`。用 `stack logs qwenpaw deeptutor` 查看服务启动进度。模型供应商可在 `stack exec qwenpaw python -m qwenpaw --host 127.0.0.1 --port 8088 models config` 中配置和选择。调用任务和流式接口需要支持工具调用的模型。DeepTutor 笔记本验证无需模型密钥。

4. 账号登录后可使用以下 Backend 端点。除 GET 外的客户端 API 请求需要 `X-Learning-Client: 1`，Web 使用同源 HttpOnly Cookie，Android 使用 `Authorization: Bearer …`。

   | 操作 | 请求 |
   | --- | --- |
   | 创建连接验证笔记本、读取列表 | `POST /api/integrations/workspace/notebooks`、`GET /api/integrations/workspace/notebooks` |
   | 发起固定探测任务、查询结果 | `POST /api/integrations/agent/tasks`、`GET /api/integrations/agent/tasks/{task_id}` |
   | 实时接收 SSE | `POST /api/integrations/agent/stream` |
   | 工具访问 Backend | QwenPaw 插件携带专用票据访问 `GET /internal/runtime/probe`，返回绑定用户 UUID 和当次请求回执 |

未绑定账号访问集成端点会收到 503。任务和笔记本请求只发往管理员为当前账号登记的实例。账号密码使用 Argon2，服务票据与会话凭据分别校验。每份文件按所有者鉴权，最大 16 MiB。文件上传采用原始请求体，文件名由 `POST /api/files?name=...` 的查询参数提供，文件列表和下载分别使用 `GET /api/files`、`GET /api/files/{id}`。

## 开发与测试

| 目录 | 内容 |
| --- | --- |
| `services/backend/` | FastAPI、SQLAlchemy、Alembic、账号管理 CLI 和 HTTP 验收测试 |
| `apps/android/` | Kotlin、Jetpack Compose、OkHttp |
| `apps/web/` | React、TypeScript、Vite，部署使用 Nginx 同源转发 |
| `integrations/qwenpaw/` | 自定义工具及插件清单 |
| `deploy/` | 独立服务镜像、Compose 覆盖文件、浏览器和集成验证脚本 |

Web 热更新用 Node.js 22，在 `apps/web` 执行 `npm ci && npm run dev`，默认向本机 8010 端口转发 API，可用 `BACKEND_ORIGIN` 覆盖。Backend 原生开发用 Python 3.12，在 `services/backend` 安装 `requirements.txt`，设置 `DATABASE_URL`（postgresql+psycopg 连接串）、`FILE_ROOT` 和本地 HTTP 所需的 `COOKIE_SECURE=false`，随后执行 `alembic upgrade head` 和 `uvicorn learning.main:app --port 8010 --no-access-log`。

含企业代理的构建环境可将 `BUILD_CA_FILE` 指向可信 PEM 证书包，在 Compose 命令中追加 `-f deploy/build-ca.compose.yaml`。构建上游时同时追加 `-f deploy/upstreams-ca.compose.yaml`。证书以 BuildKit secret 提供。

见 [Phase 1 验证记录](docs/phase1-validation.md)。
