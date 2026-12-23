"""Choose a starting step from verified work. Never carry course policy across terms."""
import os
import re
from itertools import groupby

from sqlalchemy import select

from . import attempt_evidence as evidence
from .learning_skills import describe, digest
from .library_schema import pages

SKIP_DAYS = 150
DAY_MS = 86400000
ENTRY = re.compile(r"从哪|如何入手|怎么入手|怎么[做学解算看读]|先[做读找看学]|第一步|帮我理解|带我|教我|"
                   r"没跟上|卡住|卡在|复测|重新来|换[一张组幅个]+图|start|first step", re.I)
DIRECT = re.compile(r"只[需要给看要]+.{0,6}(答案|结果|数值)|不[要用]讲|不[要用].{0,6}(历史|以前|之前|旧题)|只翻译")
OPERATIONS = {
    "impedance.read": ("确认交点的实部和虚部符号", "换到本题的参考面，再选择补偿方向", "读出归一化阻抗不代表已会设计匹配网络"),
    "impedance.cancel": ("判断电抗的符号", "用当前负载选择串联电抗", "并联元件要转到导纳，不能直接相加"),
    "impedance.match": ("对照参考阻抗判断匹配", "核对本题端口与补偿后的实部", "仅消掉虚部不足以保证匹配"),
    "rc.tau": ("把电阻与电容换到一致单位", "按本题端口求等效电阻再换算时间", "多储能元件未必是一阶响应"),
    "echo.distance": ("识别发射与回波的传播时差", "按本题波速和时间零点定位", "单程传播、多重回波或波速未知要另核实"),
    "scale.length": ("核对每格对应的长度", "按这次的标定换算样本尺寸", "倍率变化后不能沿用旧标尺"),
    "circuit.current": ("确认电压和电阻的单位", "从本题电阻两端的电压开始", "非欧姆元件不适用固定电阻"),
    "circuit.power": ("核对电压和电流是否属于同一支路", "按题目的已知量选功率关系", "交流电路需考虑相位"),
}


def threshold():
    try:
        return min(6, max(2, int(os.getenv("LEARNING_INDEPENDENT_VARIANTS", "2"))))
    except ValueError:
        return 2


def current_source(db, run):
    p, owner = run["payload"], run["owner"]
    source = evidence.location(p.get("source") or {})
    req = p.get("guide_request") or {}
    ids = {str(c) for c in (source.get("course_id"), p.get("course_hint"), req.get("course_id")) if c}
    if len(ids) > 1:
        return None
    if ids:
        source["course_id"] = ids.pop()
    asset = req.get("target_asset")
    if asset and source.get("asset_id", asset) != asset:
        return None
    if asset:
        source["asset_id"] = asset
    if not source.get("asset_id") and source.get("course_id") and not source.get("recording_id"):
        # With one unambiguous problem in the current course, resolve a deictic
        # "this problem". More than one hit requires an explicit page.
        from .db import Asset
        if re.search(r"这[道个份张]|本题", run["text"]):
            refs = db.execute(select(pages.c.asset_id, pages.c.page).join(
                Asset, Asset.id == pages.c.asset_id).where(Asset.owner == owner, ~Asset.internal_snapshot,
                Asset.course_id == source["course_id"], pages.c.body != "").limit(2)).all()
            if len(refs) == 1:
                source.update(asset_id=refs[0].asset_id, page=refs[0].page)
    if not source:
        return None
    scope = next(evidence.visible_sources(db, owner, [source]))
    if not scope or not scope["course_id"]:
        return None
    if source.get("asset_id"):
        source.setdefault("page", 1)
        source.setdefault("file_revision", source["asset_id"])
    return {**source, "course_id":scope["course_id"]}


def target(db, run, source):
    """Use only the selected problem and question, never a similarly named past course."""
    question = run["text"]
    material = ""
    if source.get("asset_id"):
        material = db.scalar(select(pages.c.body).where(pages.c.asset_id == source["asset_id"],
                             pages.c.page == source["page"])) or ""
    if not material:
        info = run["payload"].get("source_info") or {}
        if info.get("asset_id") and info.get("asset_id") == source.get("asset_id"):
            material = str(info.get("text") or info.get("excerpt") or "")
    item = describe(question)
    # "This problem" may borrow a target from the selected page. An explicit
    # unsupported target must not be silently replaced by the page's skill.
    if item["skill_id"] == "unknown" and item["target"] == "unknown":
        item = describe(material)
    if item["skill_id"] == "unknown" and re.search("阻抗匹配|读圆图|阻抗圆图", question):
        # A plain "matching problem" without an electrical context is ambiguous.
        if "圆图" in question:
            item = describe("从阻抗圆图读归一化阻抗")
    return item, digest([source, material])


