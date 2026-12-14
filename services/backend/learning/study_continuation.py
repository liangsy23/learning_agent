"""Local study commands. Resolve pronouns once, against the student's visible turn."""
from datetime import datetime
import re
import time
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select

from . import study
from .advice_policy import settings
from .agent_schema import messages
from .classroom_schema import courses
from .study_progress import LABELS, course_map, progress, restricted, weekly
from .study_suggestions import Plan, UNAVAILABLE, decide, practice_target, resume_activity
from .workspace_schema import activities, appearances
from .study_week import context

# Only complete requests. Materials, cited speech, negations and compound questions
# never edit a student's record.
FLAGS = {
    "guess": r"(?:其实|刚才|刚刚|纯|就是|完全|纯粹|是|靠|只|我|也)*(?:瞎)?(?:蒙|猜)(?:中|对|出来)?(?:的|了|答对的)?",
    "hint": r"(?:我|是|刚才|其实|先|也)*(?:看过|看了|用了|靠了?|参考了)(?:一下)?提示(?:才(?:做|选|答)对)?(?:的|了)?",
    "disputed": r"(?:我觉得|我认为|感觉|这题|题目|答案|题干|有点)*(?:有问题|有歧义|不对劲|存疑|标为存疑)(?:先别再?推荐了?)?",
}
SUBJECT = r"(?:我)?(?:刚刚|刚才|上次)?(?:这|那|上一?|刚才那)(?:一?道)?题"
CLEAR = re.compile(r"(?:撤销|取消|去掉|清除)" + SUBJECT + r"(?:的)?(?:标记|说明|存疑|备注)")
REQUESTS = {
    "week": r"(?:帮我)?(?:回顾一下|回顾|看看|总结一下|总结|复盘一下|复盘)?我?(?:这门课|这周|最近一周|近一周|最近7天|近7天|本周|最近|这一周|这几天)(?:我|的|都|这门课)*(?:学习情况|学习进度|练习情况|练习进度|作答情况|答题记录|学得怎么样|学的怎么样|练得怎么样|做得怎么样|做了什么|练了什么|学了什么|做过哪些题|做了几道题|练了多少题)(?:了|吧|如何|怎么样)?",
    "draft": r"(?:帮我)?(?:打开|找回|继续|接着|接着做|接上|回到|继续做|做完|把)?(?:我|上次|之前|刚才|那道|这道|没|还没|未|有|剩下|已经|的)*(?:做完|写完|答完|提交|交|答到一半|做了一半|草稿)(?:的|那道|选择题|题|练习|草稿|作业|继续做|拿出来|接着做|吧|吗|了|呢)*",
    "cards": r"(?:帮我)?(?:继续|接着|打开|再)(?:翻|看|复习|背)?(?:上次|之前|那组|的)*(?:记忆卡|闪卡)(?:片|吧)?",
    "retry": r"(?:我想|帮我)?(?:重做|复习|再练|重新做|再做)(?:一道|一次|一题|上次|之前|我|最近|的|那道)*(?:错题|做错的题|选错的题|没把握的题|蒙对的题)(?:吧)?",
    "next": r"(?:我|现在|今天|接下来|接着|继续|先|空下来|课间|能|可以|该|应该|帮我|给我|想|还|要)*(?:接着学|学点?什么|做点?什么|看点?什么|练点?什么|复习点?什么|从哪[里儿]?开始|学点啥|做点啥|继续学习|推荐一件事|安排一下|安排点学习|来点复习|干点什么|干什么|学啥|看啥|做啥|练啥)(?:好|合适|呢|吗|吧)?",
    "why": r"(?:你)?(?:为什么|为啥)(?:会|要|让我|给我|觉得我需要|建议我|推荐我|推荐|提醒我|现在|先|还要|又)*(?:这[个道条门]|这个建议|做这道题|复习这个|这题|重做|看这个|推荐|复习它)(?:题|建议|课|给我|呢)?",
    "later": r"(?:这条建议|这个建议|这条|这道题)(?:先)?(?:晚点(?:再说|再看)?|过会再说|放一放|放着|稍后再说)(?:吧)?",
    "dismiss": r"(?:这条建议|这条|这个建议)(?:以后)?(?:别|不要|不用)(?:再)?(?:推荐|提|出现|提醒)(?:了|我)?",
    "mute": r"(?:这门课|这门课的建议)(?:以后)?(?:别|不要|不用)(?:再)?(?:给我)?(?:推荐|提学习建议|推荐练习|推荐学习内容)(?:了)?",
}
NUMBERS = {"一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5, "十": 10, "十五": 15, "二十": 20}
TIME = re.compile(r"(?:我|课间|只有|现在|还有|有|就|只剩|还剩|大概|空出|空闲|了|能用)*"
                  r"([1-9]\d?|十五|二十|[一两二三四五十])分钟(?:空闲|空档|时间|了|左右|的时间)?")


def intent(text):
    if len(text) > 90 or re.search(r"[\n‘“\"「『]|假如|假设|如果|翻译|转述|原文|[：:]", text):
        return None
    text = re.sub(r"[\s,，]+", "", text).rstrip("。!！~～")
    if CLEAR.fullmatch(text):
        return {"op": "reflect", "flag": "clear"}
    for flag, pattern in FLAGS.items():
        if re.fullmatch(SUBJECT + pattern, text):
            return {"op": "reflect", "flag": flag}
    text = text.rstrip("?？")
    minutes = 5
    match = TIME.match(text)
    if match:
        minutes = min(60, int(match[1]) if match[1].isdigit() else NUMBERS[match[1]])
        text = text[match.end():]
        if not text:
            return {"op": "next", "minutes": minutes}
    for action, pattern in REQUESTS.items():
        if action == "draft" and not (re.search("草稿|没|未|一半|剩下", text) and re.search("题|草稿|练习", text)):
            continue
        if re.fullmatch(pattern, text):
            return {"op": action, "minutes": minutes}
    return None


def pin(db, owner, conversation, body):
    action = intent(body.text)
    if not action and len(body.text) < 90 and re.search(r"复习|练得|学习进度|练习情况|先学|最近|这周|错题|没交", body.text):
        found = [(cid, name) for cid, name in db.execute(select(courses.c.id, courses.c.name)
            .where(courses.c.owner == owner)) if len(name) >= 2 and name in body.text]
        if found:
            cid, name = max(found, key=lambda pair: len(pair[1]))
            action = intent(body.text.replace("《" + name + "》", "").replace(name, ""))
            if action and action["op"] in ("week", "draft", "next", "retry", "cards"):
                explicit = str(body.source.course_id) if body.source and body.source.course_id else None
                if explicit and explicit in {k for k, n in found if n == name}:
                    action["course"] = explicit
                elif explicit or sum(n == name for _, n in found) != 1:
                    return {"op": "ambiguous", "kind": "continuation"}
                else:
                    action["course"] = cid
            else:
                return None
    if not action:
        return None
    action["kind"] = "continuation"
    op = action["op"]
    if op not in {"reflect", "why", "later", "dismiss", "mute"}:
        return action
    last = db.execute(select(messages.c.data, messages.c.created).where(
        messages.c.conversation_id == str(conversation), messages.c.role == "assistant"
    ).order_by(messages.c.ordinal.desc()).limit(1)).first()
    now = int(time.time())
    data = last.data if last and now * 1000 - last.created <= 12 * 3600 * 1000 else {}
    if op != "reflect":
        if data.get("study_now"):
            action["key"] = data["study_now"]["id"]
        elif op == "why":
            action["key"] = db.scalar(select(appearances.c.key).where(appearances.c.owner == owner,
                appearances.c.last_seen >= now - 1800).order_by(appearances.c.last_seen.desc()).limit(1))
        return action
    ids = [data["study_receipt"]] if data.get("study_receipt") else data.get("activity_ids", [])
    if not ids and (data.get("study_now") or {}).get("target"):
        ids = [data["study_now"]["target"]]
    if not ids or len(ids) != 1:
        return action
    row = db.execute(select(activities).where(activities.c.owner == owner,
        activities.c.id == ids[0], activities.c.kind == "quiz", activities.c.answered_at.is_not(None)
    )).mappings().first()
    if row:
        scope = body.source.model_dump(mode="json", exclude_none=True) if body.source else {}
        if body.note_id:
            scope["note_id"] = str(body.note_id)
        if not any(scope.get(k) and scope[k] != row.source.get(k)
                   for k in ("course_id", "asset_id", "recording_id", "note_id")):
            action.update(target=row.id, revision=(row.reflection or {}).get("revision", 0))
    return action


def result(db, run, action):
    owner, now, op = run.owner, int(time.time()), action["op"]
    if restricted(db, owner, now):
        return "当前有考试或答题限制。结束后再继续复练或查看进度。", {}
    if op == "ambiguous":
        return "有同名课程。打开对应学期的课程后再问，就能只看那门课。", {}
    if op == "reflect":
        if not action.get("target"):
            return "我没法确定你指哪一道题。可以在那道题的结果下点“补充说明”，原答会保留。", {}
        try:
            row = study.owned(db, owner, action["target"], True)
            flag = action["flag"]
            study.reflect(db, row, study.Reflection(kind=flag, revision=action["revision"]))
        except HTTPException as exc:
            return exc.detail, {}
        text = {"clear": "已经撤销这次说明。", "disputed": "这道题已标记为存疑，暂时不参与统计和复练。"}.get(flag)
        if not text:
            text = f"这次作答已标记为“{LABELS[flag]}”。下次复习时可以再独立试试。"
        return text + "原答和批改结果都保留了。", {"study_receipt": row.id}
    if op in {"why", "later", "dismiss", "mute"} and not action.get("key"):
        return "没找到这条建议。可以直接在建议旁查看依据，或让它晚点再出现。", {}
    if op in {"later", "dismiss", "mute"}:
        try:
            decide(db, owner, action["key"], op, now)
        except HTTPException as exc:
            return exc.detail, {}
        return {"later": "这条建议先放下，3 小时内不再出现。",
                "dismiss": "这条建议已经收起。进度有新变化后才会重新考虑。",
                "mute": "已暂停这门课的接续建议。你交代过的提醒仍然保留。"}[op], {}
    scope, course = context(run.payload)
    if op == "week":
        zone = settings(db, owner).timezone
        catalog = course_map(db, owner, now, zone)
        facts = progress(db, owner, now, catalog, course=course, scope=scope)
        dated = datetime.fromtimestamp(now, ZoneInfo(zone)).strftime("%m/%d %H:%M")
        return f"{dated} 回顾 · " + weekly(facts, now, catalog), {"study_week": run.id}
    only = op if op in {"draft", "retry", "cards"} else None
    plan = Plan(db, owner, now, manual=True, course=course, scope=scope, minutes=action.get("minutes", 5), only=only)
    if op == "retry":
        allowed = {x["id"] for x in plan.facts["latest"] if
                   (x["flag"] == "guess" and x["correct"] if "蒙对" in run.text else
                    x["flag"] in ("guess", "hint") if "没把握" in run.text else not x["correct"])}
        plan.items = [x for x in plan.items if x["activity"] in allowed]
    chosen = plan.pick(action.get("key"))
    if not chosen:
        if op == "why":
            return UNAVAILABLE, {}
        if op == "draft":
            return "这里没有近期能接着做的草稿。未作答、已跳过和已提交的题都已排除。", {}
        if op == "retry":
            return "没有找到近期还需要重做的对应题目。后续关联题已经选对的，也先放下。", {}
        if op == "cards":
            return "近期没有需要接着翻的记忆卡。", {}
        return "这段时间没有合适的接续内容，可以先休息。有明确的课件或题目时，发给我就能接着学。", {}
    item = chosen["item"]
    subject = f"《{item['course']}》" if item["course"] else ""
    if only:
        try:
            activity = resume_activity(db, owner, chosen, now)
        except HTTPException as exc:
            return exc.detail, {}
        return subject + item["reason"], {"study_skill": activity["kind"], "activity_ids": [activity["id"]]}
    prefix = "建议的依据" if op == "why" else f"先用约 {item['minutes']} 分钟"
    text = prefix + " · " + subject + item["title"] + "。\n\n" + item["reason"]
    link = {"id": item["id"], "action": item["action"]}
    if target := practice_target(owner, chosen):
        link["target"] = target
    return text, {"study_now": link}
