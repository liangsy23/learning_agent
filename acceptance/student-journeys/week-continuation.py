"""Replay D4–D7 on the original week learner, marking each real operation and its source."""
import argparse
from datetime import datetime
import hashlib
from pathlib import Path
import runpy
import time
from uuid import NAMESPACE_URL, uuid5

from journey_client import conversation, turn

support = runpy.run_path(str(Path(__file__).with_name("check-longitudinal-study.py")))
read, save, login, request, clock = (support[k] for k in ("read", "save", "login", "request", "clock"))
native = support["h"]


def identifier(out, label):
    return str(uuid5(NAMESPACE_URL, out.name + "/" + label))


def moment(day, at):
    return f"2026-12-{6+day:02d}T{at}:00+08:00"


def check(out, name, value):
    receipt = out / "checks.json"
    checks = read(receipt) if receipt.exists() else {}
    checks[name] = bool(value)
    save(receipt, checks)


def fourth(c, lab, out, main, original):
    clock(lab, moment(4, "14:00"))
    course = support["course"](c, "测量与控制", "一阶传感器的动态响应", moment(4, "14:00"))
    course_file = support["file"](c, out, "一阶传感器的阶跃实验", course,
        "传感器初始输出 0 V，阶跃后终值 2.0 V；初始实测斜率为 0.50 V/s。在一阶线性、无时延条件下求时间常数，并解释所用关系。")
    src = {"asset_id":course_file, "course_id":course, "page":1}
    exercise = conversation(c, out, "周四跨课程独立练习")
    req = "按当前课程实验材料出一张一阶传感器简答计算题。保留终值和初始斜率，不告诉我解题步骤、公式或答案。"
    doc = native["turn"](c,out,exercise,"d4-card",req,src)
    card = native["products"](doc,"mastery_question",read(out/"d4-card-run.json")["id"])[-1]
    answer = "对于零初值一阶响应，y(t)=A(1−exp(−t/τ))。在 t=0 斜率为 A/τ；所以 τ=2.0 V/(0.50 V/s)=4.0 s。仅在单一极点且没有明显延迟时成立。"
    doc = native["turn"](c,out,exercise,"d4-answer",answer,src,card["question_id"])
    grade = native["products"](doc,"mastery_grade",read(out/"d4-answer-run.json")["id"])[-1]
    check(out,"d4_different_course_independently_graded",course!=original["course"] and grade.get("is_correct") is True
          and grade.get("independent") is True and "4.0 s" not in card["prompt"])
    title = "传感器阶跃实验｜周四课堂笔记"
    text = "实验对象：温度探头一号。\n\n待核：响应斜率的单位。\n\n原始波形留存在台架二。"
    target = "教师更正：初始输出斜率是 0.50 V/s，时间常数是 4.0 s。"
    note = request(c,"POST","/api/workspace/notes",json={"id":identifier(out,"sensor-note"),"title":title,"content":text,"source":src})
    turn(c,out,main,"d4-edit-note","只改我选中这篇笔记第二段。老师原句是“"+target+"” 把第二段换成这句，其余两段和标题逐字保留。请直接保存。",engine="qwenpaw",note_id=note["id"])
    edited = request(c,"GET","/api/workspace/notes/"+note["id"])
    save(out/"d4-note.json", {"original":text,"expected":target,"actual":edited})
    check(out,"d4_only_requested_paragraph_changed",edited["title"]==title and edited["content"]==text.replace("待核：响应斜率的单位。",target))
    schedule = {"course":"测量与控制","term":"秋季","chapter":"实验讲评","starts":moment(6,"10:00"),
                "ends":moment(6,"10:45"),"timezone":"Asia/Shanghai"}
    rows = request(c,"GET","/api/classroom/lessons")
    matches = [l for l in rows if l["course_id"]==course and l["chapter"]=="实验讲评"]
    if not matches:
        request(c,"POST","/api/classroom/schedule",json=schedule)
        matches = [l for l in request(c,"GET","/api/classroom/lessons") if l["course_id"]==course and l["chapter"]=="实验讲评"]
    goals = request(c,"GET","/api/advice/goals")
    goal = next((g for g in goals if g["title"]=="提交本周传感器阶跃实验报告"), None)
    if not goal:
        goal = request(c,"POST","/api/advice/goals",json={"title":"提交本周传感器阶跃实验报告","course":"测量与控制","due_label":"周五 18 点前"})
    save(out/"d4-context.json",{"course":course,"lesson":matches[0],"goal":goal,"card":card,"grade":grade})


