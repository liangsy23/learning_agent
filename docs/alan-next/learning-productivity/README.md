# 阿蓝 · 从一个课堂疑点到独立验证

工作分支 `feat/alan-learning-productivity` 从 `liangsy23/learning_agent` 的 `huangzhenghao` 历史精确定位到 `f64eb2585925b5143069774d450b6137e289834b`。沿用 v7 开发代码的「对话、学习、跟进」。v8 文稿用于定义场景，已发布的 v6 安装包不含这些改动。

**第一次看效果**，按 [两学期演示](DEMO.md) 建立独立测试库和三名合成学生，先跑第一学期，再比较同一道新课题的三种起点。验证范围见 [测试报告](TEST_REPORT.md)。另有 [接口约定](CONTRACT.md)、[分阶段记录](PROGRESS.md) 和 [三组试用设计](EVALUATION.md)。

## 学生能做什么

| 场景 | Web 与 Android 上的入口 | 可以现场核对的变化 |
| --- | --- | --- |
| 课堂插讲，没跟上一页 | Web 阅读器的麦克风和「这步没跟上」，课堂录音的「标记此刻与补读」。Android 阅读页的课堂标记，学习 → 课堂录音 → 课堂疑点与补读 | 确认录音后，点击记下当时页和时间。能校正、回听、从同一句话打开多份资料。只标页也能找到补读位置 |
| 开始新课作业 | 对话或带学时选定新课程的实际题目，查看回答中的「为什么从这里开始」。在「关于你」中打开学习证据 | 两个不同的独立正确变式可以跳过相同步骤。受助、过期或证据不足时先做一次短测。可查原答、改标帮助时机、收藏、存疑、撤回或关闭个人历史 |
| 想验证自己的判断 | 解决主任务后，相关回答下面的「动手验证」。只有主动保留才进入「跟进」 | 先交第一次预测，再看复平面或波形，最后做不同条件的新题。允许失败、稍后、拒绝及回原题。完成后只更新实际判过的子技能 |

默认的录音提醒需要学生确认后才开始录音。Android 保留原有的自动录音选项，由学生主动开启。课堂标记不会启动麦克风。学生选中的页是线索。听不清、没有授权或缺少上下文时，不能把书上的结论说成老师说过的话。

## 数据流和代码入口

以下后端模块相对 `services/backend/learning/`，网页相对 `apps/web/src/`，Android 相对 `apps/android/app/src/main/java/dev/learning/agent/`。

### 1. 从点击到可以停止的补读路线

- `BrowserRecording.tsx`、`lessonPath.ts` 与 `LessonTap.kt`、`Recorder.kt`、`RecordingStore.kt` 保存点击编号、录音编号、当时的时间偏移、文件版本和物理页。浏览器和 Android 都按实际采集的 PCM 样本计时。资料已移走时，学生可以先传录音与时间点，再补标。`classroom.py` 仍接受旧版 `marks_ms`。`lesson_marks.py` 保留原始点击，校正使用独立版本。音频偏移相对文件起点。
- `speech.py` 拼接 60 秒音频分片。`class_worker.py` 在 60 段文本批次之间保留上下文和全局段号，在整份索引中按需找候选，核实原句和页证据。`lesson_requirements.py` 按学期、考核场次、动作和来源分开处理要求。明确更正只换对应动作。说话人不明或要求冲突时需要核对。`lesson_links.py` 支持同一句原话对应多个独立引用，选书变更可重建派生引用。
- `study_retrieval.py` 为每本书单独取候选和邻页。`reading_path.py` 组织课堂顺序、读到哪里、练什么、如何返回及缺口。`lesson_routes.py` 重算版本，分别处理回原页、查看原图、确认范围、在旧批注后追加和出题。原页与批注接 `workspace.py` 的 DeepTutor 服务。`study.run_model` 经 QwenPaw 出题，校验后在 Backend 保存练习。Web 见 `DesktopApp.tsx`、`DesktopReader.tsx`、`LessonReview.tsx`，手机见 `CalmReader.kt`、`LessonReview.kt`、`RecordingControls.kt`。
- `/api/classroom/lessons/{id}/reading` 和 `/api/classroom/lessons/{id}/marks` 支持 GET、PUT。校正用 `PATCH /api/classroom/marks/{key}`，路线和动作分别为其下的 `POST /route` 与 `POST /action`。旧原声引用走 `GET /api/classroom/recordings/{id}/links/{link_id}`。读取路线复用转写，不重复请求 ASR。

### 2. 从原答到本次的教学起点

- `attempt_evidence.py` 读取普通题、专项判分、短测和实验换题结果，统一时间，关联 `study.submit`、`reflect`、`followup_evidence.record_grade` 与后续更正。先筛适用能力再分页。旧专项记录沿用当时明确记录的独立性，帮助信息不明时保留未知。收藏不会改变判分。`study_progress.py` 的近期视图仍有边界，长期召回独立查询。周报、复练与关于你的相关显示共用状态及来源检查。
- `learning_skills.py` 区分目标、表示方式、前提和变式。同一数据换单位、换序或改题号不能代替新条件。`personal_teaching.py` 先确认新课题意，只迁移共同的操作。近 150 天内连续、独立、正确、条件相符且变式不同的原答才可用于跳过。近期错误、争议或受助会中断判断。纯资料收藏和偏好都不能证明学生会做。
- `followup_evidence.py` 保留显式复习，接入自然提问。`agent_worker.py`、`transfer_review.py`、`agent_store.py`、`agent_api.py` 复核生成内容和授权。草稿不先显示，发送、保存和重新打开时核对依赖。新课沿用本课的题目和考核要求。`teaching_probe.py` 生成可判分的短测，`teaching_api.py` 只公开题面，错误时解释这一步并换条件，成功后接回原题。
- `GET /api/assistant/evidence`、`GET/PATCH /api/assistant/evidence/{key}` 和 `PUT /api/assistant/evidence/settings` 用于管理本人记录。`GET /api/agent/teaching/{run_id}` 读取教学动作，`POST /api/agent/teaching/{run_id}/answer` 提交短测。Web 见 `PersonalTeaching.tsx`、`MemoryModal.tsx`、`PracticeCard.tsx`，手机见 `PersonalTeaching.kt`、`EvidenceHistory.kt` 和 `PracticeCard.kt`。

