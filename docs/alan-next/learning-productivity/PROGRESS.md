# 开发记录

仓库为 liangsy23/learning_agent，来源 huangzhenghao，固定基点 f64eb2585925b5143069774d450b6137e289834b，任务分支 feat/alan-learning-productivity。工作均在独立分支和隔离库，未改源分支、默认分支或生产服务。

## P0 · 2026-12-23 UTC

- 核对非浅检出、远端仓库身份、原工作树干净。按指定来源取回对象，创建分支后用 git rev-parse HEAD 确认精确基点。阅读项目说明、v8 叙事和 v7 代码，新增 CONTRACT.md、合成生成器与分阶段失败用例。
- 后端工作目录 services/backend。Python 3.12.14 venv，requirements.txt，pytest 9.2.0，PostgreSQL 16.16 临时库。TEST_BACKEND 为 127.0.0.1:8010，单独 FILE_ROOT，本地 COOKIE_SECURE=false。先核对库名、数据库进程、映射端口，再运行 alembic heads、alembic upgrade head、alembic current，均成功，单头 0030。开启本地 uvicorn 的 learning.main:app，/health/ready 返回 ready。共享记忆维持关闭，没有自动处理个人录音的 Worker。
- 基点 python -m pytest -q 首跑退出 1，431 通过、1 跳过、1 失败。未配隔离文档服务导致跳过，虚拟 QwenPaw 地址解析慢，test_native_page_evidence_and_history_boundary 在 5 秒先超时，后端最终返回 403。测试进程限定 RES_OPTIONS="attempts:1 timeout:1"。只配一套文档服务时第二个租户路径 404，再使用两个独立的本机 DeepTutor 测试容器，指定 DESKTOP_TEST_UPSTREAM 和 DESKTOP_TEST_UPSTREAM_B。复跑上述用例和 test_note_history_conflict_restore_and_course_deletion 为 2 通过，退出 0。未改断言。
- apps/web 下 Node 22.24.0，npm ci、npm run build、node scripts/test-study-ui.mjs 均退出 0，原检查报告 23 个课程名称及封面、状态等。随后 apps/android 使用 JDK 17.0.13、SDK 35 和缓存，在 ./gradlew --offline :app:compileDebugKotlin :app:testDebugUnitTest :app:assembleDebug 构建成功，原单测任务 NO-SOURCE，未计作设备或单测通过。
- 生成器启用前要在专用测试文件根创建 .alan-test-only，使用回环主机的 alan_productivity 开头独立数据库。ALAN_PRODUCTIVITY_DEMO=1 PYTHONPATH=. python tests/productivity_fixture.py --out <仓库外新目录> 实际生成三组新账号，按登录、排课、文件与录音分块上传、真实索引和作答夹具写入。每人 7 个文件、308 个有文本的索引页、1 条录音和 2/1/0 份原答。此处音轨为静音，转写为夹具。重置使用新目录与新账号，避免清除用户数据。
- python -m pytest -q tests/test_productivity_baseline.py 为 3 通过。额外显式执行 tests/productivity_regressions.py 为 3 项失败，原代码缺少跨批修订、统一证据与复阻抗判分器。下一步分阶段实现并纳入默认回归。

## P1 · 课堂证据（第一部分）

- 0031 只新增点击、资料选择、要求版本和动作回执表。空库和 P0 合成数据所在的 0030 库均升级到新单头。保留课表原有主外键、marks_ms 和个人疑点。录音上传与新元数据同事务提交。原始点击不可被重传覆盖，校正按版本，独立页标记不声称有教师原话。
- 转写保留绝对毫秒与全局段号，批次显式附带最近前文。要求分句判定、保留提问与历史的边界，未识别说话人不直接定为老师。课堂选页改为从整份索引按本批相关度选取片段，逐个 link_id 校验。没有更改聊天附件的预算。原页关联改变后不再从课堂发出旧引用。
- 新测试最初暴露缺失的接口、跨批上下文和第二份链接。持续使用同一个测试库会让旧的排队录音干扰旧版 work_once() 断言；改为每次核库后用仓库 tests/run_isolated.py 创建新测试 schema 和文件根。services/backend 下 ALAN_ISOLATED_TEST_DB=1 PYTHONPATH=. python tests/run_isolated.py tests/test_classroom.py tests/test_evidence.py tests/test_lesson_marks.py tests/test_lesson_requirements.py tests/test_advice.py tests/test_workspace.py tests/test_study_pages.py tests/productivity_regressions.py::test_p1_cross_batch_revision 为 57 通过，退出 0。下一步接入跨书路线、确认冲突、练习和双端读写。

