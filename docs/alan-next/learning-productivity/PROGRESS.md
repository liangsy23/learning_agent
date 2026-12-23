# 开发记录

仓库为 liangsy23/learning_agent，来源 huangzhenghao，固定基点 f64eb2585925b5143069774d450b6137e289834b，任务分支 feat/alan-learning-productivity。工作均在独立分支和隔离库，未改源分支、默认分支或生产服务。

## P0 · 2026-12-23 UTC

- 核对非浅检出、远端仓库身份、原工作树干净。按指定来源取回对象，创建分支后用 git rev-parse HEAD 确认精确基点。阅读项目说明、v8 叙事和 v7 代码，新增 CONTRACT.md、合成生成器与分阶段失败用例。
- 后端工作目录 services/backend。Python 3.12.14 venv，requirements.txt，pytest 9.2.0，PostgreSQL 16.16 临时库。TEST_BACKEND 为 127.0.0.1:8010，单独 FILE_ROOT，本地 COOKIE_SECURE=false。先核对库名、数据库进程、映射端口，再运行 alembic heads、alembic upgrade head、alembic current，均成功，单头 0030。开启本地 uvicorn 的 learning.main:app，/health/ready 返回 ready。共享记忆维持关闭，没有自动处理个人录音的 Worker。
- 基点 python -m pytest -q 首跑退出 1，431 通过、1 跳过、1 失败。未配隔离文档服务导致跳过，虚拟 QwenPaw 地址解析慢，test_native_page_evidence_and_history_boundary 在 5 秒先超时，后端最终返回 403。测试进程限定 RES_OPTIONS="attempts:1 timeout:1"。只配一套文档服务时第二个租户路径 404，再使用两个独立的本机 DeepTutor 测试容器，指定 DESKTOP_TEST_UPSTREAM 和 DESKTOP_TEST_UPSTREAM_B。复跑上述用例和 test_note_history_conflict_restore_and_course_deletion 为 2 通过，退出 0。未改断言。
- apps/web 下 Node 22.24.0，npm ci、npm run build、node scripts/test-study-ui.mjs 均退出 0，原检查报告 23 个课程名称及封面、状态等。随后 apps/android 使用 JDK 17.0.13、SDK 35 和缓存，在 ./gradlew --offline :app:compileDebugKotlin :app:testDebugUnitTest :app:assembleDebug 构建成功，原单测任务 NO-SOURCE，未计作设备或单测通过。
- 生成器启用前要在专用测试文件根创建 .alan-test-only，使用回环主机的 alan_productivity 开头独立数据库。ALAN_PRODUCTIVITY_DEMO=1 PYTHONPATH=. python tests/productivity_fixture.py --out <仓库外新目录> 实际生成三组新账号，按登录、排课、文件与录音分块上传、真实索引和作答夹具写入。每人 7 个文件、308 个有文本的索引页、1 条录音和 2/1/0 份原答。此处音轨为静音，转写为夹具。重置使用新目录与新账号，避免清除用户数据。
- python -m pytest -q tests/test_productivity_baseline.py 为 3 通过。额外显式执行 tests/productivity_regressions.py 为 3 项失败，原代码缺少跨批修订、统一证据与复阻抗判分器。下一步分阶段实现并纳入默认回归。
