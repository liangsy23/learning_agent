# 验收记录

固定基点 `f64eb2585925b5143069774d450b6137e289834b`，工作分支 `feat/alan-learning-productivity`。测试使用仓库源码与专用合成账号。完整命令、执行顺序和测试保护见 [DEMO.md](DEMO.md)，阶段性失败、修复和复跑记录见 [PROGRESS.md](PROGRESS.md)。

## 运行条件

| 项目 | 实际环境 |
| --- | --- |
| 后端 | Python 3.12.14 独立 venv、FastAPI 0.165.0、SQLAlchemy 2.1.9、psycopg 3.3.9、Alembic 1.20.1、pytest 9.2.0 |
| 服务 | Docker 29.9.2、Compose v2.40.3、PostgreSQL 16.16。临时数据库、独立文件根、独占测试端口、按用户分配的 DeepTutor。测试脚本按任务编号调用 Worker |
| Web | Node 22.24.0、npm 11.19.1、Playwright 1.66.1、Chromium 156.0.8078.79，桌面 1340 和窄屏 390 像素 |
| Android | Temurin 17.0.13、Gradle Wrapper 8.9、SDK 35、Android 9 API 28 x86_64 软件模拟器，独立调试包名 `dev.learning.agent.productivity` |

本地 `TEST_BACKEND=http://127.0.0.1:8010`，`COOKIE_SECURE=false`。运行数据库测试前检查回环地址、专用端口 15471、库名 `alan_productivity` 及独立文件根。生成器还检查测试哨兵与显式授权开关。全量回归使用同一专用库内全新的随机 schema 和单独的临时文件夹与 HTTP 服务。没有在业务库上运行迁移或测试。

## 1. 后端、迁移与兼容

在 `services/backend` 安装 `requirements.txt` 和 pytest 后，核库，运行 `alembic heads`、`alembic upgrade head`、`alembic current`。基点单头 0030，最终单头 0034。启动 `python -m uvicorn learning.main:app --host 127.0.0.1 --port 8010 --no-access-log`，等待 `/health/ready`，改动后重新启动。早期直接执行 `python -m pytest -q` 和指定测试文件。最终使用 `tests/run_isolated.py`，它从空 schema 安装、在回环 18012 启动本次源码并执行完整 pytest。每项结束后回收自己的 schema。

| 核库后实际执行的内容 | 结果 | 退出码 |
| --- | --- | --- |
| 基点 `python -m pytest -q` 首次 | 431 通过、1 跳过、1 失败。双租户文档服务未配齐，模拟上游地址解析慢导致请求超时 | 1 |
| 配置两套独立 DeepTutor 并限定测试进程的 DNS 等待后重跑上述两例 | 2 通过 | 0 |
| 基点先写三条能力回归，显式运行 `tests/productivity_regressions.py` | 3 失败。对应批间更正、独立证据、复阻抗判分器尚不存在。后来并入 `test_productivity_regressions.py` | 1 |
| `ALAN_ISOLATED_TEST_DB=1 PYTHONPATH=. python tests/run_isolated.py`，默认关闭共享记忆 | **550 通过，0 跳过**，2 警告，281.79 秒 | 0 |
| 同一命令增加 `LEARNING_SHARED_MEMORY=true` | **550 通过，0 跳过**，2 警告，355.71 秒 | 0 |
| `ALAN_PRODUCTIVITY_DEMO=1 ALAN_ISOLATED_TEST_DB=1 PYTHONPATH=. python tests/productivity_upgrade.py` | 0030 写入后升级两次，回退至 0030，再升级到 0034。旧 43 表、336 行与 8 个文件的摘要一致，新增 10 表 | 0 |

两次 550 项是同一批用例的两种配置。两条警告来自 FastAPI 依赖的 OpenTelemetry 日志接口弃用、Starlette TestClient 使用 httpx 的弃用提醒。升级演练从 Git 中提取指定基点的真实服务和迁移，用旧 FastAPI 写入合成数据，排除迁移版本表后逐表比较。**回退只在新增表尚未写入数据时验证**。有新数据时直接降级会丢弃新表。