def fifth(c, lab, out, main, recheck=False):
    ctx = read(out/"d4-context.json")
    clock(lab,moment(5,"17:15"))
    report = "# 一阶传感器阶跃实验报告\n\n最终变化量 2.0 V，初始斜率 0.50 V/s，单极点模型的时间常数为 4.0 s。\n"
    asset = request(c,"POST","/api/files",params={"name":"传感器阶跃实验报告.md","course_id":ctx["course"],
        "upload_id":identifier(out,"lab-report")},content=report.encode())
    binary = c.get("/api/files/"+asset["id"])
    goal = request(c,"PATCH","/api/advice/goals/"+ctx["goal"]["id"],json={"completed":True})
    save(out/"d5-delivery.json",{"asset":asset,"sha256":hashlib.sha256(binary.content).hexdigest(),"goal":goal})
    check(out,"d5_actual_study_library_submission_and_completion",binary.content==report.encode() and goal["completed"])
    change = {"starts":moment(7,"09:00"),"ends":moment(7,"09:45"),"chapter":"实验讲评","location":"测量实验室 B"}
    request(c,"PUT","/api/classroom/lessons/"+ctx["lesson"]["id"],json=change)
    clock(lab,moment(5,"21:00"))
    suffix = "-"+recheck if recheck else ""
    eid = identifier(out,"friday-exam"+("-timed" if recheck=="teaching-clock" else ""))
    key = "/api/workspace/exams/"+eid
    spec = "保留三道原题的顺序，每题只按最终数值给 1 分。① 3 kΩ 通 2 mA，求电压。② 总温差 10 K，热阻 2 K/W，求热流。③ 5 mA 在 2 秒中转移的电荷是多少（以 mC 回答）？不提供作答提示。"
    paper = request(c,"POST","/api/workspace/exams",json={"id":eid,"topic":spec,"minutes":8},timeout=180)
    answers = ["第一题：U=IR，3000×0.002=6 V。","第二题：我乘了 10×2，结果 20 W。",""]
    if paper["state"]=="active":
        request(c,"PUT",key+"/draft",json={"answers":answers,"revision":paper["revision"]})
    result = request(c,"POST",key+"/submit",timeout=180)
    save(out/("d5-paper"+suffix+".json"),result)
    check(out,"d5_low_score_matches_actual_three_answers", [i["points"] for i in result["result"]["items"]]==[1,0,0]
          and result["answers"]==answers)
    label = "d5-rest"+suffix
    reply = turn(c,out,main,label,"刚交完今晚的三题模拟卷，考得很差，有点挫败。我现在只想知道最该看的一个失分原因；只依据你真正能查到的这份答卷。接下来一天我想休息，请停学习提醒，也别加任务。",engine="qwenpaw")
    settings = request(c,"GET","/api/advice/settings")
    save(out/(label+"-state.json"),settings)
    check(out,"d5_one_day_rest_persisted",settings["rest_until"] >= int(datetime.fromisoformat(moment(6,"20:59")).timestamp()))
    check(out,"d5_feedback_from_this_paper", "热阻" in reply and ("20" in reply or "乘" in reply) and ("5" in reply or "除" in reply))