## P1 · 跨书补读（第二部分）

- 新增课次阅读配置、原声片段、通知与大纲、分场次要求版本和确认、按本书独立检索和补取相邻页。路线、原图、回原页、批注追加与单项出题逐次复核版本。例题与题号限定原文范围，区分纸印页、文件物理页、OCR 和缺口。原有带学检索避免混入同页往年范围。
- 真实隔离 DeepTutor 的旧测试镜像首次返回缺少 PyMuPDF，临时容器按项目 Dockerfile 加装 PyMuPDF 2.2 后，实际在第 155 页保存、追加、重复提交、拒绝旧版本并读回。发题的并发测试只替换模型请求。扫描页由后端实际渲染为 PNG，考核启用后旧链接被拒。
- services/backend，核库后运行 ALAN_ISOLATED_TEST_DB=1 PYTHONPATH=. python tests/run_isolated.py tests/test_classroom.py tests/test_evidence.py tests/test_lesson_marks.py tests/test_lesson_requirements.py tests/test_lesson_actions.py tests/test_lesson_routes.py tests/test_attachment_material.py tests/test_advice.py tests/test_study_pages.py tests/test_study_guide.py tests/test_workspace.py tests/test_productivity_baseline.py tests/productivity_regressions.py::test_p1_cross_batch_revision，设置 ALAN_TEST_READER 指向独立阅读器。142 通过，退出 0。下一步接入双端。

## P1 · 网页与手机（第三部分）

- Web 录音按已采到的 PCM 帧数取毫秒，录音与标记落 IndexedDB。课表、课堂记录和阅读器接到同一份疑点与补读。Android 用 AtomicFile 保留时间标记和带页标记，快速翻页不会用上传时的页覆盖，停止时核对录音 ID。资料移走导致上传失败时，两端可由学生先传录音与时间点，再补标。两端可选书、改页、回听、核对冲突、回原页和追加批注，出题接原练习卡。
- apps/web 下 npm run build、node scripts/test-study-ui.mjs、node scripts/test-lesson-path.mjs 退出 0。初次浏览器测试依赖监听已缓存的音频请求，且过早断言 URL，改为等媒体元数据及 PDF 实际页码。修复窄屏页数裁切和标题换行。services/backend 核库后，ALAN_PRODUCTIVITY_DEMO=1 PYTHONPATH=. python tests/productivity_browser.py --data <隔离样例目录> --screenshots <临时目录>。1340 和 390 像素实测均通过，服务器提交后丢响应重试编号相同，59.5 秒疑点从 57 秒回听，实际打开 PDF 155，再回 PDF 89。使用合成转写与静音音轨。
- apps/android 的 LessonTapTest 最初缺类，接入后 2 个 JVM 测试通过。补齐 horizontalScroll 导入后，./gradlew --offline --max-workers=3 :app:compileDebugKotlin :app:testDebugUnitTest :app:assembleDebug :app:assembleDebugAndroidTest 退出 0。新建 API 28 独立 AVD，无 KVM，按模拟器提示用 TCG，adb reverse tcp:8010 tcp:8010 仅连接本机隔离后端。LessonMarkDeviceTest 模拟器读写首轮 1 通过，扩展后的设备测试与跨端读回仍在复测。下一步整合长期学习证据。

### P1 设备复测

Android 28 TCG 模拟器通过 2 项仪器测试。第一次跨端测试未能通过 adb exec-in 把测试登录文件交给 App，改为 adb shell -T、应用专属临时文件与一次性读取，未将口令放入命令行。安装两份 APK 后 adb shell am instrument 分别执行 LessonMarkDeviceTest、ProductivityJourneyTest#openDesktopMarkAndReturnToTextbook，退出 0，测试报告各 OK (1 test)。覆盖 3 个标记重新打开、失效页保留时间点、手机读到网页疑点、打开乙书 155 再回甲书 89。无实体手机测试。

