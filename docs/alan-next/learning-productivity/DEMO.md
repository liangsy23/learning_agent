# 两个学期的可重置演示

这是 Linux 本机的隔离验收。使用合成教材和随机学生，**不会去找、下载或转写现有学生的录音**。建议先看末尾的现场流程。第一次准备环境时按以下顺序操作。脚本均在本仓库，命令使用同一个 Bash 终端。不要在现有业务库、正式上游实例、真实手机或已经登录个人账号的浏览器中执行。

## 1. 新建测试环境

需要 Python 3.12、Node 22、Git、可运行 Chromium 的系统、Docker 或等价的独立本地测试服务。先确认回环端口 8010、18012、15471–15476、15495、15497–15501 可用。任何端口已被占用时保留原进程，换隔离主机。脚本默认对接本机 8010，不能直接改成在线地址。

从仓库根执行。下列 Docker 命令只建临时实例，实验库和阅读器随容器停止清除。需要保留进度时暂不执行清理。新建命令失败就先排查，不要沿用已存在的同名实例。

```bash
set -eo pipefail
umask 077
export REPO="$(git rev-parse --show-toplevel)"
export LAB="$(mktemp -d /tmp/alan-productivity.XXXXXXXX)"
export RUN_ID="alan-$(python3 -c 'from uuid import uuid4; print(uuid4().hex[:12])')"
export FILE_ROOT="$LAB/files" TEST_BACKEND=http://127.0.0.1:8010 COOKIE_SECURE=false
export ALAN_PRODUCTIVITY_DEMO=1 ALAN_DEMO_PORT_OFFSET=20
export RES_OPTIONS="attempts:1 timeout:1"
mkdir -p "$FILE_ROOT" "$LAB/shots"
touch "$FILE_ROOT/.alan-test-only"
cd "$REPO/services/backend"
python3.12 -m venv "$LAB/venv"
source "$LAB/venv/bin/activate"
python -m pip install -r requirements.txt pytest playwright
# 若系统已有 Chromium，也可直接 export ALAN_CHROMIUM=/usr/bin/chromium
python -m playwright install chromium
export ALAN_CHROMIUM="$(python -c 'from playwright.sync_api import sync_playwright; p=sync_playwright().start(); print(p.chromium.executable_path); p.stop()')"
test -x "$ALAN_CHROMIUM"

export POSTGRES_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
docker run -d --rm --name "$RUN_ID-db" --label "alan.qa=$RUN_ID" \
  -p 127.0.0.1:15471:5432 --tmpfs /var/lib/postgresql/data \
  -e POSTGRES_USER=alan_test -e POSTGRES_DB=alan_productivity \
  -e POSTGRES_PASSWORD postgres:16-alpine
export DATABASE_URL="postgresql+psycopg://alan_test:$POSTGRES_PASSWORD@127.0.0.1:15471/alan_productivity"
unset POSTGRES_PASSWORD
for i in {1..60}; do
  docker exec "$RUN_ID-db" pg_isready -h 127.0.0.1 -U alan_test -d alan_productivity && break
  sleep 1
done

verify_demo_db() {
  test "$PWD" = "$REPO/services/backend"
  test "$(docker port "$RUN_ID-db" 5432/tcp)" = "127.0.0.1:15471"
  test "$(docker inspect -f '{{index .Config.Labels "alan.qa"}}' "$RUN_ID-db")" = "$RUN_ID"
  PYTHONPATH=.:tests python - <<'PY'
from productivity_fixture import require_lab
from learning.db import engine
from sqlalchemy import text
require_lab()
assert engine.url.port == 15471 and engine.url.database == "alan_productivity"
with engine.connect() as c:
    assert c.scalar(text("select current_user")) == "alan_test"
    assert c.scalar(text("select current_schema()")) == "public"
    print("Verified isolated test database")
PY
}
verify_demo_db
alembic heads
alembic upgrade head
alembic current
```

