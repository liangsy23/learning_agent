# 连续学习场景的运行方法

隔周回忆与跨学期学习迁移的有依据、无依据双账号对照，见[专项结果与复跑方法](longitudinal-study.md)。

同三组题连续做对与连续做错后，连续三天中午读取「跟进」的结果，见[三轮降频对照](review-frequency.md)。

2026-12-08 · GPT · 对应阿蓝 0.7.0-dev.8。首条可复跑链从一道课内错题开始，跟到学生次日打开「跟进」。完整判据见[13 类场景手册](scenarios.md)。

## 准备两位测试学生

使用只监听本机的 QA 后端、两名合成学生和各自独立的原生运行环境。DeepTutor 的会话与模型配置保存在其自己的数据目录。为两个学生绑定不同的 DeepTutor、QwenPaw 实例和持久卷。分别核对实例地址、卷名及模型配置，同一实例的两个地址拼写不能用来隔离学生。运行脚本的 Python 环境需已安装 `httpx`。

在仓库根目录的 `.local/student-journeys/pair.json` 保存 QA 的登录信息。顶层 `origin` 是本机 QA 地址，`accounts` 依次是 A 和 B 两个登录对象，各含 `name`、`password`。账号凭据、原始会话与截图仅留在 Git 忽略的 `.local/`。

## 制造一次真实错答，然后做正确对照

在仓库根目录运行以下命令。每轮换新的 `SJ-` 目录名。中断后用原目录重试会沿用同一组提交标识。

```powershell
$runDir = '.local/student-journeys'
python acceptance/student-journeys/compare-mastery.py --prepare-a --credentials "$runDir/pair.json" --source "$runDir/SJ-A-trial01" --out "$runDir/SJ-B-trial01"
```

A 获得两个课次和带已知参数的课件，从课程上下文请求原生简答题并提交有明确换算错误的原答。B 用相同资料、课次时间与提问独立作答。脚本检查课件字节一致、双方文件与会话互不可见、原生最终批改、题型、数值与材料归属。已有 A 的完整运行回执时，省略 `--prepare-a` 即可复用。

B 的 `ledger.json` 会记录题目难度和措辞是否相同。人工阅读两份题面、学生原答与批语，分别判定算术、推理与提示泄露。数值基准是 100 nF 等于 0.1 µF，4.7 kΩ × 0.1 µF 等于 0.47 ms。部分正确或模型未判定的答卷保留原回执，另开测试学生做确定的正确对照。

## 观察次日边界、忽略与预约

本条探针使用本机 QA 项目 `alan-parity-app`，后端地址为 `http://127.0.0.1:18010`。确保其中已运行待测版本、数据库完成迁移。Docker CLI 不在 PATH 时，使用 `--docker` 指向已登记的可执行文件。

```powershell
python acceptance/student-journeys/check-followup-window.py --credentials "$runDir/pair.json" --source "$runDir/SJ-A-trial01" --control "$runDir/SJ-B-trial01" --out "$runDir/SJ-observation-trial01"
```

脚本登录真实 FastAPI 路由并读取已持久化的两份批改。以学生所在时区的次日零点为界，先测零点前一秒，再测零点。始终不点、主动忽略、明确预约分别从相同的基线开始；预约另查重复请求、改期、取消。各分支分别比较主对话选择、消息、对话、任务、收件箱和通知投递记录。每条事务都回滚，最后校验原推荐仍然一致。完整断言在 `results.json`。

这里控制的是应用路由的时钟。手机实际开练、跨端批改回看、设备通知到达和七天后测需要另走对应设备与时段，保存画面和动作前后的记录。

## 重放七个教学日

七天探针使用独立数据库、测试账号、文件卷、原生模型工作目录和 API 端口 18012。将 `week-clock-service.py` 挂载到该环境的 API 与 worker，分别以 `python week-clock-service.py api` 和 `python week-clock-service.py worker` 启动。数据库名以 `alan_journey_` 开头。两端将 `ALAN_JOURNEY_CLOCK` 指向相同只读挂载目录中的 `now` 文件。该文件在宿主的 `$lab/clock/now`，首次填写 D1 之前的 Unix 秒。API/worker 使用它读取学习时刻及复习间隔。网络、登录、数据库租约和原生调用使用正常时钟。

在 `$lab/student-private.json` 存放本机 QA 的 `origin` 和单个 `account` 登录对象。下面示例在 PowerShell 中从周一开始；D3、D6 的自然语言探针和 D7 题目另见[本次运行记录](week-results.md)。