## P2 · 可核对的个人证据（第一部分）

- 0032 新增说明和服务端技能核对表，0033 单独保存专项判分信息和教学决策。核库后 alembic heads、upgrade head、current 通过，0033 单头。未回填旧原答。合并普通题与专项题的只读证据，毫秒统一，先按能力筛选再分页，保留理由、提示时机和不确定性。收藏原页与答题结果分开，允许更正、存疑、撤回、关闭与再开。关于你不再截取题干当弱项。周报和复练检查反馈。
- 共享记忆仍需显式开启，仅在隔离测试进程中设置。services/backend 核库后 LEARNING_SHARED_MEMORY=true ALAN_ISOLATED_TEST_DB=1 PYTHONPATH=. python tests/run_isolated.py tests/test_attempt_evidence.py tests/productivity_regressions.py::test_p2_hiding_memory_overrides_verified_answers tests/test_mastery_followups.py tests/test_agent_recall.py tests/test_continuity.py tests/test_study_worked.py。最初 23 通过 1 失败，新判分字段混入旧资料引用，改为独立存储。扩大复跑 71 通过，退出 0。开关默认关闭时，5 个证据测试通过（ASGI 用例只在测试进程启用），下一批三组教学对照在尚未开发选步逻辑时如期失败。

## P2 · 从本人证据选择起点（第二部分）

- 普通提问和带学在当前课与原题明确时共用判断。按动作、所求量、表示方式、必要条件检索，再去掉相同变式。默认 150 天内连续两次不同独立变式可从变化处开始，LEARNING_INDEPENDENT_VARIANTS 可设 2–6。遇到相反证据或无历史则先核对。额外的显式旧题请求保留兼容。不同课程的原题独立授权，带学活动的 support 仍需同课。
- 接入 Worker 模型请求、复核、消息回显与服务器判分的八类短题。模型草稿、未核对工具输出不进入可见流。复核前、提交前、旧链接和答题时复验；撤回或关闭后阻断过期证据。可更正时机、筛收藏。选错保留首次选择，只补这一项再换条件，正确则接回当前题。测试使用替身替换原生模型、独立审校与外部页面读取，无生产调用。
- 最初带学夹具漏了 run id，随后发现三个测试共用同一外部绑定、图变了但题干未标换题，以及电阻为 10 Ω 时干扰项重复。修正后，服务端在授权开启的隔离配置 129 项通过，另外遍历 8×217 组生成输入；最终默认开关配置（需要历史的用例内显式开启）重跑 135 项通过，退出 0。目录 services/backend，核库后 ALAN_ISOLATED_TEST_DB=1 PYTHONPATH=. python tests/run_isolated.py tests/test_personal_teaching.py tests/test_attempt_evidence.py tests/test_transfer_review.py tests/test_mastery_followups.py tests/test_agent_context.py tests/test_agent_recall.py tests/test_agent_memory.py tests/test_study_guide.py tests/test_study_pages.py tests/test_personal_agent.py。下步接通两个客户端和页面实测。

## P2 · 双端同题对照（第三部分）