预期单头 `0034`。`.alan-test-only` 是测试文件根内的哨兵。`require_lab()` 还要求本机地址、专用库名前缀、演示开关、实际库名匹配和启用 Python 断言。不要使用 `python -O`。不要打开命令跟踪或把密钥文件、数据库 URL 和测试口令贴进日志。

## 2. 准备独立阅读器

`tests/run_isolated.py` 全量回归用 15472、15473 两个独立笔记服务和 15475 的 PDF 阅读器。两学期演示另用 15495、15498、15500，三人独享各自的 DeepTutor。只做演示可省去前三个。回环端口 15497、15499、15501 留给演示时的模型协议替身。各套均需未绑定的新地址。重复生成时换新端口偏移和相应阅读器，或整套重建临时环境。

以下用根目录所列 DeepTutor 提交构建。已有匹配的独立镜像可跳过构建，设 `DT_IMAGE` 指向该镜像。要能加载 `fitz`、渲染 PDF 并使用原生笔记接口。此次云端实际复用预装上游镜像，在临时阅读器中补装了 `PyMuPDF==2.2`，未覆盖原镜像。

```bash
export DT_SRC="$REPO/../integration-upstream/DeepTutor"
test "$(git -C "$DT_SRC" rev-parse HEAD)" = 122cd9846e692fe8e5637815a626e906d4f7dc9c
export DT_IMAGE="$RUN_ID-deeptutor"
docker buildx build --load -f "$REPO/deploy/deeptutor.Dockerfile" \
  --build-context alan_deeptutor="$REPO/integrations/deeptutor" \
  -t "$DT_IMAGE" "$DT_SRC"

wait_demo_url() {
  for i in {1..120}; do
    if curl --noproxy '*' -fsS "$1" -o /dev/null 2>/dev/null; then return 0; fi
    sleep 1
  done
  echo "测试服务未就绪" >&2
  return 1
}
for port in 15472 15473 15475 15495 15498 15500; do
  docker run -d --rm --name "$RUN_ID-reader-$port" --label "alan.qa=$RUN_ID" \
    --security-opt=no-new-privileges -p "127.0.0.1:$port:8001" \
    -e DEEPTUTOR_HOME=/runtime "$DT_IMAGE" \
    python -m uvicorn deeptutor.api.main:app --host 0.0.0.0 --port 8001 --no-access-log
  wait_demo_url "http://127.0.0.1:$port/openapi.json"
done
export DESKTOP_TEST_UPSTREAM=http://127.0.0.1:15472
export DESKTOP_TEST_UPSTREAM_B=http://127.0.0.1:15473
export ALAN_TEST_READER=http://127.0.0.1:15475
```

## 3. 构建客户端，启动本地服务

Node 22 安装 Web 依赖后再构建 Android，后者会复制 KaTeX 和报告资源。只有需要 Android 时才执行第二段。`--offline` 只适合已准备好全部 Gradle 依赖和 SDK 的构建机，首次联网安装去掉该参数。

```bash
cd "$REPO/apps/web"
npm ci
npm run build
node scripts/test-study-ui.mjs
node scripts/test-lesson-path.mjs
node scripts/test-evidence.mjs
node scripts/test-experiments.mjs
BACKEND_ORIGIN="$TEST_BACKEND" node node_modules/vite/bin/vite.js preview \
  --host 127.0.0.1 --port 15476 --strictPort >"$LAB/web.log" 2>&1 &
WEB_PID=$!
wait_demo_url http://127.0.0.1:15476
kill -0 "$WEB_PID"
```

```bash
cd "$REPO/apps/android"
# JAVA_HOME 指向 JDK 17，ANDROID_HOME 中安装 SDK 35 和 platform-tools。
./gradlew --offline --max-workers=3 -PalanApplicationId=dev.learning.agent.productivity \
  :app:compileDebugKotlin :app:testDebugUnitTest :app:assembleDebug :app:assembleDebugAndroidTest
```

以下开关只对本终端启动的测试进程有效。新生成的学生是唯一的演示对象。这里不需要用户密钥，不需要开放外网入站，不要从其他项目复制配置。

