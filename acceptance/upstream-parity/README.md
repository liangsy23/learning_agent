# 原生能力与阿蓝对照验收

工具版本 0.4 · GPT · 2026-12-07。设计与状态见 [整合计划](../../docs/upstream-integration-acceptance-plan.md)、[能力矩阵](../../docs/upstream-capability-matrix.md)。这些工具直接请求真实上游，不使用预编答案或模拟模型。旧 `integration-research/lab` 的受控供应商实验仍可用于协议检查，但不计入真实效果等价验收。

## 运行条件

Node.js 24，原生 fetch/WebSocket，无新增 npm 依赖。复用自己的原版实例和已配置的真实模型。比较时记录构建版本、模型与工具配置；同名模型不表示提示词、采样或工具相同。

默认读取本机 DeepTutor 18801 与 QwenPaw 64813。执行文件和调度场景必须另外指定独立 QA 实例；不要将 `PARITY_NATIVE_CONTAINER` 指向生产服务。首次启用原版工作区可能触发引导，正式场景提示词明确说明独立验收。真实模型调用会使用所配置的供应商额度。

## 已冻结的子场景

| 脚本 | 实际范围 | 不据此判定的能力 |
| --- | --- | --- |
| `run-baseline.mjs` / J01-S0 | 四轮计算、更正、限幅、总结 | 原生教学、资料索引、文件和任务 |
| `run-baseline.mjs` / J01-S1 | 实际材料读取、跨章节更正、缺失事实 | 知识库检索；阿蓝材料链 |
| `run-solve-baseline.mjs` / J01-S2 | DeepTutor 原生 solve 工具与 RC 推导、更正 | 双端接入与所有解题效果 |
| `run-file-baseline.mjs` / J03 | 原生真实文件读写边界、新会话回读 | 阿蓝应用笔记版本控制、手机成果查看 |
| `run-scheduler-baseline.mjs` / J05 | 原生改期、隔离容器重启、真实模型写文件、取消后不执行 | 阿蓝通知、跨端任务展示、其他触发器 |

J02/J04/J06 完整连续场景和少量压力场景仍需补齐。不能把子场景通过统计为整个主线通过。

## 命令

以下从仓库根目录运行，`node` 代表本机已登记的 Node 绝对路径或其可用命令。Windows 本次使用 `D:\Program Files\nodejs\node.exe`。

```powershell
node --test acceptance/upstream-parity/evaluate.test.mjs
$env:PARITY_CASE = 'J01-S0'
node acceptance/upstream-parity/run-baseline.mjs
# 只运行一个原版时不要求另一个原版可连接
node acceptance/upstream-parity/run-baseline.mjs deeptutor
node acceptance/upstream-parity/run-solve-baseline.mjs
```

J01-S1 先将 [reading.md](fixtures/reading.md) 分别放入两边的测试工作区：DeepTutor 使用 `POST /api/reading/materials` 上传并核对返回的 unit_count，通过材料 units 接口确认范围；QwenPaw 使用它可读取的独立文件副本。填写实际上传结果：

```powershell
$env:PARITY_CASE = 'J01-S1'
$env:DT_MATERIAL_ID = '<真实上传返回的 material_id>'
$env:DT_MATERIAL_LOCATORS = '[1,2,3,4]'
$env:QP_MATERIAL_PATH = '<原生 QA 工作区中的材料副本路径>'
node acceptance/upstream-parity/run-baseline.mjs
```

本次 Markdown 在 DeepTutor 中分为四个单元，locator 1 仅是前言。不要复制四单元配置去读取其他材料。上传脚本、端口隧道和本机账号操作脚本位于私有 `.local`，共享工具不内置凭据。

文件与调度测试需要 SSH 可访问的自有 Linux QA 容器。通过 `QP_ORIGIN` 指定受管隧道入口；容器需要使用原生启动入口与独立的持久化工作区，已有真实模型可用。自行从已授权配置启用，不要复制他人的服务器配置。

```powershell
$env:PARITY_SSH_HOST = '<自己的 SSH 别名>'
$env:PARITY_NATIVE_CONTAINER = 'learning-agent-parity-native-qwenpaw-1'
$env:QP_ORIGIN = 'http://127.0.0.1:<自己的隧道端口>'
node acceptance/upstream-parity/run-file-baseline.mjs
node acceptance/upstream-parity/run-scheduler-baseline.mjs
```