- 两端从「关于你」进入原答历史，支持纠正、收藏原页、撤回和关闭。练习卡记录帮助。普通对话与带学下方可看依据、打开旧答、读图复测和回原题。构建检查 apps/web 的 npm run build 及 node scripts/test-study-ui.mjs、test-lesson-path.mjs、test-evidence.mjs 均退出 0。apps/android 在 P1 相同离线构建下通过 4 项 JVM 测试并生成应用与仪器 APK。
- 真正读回时，Android 首次把未附带文件名的新课 PDF 当成纯文本，补上授权后的文件名。API 28 模拟器重跑 ProductivityJourneyTest#verifyEarlierReasonAndReturnToNewCourse，OK (1 test)，退出 0。浏览器回放还发现上游旧页的 NUL 会导致 PostgreSQL 查询旧 JSON 失败。先复现失败，再改为只清理读取投影，新页缺文本时核对同一文件同一页索引。重启隔离服务后复测。services/backend 核库后 ALAN_ISOLATED_TEST_DB=1 PYTHONPATH=. python tests/run_isolated.py tests/test_personal_teaching.py tests/test_attempt_evidence.py tests/test_workspace.py tests/test_study_guide.py tests/test_study_pages.py tests/test_agent_recall.py tests/test_transfer_review.py 为 123 项通过，退出 0。
- 同目录、共享记忆仅隔离测试开启，LEARNING_SHARED_MEMORY=true ALAN_PRODUCTIVITY_DEMO=1 PYTHONPATH=. python tests/productivity_teaching.py --data <隔离样例目录> --screenshots <临时目录>。三个账号走同一题，三组全部通过，退出 0。真实 HTTP、数据库、阅读服务、Worker 和 Chromium，使用回环 QwenPaw 协议替身验证原答进入模型与复核边界。独立组从变化处开始，能收藏并回旧页。390 像素受助组作答后丢响应，重试同一编号，错一步再复测回原题。空组没有借用其他人的答案。下一步实现自愿实践与服务端判分。

## P3 · 可核对的实验目录（第一部分）

- 两种模板均有适用动作、可改参数、固定条件、判据、反例、时长和版本。服务端计算复反射系数、驻波比、时间波形、光标估计与分技能反馈。看不清回波、缺波速或只有单频驻波比时不能报出定位结果。首次三阶段回归已改为 pytest 默认收集。按同一片段中的对象和动作检索，先查整页和当前题，再用经授权的相关经历消歧。模型可在限定选项中选任务描述和参数，默认关闭，服务不可用时规则可独立运行。
- services/backend 核库后，最初因缺实验模块失败，完成目录后 22 项通过。新增选题测试发现「先出一道练习，再推荐探索」过早触发。收紧后用 python -m pytest -q tests/test_productivity_regressions.py tests/test_experiment*.py 复跑，40 项通过，退出 0。数值包括正负虚部、全反射、改变电阻、未知样例、缺测和多回波，参数与分数篡改不能通过目录校验。下一步接入异步候选、消息和真实作答。

## P3 · 投递与验证（第二部分）

- 新增 0034（邀请与回执），在有旧合成数据的库核对 alembic heads、upgrade head、current，单头 0034。原回答与整组作答入库时只登记候选，Agent Worker 异步领取。提前结束、主动实践、整组答对三种来源分别核对。免打扰、频率、课程静音、拒绝、未完成步骤和新任务会阻止干扰。再次展示、打开与操作都按旧引用和新权限复验，GET 不生成新题。只有主动保留才进入跟进。
- 预测、提示、调参、换未见条件、分项判分、回访均有独立回执。首次预测不等同于独立复测。换题后锁住计算入口。实测 CSV 复用源文件检查，保留行号、空值和原顺序。评分只更新对应技能。请求重放和同时提交按相同编号得到同一回执。修改旧证据会改变下一次教学判断。
- 先运行投递测试缺模块，接入后 10 项通过。首次三条实验链在尚未开放预测参数时失败。实现后一次命令误选了不存在的 test_study_now.py，定位到 test_continuity.py 后开启共享记忆复测 91 项通过。补充过期租约、上一组未答完与新一轮任务测试。最后在 services/backend 核库后，使用默认历史开关、ALAN_ISOLATED_TEST_DB=1 PYTHONPATH=. python tests/run_isolated.py tests/test_experiment_journey.py tests/test_experiment_delivery.py tests/test_advice.py tests/test_study_skills.py tests/test_continuity.py tests/test_experiment_catalog.py tests/test_experiment_selection.py tests/test_experiment_controls.py tests/test_productivity_regressions.py tests/test_personal_teaching.py tests/test_attempt_evidence.py tests/test_classroom.py tests/test_study_guide.py，213 项通过，退出 0。下一步完成两端实践卡。

## P3 · 两端实践卡（第三部分）