```bash
cd "$REPO/services/backend"
export LEARNING_SHARED_MEMORY=true LEARNING_INDEPENDENT_VARIANTS=2
export LEARNING_EXPERIMENT_MODEL=false
start_demo_api() {
  verify_demo_db
  python -m uvicorn learning.main:app --host 127.0.0.1 --port 8010 \
    --no-access-log >>"$LAB/backend.log" 2>&1 &
  API_PID=$!
  wait_demo_url "$TEST_BACKEND/health/ready"
  kill -0 "$API_PID"
}
stop_demo_api() {
  test "$(ps -p "$API_PID" -o args=)" = "python -m uvicorn learning.main:app --host 127.0.0.1 --port 8010 --no-access-log"
  kill -TERM "$API_PID"
  wait "$API_PID" || test "$?" -eq 143
}
run_demo() {
  verify_demo_db
  PYTHONPATH=. python "tests/productivity_$1.py" "${@:2}"
}
start_demo_api
run_demo fixture --queued --out "$LAB/students"
```

`$LAB/students` 保存两本合成教材、一份插讲课件、作业、另课资料、通知、转写、三名合成学生的清单与私有登录文件。生成器通过登录、课次、文件、分块上传、真实索引和答题夹具写入。`--queued` 让第一名学生的录音等候定向处理。演示用 64 秒静音 WAV，59.5 秒是疑点位置。合成转写与原句是可重放的测试数据，不能据此评价 ASR。

## 4. 顺序重放两个学期

保持服务运行，执行下列命令。各步需使用同一个 `$LAB/students`，不要在自动测试中途修改当前对话。默认桌面 1340 像素、窄屏 390 像素，真实网页通过 `http://127.0.0.1:15476` 访问同源 API。若需在另一台电脑查看，应另设受控本地转发，不要把该回环地址当作公网入口。

```bash
cd "$REPO/services/backend"
demo_args=(--data "$LAB/students" --screenshots "$LAB/shots")
run_demo journey lesson "${demo_args[@]}"
# 此时可以做 Android 的 storage、lesson、links 三个检查
run_demo teaching "${demo_args[@]}"
# 此时做 Android teaching，后续步骤会切换当前对话
run_demo journey before "${demo_args[@]}"
run_demo experiments "${demo_args[@]}"
stop_demo_api
start_demo_api
run_demo experiments --resume "${demo_args[@]}"
# 此时做 Android experiment
run_demo journey after "${demo_args[@]}"
# 另开浏览器上下文，不使用真实麦克风，也不发起转写
run_demo capture --data "$LAB/students"
```

`productivity_boundary.py` 在每段脚本期间只对合成账号启用回环的 QwenPaw 协议替身，任务按实际编号交给原 Worker。`lesson` 定向替换语音识别与课堂模型输出。登录、API、PostgreSQL、文件、索引、DeepTutor 页面及批注、后台状态、权限校验、题目和实验判分都走项目代码。脚本结束后协议替身随即关闭，已保存内容可读，手工发起新的模型请求另需正常运行的上游。生成目录只供本机查看，禁止上传登录文件或带个人信息的截图。

### 第一学期

1. 打开旧课「微波技术」的课堂录音，定位 59.5 秒，点「标记此刻与补读」。选择主书、课件、补充教材和作业，原页选课件 13。服务端已保存但浏览器收不到响应时，重试不重复标记。
2. 处理完成后，从前一句开始回听，检查原话关联的课件 13、乙书 PDF 155 和作业 PDF 2。读甲书印页 86–88，接课件 12–14 和原声，读乙书印页 143–145（PDF 155–157）到例题结束。先停在同页推导前，做作业第 3 题，回甲书 89。查看原图、打开原页、追加两行批注，再出题、写理由、提交和更正。`lesson` 会核对实际持久化结果。
3. 单独复测浏览器实录可运行 `capture`。它通过 Chromium 合成麦克风直接录 WAV，读第 13、14 页并各点一次，中断上传回执、刷新、再传，检查实际返回的两份原始标记和 WAV 摘要。对尚未转写的音频不展示教师原话。