J03 只创建独立命名的验收文件，按字节回读每步结果。J05 会重启名称以 `learning-agent-parity-native-` 开头的隔离容器；创建自己的短时任务、改期、等真实执行、删除并核对取消，最后清理本次任务定义。它不重启生产容器，不向外部渠道发消息。验收文件保留供独立回读，清理应按记录的文件名处理。

可用环境变量还包括 `DT_ORIGIN`、`PARITY_OUT`（默认 `.local/upstream-parity`）、`PARITY_SSH`。原始事件和报告生成时间戳文件名。未提交的本机脚本运行过的结果不能当作别人的部署已验证。

## 三道验收分别记录

- **执行：** 有真实工具事件，且独立读取文件、调度历史、持久化状态或成果符合预期；模型说“完成”不足以通过。
- **内容：** 人工结合完整答案检查条件、单位、计算、否定、指代、更正与缺失信息；数字/合成标签匹配只是必要检查。开放式教学和研究要按预先制定的标准单独评审。
- **前端：** 原版和阿蓝的实际任务界面，桌面 Web、移动 Web、原生 APK 的关键状态截图和操作；载入中、部分回复不能冒充完成截图。

报告保留 `semanticReview`、`frontendReview` 待审字段；评审结果写入独立 review 文件，不改写原始执行报告来掩盖旧失败。`comparisonEligible:false` 表示还没有拿到完整的同场景、同条件双端比较。

原生 DeepTutor 的入场冲突采用有界重试，仅针对明确的前置拒绝并保持提交标识。QwenPaw 客户端当前网络中断会停止读取，但不能据此断言后台任务取消；DeepTutor 超时发送取消请求也未核对取消确认。取消、重连与幂等仍是必须补齐的专项，不能从本工具的超时退出判为通过。

## Android 的跨端子场景

0.11候选增加两项发布检查：`check-runner-deployment.py`通过QA容器里的真实原生exec调用官方runner，核对NumPy、共享文件和C编译；`check-apk-upgrade.py`只允许指定模拟器，在真实旧正式包上验证同证书覆盖升级与加密登录态，最后还原旧包/数据。后者须先准备已安装的旧APK、同签名新APK和正式包名instrumentation，环境变量见脚本头部。不要将它指向用户手机。

完整构建、实际验收和仍未通过的研究内容见[候选交付说明](../../docs/integration-release-candidate.md)。原始执行JSON的pending字段保持原样，人工阅读与截图结论另写评审，避免覆盖失败历史。

`ContinuousAcceptanceTest#continueWebExperimentWithoutSaving` 只在明确准备好的 peter 或独立验收账号中使用：先在 Web 完成 J01-S0 四轮，再由 APK 续问，期待 3.6 V。测试保护设备上的其他账号，不清除其登录。真实场景会向该账号新增测试消息，不会自动删除整段历史。

`#readSavedCrossDeviceResult` 是后续只读回看，不重复发问。测试等待停止按钮消失、加号恢复、草稿为空后截图到目标 App 私有 cache；复制截图时使用所测包名。当前它仅覆盖明确准备的上下文，不能代替通用会话切换测试。

## 0.7 开发分支的真实集成工具

以下从当前仓库根目录运行，使用自己准备的隔离QA账号。`ALAN_PARITY_CREDENTIALS` 指向本机JSON：`origin` 为回环QA地址，`accounts` 为两个 `{name,password}` 账号（第一项为实际验收用户，第二项仅作隔离检查）；文件放在 `.local`，不要提交。