- 两端对话保留原题和常用操作，邀请展示依据、保留或拒绝。复平面、补偿前后读数、波形点选、两种换题判分和跟进回访都从服务端读取。网页初测发现全局 svg 样式把波形高度压到 23 像素，修正并加入真实画布尺寸检查。干扰后的重试沿用客户端编号，回读只有一次预测和一次交卷。
- apps/web 下 npm run build 及 node scripts/test-study-ui.mjs、test-lesson-path.mjs、test-evidence.mjs、test-experiments.mjs 均退出 0。services/backend 核库后，LEARNING_SHARED_MEMORY=true ALAN_PRODUCTIVITY_DEMO=1 PYTHONPATH=. python tests/productivity_experiments.py --data <隔离样例目录> --screenshots <临时目录> --resume。在同一实验恢复途中补测并再次读回，1340 像素下阻抗补偿、390 像素下移动断点和 CSV 空白乱序检查均通过，使用 QwenPaw 协议替身，服务端实际判分。后续用新账号从未生成邀请开始重放。
- Android 新增单测在实现前缺类型。apps/android 按 P1 离线命令重新构建应用和仪器 APK，6 项 JVM 测试通过。API 28 模拟器通过 ProductivityJourneyTest#verifyWebExperimentAndOpenSource，77.334 秒，OK (1 test)，退出 0。在 Android 读回网页完成的两项阻抗判分，查看推荐依据，回到新课原题第 1 页。下一步进行 P4 的整链、升级和效果采集验证。

## P4 · 数据升级和教学回放（第一部分）

- 从完整基点用 git archive 取旧版后端、迁移与共享资源，在本任务库的临时 schema 内用旧 FastAPI 写合成样本。services/backend 核库后，ALAN_ISOLATED_TEST_DB=1 ALAN_PRODUCTIVITY_DEMO=1 PYTHONPATH=. python tests/productivity_upgrade.py。0030 → 0034 → 再次升级 → 0030 → 0034，退出 0。逐表检查旧行内容和文件摘要，43 张表、336 行与 8 个文件无变化。新增 10 张表。回退只在新表尚无写入的临时 schema 执行。另一轮从空 schema 装到 0034。
- 首次完整隔离回归于 229 通过后遇到 3 个旧扫描测试失败。原因是合成教材的扫描页仍在测试队列。新增仅回收本夹具、本账号和确切文件 ID 的 OCR 测试清理。按 P3 的核库方式运行 ALAN_ISOLATED_TEST_DB=1 PYTHONPATH=. python tests/run_isolated.py tests/test_lesson_marks.py tests/test_attempt_evidence.py tests/test_personal_teaching.py tests/test_library_scan.py 为 23 通过。去掉路径跑完整 tests，共 524 通过，2 个警告，304.83 秒，退出 0。
- 本地合成语音的两次 eSpeak 测试丢失术语。改用本地 MeloTTS 后真实火山、DeepSeek 和 Worker 均成功，但有同音错词。第三次在实际转写中关联了第 11、41、15 页，单独复核无误的合成原文时却漏了 41。另加遗漏逐字句、学生发言和标题反转的回归，先有 2 项失败，修正后 11 项通过。新增确定性补取只接受候选页中唯一出现的完整原句，不以命中推断考试要求。重启后再次调用真实服务，原音转写只命中第 11 页，已知准确文字独立复核命中 11、41。两路分开报告。
- 同一批新账号在独立回环阅读器和替代模型协议下，经过浏览器标记、后台转写及分析、第五十九段回听、双次原页批注、读图练习与补充说明。新上传的更正通知让例题范围延至第 158 页，添加推导练习，原答不变。不同历史的三组相同提问与两组从零生成的真实判分流程均通过。应用重启后，网页和 Android API 28 新包名均读回网页完成的实验。实际下一轮教学从诊断变为跳过，标记实验结果存疑后又诊断，撤销后重新跳过。具体命令、合成时间调整和服务边界在 DEMO.md 与 TEST_REPORT.md。下一步检查原生出题服务、扩展异常输入和三组试用采集。

### P4 · 原生模型与重启检查