原回归中保留旧录音与上传、课程文件与笔记、阅读器、多个附件及阅读范围、普通问答、教学复核、带学与技能、练习和学习建议、权限和考核限制。包含 `test_classroom.py`、`test_study_pages.py`、`test_attachment_material.py`、`test_agent_recall.py`、`test_transfer_review.py`、`test_study_guide.py`、`test_study_skills.py`、`test_advice.py`。仓库根执行 `docker compose config --format json`，仅核对渲染后的默认值、阈值及 Worker 开关，未启动业务栈。

### 重点反例

- 双端标记重试、过时的版本和失效链接。60 秒音频分片、60 段文本批次、只在第 41 页出现的依据、同一句原话对应三份资料。拿正确原句却把要求说反时拒用。往年、条件句、教师改口、未识别说话人和多考核场次分开处理。
- 过期和新近错误、受助、猜测、争议、撤销、旧资料撤权及不同主体。普通题毫秒与专项秒对齐。跨教材同技能、同书异技能、不同所求量、条件换序、单位与指数写法、实验题重复作普通题不能重复计分。
- 额外实验的静默条件、拒绝后重进、到期、越权、断线重试、并发重放、篡改分数和预测前答案隐藏。数值测试覆盖正负电抗、补偿后仍失配、完全匹配、全反射、非有限值、80／120 米、信息不足及带缺测和乱序的 CSV。

## 2. Web 与跨端流程

`apps/web` 中依次运行 `npm ci`、`npm run build`、`node scripts/test-study-ui.mjs`、`node scripts/test-lesson-path.mjs`、`node scripts/test-evidence.mjs`、`node scripts/test-experiments.mjs`，均退出 0。安装 259 个包，npm 对 esbuild 的安装脚本有提示。补上阅读器麦克风入口后重新构建，379 个模块，8.40 秒。四份脚本覆盖 23 个课程名称与原有界面状态，以及标记重试与页码、帮助时机与撤销、预测重试与波形单位。

在 `services/backend` 按 [演示第 4 节](DEMO.md) 调用以下脚本，网页通过 15476 访问，与后端同源。每个流程使用唯一演示目录，前后步骤共享同一批学生。静音课堂的语音识别与理解采用测试夹具，聊天使用回环模型协议替身。真实执行浏览器、登录与会话、HTTP、文件、数据库、索引、Worker、DeepTutor 原页与批注、判分和撤销。真实外部模型另测，见第 4 节。

| 脚本 | 检查的实际结果 |
| --- | --- |
| `productivity_fixture.py --queued` 和 `productivity_journey.py lesson` | 三名新学生。第一学期 59.5 秒的疑点对应原声、讲义 PDF 13、补书 155、作业 2。读甲书 86–88，插讲 12–14，乙书印页 143–145，做第 3 题，回甲书 89。两次批注保留旧内容，出题、作答、理由和订正有回执 |
| `productivity_teaching.py` | 相同的新课作业和提问。两份独立不同变式的学生跳过已验证步骤。受助学生先核对，错误后只补一步，换题正确后回原题。空学生不引用别人历史。检查发往模型协议的本人原答和旧题入口 |
| `productivity_journey.py before` | 仅改变教师要求后，原路线失效，新增读到 PDF 158 和推导题，读图成绩不变。赶时间不追加邀请。记录独立的实验前短测 |
| `productivity_experiments.py` | 阻抗与回波两种邀请都从真实消息进入。先预测再调参，移动断点并重算，查看原始 CSV 行，换题判分。丢失判分回执后重试不重复记分 |
| 重启后 `productivity_experiments.py --resume`、`productivity_journey.py after` | 原页批注、原答、教学和换题结果可重读。匹配判断从先核对变成跳过。将实验证据标为存疑后又先核对，撤销存疑恢复跳过 |
| `productivity_capture.py` | 1340 和 390 像素下用浏览器虚拟麦克风录制 WAV，分别在 PDF 13 和 14 点击。服务端写入后截断响应，重载后从 IndexedDB 重传，录音摘要与原始点击逐项一致，每次点击只留一份 |