def distinct(records, stamp, *, wanted=None):
    """An unresolved later error, dispute or help stops the independent streak."""
    known, seen = [], set()
    for row in records:
        if stamp - row["answered_at_ms"] > SKIP_DAYS * DAY_MS:
            break
        if row["correct"] is not True or row["state"] != "independent":
            break
        if row["variant"] not in seen and row["variant"] != wanted:
            known.append(row)
        seen.add(row["variant"])
    return known


def excerpt(item):
    return {key:item.get(key) for key in ("id", "course", "term", "answered_at_ms", "state",
        "question", "answer", "reason", "correct", "skill_id", "label")}


def decide(db, run):
    p, text, owner = run["payload"], run["text"], run["owner"]
    if (run.get("capability") != "chat" or run.get("engine", "qwenpaw") != "qwenpaw"
            or p.get("assessment_rule") or p.get("practice") or p.get("study_action")
            or p.get("study_skill") or p.get("guide_request", {}).get("previous")
            or DIRECT.search(text) or not (ENTRY.search(text) or p.get("guide_request"))
            or not evidence.access(db, owner)):
        return None
    source = current_source(db, run)
    if not source:
        return None
    operation, source_key = target(db, run, source)
    skill = operation["skill_id"]
    if skill not in OPERATIONS:
        return None
    if skill == "echo.distance" and operation["conditions"] != ["round_trip"]:
        return None  # Do not train a round-trip calculation on a different or underdetermined task.
    stamp = run["created"]
    relevant = [x for x in evidence.evidence_for(db, owner, at_ms=stamp, skill_id=skill)
                if x["course_id"] and x["family"] == operation["family"]]
    known = distinct(relevant, stamp, wanted=operation["variant"])
    skip = len(known) >= threshold()
    if skip:
        reason = f"有 {len(known)} 个条件相符的独立正确变式，可以从变化的部分开始。"
    elif not relevant:
        reason = "还没有这一步的可靠原答，先用一个新条件找起点。"
    elif stamp - relevant[0]["answered_at_ms"] > SKIP_DAYS * DAY_MS:
        reason = "最近一次可核对的作答已隔较久，先换条件确认。"
    elif relevant[0]["state"] != "independent":
        reason = {"assisted":"上次使用了提示或解答", "guess":"上次标记为猜测",
                  "disputed":"最近的题目存疑", "partial":"上次只完成了一部分"}.get(
                       relevant[0]["state"], "上次有没有用提示还不清楚") + "，先单独核对这一步。"
    elif relevant[0]["correct"] is False:
        reason = "最近一次在这一步出现不同结果，先换个点位核对。"
    else:
        reason = "可核对的独立变式还不够，先确认这一步。"
    common, change, limit = OPERATIONS[skill]
    visible = (known if skip else [r for r in relevant if r["state"] != "disputed"])[:threshold()]
    refs = [{"id":x["id"], "fingerprint":x["fingerprint"]} for x in relevant[:max(6, threshold())]]
    for x in visible:
        if not any(r["id"] == x["id"] for r in refs):
            refs.append({"id":x["id"], "fingerprint":x["fingerprint"]})
    return dict(stage="skip" if skip else "probe", operation=operation, common=common, change=change, limit=limit,
                reason=reason, records=[excerpt(x) for x in visible], source=source,
                dependencies=dict(items=refs, material=source_key))


def teaching_context(plan):
    return {k:plan[k] for k in ("stage","operation","reason","common","change","limit","records")}


def same(db, run, dependencies):
    plan = decide(db, run)
    return plan is not None and dependencies == plan["dependencies"]


def transfer(db, run, source):
    """Explicit requests can still inspect legacy course grades with shared recall off."""
    owner, stamp = run["owner"], run["created"]
    scopes = ("quiz","mastery","probe","experiment") if evidence.enabled(db, owner) else ("mastery",)
    rows = evidence.project(db, owner, at_ms=stamp, kinds=scopes)
    catalog = [r for r in rows if r["course_id"] and (not source or r["course_id"] != source["course_id"])
               and r["skill_id"] != "unknown"]
    operation = target(db, run, source)[0] if source else describe(run["text"])
    groups = []
    for family, group in groupby(sorted(catalog, key=lambda x:x["family"]), lambda x:x["family"]):
        records = list(group)
        passed = distinct(records, stamp)
        mistakes = [r for r in records if r["correct"] is False and r["state"] != "disputed"]
        prior = {r["variant"] for r in mistakes}
        passed = [r for r in passed if r["variant"] not in prior]
        if len(passed) < threshold():
            continue
        compatible = operation["family"] == family
        if operation["skill_id"] != "unknown" and not compatible:
            continue
        examples = [excerpt(r) for r in passed[:threshold()]]
        groups.append(dict(course=examples[0]["course"], term=examples[0]["term"], examples=examples,
                           previous_mistakes=[excerpt(r) for r in mistakes[:2]]))
    return dict(mode="transfer", demonstrated=sorted(groups,
                key=lambda g:g["examples"][0]["answered_at_ms"], reverse=True)[:6])