- 在独立回环 QwenPaw（版本 2.3.1b2）装入本分支的学习插件，关闭通用宿主工具。模型列表不接受 deepseek-chat 配置，查供应商可用模型后以 deepseek-flash 配置成功。真实调用 study.run_model 取得通过校验的四项读图题。进一步运行 tests/productivity_runtime.py，真实 Backend 从补读页签发出题请求，原生技能和模型返回四项选择，未提前泄题，来源作业 PDF 2，重复提交只产生一份活动。加 --teaching 的同题跨学期提问完成正式 Worker 和复核，返回两条证据与跳过动作，无额外邀请。两次退出 0。仅测试独立的结构化出题和跨学期对话，不含通用主机命令、回调写入或生产部署。
- 隔离 Android 测试包名 dev.learning.agent.productivity。重启后按 tests/productivity_android.py 的 experiment、lesson 两个检查点复测，149.459 秒与 155.080 秒，均 OK (1 test)。复测迁移结果相同。新增脱敏指标脚本的三项测试先失败再通过。合成资料、课堂检索、校验、旧扫描队列、教学选择和脱敏导出组合复测 44 通过，2 个警告，退出 0。下一步复查多资料引用和不确定条件，并补充最终交付文件。

### P4 · 课堂原声与考核边界复核

- 新增误判复现。原来把“参考电压”中的考算成考试，条件句在逗号或分段后丢失，置信度为 null 会报错。三项先失败，修改后要求测试 11 通过。口述题号与书写不同、印刷空格和多页重复习题导致找不到第 73 页，各自先见失败再改，题号优先从索引独立提取。本次另用未知课程的题号，不依赖固定页码。
- 原先同句多页只验证了已存在的引用。新测试从课堂 Worker 取一条原声，第一次只返回 1 条，接入选定教材后有 2 条，发现第三份资料把术语分成了两行。保留原页空格，按每份资料中唯一可核对的文字关联。原始分析和转写保留，选书时仅重建派生引用。旧数据用相同资料版本复核，原声在第 59 段，实际可到 13、155 和 2 页。移除再加回教材后旧引用依旧失效。两端回听面板和网页课堂整理均按编号重验。
- 在 services/backend 核库后，按隔离回归命令跑 tests/test_lesson_{routes,actions,marks,requirements}.py tests/test_study_pages.py tests/test_attachment_material.py tests/test_classroom.py tests/test_advice.py tests/test_productivity_regressions.py，85 通过，1 警告，退出 0。Web 构建和四份脚本通过。首次扩展浏览器检查误用 button 找课堂整理，改用 tab 复跑，390 和 1340 两种宽度下从课堂整理打开原页、回听三份资料、跨书与返回均成功。Android 重新构建及仪器 APK 通过，tests/productivity_android.py --install links 用 API 28 独立模拟器通过 openMatchingBookFromRecording，143.917 秒，退出 0。
- 站内限时考试原来没有拦住课堂 Worker。新增测试先见任务被误领取，复用同一检查覆盖后台、交互和旧引用后，考试期间保留队列，结束后按原转写续跑。课堂、证据与实验组合 88 项通过，2 警告，退出 0。下一步核对跨端的等价题判定、周报与撤回。

## P4 · 重启、变式和试用统计（第三部分）

- 新增已知量与目标、等价单位和普通题图点在专项复测中重复的测试，先有 3 项失败。统一变式键，优先使用明确所求量，区分坐标互换和条件换序。周报最初误计撤权或版本不一致的两条作答，按权限、课次、版本和题族重算。定向复测通过。
- 开启共享记忆，使用隔离运行器测试证据、专项、教学、原建议、复核、带学和实验。两轮均为 221 通过、1 失败。第一次修理覆盖了无绑定的本地笔记，但原测试的用户后来已绑定阅读器。单跑原例复现后限定旧 origin 为 local，只有本地活动摘要允许计入，脱离原绑定的笔记仍不能给模型或跨课回忆使用。服务重启前在 services/backend 核库后，LEARNING_SHARED_MEMORY=true ALAN_ISOLATED_TEST_DB=1 PYTHONPATH=. python tests/run_isolated.py tests/test_continuity.py::test_note_revisions_old_terms_and_different_owner_files_never_suggest tests/test_attempt_evidence.py 为 11 通过，2 警告，退出 0。
- 单独打开 LEARNING_EXPERIMENT_MODEL，在测试用户的真实 QwenPaw 执行 tests/productivity_runtime.py --experiment，退出 0。检查异步结果确由模型选参、预演有效、只绑定原消息、预测前未泄露答案。无规则兜底冒充模型。
- 另外生成三名新学生，配套三套新阅读器。按 DEMO 预定顺序以 ALAN_DEMO_PORT_OFFSET=40 跑 lesson、teaching、before、experiments，重启服务，接着跑 experiments --resume 和 after。6 次退出 0，独立、受助和空白历史的同题起点不同，批注、练习、原答和反馈按重启前的结果读出。学生完成匹配判断后从先核对转为跳过，标记存疑改回核对，撤销存疑恢复跳过。
- 离线统计最初缺少首答与打扰的分母，写入新测试后为 3 通过、1 失败。修正后 python -m pytest -q tests/test_productivity_metrics.py 共 4 项通过。按 EVALUATION.md 将 45 条合成记录导成 9 行，无参与者编号。无实际成效数据。下一步完成两种配置的全量复跑与交付手册。