### 第二学期与三个可变条件

| 改动 | 实际步骤 | 应观察到的变化 |
| --- | --- | --- |
| 只改老师要求 | `journey before` 上传只改一条要求的更正通知，将「推导不要求」改为「推导也要求」，保存后复核并恢复原选择 | 读到乙书 PDF 158，多一项推导练习。原读图答案、其他步骤和返回页不变。旧路线被拒，重新获取后可用 |
| 只换学生历史 | `teaching` 在「射频电路」的同一份作业上问「我只有十五分钟，这道匹配题从哪里开始？」 | 两次独立变式的学生看到共同步骤和变化条件，旧题能回原页。受助学生先核对一个新点，错后只补一步再换题，做对接回原题。空账号没有他人的原答。紧迫提问下无实验邀请 |
| 只改工程条件 | `experiments` 在学生主动探索后，先记录预测，固定参考面、频率和 50 Ω 参考阻抗。对 30+j40 Ω 串联 −j40 Ω，再只改为 50+j40 Ω。另一个账号移动断点 | 前者电抗消掉但实部 30 Ω，反射系数 −0.25，驻波比 5/3。后者匹配，驻波比 1。波速 2×10⁸ m/s 时 0.8 μs 为 80 m，1.2 μs 为 120 m。实际随机波速要用界面数值重算 |

实验后先保留到跟进，再做一组未预览过的条件。网页故意截断一次判分回执，重试和回访不产生两份分数。CSV 使用合成测量文件演练空值和乱序，原始行顺序保留。`--resume` 检查重启后的实验结果。`journey after` 再查原批注、原答和对话，先前的短测加上独立迁移题使匹配判断可以跳过。将实验记录改成「存疑」再问时变回先核对，撤销存疑后恢复。

## 5. Android 跨端检查（可选）

在专用的空白 AVD 上测试。安装前确认应用 ID 是 `dev.learning.agent.productivity`。测试仅接受与指定机名匹配、启动完成的 `emulator-数字`，通过 `adb reverse` 连接回环地址 8010，不使用 App 的默认地址。口令从私有文件走标准输入交给调试应用，用后删除。已登录的其他账号不会被清理。新建演示数据后若账号变了，应使用另一台全新的测试 AVD。

下面用本次的 API 28、x86_64 举例。常规支持硬件加速的开发机可省略 `-accel off`。没有缓存时需要先通过 SDK Manager 安装对应系统镜像、模拟器与 platform-tools。确保 `ANDROID_HOME` 与 SDK 安装位置一致。

```bash
cd "$REPO/services/backend"
export PATH="$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$ANDROID_HOME/cmdline-tools/latest/bin:$PATH"
export ANDROID_AVD_HOME="$LAB/avds"
export ANDROID_ADB_SERVER_PORT=15037 ANDROID_SERIAL=emulator-5588
mkdir -p "$ANDROID_AVD_HOME"
echo no | avdmanager create avd --name AlanProductivity --package 'system-images;android-28;default;x86_64'
adb start-server
emulator -avd AlanProductivity -port 5588 -no-window -no-snapshot -no-audio \
  -gpu swiftshader_indirect -accel off >"$LAB/emulator.log" 2>&1 &
EMU_PID=$!
adb -s "$ANDROID_SERIAL" wait-for-device
adb -s "$ANDROID_SERIAL" shell getprop sys.boot_completed
```

`sys.boot_completed` 输出 1 后，将下面各行插入第 4 节标出的检查点。每个检查点作为一次独立的 instrumentation 运行，按实际顺序执行。仿真机首启可能需要几分钟。

```bash
phone_step() {
  run_demo android --avd AlanProductivity --data "$LAB/students" "$@"
}
# journey lesson 后
phone_step --install storage
phone_step lesson
phone_step links
# teaching 后
phone_step teaching
# experiments --resume 后，journey after 前
phone_step experiment
```