最后另建三名学生和三个干净的阅读器，将端口偏移从 20 改为 60，从 `fixture --queued` 到 `capture` 按手册重放一次。所有步骤均退出 0。修复跨学科误判后，再次重启并重复 `journey after`，仍能根据存疑和撤销恢复正确教学选择。旧答的时间、冷却场景和学生历史由隔离测试数据提供。真实流逝一个学期的学习效果尚无数据。

## 3. Android 构建与设备检查

先在 Web 安装依赖，随后在 `apps/android` 使用下列命令。强制重建执行 70 个任务，耗时 83 秒，退出 0。补充回波仪器用例后再次构建，耗时 6 秒。录音计时修正后，去掉 `--rerun-tasks` 再构建，耗时 14 秒，退出 0。检查 `app/build/test-results/testDebugUnitTest` 中的 XML，`LessonTapTest` 3 项、`TeachingReceiptTest` 和 `PracticalTest` 各 2 项，**7 项 JVM 测试通过**，无失败或跳过。

```bash
./gradlew --offline --max-workers=3 --rerun-tasks -PalanApplicationId=dev.learning.agent.productivity \
  :app:compileDebugKotlin :app:testDebugUnitTest :app:assembleDebug :app:assembleDebugAndroidTest
```

以下是不同阶段在同一专用模拟器上逐项运行的 **7 个不同仪器检查点**，各返回 `OK (1 test)`。使用独立 ADB 端口、`adb reverse` 和回环 8010，专用登录文件一次性传入应用。复跑方法见 `services/backend/tests/productivity_android.py` 及 [演示第 5 节](DEMO.md)。表内记录各项的一次成功执行，重复运行不重复计数。

| 检查点 | 观察结果 | 秒 |
| --- | --- | ---: |
| `storage` | 3 个点击重开后可读，资料失效仍保留时间点 | 2.769 |
| `capture` | 使用关闭宿主音频的模拟器，前台录音、快速标记两页、停止、关联课次、同步两遍。后端取回的 WAV 与本机摘要一致，两个时间点均在文件内，录音权限恢复原状 | 81.475 |
| `lesson` | 读到网页疑点，打开补充教材 155 页，返回主教材 89 页 | 155.080 |
| `links` | 从同一原声定位对应的补书原页 | 143.917 |
| `teaching` | 核对旧答与理由，回到新课程 | 94.124 |
| `experiment` | 读回网页完成的两项阻抗判分，查看依据并打开新课来源 | 149.459 |
| `echo` | 先错选条件不足，移动断点、标出两峰并重算。读屏取得未见条件，独立完成两项新判断。再由 API 检查首次记录和新成绩 | 237.076 |

模拟器为软件仿真，以上时长包含 UI 等待，不能据此估算手机实际速度。未在实体 Android 上测试后台长录音、系统回收、通知或真实设备网络变动。

## 4. 已调用的真实服务

测试均使用专用临时账号，授权密钥只从运行环境取得，未调用用户原录音。重复流程使用的模型替身不计入这些实测。入口与可复跑命令在 [演示第 7 节](DEMO.md)。

