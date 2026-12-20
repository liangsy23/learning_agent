"""阿蓝交互研究 v2.0 · GPT · 仅复现指定版本的候选排序。无网络、数据库或写操作。"""
import ast
import hashlib
from pathlib import Path
from types import SimpleNamespace
from uuid import NAMESPACE_URL, uuid5

DAY = 86400
BASE = Path(__file__).resolve().parents[3] / "services/backend/learning"


def read_snapshot(name, expected):
    data = (BASE / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise SystemExit(f"{name} 与报告快照不同，请先复核文件版本与换行符。")
    return ast.parse(data)


suggestions = read_snapshot("study_suggestions.py",
    "800db25ab5b699d1e5661dbc00022d0dabb9dc2035f2697fbd6b729eaa4d3fc2")
preparation = read_snapshot("study_preparation.py",
    "4a555239d25a5c501ebd25c9ccd0e01f171acc991c9931cd67436cbdb0998d05")

# 只取目标函数和常量，跳过导入、路由注册、数据库与 Plan 构造过程。
suggestions.body = [node for node in suggestions.body if (
    isinstance(node, ast.ClassDef) and node.name == "Plan"
    or isinstance(node, ast.FunctionDef) and node.name == "exercise_steps"
    or isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
    and node.targets[0].id in {"RETRY_DELAY", "COOLDOWN"}
)]
exec(compile(suggestions, "study_suggestions.py", "exec"))
preview = next(node for node in ast.walk(preparation)
               if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
               and node.func.id == "add" and node.args
               and isinstance(node.args[0], ast.Constant) and node.args[0].value == "preview")
priority = next(arg.value for arg in preview.keywords if arg.arg == "priority")
preview_score = compile(ast.Expression(priority), "study_preparation.py", "eval")


def describe(entry):
    if entry is None:
        return "none"
    item = entry["item"]
    return f"{item['course_id']}.{item['kind']}"


def test(course=None, seconds=None, retry_age=6*3600, draft_age=None,
         minutes=5, seen=0, until=0, manual=False):
    now = 1800000000  # 固定相对时间，所有候选均为合成记录
    plan = object.__new__(Plan)
    plan.owner, plan.course, plan.only = "isolated", course, None
    plan.items, plan.records, plan.muted, plan.hidden = [], {}, {}, {}
    plan.minutes, plan.manual, plan.now = minutes, manual, now
    plan.catalog = {"A": dict(current=True, course="电磁场与微波"),
                    "B": dict(current=True, course="信息论与编码基础 B")}
    wrong = dict(id="qb", revision=1, course_id="B", location="2", flag="clear",
                 pending=False, correct=False, at=(now-retry_age)*1000)
    facts = dict(latest=[wrong], drafts=[], cards=[])
    if draft_age is not None:
        facts["drafts"].append(dict(id="qb2", revision=1, course_id="B", location="3",
                                    selected=True, written=False, touched=(now-draft_age)*1000))
    if seen:
        exercise_steps(facts, plan.add)
        key = plan.pick()["item"]["id"]
        plan.items.clear()
        plan.records[key] = SimpleNamespace(decision="seen", until=now+until, seen=seen)
    exercise_steps(facts, plan.add)
    plan.add("reading", (now-3600, "page12"), "A", "上次阅读", "示例", 1, "回到原文",
             priority=45, after=now-1800, expires=now-3600+5*DAY, sort=now-3600)
    if seconds is not None:
        score = eval(preview_score, {"before": seconds})
        plan.add("preview", "lesson", "A", "课件", "示例", 1, "打开课件", priority=score,
                 after=now+seconds-10800, expires=now+seconds+600, sort=-now-seconds)
    values = ", ".join(f"{describe(v)}({v['priority']})" for v in plan.items)
    return values, describe(plan.pick())


cases = [
    ('同一时段，未限定课程', {}, 'B.retry'),
    ('仅加当前课程范围', dict(course='A'), 'A.reading'),
    ('未到错题重试时间', dict(retry_age=14399), 'A.reading'),
    ('正好达到四小时', dict(retry_age=14400), 'B.retry'),
    ('只给一分钟', dict(minutes=1), 'A.reading'),
    ('课前 46 分钟，有未交题', dict(seconds=2760, draft_age=1800), 'B.draft'),
    ('课前 45 分钟，有未交题', dict(seconds=2700, draft_age=1800), 'A.preview'),
    ('仅限定到 B 课，课前 45 分钟', dict(course='B', seconds=2700, draft_age=1800), 'B.draft'),
    ('错题已展示一次且间隔已过', dict(seen=1, until=-5), 'A.reading'),
    ('错题仍在冷却', dict(seen=1, until=500), 'A.reading'),
    ('主动请求建议，错题仅过一小时', dict(manual=True, retry_age=3600), 'B.retry'),
    ('限 B 课且只给一分钟', dict(course='B', minutes=1), 'none'),
]
if __name__ == "__main__":
    for index, (name, params, expected) in enumerate(cases, 1):
        values, pick = test(**params)
        if pick != expected:
            raise ValueError((name, values, pick, expected))
        print(f"{index:2} {name}  {values} => {pick}")