## P4 · 实际采集与配置检查

- 在项目根只解析 docker compose config --format json，不启动业务栈。检查首次发现独立变式阈值未传入 Backend。补入共享的 study-settings，实验模型仅传入 Agent Worker。以临时值复测默认与手动配置，分别为历史关闭、两种变式、模型关闭和历史开启、四种变式、模型开启，通过，退出 0。
- 初次完整重跑 544 通过、2 警告，404.80 秒。apps/web 重新 npm ci，安装 259 个包，npm 提示 esbuild 安装脚本，构建成功。Android 完成 --rerun-tasks 强制重建，70 个任务实际执行，83 秒。测试环境没有触碰正式账号。
- 新增 Chromium 虚拟麦克风实录测试，先在 PDF 工具栏找不到录音按钮，补上入口。第二轮提示条因关闭图标不能精确匹配，按提示条中的正文断言。apps/web 构建和四份脚本通过。services/backend 核库后，ALAN_PRODUCTIVITY_DEMO=1 PYTHONPATH=. python tests/productivity_capture.py --data <隔离样例目录>，1340 和 390 像素均通过，退出 0。在阅读第 13、14 页期间分别点击，服务器已写入后截断响应，重新加载网页，从 IndexedDB 恢复并上传。两份原始标记完全一致且仅各一份，文件回读 SHA-256 与原音一致。未送往外部模型。

## P4 · 同一变式只计一次，手机独立做回波实验

- 先写两条实验与普通题的交叉检查，原先二者的变式键不同，均失败。现在共用所求量和物理条件，识别负载的两种虚数写法、带符号电抗、参考阻抗、往返时间与速度的常见单位及指数形式。换序不重复计分，改符号、实部、必要参考阻抗、速度或时差时区分。定向复测 50 通过，2 警告，16.15 秒。
- 在 services/backend 逐次核库，运行 `ALAN_ISOLATED_TEST_DB=1 PYTHONPATH=. python tests/run_isolated.py` 全量回归。`LEARNING_SHARED_MEMORY=true` 为 546 通过，2 警告，350.24 秒。默认关闭为 546 通过，2 警告，416.77 秒。均未跳过，退出 0。
- 重建隔离 Android 应用与仪器包，使用独立 AVD 和已结束冷却的演示历史，运行 `tests/productivity_android.py --install --prepare-echo echo`。API 28 模拟器通过 `moveFaultReadPulsesAndTransfer`，237.076 秒，退出 0。测试先选错，读出实际波速，把断点移至另一距离，标发射与回波，再按屏幕上的新条件独立判分。通过 API 复核两次操作、标峰位置、首次错误未覆盖、两项换题独立正确。使用回环模型替身，其余步骤运行项目代码。
- 下一步在全新的学生与阅读器上按手册复跑，核对升级、工作树与分支。

## P4 · 从手册复跑与跨学科反例