另可单测安卓录音。仅在上述专用模拟器上操作，须以 `-no-audio` 启动，确认没有接入宿主麦克风。安排在 `journey after` 和 `capture` 网页流程完成之后，学生当前无进行中课次，保持自动录音关闭。下列命令只给这个测试包临时授予录音权限，原来未授予时结束即撤销。它调用系统录音服务，快速标记两页，停止，关联课次，连续同步两次，从后端读回 WAV 并检查文件摘要和每个标记在真实音频范围内。此处验证文件与计时，不评估语音识别。

```bash
ALAN_SIMULATED_MIC=1 phone_step --install capture
```

另一个 `echo` 检查可从空白的专用演示数据独立运行。先设置与学生对应的三套未占用阅读器和 `ALAN_DEMO_PORT_OFFSET`。也可在上述主流程全部结束后使用同一账号，等待前一次邀请和最近学习卡满一小时冷却时间，并保留每日额度。`--prepare-echo` 会主动申请一次新的回波实验并改变当前对话，不要穿插在前述流程之间。

```bash
phone_step --install --prepare-echo echo
# 已生成邀请，需要在本次状态重试时只执行下一行
# phone_step echo
```

## 6. 整套回归与升级演练

`run_isolated.py` 在同一个测试数据库内创建随机 schema、临时文件夹和 18012 端口的新 HTTP 服务。内部实际执行 `python -m pytest tests -q --disable-warnings --maxfail=3`。每次结束只删除它创建的 schema。不同运行共用一个端口和日志路径，应串行执行。模型协议替身和模拟器均无需常开。笔记与原页验收仍需第 2 节的三套服务。无阅读器时的跳过必须单列。

```bash
cd "$REPO/services/backend"
verify_demo_db
ALAN_ISOLATED_TEST_DB=1 PYTHONPATH=. python tests/productivity_upgrade.py
verify_demo_db
LEARNING_SHARED_MEMORY=false ALAN_ISOLATED_TEST_DB=1 PYTHONPATH=. python tests/run_isolated.py
verify_demo_db
LEARNING_SHARED_MEMORY=true ALAN_ISOLATED_TEST_DB=1 PYTHONPATH=. python tests/run_isolated.py
```

单测可在运行器后追加路径。若在 8010 直接运行 `python -m pytest -q`，应先核验从空库启动且没有演示账号和排队录音的测试实例。旧链路需要独立的队列。`productivity_upgrade.py` 用 Git 内的固定基点起旧应用，逐表比对行与文件摘要，需本地已有基点对象。只对新增表尚无业务写入的临时 schema 运行回退。

## 7. 单独接真实上游（可选）

只在批准用于合成样本的隔离服务上操作。没有密钥时停在第 6 节。以下脚本不会扫描既有账号，也不会接受用户音频路径。实际调用受网络、模型版本和服务配额影响。不要提交任何上游部署凭据。

### 合成中文 → 真实语音识别 → 课堂理解

先安装 ffmpeg，并根据原项目配置在环境中提供 `SPEECH_API_KEY`、`CLASS_MODEL_KEY`。本地合成模型使用 [sherpa-onnx 的 vits-melo-tts-zh_en 归档](https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-melo-tts-zh_en.tar.bz2)。以下命令假设已经把对应归档存到 `$LAB`。脚本自行生成短音频、建立新账号、上传并分两次领取本次任务，先核实真实识别再独立检查固定原文。

```bash
cd "$REPO/services/backend"
python -m pip install --target "$LAB/tts-lib" sherpa-onnx==1.13.8 numpy==2.5.5
echo "826530766943389dad1512371db97997f51676922039268178105d79b5db8217  $LAB/vits-melo-tts-zh_en.tar.bz2" | sha256sum -c -
tar -xjf "$LAB/vits-melo-tts-zh_en.tar.bz2" -C "$LAB"
verify_demo_db
ALAN_LIVE_SYNTHETIC=1 CLASS_MODEL_NAME=deepseek-chat \
  SPEECH_RESOURCE_ID=volc.seedasr.sauc.duration \
  ALAN_MELO_TTS="$LAB/vits-melo-tts-zh_en" PYTHONPATH=".:$LAB/tts-lib" \
  python tests/productivity_live.py
```