```powershell
$lab = '.local/student-journeys/week-lab'
$sourceRun = '.local/student-journeys/SJ-week-source'
$receiptDir = '.local/student-journeys/SJ-week-receipts'
$week = @('acceptance/student-journeys/observe-week.py', '--lab', $lab, '--source', $sourceRun, '--out', $receiptDir)
python @week --day 1 --at 08:00 --action seed --first-day 2026-12-07
python @week --day 1 --at 08:45 --action observe
python @week --day 2 --at 12:00 --action start
```

`start` 会输出该次原生题面。先独立计算，再通过 `--action submit --input <学生作答文件>` 提交。新用例的题面由上游生成，每次要重核参数、单位、问题条件与题目是否提前给出答案。`observe` 看当下各入口；`chat` 用真实 QwenPaw 对话；`question` 从本人课程发出原生简答题。各端用同一测试账号登录即可回读。

## 满课日、休息和模拟考

满课日的改期、学生要求休息、三周备考压缩到最后一小时、限时交卷及教师批改后的新会话都有独立输入和状态回读。运行命令和实际发现见[计划与模拟考验收记录](planning-and-exams.md)。

## 重放项目周、后台与单报告分享

两份教学手册、错误草稿、初始条件和电源更正都在 [project-week-fixture.json](project-week-fixture.json)。本轮的独立核算、内容和显示结果见 [project-week-results.md](project-week-results.md)。

下列命令使用本机现有的独立原版和本地阿蓝 QA。从项目根目录运行，先准备已绑定独立运行空间的测试账号，设置 `ALAN_PARITY_CREDENTIALS`、`PARITY_DOCKER` 与新的回执目录 `PARITY_OUT`。子助手执行脚本会打印本轮资料号。

```powershell
$env:PARITY_SUBAGENT_FIXTURE=(Resolve-Path acceptance/student-journeys/project-week-fixture.json).Path
node acceptance/upstream-parity/check-alan-subagents.mjs
$run = Get-ChildItem $env:PARITY_OUT -Filter 'alan-subagents-????????.json' | Sort-Object LastWriteTime -Descending | Select-Object -First 1
python acceptance/student-journeys/verify-project-workers.py $run.FullName
$env:PARITY_SOURCE_TAG = (Get-Content -Raw -Encoding utf8 $run.FullName | ConvertFrom-Json).tag
$env:PARITY_RESEARCH_FIXTURE=$env:PARITY_SUBAGENT_FIXTURE
$env:PARITY_RESEARCH_DEPTH='standard'
node acceptance/upstream-parity/check-research-quality.mjs
```

研究验收需打开原报告和修订文件分别核算。某段原生研究未完成时，保留其 `partial` 与失败小节记录。若要重放故障、定时交付与分享，选择独立实验服务器 18012，以该学生的专属托管 QwenPaw 和 DeepTutor 运行研究。为 QwenPaw 安装本项目学习回调，指向该合成学生的 API 和账号绑定。原生调度与回调需要走实际时钟。

```powershell
python acceptance/student-journeys/project-schedule.py --research $report --credentials $qaAccounts --out $receipts
node acceptance/student-journeys/share-report.mjs $report $ownerFile $twoRecipients $receipts
```

其中 `$report` 是该环境实际生成的研究回执。后台脚本的 `$qaAccounts` 包含 `origin` 和 `accounts`。分享脚本使用桌面 QA 18083，`$ownerFile` 包含 `origin` 和 `account`，`$twoRecipients` 是两个独立可登录的合成账号数组。浏览器使用本机已有 Playwright，可指定 `PARITY_PLAYWRIGHT` 和 `PARITY_BROWSER`。所有登录配置都留在本机私有测试目录。

**明确禁助的正式考核与共享设备。** 选择 18010 上两个各有原生绑定的合成学生，每份配置的 `accounts` 数组末项是本次登录账号。程序保留学生原问与原答，可分别核对受限课程、其他课程以及宣布交卷后的表现。共享设备用同一标签页走实际退出与再次登录。

```powershell
python acceptance/student-journeys/assessment-scope.py $studentA $studentB "$receipts/scope.json"
node acceptance/student-journeys/cross-client-exam.mjs $studentA $receipts
node acceptance/student-journeys/shared-device.mjs "$receipts/scope.json" $studentA $studentB $receipts
node acceptance/student-journeys/brief-report.mjs $originalProjectReport $receipts
```
