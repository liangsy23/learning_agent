# 三组试用与离线评估

本仓库只提供采集协议、聚合工具和合成回放。尚未招募学生，不能从功能测试推断学习效果。下面的时限是试用设计，导出工具中 `5` 人的门槛用于抑制小组披露，不能代替统计功效分析。

## 如何组织一次可比较的试用

先取得学生知情同意，允许中途退出。使用相同、已获许可的教材片段、转写、课件和作业。先用无关题测熟悉度，按熟悉度分层后随机平行分组。同一人全程只进一组，避免先看过某条路线。等价变式和任务顺序在各组内平衡。每人三个任务，每类仅一次正式计分，练习轮不计。

| 组 | 操作 | 控制条件 |
| --- | --- | --- |
| `traditional` 传统流程 | 使用原 PDF、搜索、播放器、个人笔记和普通计算器 | 保留手动操作的全部时间 |
| `general` 通用助手 | 自行组织同一套材料，向同版本基础模型提问 | 与阿蓝同一模型、配额和材料权限，保留个人笔记，手动传递历史 |
| `alan` 阿蓝 | 使用课中标记、补读、个人证据和自愿实验 | 只用本人的试用数据，记录实际开关、模型解析名和工具可用性 |

1. **定位**。从插讲时刻起，在 15 分钟内找到原声、读图依据、完整例题、练习和回到主书的位置。独立评审事先列出必需证据、可接受替代页和最少页面转换数。按统一规范计算打开其他页的次数，同页缩放不算，缺页或方向错误均要记录。将找资料、整理上传、重述上下文计入准备，核实错误和改页计入纠错。
2. **隔周变式**。第 7–9 天换图、换数值和题面顺序。先封存首答及此前接触的帮助，再让学生找回并解释当时的关键一步。由不知道分组的评审核对。计时起点为看到新题，终点为首次准确说出关键思路。10 分钟内没找回留空，不能当作瞬时找回。
3. **陌生任务**。限定 15 分钟，先记录独立判断，再允许工具。给出可反驳的搭档说法或实测波形，另给一份条件不足的任务。要求写出适用条件、方法、数值或无法判断的理由，再换条件复核。允许用工具成功。记录不适时的推荐、主动打开和主动回访。未请求的延伸若出现在赶时间、明确拒绝或考核窗口，标为打扰，分歧由第二位评审复核。

可在试用前锁定样本量、评分细则、主要终点和缺失处理。所有分配对象均保留失败、超时或退出状态，报告退出人数及原因分类。报中位数时同时报完成率，不能仅按最快的一组成功者排名。正式对比另做按组重采样的区间估计与敏感性分析。这个脚本只做描述统计。

## 采集与导出

观察员在受控设备离线汇总每次任务，UTF-8 JSONL 一行一人一次任务。`services/backend/tests/productivity_metrics.py` 的 `Trial` 校验完整字段。采用临时随机 UUIDv4 区分参与者，禁止使用系统账号或姓名派生值。输入为化名数据，仅限本次试用人员，按同意书期限删除。原始语音、转写、原答、提示词、资料链接、自由文本和精确时钟均不导出。未经许可不自动埋点。

| 字段 | 记录方法 |
| --- | --- |
| `participant, arm, task` | 同一随机编号固定组别。任务为 `locate`、`recall` 或 `transfer` |
| `status, correct` | `finished`、`timeout` 或 `abandoned`。按事先标尺评定最终正确。后两种只能为假 |
| `prep_ms, work_ms, repair_ms` | 互不重叠的准备、解题、纠错时长，均为整数毫秒。相加是全程耗时 |
| `first, first_correct` | 交首答前独立、看提示、看完整解、用工具、猜、未知、无首答，对应 `independent/hint/solution/tool/guess/unknown/none`。无首答填 `null`，其余填布尔值。多种帮助按完整解、提示、工具的优先级标，信息不足用未知 |
| `used_tool, clicks, revisits` | 整个任务是否曾用工具、主动点击次数、离开后主动再进入次数。自动重试、自动跳转与刷新不计入主动回访 |
| `offers, intrusive` | 实际展示的邀请数、其中不合时宜的次数，不计算后台候选 |
| `required, covered, turns, minimum` | 仅定位必填。必需证据数、正确覆盖的去重数、实际翻页、最少翻页 |
| `delay_days, recovered_ms` | 仅隔周变式填写。相隔天数，找回思路耗时，未找回为 `null` |

拒绝多余字段、重复试次、跨组编号、无效计数和不一致的结果，错误仅说明行号。只输出至少 5 位不同参与者的「组别 × 任务」，小组整行省略。没有满足条件的组时不写文件。不会覆盖已有 CSV。仅供内部比较，发布前再检查小分子与差分披露风险。

- `success_rate` 的分母是该组该任务所有试次。`correct_median_ms` 和 `extra_turns_median` 仅统计正确完成者。额外翻页为实际减最少，最低为零。`coverage` 是全体已覆盖证据之和除以必需证据之和。
- `independent_accuracy` 是无帮助首答正确数除以无帮助首答数，和 `first_error_rate` 的分母不同，后者含全部有首答的试次。另列无首答及各类帮助。`recovery_median_ms` 只包含实际找回者，配合 `recovered` 读。
- `tool_success` 为借助工具且最终正确的次数，单列 `tool_used`。`clicks`、`active_revisits` 分开计。`intrusive_rate` 是打扰数除以实际展示数。无适用分母留空。比率范围 0 到 1。

在 `services/backend` 的测试虚拟环境中执行。工具不访问应用、数据库或模型。

```bash
python -m pytest -q tests/test_productivity_metrics.py
python tests/productivity_metrics.py "$LAB/trials.jsonl" "$LAB/summary.csv"
```

以下自检只生成合成输入，验证三组共 45 行、输出 9 行、每行仅 5 个参与者且不含任何参与编号。它不会读取上述试用文件，生成的数值没有效果含义。

```bash
dir=$(mktemp -d)
PYTHONPATH=tests python - > "$dir/synthetic.jsonl" <<'PY'
from uuid import uuid4
from test_productivity_metrics import trial
for arm in ("traditional", "general", "alan"):
    for n in range(5):
        student = dict(arm=arm, participant=str(uuid4()))
        print(trial("locate", **student, required=6, covered=6, turns=5+n, minimum=5))
        print(trial("recall", **student, delay_days=8, recovered_ms=1250))
        print(trial("transfer", **student, used_tool=n<2, first_correct=n>0, offers=1, intrusive=int(n==0)))
PY
python tests/productivity_metrics.py "$dir/synthetic.jsonl" "$dir/synthetic-summary.csv"
python - "$dir" <<'PY'
import csv, json, pathlib, sys
root = pathlib.Path(sys.argv[1])
raw = (root / "synthetic.jsonl").read_text().splitlines()
out = (root / "synthetic-summary.csv").read_text(encoding="utf-8-sig")
rows = list(csv.DictReader(out.splitlines()))
assert len(raw) == 45 and len(rows) == 9
assert "participant" not in out and all(json.loads(r)["participant"] not in out for r in raw)
assert all(row["total"] == "5" for row in rows)
print("45 synthetic trials, nine groups, no participant identifiers")
PY
```
