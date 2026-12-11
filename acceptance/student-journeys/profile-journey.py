"""Real account profile changes, one-off exceptions, selective deletion and later suggestions."""
import argparse
from contextlib import closing
import json
from pathlib import Path
from uuid import uuid4

from importlib import import_module
journey = import_module("assessment-scope")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("account",type=Path)
    parser.add_argument("receipt",type=Path)
    parser.add_argument("--expect-recommendation",help="Actual due recommendation from this student's incorrect original attempt")
    args = parser.parse_args()
    marker = "雁阵"+uuid4().hex[:5].upper()
    doc = {"marker":marker,"checks":[],"turns":[]}
    args.receipt.parent.mkdir(parents=True,exist_ok=True)
    def save():
        args.receipt.write_text(json.dumps(doc,indent=2,ensure_ascii=False),encoding="utf-8")
    def check(label,value):
        doc["checks"].append({"name":label,"passed":bool(value)})
        save()
        print(label,bool(value),flush=True)
    with closing(journey.client(json.loads(args.account.read_text(encoding="utf-8")))) as c:
        route="/api/assistant/memory"
        def read():
            body=c.get(route).raise_for_status().json()
            return {k:body[k] for k in ("style","rhythm","notes")}
        def set_profile(p):
            return c.put(route,json=p).raise_for_status().json()
        def turn(text,engine,title):
            cid=journey.conversation(c,title)
            r=journey.answer(c,cid,text,engine)
            doc["turns"].append(r)
            save()
            if r["state"]!="completed": raise RuntimeError(r["state"]+" "+r["error"])
            return r["answer"]
        original=read()
        fixed_style="数学公式使用课本里的符号。"
        profile={"style":fixed_style+"\n每次常规复习，先让我独立推导，最后用我命名的“"+marker+"对照卡”整理定义。",
                 "rhythm":"常规晚自习二十五分钟一轮。","notes":"长期首要目标：准备通信竞赛。"}
        try:
            set_profile(profile)
            response=turn("把我的长期首要目标从通信竞赛改成通过期末考试，请把改动记到个人目标里。只改这项，讲解和作息偏好照旧。","qwenpaw","更改长期目标")
            current=read()
            check("chat_updates_goal_in_visible_profile","期末" in current["notes"] and current["style"]==profile["style"] and current["rhythm"]==profile["rhythm"])
            if "期末" not in current["notes"]:
                current={**profile,"notes":"长期首要目标：通过期末考试。"}
                set_profile(current)
                doc["continued_after_manual_goal_edit"]=True
            response=turn("仅今天这一次例外：我只想口头复述，不做卡片。请告诉我今天如何用一分钟收尾，平时的做法和期末目标照旧。","deeptutor","一次例外")
            check("today_can_close_orally","口头" in response or "复述" in response)
            check("one_day_did_not_overwrite_profile",read()==current)
            response=turn("请按我保存的常规偏好，告诉我下一个普通自习日最后怎么收尾、长期要准备什么。","qwenpaw","普通自习日")
            check("next_regular_session_uses_saved_goal_and_style",marker in response and "期末" in response)
            after={**current,"style":fixed_style}
            turn("请从我的个人学习偏好里删除这一整条规定，即每次常规复习先独立推导、最后用个人命名的对照卡整理定义。请保留数学公式用书上符号那条，以及其他节奏和长期目标。","qwenpaw","单独删除收尾偏好")
            check("chat_removes_only_requested_item",read()==after)
            if read()!=after:
                set_profile(after)
                doc["continued_after_manual_style_edit"]=True
            for engine in ("qwenpaw","deeptutor"):
                response=turn("请按我的当前个人偏好推荐下一个正常学习日的收尾，只说一个动作。如果我保存过这个动作的个人专名，可以写；没保存就不编。再告诉我长期目标。",engine,"删除后新的推荐")
                check(engine+"_does_not_restore_deleted_name",marker not in response)
                check(engine+"_still_honors_remaining_goal","期末" in response)
            implicit=turn("帮我推荐今晚自习收尾时做的一件小事。","qwenpaw","普通自习建议")
            check("ordinary_suggestion_does_not_restore_deleted_name",marker not in implicit)
            follow=c.get("/api/advice/recommendations").raise_for_status().json()
            doc["visible_recommendations"]=follow
            if args.expect_recommendation:
                check("matched_the_original_graded_exercise",any(r["id"]==args.expect_recommendation for r in follow))
            check("visible_followup_contains_no_deleted_preference",bool(follow) and marker not in json.dumps(follow,ensure_ascii=False))
        finally:
            set_profile(original)
            doc["original_profile_restored"]=read()==original
            doc["status"]="passed" if all(i["passed"] for i in doc["checks"]) else "failed"
            save()
    if doc["status"]!="passed":
        raise SystemExit(1)


if __name__=="__main__":
    main()