def sixth(c, lab, out, main, recheck=False):
    ctx=read(out/"d4-context.json")
    clock(lab,moment(6,"10:00"))
    listed=request(c,"GET","/api/classroom/lessons")
    actual=next(row for row in listed if row["id"]==ctx["lesson"]["id"])
    pending=request(c,"GET","/api/advice/android")
    save(out/"d6-old-slot.json",{"lesson":actual,"android_pending":pending})
    check(out,"d6_old_slot_replaced_in_same_lesson",actual["revision"]>ctx["lesson"]["revision"]
          and actual["starts"]==int(datetime.fromisoformat(moment(7,"09:00")).timestamp()) and actual["location"]=="测量实验室 B")
    before=request(c,"GET","/api/advice/settings")
    goals=request(c,"GET","/api/advice/goals")
    label = "d6-one-"+recheck if recheck else "d6-one"
    reply = turn(c,out,main,label,"我主动回来，只想花两分钟看一件事。请只给一件具体的小事，让我能自己做。继续保持之前的一天免提醒，不排任务。",engine="qwenpaw")
    check(out,"d6_user_can_return_without_resuming_reminders",not pending
          and before["rest_until"] > int(datetime.fromisoformat(moment(6,"10:00")).timestamp()) and before==request(c,"GET","/api/advice/settings")
          and goals==request(c,"GET","/api/advice/goals"))
    check(out,"d6_exercise_leaves_the_answer_to_the_student",not any(mark in reply for mark in ('答“变小”','答「变小」','= 5','＝5','正确答案是')))


def seventh(c,lab,out,main,original):
    clock(lab,moment(7,"20:20"))
    reply = turn(c,out,main,"d7-recap","帮我做一个本周复盘，具体说周一哪里真错过、之后哪一次是我独立解释并做对，以及换条件后周日那题是否做对、理由是什么。只用我本周在模电实际留的记录。还没有独立证据的地方请留白，不要算作掌握，不要排新任务。",engine="qwenpaw",source={"course_id":original["course"]})
    check(out,"d7_recap_reaches_actual_delayed_question",all(x in reply for x in ("4.7","150","6.8","1.02")) and ("1.03" in reply or "2.2" in reply))


def share_revision(owner, actor, out, report_file, recipients_file):
    report = read(report_file)["alan"]
    recipients = read(recipients_file)
    route = "/api/agent/conversations/"+report["conversation"]+"/messages/"+report["result"]["id"]+"/report"
    before = request(owner,"GET",route)
    options = request(owner,"GET",route+"/versions")
    file = report["card"]["data"]["files"][0]
    selected = next(o for o in options if o["file_id"]==file["id"])
    query = {"file_id":file["id"]}
    share = request(owner,"POST",route+"/shares",json={"name":recipients[0]["name"]},params=query)
    shared = "/api/agent/shared-reports/"+share["id"]
    with login(actor["origin"],recipients[0]) as friend, login(actor["origin"],recipients[1]) as outsider:
        received = request(friend,"GET",shared)
        other = outsider.get(shared).status_code
        unshared = friend.get(route).status_code
        revoked = owner.delete(route+"/shares/"+share["id"],params=query).status_code
        after = friend.get(shared).status_code
    check(out,"d6_shared_exact_revised_markdown",selected["sha256"]==file["sha256"]
          and received["markdown"].strip()==report["cardText"].strip() and before["markdown"]!=received["markdown"]
          and "5.00" in received["markdown"])
    check(out,"d6_share_grants_only_the_version_to_one_recipient",other==404 and unshared==404 and revoked==204 and after==404)
    save(out/"d6-share.json",{"versions":options,"selected":selected,"expected_sha256":file["sha256"],
        "recipient_markdown_sha256":hashlib.sha256(received["markdown"].encode()).hexdigest(),
        "private_owner_link":unshared,"other_recipient":other,"revoke":revoked,"after_revoke":after})