`Verified slide pages` 是本次真实 ASR 的课件结果。`Fixed transcript only` 是把同一段合成朗读的原文直接交给理解模块的独立对照，两者不能混报。还可重新核库后，在末行 `python tests/productivity_live.py` 后加 `--pauses` 另跑一遍。它用相同文字逐句合成，句间插入 650 毫秒静音，使用新账号，重新请求两家服务。检查 `ASR run located slide 41` 以及专业名词，不要只看脚本的退出码。

### QwenPaw 原生调用

准备一套从未绑定其他人的测试 QwenPaw（本机 15506）和测试 DeepTutor（15507）。生成一份新的合成主体 UUID，作为这套 QwenPaw 的 `LEARNING_SUBJECT`。仅在这套独立服务上配置 `LEARNING_NATIVE_TOOLS=false`，工作目录和密钥目录独立。启动和插件注册逻辑可对照 `deploy/upstreams.compose.yaml`、`integrations/qwenpaw/learning_runtime.py` 和 `deploy/dev_setup.py` 的 `qwenpaw()`。通过原生安装接口安装当前分支的 `integrations/qwenpaw` 插件，状态须为 `active`。模型选择使用该实例支持的实际名称。不要运行整套开发引导程序去覆盖现有账号。

```bash
cd "$REPO/services/backend"
python -c 'from uuid import uuid4; print(uuid4())' > "$LAB/runtime-owner"
export LEARNING_SUBJECT="$(cat "$LAB/runtime-owner")"
# 先使用该主体在独立测试实例上配置原生服务与模型，随后检查健康状态
wait_demo_url http://127.0.0.1:15506/api/healthz
wait_demo_url http://127.0.0.1:15507/openapi.json
native_args=(--data "$LAB/native" --subject-file "$LAB/runtime-owner")
ALAN_LIVE_SYNTHETIC=1 run_demo runtime "${native_args[@]}"
ALAN_LIVE_SYNTHETIC=1 run_demo runtime "${native_args[@]}" --teaching
ALAN_LIVE_SYNTHETIC=1 LEARNING_EXPERIMENT_MODEL=true run_demo runtime "${native_args[@]}" --experiment
```

第一条新建账号并验证作业页出题、隐藏答案和回执，第二条核对实际跨学期提问，第三条要求模型选参且预演合格，退到规则不会判为模型测试成功。此项未测试允许原生宿主命令或真实回调写入的模式。现有上游镜像与本仓库的 shell 补丁摘要兼容性见 [测试报告](TEST_REPORT.md)，不要关闭校验来强行启用宿主工具。

## 8. 结束与重置

只关闭本次专用终端中按以上步骤启动的进程和带本次随机标签的临时容器。本机样例文件和截图保留在 `$LAB`，其中包含私有登录文件，禁止把整个目录作为展示材料。重演使用新目录、独立账号和空白测试库。不要清空既有数据库。试用指标与合成回放见 [EVALUATION.md](EVALUATION.md)。

```bash
cd "$REPO/services/backend"
stop_demo_api
if test -n "${WEB_PID:-}" && kill -0 "$WEB_PID" 2>/dev/null; then
  case "$(ps -p "$WEB_PID" -o args=)" in
    "node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port 15476 --strictPort") kill -TERM "$WEB_PID" ;;
  esac
fi
if test -n "${EMU_PID:-}" && kill -0 "$EMU_PID" 2>/dev/null; then
  test "$(adb -s "$ANDROID_SERIAL" emu avd name | head -1 | tr -d '\r')" = AlanProductivity
  adb -s "$ANDROID_SERIAL" emu kill
fi
test -n "$RUN_ID"
docker ps -q --filter "label=alan.qa=$RUN_ID" | xargs -r docker stop
```