| 脚本 | 实际范围 |
| --- | --- |
| run-alan-chain.py | 六轮原生QP/DT/solve跨引擎，更正条件、断读后继续 |
| check-native-ownership.py | 原版会话导入归属，客户端不能任填身份和来源URL |
| run-mastery-baseline.mjs | 原版实际简答诊断、故意答错和真实判题 |
| check-alan-files.py | 实际write/edit成功回执、不可变成果快照、下载和账户隔离 |
| check-alan-knowledge.py | 真文件上传、索引、未知标签、跨引擎检索、缺失事实、删源后拒绝旧索引 |
| run-knowledge-baseline.mjs | DT_KNOWLEDGE_ID 指定原版独立ready索引，以同一材料作连续问答；PARITY_FIXTURE_TOKEN 指定私有随机标签 |
| check-alan-recovery.py | 实际命令启动后停止、延迟副作用、阿蓝worker重启、同run恢复与只写一次 |
| check-native-shell-cancel.py | 原生真实子进程回收对照；仅在一次性容器内分别用原版和 --patch 运行 |
| check-native-cancel-replay.py | 专用镜像内验证同一取消调用不重新执行，另一会话独立 |
| check-alan-report-continuation.py | ALAN_RESEARCH_REPORT 指向已完成真实报告回执，切到QP全文续读→先不保存→确认生成操作卡→原报告不变 |
| check-alan-report-reading.py | 长对话明确要求阅读全文，核对实际读取事件/哈希、末尾内容、只读约束及原报告不变 |
| check-alan-schedule-history.py | ALAN_SCHEDULE_RECEIPT 指定成功J05回执；真实重启、历史恢复、结果去重，暂改本次验收文件后旧成果不变并还原文件 |
| check-alan-memory.py | 手动个人档案在两个引擎的新会话共享；显式清空、旧副本不复活、归属隔离；最后还原原档案 |
| check-alan-recall.py | 原生ReMe自动提炼/实际检索与阿蓝独立讨论对照；真实单位错误、后来更正参数、新会话跨引擎接续及原始讨论归属 |
| check-alan-mcp.py | 官方只读filesystem服务，独立原版/阿蓝实例与材料；真实读取、重读更正、跨引擎续算 |
| check-alan-skills.py | 四项已注册的学习Skill，在原生/阿蓝独立会话真实生成；选择题先隐藏答案，作答/反馈/持久化；不等于所有上游Skill |
| run-reading-baseline.mjs / check-alan-reading.py | 独立三页PDF实际第2页→只读→预览→确认保存→跨引擎核对；原版Co-Writer也实际预览和确认，不由脚本代写模型结果 |

恢复工具另外需要 `QP_ORIGIN`、`ALAN_QA_WORKER_CONTAINER`（必须为 alan-parity-app-…agent-worker-1）、可选 `ALAN_QA_NATIVE_CONTAINER` 和 `PARITY_DOCKER`。它会重启指定的独立worker，不能指向生产或其他项目。原生内置的JSON/SSE协议会保留实际结果，原始reasoning留在私有回执，不应作为团队文档提交。

本轮真实索引使用的[本地Embedding配置](../../integrations/embedding/README.md)有单独说明。开发机服务不等于服务器已经有Embedding。正式部署须配置同一个DEEPTUTOR_BRIDGE_KEY到自己的backend/worker和DT桥。两端报告阅读器的Markdown/KaTeX/Mermaid在本机构建，不依赖远端CDN；Web运行 npm ci / npm run build，Android构建前安装Web依赖，Gradle会准备阅读资源。Node不在PATH时可用ALAN_NODE指定已有Node入口，不需重复安装。

实际增量结果及未通过范围见[评审记录](review-integration-2026-12-07.md)。首批基线章节保留历史边界，不能用其旧状态替代当前能力矩阵，也不能把子场景数量加起来宣称整轮验收完成。

### 0.5 增量说明

用户补充 API 后，也实际对照了火山方舟 2048 维文本索引。独立 API 适配、BGE 旧索引共存和服务器部署边界见[Embedding 说明](../../integrations/embedding/README.md)。`PARITY_KNOWLEDGE_FIXTURE` 可指定同一份合成材料副本，`PARITY_FIXTURE_TOKEN` 指定其中事先冻结的随机标签；基线和阿蓝分别建立新索引，不互读答案。

调度历史专项还需 `QP_ORIGIN`、`ALAN_QA_NATIVE_CONTAINER`、`PARITY_DOCKER`；只允许明确命名的 `acceptance/alan-scheduled-*.txt` 验收文件，使用真实 ETag 暂改/还原。可用 `ALAN_PARITY_OUTPUT` 指定忽略目录中的回执位置。不得对生产或用户原文件运行此项压力检查。

后端完整回归可在准备好的自有 QA 容器内运行 `ALAN_ISOLATED_TEST_DB=1 python tests/run_isolated.py`。需要测试依赖 pytest；脚本建立独立 PostgreSQL schema、临时 FILE_ROOT 和独立 HTTP 进程，不启动模型 worker，完成后只清理自己创建的 schema。不要反复使用含真实待处理录音的应用数据库跑旧测试。

Android `AgentConversationAcceptanceTest#readSavedNoteAndPreserveConflictingDraft` 使用明确的 `noteId` / `noteTitle` 验收副本：读回网页成果、制造另一端修改、冲突保留、对照及另存副本；不会清除其他账号。原始截图仍需独立查看，接口或仪器测试通过不能替代视觉通过。

### 0.6 记忆、MCP、Skill与阅读连续场景