- **DeepTutor**。使用预装上游镜像，给临时 PDF 实例补装 `PyMuPDF==2.2`。真实打开 PDF 物理页、查看扫描页原图、创建和追加批注、检查版本冲突、跨进程读回。多账号的文档服务分开。
- **火山语音与 DeepSeek**。运行 `tests/productivity_live.py`，语音资源 `volc.seedasr.sauc.duration`，课堂模型配置 `deepseek-chat`。最初两次 eSpeak 读专业术语不稳定。改成本地 MeloTTS 后，经真实上传和 Worker，两次分别验证实际 ASR 和固定原文。第三轮真实识别路线包含第 41 页，另行核对准确原文时却漏了这句。加入只接受唯一逐字句的补取并复测。末轮 8742 毫秒的合成录音有一段 120–8660 毫秒的转写，真实 ASR 路线只核实了课件第 11 页，**没有找回 41 页**。例如「校准」被识别成「就准」，「驻波比」也未正确转写。另将准确原文单独送入理解模块，核实了第 11、41 页。最终脚本退出 0 代表调用、存储、引文校验、授权路线和对照用例成功，不能据此声称真实语音召回完整。
- **QwenPaw**。测试镜像版本 2.3.1b2，安装当前仓库学习插件。原模型选择接口不接受 `deepseek-chat`，查询可选模型后设置 `deepseek-flash`。`tests/productivity_runtime.py` 新建学生后通过 Backend 申请作业页的四选一，核实答案未下发、重复请求只生成一次活动。`--teaching` 经真实 Agent 与展示前复核，返回两条证据、跳过已验证步骤、无额外邀请。`--experiment` 配合 `LEARNING_EXPERIMENT_MODEL=true` 验证后台模型选参、服务端预演及隐藏答案，要求来源为 `model`。三次退出 0。该缓存镜像中的通用 shell 文件摘要与本仓库补丁要求不一致，测试专用实例明确设置 `LEARNING_NATIVE_TOOLS=false`，没有修改校验器。通用宿主命令及真实回调写入未测。

**语音补充对照。** 使用 `productivity_live.py --pauses`，保持文字不变，分句合成，句间留 650 毫秒。输入 10522 毫秒，真实 ASR 返回一段 120–10502 毫秒。使用该段的转写，真实理解模型定位第 11、41 页。另送准确原文也定位到 11、41 页。此次真实转写仍把「驻波比」识别成了「煮锅饼」。单次找回两页不能证明分句可稳定解决漏召回，也不能代表噪声课堂。

## 5. 已修复的失败与未验证范围

| 曾观察到的失败 | 修复与复测 |
| --- | --- |
| 合成扫描页遗留作业抢到旧扫描测试的队首 | 夹具仅回收本次账号与文件对应的 OCR 项。定向 23 项通过，两种配置全量通过 |
| 首次仪器检测通过，复核上传文件却发现第二个标记在 5283 毫秒，超过实际的 5248 毫秒 | 停止用设备运行时间计算标记，按实际写入的采样量换算。再次录制 4608 毫秒，标记落在 3456、3712 毫秒，文件和标记均通过检查 |
| 序列匹配触发阻抗教学，未知速度与常规往返测距归成一类，只有某种测量值被判为赶时间 | 结合学科对象和实际条件，增加测量、时间和跨学科反例。4 项新回归通过，在原有 546 项基础上合计 550 项 |
| 「参考」误判为考核，口述题号与有空格的书面题号不一致，同一原声只返回一份资料 | 分句识别、独立检索题号、在所选资料上分别复核。后端课堂组合 85 项通过，浏览器及 Android 打开三个来源中的指定页 |
| 普通题、短测和实验把相同数值的复现计为多个变式，周报计入失效资料 | 共用条件标识，补入来源验证，保留旧本地笔记的活动计数。变式及实验定向 50 项通过，原有连续性测试和新证据检查 11 项通过 |
| 窄屏波形继承通用图标的尺寸，阅读器内缺录音入口 | 调整作用域和图表尺寸，补入口。两种宽度下验证点击、读图、断线恢复。手机另测标峰与重算 |
| 试用统计缺少首答与打扰的不同分母 | `python -m pytest -q tests/test_productivity_metrics.py`，4 通过。按 [三组试用设计](EVALUATION.md) 回放 45 行合成试次，得到 9 行聚合数据，无参与者标识 |

仍需单独验证实际课堂的方言、长音频、噪声和教师身份，真实扫描件的 OCR，未覆盖学科的术语和题型，实体手机多种机型，长期数据量和并发负载。三组试用尚未收集真人数据，不能填写节省时间、提分或打扰率改善的结论。验证范围止于本地隔离环境。
