# 阿蓝 · Learning Agent

**[Web 手写学习工作空间 · 启动、同步与验证](docs/c-workspace.md)**　课件手写与伴读、分级求助、独立复测、个人校订、学习接续和成果笔记。

**[下载 Android 0.7.0 正式包](https://github.com/liangsy23/learning_agent/releases/tag/huangzhenghao-android-v0.7.0)**　对应 v6 的提交 `08e9ae0`，支持 Android 8.0 及以上。下方 v7 源码仍在开发，未打入这个安装包。

**研究与参赛资料**　[大学生需求调研](docs/alan-next/大学生需求调研-v1/README.md) · [产品介绍 v8](docs/alan-next/阿蓝产品介绍-v8.md) · [参赛叙事 v8](docs/alan-next/阿蓝参赛叙事-v8.md) · [对抗评审](docs/alan-next/双文档对抗评审-v8/README.md)。v8 是文档版本，包含产品设想。已交付的功能和验证范围见[项目日志](preject_log.md)。

**v7 开发中**　[阿蓝参赛叙事与开发路线](docs/alan-next/阿蓝参赛叙事与开发路线-v7.md) · [基础 AI 能力审查](docs/alan-next/基础AI能力审查-v6/README.md)

**阿蓝 v6 · 2026-12-14**　Web 0.7.0-dev.12、后端与 Worker 0.7.0-dev.15、QwenPaw 学习插件 0.7.0-dev.8、Android 0.7.0（versionCode 23），数据库版本 0030。

主对话支持从课件查页、追问和接续练习。消息下方按学习技能或回答内容显示后续操作。双端共用[课程封面与操作规则](shared/study-ui.json)，支持中英文课程名，未匹配时用稳定图案兜底。[双端交互验收与截图](docs/alan-next/交互草图/落地验收-v6/README.md)

在 `apps/web` 依次运行 `npm ci`、`npm run build`、`node scripts/test-study-ui.mjs`。Android 构建复用 Web 依赖，在 `apps/android` 运行 `./gradlew -PalanApplicationId=dev.learning.agent.alan :app:assembleRelease` 可构建正式包名的 APK，安装前需自行签名。

**2026-12-14 交互草图 v6.0**　[打开交互草图](docs/alan-next/交互草图/阿蓝交互草图-v6.html)。点击学习页的状态面板切换情境。课表和时间使用演示数据，刷新重置。

[huangzhenghao 分支](https://github.com/liangsy23/learning_agent/tree/huangzhenghao)包含本轮学习流程、阅读工作台与主对话附件的源码。

**2026-12-14 交互研究 v2.0**　[交互研究与复验说明](docs/alan-next/交互研究与信息架构/README.md) · [v1 手机与电脑审查和旧样机对照](docs/alan-next/双端交互审查/README.md)。只更新研究方案，未改变当前产品版本。

Android 0.7.0 正式包的服务地址可在登录页编辑。[线上入口](https://learn.huangzhenghao.xyz) · [发布记录](preject_log.md) · [品牌说明](docs/brand/README.md) · [桌面工作空间](docs/desktop-workspace.md)

DeepTutor 和 QwenPaw 提供资料阅读、练习、研究与任务调度。此前线上验收覆盖了课前推荐、资料库和同一条消息的图片与文档理解。完整能力及历史候选的验证进度见[能力矩阵](docs/upstream-capability-matrix.md)、[候选构建记录](docs/integration-release-candidate.md)和[验收工具](acceptance/upstream-parity/README.md)。

开发验收可从[学生连续学习场景手册](acceptance/student-journeys/scenarios.md)和[全栈执行计划与续跑台账](docs/student-journey-execution-plan.md)进入。

## 线上体验与自行部署

`https://learn.huangzhenghao.xyz` 是维护者已发布的线上体验环境，可使用该环境的账号登录 Web 或 APK。应用登录不提供服务器部署权限，队友本地修改或构建的后端代码不会更新这台服务器。

开发联调需要在自己的电脑或自有服务器上部署 Web、Backend、数据库及所需的 QwenPaw、DeepTutor 和课堂处理服务，配置自己的账号与密钥。浏览器打开自己部署的 Web 地址，APK 在登录页「服务地址」改填自己的地址；现有 APK 可以直接切换，无需仅为改地址重新打包。同一部署内双端共用数据，不同部署的账号、聊天、课表、笔记和文件各自独立，切换地址不会迁移数据。本地电脑即可用于开发，不必先租公网服务器。

部署、地址选择和验收步骤见[队友部署、连接与验收](docs/team-handoff.md)。

## 当前能力

Android 和 Web 通过 Learning Backend 共用账号与文件。Backend 负责身份、授权、服务绑定和持久化。QwenPaw 负责执行 Agent 任务，DeepTutor 提供独立工作空间。本阶段可用笔记本创建和回读来验证 DeepTutor 连接。

Android 支持课表通知、手动录音及上传。匹配到唯一在上课的课次时，录音停止后自动上传。临时录音先保存在本机，关联课次后上传。Web 支持 CSV 课表导入、单双周排课、课堂播放和分析。教师、上课地点和教学周可同步到 Android。[Phase 2 启动与验收记录](docs/phase2-classroom.md)

Web 和 Android 提供「学习助手」入口，支持流式回复和接续同一段对话，按需查阅本人课堂与学习资料。[Phase 3 配置与验证](docs/phase3-assistant.md)

登录后可在「跟进」创建、暂停和完成定时事项，在更多菜单设置提醒偏好；课堂建议保留为次级入口，并设置免打扰时段及提醒频率。[Phase 4 启动与验证](docs/phase4-proactive.md)

个人工作空间可以从课堂建议定位到录音和课件，跨端编辑笔记与批注，并开展基于出处的练习、讨论和知识梳理。[Phase 5 部署与验证](docs/phase5-workspace.md)

## Windows 本地开发

安装 Git 和 Docker Desktop 后，克隆 `main`，在仓库根目录运行 `start-dev.cmd`。按提示创建本机账号，打开脚本打印的 Web 地址，默认为 `http://127.0.0.1:8080`。

首次部署、已有环境升级、API 密钥、Android 真机和整体验收请按[队友部署、连接与验收](docs/team-handoff.md)操作。

## 手动启动 Backend 和 Web

需要带 BuildKit 的 Docker Engine 和 Docker Compose。以下命令使用 Bash 和 OpenSSL，从仓库根目录运行。已有 `.env` 时保留该文件，跳过前三条命令。使用已有数据卷时沿用原 Compose 项目名和数据库密码。

```sh
cp .env.example .env
chmod 600 .env
sed -i "s/^POSTGRES_PASSWORD=$/POSTGRES_PASSWORD=$(openssl rand -hex 32)/" .env
docker compose up -d --build db backend agent-worker advice-worker web
curl --fail http://127.0.0.1:8010/health/ready
docker compose exec backend python -m learning.admin create-user alice
```

在提示符输入至少 10 个字符的密码，保存返回的用户 UUID。用该账号登录 `http://127.0.0.1:8080`。Web 和 Backend 默认仅绑定宿主机回环地址。开发环境通过 HTTP 访问时使用示例中的 `COOKIE_SECURE=false`。团队部署使用 HTTPS 反向代理并设置 `COOKIE_SECURE=true`。发布给客户端的入口只需代理 Web 的 `/` 和 `/api/`。两家 API 配置好后，执行 `docker compose up -d classroom-worker` 启用课堂处理。

PostgreSQL 16 保存用户、会话摘要、文件元数据和外部服务绑定，文件内容写入独立的 Docker 卷。Backend 启动时运行 Alembic 迁移。命名卷在 `docker compose stop` 和 `docker compose down` 后保留。备份时需同时保留数据库和文件卷。日志可用 `docker compose logs backend` 查看，客户端可用响应头 `X-Request-ID` 对应请求。

## 部署自己的公网环境

队友使用自己的服务器、域名、数据库、上传存储和服务配置。`learn.huangzhenghao.xyz` 已由维护者使用，体验该站点不需要、也不应重新配置它的 DNS 或隧道。

以下沿用仓库提供的 Cloudflare Tunnel 方案，将自己域名的 HTTPS 请求转发到项目内的 Nginx。也可使用自己的 HTTPS 反向代理；客户端需要访问同一入口下的 Web `/` 和 Backend `/api/`。Web 默认向浏览器当前站点发送 API 请求，随自己的 Web 部署连接对应后端。

使用 Tunnel 时，运行 Compose 的主机需要持久化磁盘，并能向 Cloudflare 的 Tunnel 端点建立出站连接（TCP 或 UDP 7844）。数据库、Backend 和 Web 均通过容器网络通信。

1. 在自己域名所属的 Cloudflare 账户中，选择自己有权管理、未被其他服务占用的主机名，为这套部署创建独立的远程管理隧道。配置自己的主机名，目标服务为 `http://web:8080`，末条回退规则为 `http_status:404`。
2. 从密钥管理器向部署进程提供此隧道专用的 `LEARNING_TUNNEL_TOKEN`，并按上文准备数据库密码。Cloudflare 管理 API Token 只供配置 DNS 和隧道时使用。首次部署使用新项目卷；更新时沿用相同的 Compose 项目名和卷。
3. 在自己的主机运行以下命令。连接器变为 Healthy 后，为自己选定的主机名新建启用代理的 CNAME，目标为该专属隧道的 `<UUID>.cfargotunnel.com`。

   ```sh
   docker compose -p learning-agent-public -f compose.yaml -f deploy/cloudflare.compose.yaml up -d --build
   ```

4. 在自己的 HTTPS 入口配置 HTTP 到 HTTPS 跳转。`apps/web/nginx.conf` 中现有的域名匹配跳转专用于维护者站点；自部署时按自己的域名调整该规则，或由自己的外层入口负责跳转。
5. 公网检查应覆盖 HTTPS 跳转、证书有效性、首页及未登录访问 `/api/me` 返回 401。通过自己的 Backend 创建验证账号，将验证脚本的 `WEB_ORIGIN` 设为自己的 HTTPS 地址，按[浏览器验证说明](docs/phase1-validation.md)执行登录、文件上传、下载和退出。APK 登录页填写同一个 HTTPS 根地址，不附加 `/api`，使用这套环境的账号登录。测试脚本的 `WEB_ORIGIN` 不会修改 APK 的默认地址。

Codex 临时演示的启动、备份和恢复步骤见[演示源站恢复说明](docs/demo-recovery.md)。

## Android

需要 JDK 17、Android SDK Platform 35、Android SDK Build Tools 和 API 26 以上模拟器或设备。设置 `ANDROID_HOME`，或通过 Android Studio 打开 `apps/android`。Windows 构建和真机连接见[队友部署指南](docs/team-handoff.md#3-安装-android-并连接)。以下为 Bash 命令。

```sh
cd apps/android
./gradlew :app:assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
adb shell am start -n dev.learning.agent.lan/dev.learning.agent.MainActivity
```

Android 初始「服务地址」为 `https://learn.huangzhenghao.xyz`，登录页可直接修改。体验线上版本保留默认值；自部署开发填自己的公网 HTTPS 根地址或启动脚本打印的 LAN 地址，使用对应环境的账号。登录后记住地址与会话；换服务器时先在「更多 → 设置」退出登录，再修改地址。不需要仅为更换地址重新打包 APK。

公网及局域网日常使用不要求 USB；连接远程服务不要求在手机旁运行本地 Docker。连接本机开发后端时，模拟器可填写 `http://10.0.2.2:8010`；USB 真机可运行 `adb reverse tcp:8010 tcp:8010` 并填写 `http://127.0.0.1:8010`，这种转发方式需要保持 USB/ADB 连接。手机的 `127.0.0.1` 指手机本身，不能直接代表电脑。各场景地址见[队友部署指南](docs/team-handoff.md#3-安装-android-并连接)。

同一部署中的同一账号可以查看 Web 上传的文件，点击文件可用系统文件选择器保存副本。Android 使用 Android Keystore 保护本机保存的登录令牌，重新打开 App 时自动恢复会话。主动退出会在服务端撤销令牌。覆盖升级沿用同一包名和签名，不主动清除登录与本机录音。明文 HTTP 仅在 debug 构建开启。

### 手动配置 Android 局域网连接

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

未绑定账号访问集成端点会收到 503。任务和笔记本请求只发往管理员为当前账号登记的实例。账号密码使用 Argon2，服务票据与会话凭据分别校验。每份文件按所有者鉴权，最大 64 MiB。文件上传采用原始请求体，文件名由 `POST /api/files?name=...` 的查询参数提供，文件列表和下载分别使用 `GET /api/files`、`GET /api/files/{id}`。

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


## 0.4.0：北邮课表与课程笔记

线上入口为 https://learn.huangzhenghao.xyz，Android 默认连接同一服务器，无需 USB 或本地 Docker。

Web 的“课表与资料 → 从学校教务系统导入”提供北邮课表书签：首次拖入书签栏，打开北邮教务并自行登录，在教务首页点击书签，回到学习助手预览、确认。浏览器的同源限制使普通网页不能直接读取另一个网站的登录页面，所以读取代码在学校页面运行。只传课表，不传学校密码、Cookie 或个人资料。Android 的“课表 → 从学校导入”在应用内登录学校，进入教务首页后自动读取并预览。整学期优先读取学期理论课表，重复导入跳过相同课次，冲突时不覆盖已有排课。

学校登录无法自动连接时，可选已保存 HTML 或 JSON。Web HTML 方式同时选择首页文件、配套文件夹的 xsdPerson.html 和完整学期 xskb_list.html。只选择某一周页面可能漏掉已结课的课程。

“管理课程”支持删除课程及全部课次、课堂录音、相关提醒，确认前显示影响；课件和笔记保留。文件上限 Web、Android、后端统一为 64 MiB。笔记支持课程归属、Markdown 阅读预览和受当前账号权限保护的图片附件。

构建 Android 前先在 apps/web 执行 npm ci，为本地公式渲染准备 KaTeX 资源；随后使用原 Android Gradle 工具链 assembleDebug。包名 dev.learning.agent.lan、versionCode 4，沿用已有签名可覆盖旧版并保留数据。


## 0.5.0：对话、学习、跟进

主导航收为三个入口，笔记默认显示排版后的正文，点“编辑”再修改；学习页按学期与课程聚合现有资料，不删除或合并原始课程记录。继续阅读会同步最近内容和页码；编辑中的草稿按账号保留在当前浏览器会话或 Android 会话中。课堂录音位于“学习 → 录音”和“对话 → ＋ → 课堂录音”，操作为开始、结束；再次开始会另存一段。Web 录音需要 HTTPS 和麦克风权限，先写入当前浏览器，关闭页面会中断录音；Android 继续使用后台录音服务。

对话传递模型实际产生的正文增量，发送接收成功即清空原草稿，手机收起键盘。生成时可停止，断流保留已收到的正文。模型的准备、检索和首字等待仍取决于上游；本版本没有用逐字播放模拟流式。

可直接交代一次性提醒，也可在跟进页选择时间。Android 在本机安排唤醒，并向服务器复核暂停、完成、免打扰和通知设置；系统限制或无网络会延后通知。Web 提供事项管理，不承诺浏览器关闭后的系统推送。设置和本机通知权限可从更多菜单进入。Android 包名和签名沿用旧版，versionCode 5，可直接覆盖安装；默认使用线上服务，无需 USB 或本机 Docker。


## 0.5.1：手机端对话细节

助手气泡两侧留白一致；回到最新消息使用悬浮箭头；输入框弱化边框。右侧主按钮随状态切换：空白时添加、输入后发送、生成时停止。学习搜索位于顶栏，按需展开。Android 支持 Markdown 表格；安装包沿用旧包名和签名，versionCode 6。

跟进页后续与 Agent 的协作方向见 [设计草案](docs/member-b-followup-direction.md)，其中复杂任务状态与成果接入仍待实现。本轮没有重做桌面工作空间。