个人档案目前指用户在阿蓝明确保存的内容。两个引擎读取同一账号的中央档案，显式清空不被旧原生副本恢复；没有声称ReMe的全部自动提炼、会话历史和长期搜索已统一。

MCP使用[官方filesystem服务](https://github.com/modelcontextprotocol/servers/blob/main/src/filesystem/README.md)2.4.2，依赖锁在`mcp/`。复用Node >=24，在该目录运行`npm ci`；只为独立验收副本启动只读服务，例如在仓库根目录：

```powershell
$env:HOST='127.0.0.1'
$env:PORT='19097'
node acceptance/upstream-parity/mcp/node_modules/@modelcontextprotocol/server-filesystem/dist/index.js --transport streamable-http --read-only '<自己准备的原版QA材料目录>'
```

另开终端用不同端口、不同目录启动阿蓝副本。在两个独立QwenPaw QA实例中通过原生MCP插件各自配置`/mcp`地址，只允许明确的验收身份和所需读取工具。Docker Desktop内访问宿主机使用`host.docker.internal`。`check-alan-mcp.py`需要`QP_NATIVE_ORIGIN`、`MCP_NATIVE_FIXTURES`、`MCP_ALAN_FIXTURES`；材料目录必须位于`PARITY_OUT`下并以`mcp-files-`开头。它只改自己的`experiment.md`，原版和阿蓝不互读结果，不对生产或个人原目录运行。

`check-alan-skills.py`也需要独立的`QP_NATIVE_ORIGIN`，两边都通过官方接口安装当前学习插件。原生插件的工厂技能按版本迁移：更新Skill内容时递增插件版本，再force安装；同版本force安装会刷新插件包，但不保证替换工作区现有技能。手动改过的用户技能须按原生迁移规则处理，不覆盖用户改稿。结构化生成使用本次请求的空工具/空Skill范围，所选注册Skill正文已由适配器准备；普通聊天保留完整工具能力。基线字段结构与阿蓝相同，但基线未复用所有Pydantic长度/条数限制，因此不宣称结构约束完全相同。

阅读脚本需要`DT_ORIGIN`指向独立原生QA，`PARITY_NODE`可指定已有Node入口。它生成明确标记的三页PDF，校验真实解析的第2页，加入其他页干扰、随机记号和缺失日期；没有用文件名或截图猜正文。原生调用同时传递段落引用、打开文档和viewport，不把阅读片段附加成功当作原生阅读器已打开。原版基线明确清空未选择的知识库，避免继承其他测试的默认选择。

Android `#readSavedLearningResult`只读指定`noteId`、唯一`noteTitle`、`expectedText`及`screenshotName`；`#switchScreensWhileFormulasRender`在准备好的真实公式对话与学习页之间切换5轮，再确认公式完成排版。它们用于新增的成果读回和视图释放竞态，不替代签名覆盖升级与整轮发布验收。

### 0.7 历史接续

`check-alan-recall.py` 需要 `QP_ORIGIN` 指向独立原版QA、`QP_APP_ORIGIN`指向账号专用阿蓝QwenPaw QA，均限本机回环地址。先按[Embedding说明](../../integrations/embedding/README.md)配置原生ReMe及可选共享记忆开关。脚本创建明确标记的实验讨论，实际批改后才更正参数；原版实际运行`auto_memory`、等待搜索命中，再在新会话调用原生`memory_search`。阿蓝使用自己的原始对话和索引副本，不能拿原版结果当答案。

数字相同不代表语义通过。必须核对实验身份、当时有效参数、原作答、批改与后续更正的顺序；不能把后来参数变更算成当时多错了一步，也不能把历史错误批改当正确结论。原始回执保留失败尝试，内容与截图单独评审。Android `#readSelectedRecallResult`用于实际已选对话的只读成果检查，接受`expectedText`和`expectedOriginalAnswer`，不代替模型语义验收。

### 0.8 研究与澄清

`check-research-quality.mjs`需要`ALAN_PARITY_CREDENTIALS`，可选`DT_NATIVE_ORIGIN`、`QP_NATIVE_ORIGIN`，均限制本机隔离实例。两边使用同一题设，各自生成实际提纲并确认范围；单一原生块也可以覆盖两项方向。两边分别生成报告，再用原版QP/阿蓝QP实际写卡。原版QP请求仅保留原生文件/计算工具，避免已安装的学习插件在没有阿蓝绑定时误调用其专用工具。阿蓝全文读取和文件按SHA核对，原报告保持不变。执行通过后仍要审阅全部推导，不能按数字命中自动判研究质量通过。

原生DeepTutor 1.7.4研究块排除web_fetch。阿蓝入口仅扩充原生工具/引用白名单，并直接保留12000字符内的实际计算和读取返回，避免短正文被有损摘要或600字符回退吞掉。较长返回仍走原生摘要；这不提供科学正确性保证。原版基线不加载此适配。搜索需实际发请求验证；配置显示已填密钥不证明可用。Search与Fetch返回的搜索摘要、可读正文、失败及限长状态分别记录。

可选[原生计算部署覆盖](../../deploy/deeptutor-exec.compose.yaml)与根compose、`deploy/upstreams.compose.yaml`一起使用。它采用固定上游的官方`Dockerfile.runner`，不开放宿主端口，只共享当前账号实例的工作区子目录，与主服务以独立内部网络连接。启用前先以当前DeepTutor服务用户在既有`dt-home`内创建`/runtime/data/user/workspaces`（`Path(...).mkdir(parents=True, exist_ok=True)`）；不要换空卷遮住现有资料。runner的UID/GID默认10001，与本项目DeepTutor镜像一致，可通过`DEEPTUTOR_RUNNER_UID/GID`适配既有部署。此配置使用volume subpath，需要支持该特性的Docker Compose；完成目录/权限准备后再启动runner和DeepTutor。

本机QA为节约重复安装，复用缓存DT镜像直接运行同一个原生stdlib runner server，只有Python及该缓存镜像已有依赖经过本轮执行验证；这不等于官方完整runner镜像已经构建。发布前另做正式构建和权限检查。禁止用`DEEPTUTOR_SANDBOX_ALLOW_SUBPROCESS=1`代替生产执行服务来凑验收。

原生ask_user可以只发送结构化tool_result而暂停，不一定另发wait_for_input；两种协议都应保留问题id并呈现等待状态。Android `#answerPendingNativeQuestion`使用`answerValues`（按原问题顺序的JSON数组）、`expectedText`；`readbackOnly=true`只读已完成结果，不能据此声称重新执行了填写。原始填写记录与后续读回截图共同评审。


### 0.10 原生子任务与研究修订

- `check-alan-subagents.mjs`：真实原版/阿蓝各委派两名原生只读子Agent，保留两个独立材料副本；父级回复不代替子级实际读取、父子关系、运行区间和语义复核。
- `check-alan-subagent-context.py`：让真实直属子Agent使用学习工具回读本人父会话的更正条件，不把事实提前复制到子任务。
- `check-subagent-cancellation.mjs`：需要已有`PARITY_DOCKER`，使用明确命名的本机QA容器；准备独立延迟写入脚本、等待实际子进程启动后停止父任务，核查进程与35秒后的副作用。只覆盖前台直属子任务；不据此声明后台或批量取消通过。
- `check-subagent-files.py`：两轮真实前台委派写入相同路径，检查阿蓝成果、下载哈希、旧版不变和其他账号隔离。后台、批量、嵌套及fork工作树目前不归档子任务成果，不能假装文件不存在或已支持。
- `check-research-revision.py`：`PARITY_RESEARCH_REFERENCE`指向`PARITY_OUT`下真实报告回执；实际续问全文复核、重新计算和原文核查，保存新修订文件并确认原报告不变。没有在提示中塞入验收题答案，执行通过后仍须独立阅读全部修订内容。

上述场景均使用`ALAN_PARITY_CREDENTIALS`、可选`PARITY_OUT`，只允许隔离回环地址。原始回执不覆盖成通过；失败定位器、网络中断与产品缺陷分别记录。Android `#readSelectedAgentResult`支持`inspectTable=true`用于真实表格视口拖动与公式测量，`expectedArtifact`、`openArtifact=true`、`artifactBody`用于真实打开成果；这些仪器断言不代替查看截图。

`integrations/deeptutor/test_research_support.py`可用现有Python运行stdlib unittest。它检查较早长搜索摘要不能吞掉后来的计算，且省略必须明确。阿蓝写作证据按块限额、保留原生引用ID、优先计算和原文；证据完整仍不证明模型概念正确。

`check-research-quality.mjs`支持`PARITY_RESEARCH_DEPTH=quick|standard|deep`，两边使用同一档位，引用旧基线时同时核对档位。固定上游quick每块仅1轮、standard3轮；不能将quick的缺少原文/计算与完整研究效果混为一谈。若本机代理返回198.18测试网段，原生抓取保护会拒绝公开域名；应先核对网络解析，不关闭SSRF保护，也不把工具拒绝写成网站不存在。
