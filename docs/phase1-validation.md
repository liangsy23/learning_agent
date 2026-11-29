# Phase 1 验证记录

2026-11-29 在云开发环境中执行。核心服务使用 PostgreSQL 16、FastAPI 和 Nginx。QwenPaw 与 DeepTutor 分别用独立进程和 Compose 容器验证过，版本见根目录 README。

| 验收项 | 本次验证与结果 |
| --- | --- |
| Backend 与数据库 | Alembic 从空 PostgreSQL 建表，`/health/ready` 通过。上传文件后重启数据库和 Backend，原会话、所有者及 73 字节内容均保留，SHA-256 为 `2257a5bdc1b9b9a7b0152e268af3aedd51ef7c640d91c401bbd3105ad455a6dc`。 |
| 用户及文件权限 | 2 项真实 HTTP 验收测试通过，覆盖双账号、密码错误、注销撤销、跨账号读取 404、未登录 401、无服务绑定 503、用户凭据调用工具接口被拒、文件名校验、16 MiB 上限和写请求头。 |
| Web | TypeScript 和 Vite 生产构建通过。Chromium 对 Vite 开发入口和 Nginx 容器入口分别完成登录、上传、下载、刷新、退出。下载与上传的 SHA-256 同为 `b832d3ac27fc2f9775a9562bb9960bd8fa499384eb562b2c0c0ab138783ff31f`。 |
| Android | Gradle Wrapper 校验发行包并完成 `:app:assembleDebug`。API 35 x86_64 模拟器安装 APK 并显示登录页。通过 `adb reverse tcp:8010 tcp:8010` 和 `http://127.0.0.1:8010`，Compose 界面测试从登录页进入个人文件列表，读到 Chromium 上传的 `browser-3a455cca.txt`，随后退出并回到登录页。AndroidJUnitRunner 返回 `OK (1 test)`。 |
| QwenPaw 任务与 SSE | 经 Nginx、Backend、独立 QwenPaw 容器提交任务 `task-03dce2870461`，轮询得到 completed。另一条独立请求收到 23 个 SSE 数据帧及完成事件。 |
| QwenPaw 自定义工具 | 两次请求均有 `foundation_probe` 成功执行的结构化结果。真实 Backend 返回同一测试账号和不同回执，分别为 `1a13121bd1844c158fa7b40ab3dd7f9e`、`d3b7204a0d154247bfd86ecbbb822e48`。 |
| DeepTutor 业务 API | 经 Backend 向独立 DeepTutor 容器创建笔记本 `2904653f`，列表接口回读到相同 ID。 |

**模型验证边界**　QwenPaw 的任务调度、工具执行、HTTP 回调和 SSE 使用真实服务。模型提供方使用本地确定性 OpenAI 兼容测试程序。当前环境未配置商业模型密钥，真实模型选取工具的表现和推理效果需在选定供应商后另测。

## 复现

- **后端与权限测试**　在一次性测试数据库上启动原生 Backend，测试进程和服务使用同一个 `DATABASE_URL`。在 `services/backend` 的 Python 3.12 虚拟环境中执行 `pip install -r requirements.txt pytest` 和 `python -m pytest -q`。本机 HTTP 测试服务设置 `COOKIE_SECURE=false`。可用 `TEST_BACKEND` 改写默认地址 `http://127.0.0.1:8010`。测试会创建临时命名的账号和文件。
- **重启持久化**　用 Web 登录后上传一个小文件，记下文件散列。在测试栈运行 `docker compose restart db backend`，等待就绪。在同一个浏览器会话下载原文件并比较散列。
- **浏览器测试**　在虚拟环境安装 `playwright`。设置 `WEB_ORIGIN`、`ACCOUNT_NAME`、`ACCOUNT_PASSWORD`、`CHROMIUM_PATH`，在仓库根目录执行 `python deploy/verify_web.py`。使用测试账号，脚本会上传一个独立命名的文件。
- **Android 与 Web 互通**　按 README 安装 APK，先用 Web 上传带有唯一文件名的样本，再在 Android 登录同一账号查看文件。云环境里的模拟器没有通往 `10.0.2.2` 的路由，本次使用 ADB 反向端口转发，在登录页把服务地址改为 `http://127.0.0.1:8010`。
- **已部署的两项上游服务**　完成 README 中的账号绑定、插件安装和模型配置。在有 `httpx` 的 Python 环境设置 `ACCOUNT_NAME`、`WEB_ORIGIN`，运行 `python deploy/verify_deployment.py`，按提示输入密码。脚本通过同一客户端入口创建笔记本、提交任务、打开 SSE、校验两份真实工具回执并注销。配置真实供应商时，这两次任务会调用所选模型。
- **无商业密钥的完整链路测试**　准备 Python 3.12、uv 和两个独立的上游环境。设置 `LAB_UPSTREAM` 为检出目录的父目录，执行 `bash integration-research/lab/setup.sh` 准备固定版本及其依赖。让原生 Backend 在 8010 端口运行，并在验证进程中设置相同的 `DATABASE_URL`。使用已安装 Backend 依赖的 Python 执行 `python deploy/verify_integrations.py`。可用 `--backend` 改写地址。该脚本创建测试账号，拉起临时的 QwenPaw、DeepTutor 和协议测试服务，校验完整工具回执，再关闭临时进程。

### Android 跨端界面测试

使用专门的测试账号，先在 Web 上传一个样本并记下文件名。在已启动 Backend 的开发机上，从仓库根目录执行以下命令。测试从实际的 Compose 登录页输入凭据，检查账号和文件名后退出。测试设备同一时间只连接一台，或通过 `ANDROID_SERIAL` 选择目标。

```bash
cd apps/android
./gradlew :app:assembleDebug :app:assembleDebugAndroidTest
adb install -r app/build/outputs/apk/debug/app-debug.apk
adb install -r -t app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
adb reverse tcp:8010 tcp:8010
python3 - <<'PYTHON'
import getpass
import shlex
import subprocess

args = ["am", "instrument", "-w",
        "-e", "account", input("测试账号: "),
        "-e", "password", getpass.getpass("测试密码: "),
        "-e", "file", input("Web 已上传的文件名: "),
        "dev.learning.agent.test/androidx.test.runner.AndroidJUnitRunner"]
result = subprocess.run(["adb", "shell", shlex.join(args)], text=True, capture_output=True)
print(result.stdout)
if result.returncode or "OK (1 test)" not in result.stdout:
    raise SystemExit("界面测试未通过")
PYTHON
```

本次云主机没有 KVM 加速。首次运行时 Android 系统因冷启动超过时限终止了测试进程。在该测试模拟器上预编译测试包、临时关闭系统的进程启动等待检查并关闭窗口动画后，上述界面检查通过。

可借助 instrumentation 参数 `-e origin` 指向其他测试 Backend。