### 3. 从主任务到自愿实验

- `experiment_worker.py` 只在学生明确请求、明确结束或有效的一组作答完成后筛选。消息提交时仅入队。Agent Worker 异步领取并复验，`GET /api/agent/study-now` 不调用模型。考核、赶时间、未完成步骤、静音、冷却、拒绝和过期都会影响展示。邀请按回答编号唯一绑定，保留与移出跟进是独立的操作。
- `experiment_choice.py` 将当前意图、资料中的对象与动作、可用时间、本人授权的先修证据结合。可以用规则，也可由模型在限定目录中给出任务描述和参数。必须通过后端结构校验和预演，模型不能提供执行代码。`experiment_catalog.py` 管理公式、物理范围、容差、首次验证和未见条件。`experiment_api.py` 逐次核对权限、版本、请求编号及阶段。客户端没有填写成绩的权限。
- `GET /api/agent/opportunities` 只列保留的邀请。`GET/POST /api/agent/opportunities/{id}` 查询和操作一张卡。实测 CSV 通过同课授权和 `study_lab.py` 核对原行，不能作为模拟答题的自报分数。两端 `ExperimentCard` 和 `ExperimentBench` 从回答、原题及跟进入口连通。
- 验证范围限于理想串联电抗与单反射点模型。阻抗分开判补偿方向和匹配，测距分开判计算和必要条件。去掉虚部不保证实部等于参考阻抗。传播速度未知、多重回波不可分辨或只有单频驻波比时不能报出确定距离。

## 安装、配置和兼容

自研 Backend 保有唯一的账号、权限、原答和教学状态。上游按账号隔离实例、存储和密钥，客户端只访问 Backend。既有上游接入见 [根目录说明](../../../README.md)。不要在生产账号上运行合成数据生成器或自动化测试。

| Alembic 版本 | 增量表 | 旧数据处理 |
| --- | --- | --- |
| `0031` | `lesson_marks`、`lesson_readings`、`requirement_versions`、`lesson_actions` | 保留旧时间点与录音。无法确认文件版本时不补造 |
| `0032` | `attempt_evidence_changes`、`verified_skill_checks` | 跨来源证据取只读投影，原答不回填 |
| `0033` | `native_grade_details`、`teaching_decisions` | 专项判分补充信息和原题来源分开 |
| `0034` | `opportunities`、`experiment_attempts` | 只新增本次邀请、进度及回执 |

先备份数据库、文件和上游笔记，确认目标库。在 `services/backend` 的 Python 3.12 虚拟环境安装 `requirements.txt`，按 [演示手册](DEMO.md) 设置本地测试环境并核库，再按以下顺序执行。

```bash
alembic heads
alembic upgrade head
alembic current
python -m uvicorn learning.main:app --host 127.0.0.1 --port 8010 --no-access-log
```

常规集成使用独立进程 `python -m learning.agent_worker`（含资料索引及实验候选）、`python -m learning.class_worker`（课堂处理）和 `python -m learning.advice_worker`（原有建议）。各进程指向同一套授权数据库和所需的文件根。确定性演示脚本会自行领取指定任务，执行演示时不要并行开启常驻 Worker。

| 变量 | 默认值与作用 |
| --- | --- |
| `DATABASE_URL`、`FILE_ROOT`、`COOKIE_SECURE` | PostgreSQL 的 `postgresql+psycopg` 连接和独立文件根。只有本机 HTTP 测试使用 `COOKIE_SECURE=false` |
| `LEARNING_SHARED_MEMORY` | 默认 `false`。确认有授权并配置个人运行时后，Backend 和 Agent Worker 同时设为 `true` 才启用跨课自然教学。本人还可以单独关闭 |
| `LEARNING_INDEPENDENT_VARIANTS` | 默认 2，范围 2–6，Backend 和 Agent Worker 使用同一数值 |
| `LEARNING_EXPERIMENT_MODEL` | 默认 `false`。仅 Agent Worker 需要，设为 `true` 后可请求 QwenPaw 参与选题，仍由后端校验 |
| `ALAN_STUDY_QUIZ` 等 | 保留已有学习工具开关。关停相应能力时返回当前不可用 |
| `SPEECH_API_KEY`、`SPEECH_RESOURCE_ID`、`CLASS_MODEL_KEY`、`CLASS_MODEL_NAME` | 仅通过受控环境提供真实语音及理解服务配置。不要把值放入代码、测试数据或截图 |

迁移完成后再启动对应版本的服务。需要回退应用时先停新写入，保留新增表及备份，按变更流程验证旧应用可读性。`downgrade` 会丢弃新增表，只在没有新数据的演练库验证过。旧链接失效或版本冲突时刷新重新定位。外部操作失败可按相同请求编号重试未完成的一步。

## 仍有边界

教学要求、技能识别和跨书检索是首版的规则与索引组合。未知说话人、模糊题意、识别错词或纯图扫描都可能需要学生确认。两套实验及有限的短测目录不能覆盖所有课程。当前个人历史按需即时计算，尚未做大规模负载测试。合成语音和本地模拟器验收不能说明真实课堂准确率、实体手机后台稳定性或真实学生收益。