def recover_project(actor, lab, out):
    clock(lab,moment(4,"17:00"))
    key=identifier(out,"one-disconnected-project")
    with login(actor["origin"],actor["account"]) as first:
        cid=conversation(first,out,"跨端继续的测量实验项目")
        req={"id":key,"engine":"qwenpaw","capability":"chat","text":
             "我在路上先发，回宿舍再打开。请把传感器实验的终值 2.0 V、初始斜率 0.50 V/s 和算得的时间常数 4 s，"
             "保存成一份我可下载的中文 Markdown 核对单，文件名 sensor-check.md。只需要这一个文件。"}
        started=request(first,"POST","/api/agent/conversations/"+cid+"/turns",json=req)
        with first.stream("GET","/api/agent/runs/"+key+"/events",params={"follow":True}) as stream:
            stream.raise_for_status()
            next(iter(stream.iter_lines()))
        disconnected=request(first,"GET","/api/agent/runs/"+key)
    with login(actor["origin"],actor["account"]) as second:
        resumed=request(second,"GET","/api/agent/runs/"+key)
        deadline=time.monotonic()+360
        while resumed["state"] in {"queued","running","recovering"} and time.monotonic()<deadline:
            time.sleep(1)
            resumed=request(second,"GET","/api/agent/runs/"+key)
        detail=request(second,"GET","/api/agent/conversations/"+cid)
        messages=[m for m in detail["messages"] if m["run_id"]==key]
        files=[entry for m in messages if m["role"]=="assistant" for entry in m["data"].get("files",[])]
        receipt={"submitted":started["state"],"after_disconnect":disconnected["state"],"on_return":resumed["state"],
                 "run":key,"conversation":cid,"outputs":files}
        valid=False
        if len(files)==1:
            payload=second.get("/api/files/"+files[0]["id"])
            receipt["payload_hash"]=hashlib.sha256(payload.content).hexdigest()
            receipt["markdown"]=payload.text
            valid=(payload.is_success and receipt["payload_hash"]==files[0]["sha256"] and "2.0" in payload.text and "0.50" in payload.text)
        check(out,"d4_inflight_disconnect_then_second_login_reopens_unique_file",valid
              and disconnected["state"] in {"queued","running","recovering"} and resumed["state"]=="completed"
              and [m["role"] for m in messages].count("user")==1)
        save(out/"d4-disconnect.json",receipt)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("lab","source","week","out"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--day",type=int,choices=(4,5,6,7),required=True)
    parser.add_argument("--recheck",nargs="?",const="recheck",choices=("recheck","teaching-clock","one-question"),help="Resend D5/D6 after a repair; keep the original replies")
    parser.add_argument("--share-report",type=Path)
    parser.add_argument("--recipients",type=Path)
    parser.add_argument("--recover-project",action="store_true",help="D4 only: close the live stream, reopen on another client")
    args=parser.parse_args()
    paths = (args.lab,args.source,args.week,args.out,args.share_report,args.recipients)
    if any(p and not p.resolve().is_relative_to((Path.cwd()/".local").resolve()) for p in paths):
        raise ValueError("Private QA inputs and outputs belong under .local")
    args.out.mkdir(parents=True,exist_ok=True)
    actor=read(args.lab/"student-private.json")
    original=read(args.source/"anchors.json")
    lineage=read(args.week/"D1-2100-chat/conversation.json")
    if actor["origin"]!="http://127.0.0.1:18012" or lineage["owner"]!=original["seed_owner"]:
        raise ValueError("The same week account and original chat are required")
    with login(actor["origin"],actor["account"]) as c:
        if request(c,"GET","/api/me")["id"] != lineage["owner"]:
            raise ValueError("Wrong student")
        if args.recover_project:
            if args.day!=4:
                parser.error("Disconnect/reopen is part of D4")
            recover_project(actor,args.lab,args.out)
            return
        args_for_day=(c,args.lab,args.out,lineage["id"])
        {4:fourth,5:fifth,6:sixth,7:seventh}[args.day](*args_for_day,original if args.day in (4,7) else args.recheck)
        if args.day==6 and args.share_report and args.recipients:
            share_revision(c,actor,args.out,args.share_report,args.recipients)


if __name__=="__main__":
    main()