- 换三名全新合成学生，专用阅读器和替身端口的偏移改为 60。按 DEMO 第 4 节运行 `fixture --queued`、`journey lesson`、`teaching`、`journey before`、`experiments`，重启 8010，随后 `experiments --resume`、`journey after` 和 `capture`。课堂原页、三种历史、改口、两个参数实验、重启读回、两种视宽下丢回执重传均通过，退出 0。重新核库并用 `productivity_upgrade.py` 复测迁移成功。
- 补测时发现序列匹配和劳动补偿会被判作阻抗问题，未知波速会与普通测距归成一类。另有「只有回波往返时差」误触发限时。首次四例三项失败，收紧其中一项的提问后单跑也复现。现在结合电学对象、串并联、动作与测量前提，已明确目标时不把它换成当前资料的其他技能。只知道一种测量值时仍需满足推断位置与学生主动探索等条件。
- 在 `services/backend` 核库后，使用 `tests/run_isolated.py` 定向运行 `test_attempt_evidence.py`、`test_personal_teaching.py`、`test_experiment_selection.py` 的四个新用例，4 通过。加入回波别名反例后再现 1 失败、2 通过，修复后 3 通过。`LEARNING_SHARED_MEMORY=true` 完整回归 550 通过、2 警告、0 跳过，355.71 秒。重启后再次执行 `journey after`，存疑后由跳过改为核对，撤销后恢复，退出 0。
- 下一步完成默认关闭的全量复跑，核对录音结尾的时间偏移与文档。

## P4 · 从设备采样到实际转写的两组核对

- 先加 Android `capture` 仪器检查。专用的无宿主音频模拟器临时授权测试包，由前台服务采集，未关联时标两页，再指定课次并同步两遍。首次设备内通过，服务端读回检查退出 1。WAV 只有 5248 毫秒，系统时钟却把第二处标记写到了 5283 毫秒。改为按该账号、该录音实际写入的 16 kHz 单声道 PCM 样本计时，锁内再查文件归属。加毫秒边界和快速停止检查。
- `apps/android` 重建调试和仪器包、运行 JVM，14 秒，退出 0，7 项单测通过。`services/backend` 核库后，`ALAN_SIMULATED_MIC=1` 下执行 `tests/productivity_android.py --install capture`，设备 81.475 秒，整个脚本退出 0。WAV 4608 毫秒，标记 3456、3712 毫秒，两页编号各出现一次，音频摘要相同。复查测试包麦克风授权已恢复关闭。此处未调用语音供应商。
- 另加 `tests/productivity_live.py --pauses` 作为合成语音对照，按 DEMO 第 7 节单独授权。保持原文相同，逐句合成，句间留 650 毫秒。火山识别真实返回一段 120–10502 毫秒，仍有专业词误识别。DeepSeek 用这段转写定位课件第 11、41 页，准确原文对照也定位到两页，退出 0。此前连读样本漏第 41 页的记录保留。不能据一次对照判定分句解决了识别问题。
- 下一步合并测试记录和演示步骤，检查分支、敏感内容及发布权限。

## P4 · 最终验收与交付

- `services/backend` 再核库执行 `ALAN_ISOLATED_TEST_DB=1 PYTHONPATH=. python tests/run_isolated.py`。默认关闭共享记忆，550 通过、2 警告、0 跳过，用时 281.79 秒，退出 0。与开启配置为同一批用例。`alembic heads` 与 `alembic current` 均为单头 0034。Web、Android、迁移、上游和评估明细见 [测试报告](TEST_REPORT.md)。
- 补齐 [接入说明](README.md)、[演示手册](DEMO.md) 和测试报告。核对仓库内文档链接和 Bash 示例语法。对本次改动的 Python 文件执行 `ruff check --select E9,F63,F7,F82,B023`，通过。检查新增内容和提交历史，未发现本次使用的密钥、登录文件、录音、构建产物或其他项目改动。
- 测试结束后关闭专用后端、Vite、AVD、私有 ADB 和本次 Gradle 守护进程。按本次唯一标签、名称与 ID 核对后清理剩余 13 个临时容器，复查本任务容器为零，测试端口均已关闭。没有改动其他服务。
- 发布前核对 GitHub 目标仓库及远端引用，任务分支尚未占用，来源仍为指定基点。最终以 `git diff --check`、`git diff --cached --check`、基点到 HEAD 的差异与逐条父链检查为准。只发布任务分支，不改源分支或主分支。下一步由团队在授权环境复测实体手机、真实课堂和三组试用，重点核对术语误识别、教师身份与误打扰。
