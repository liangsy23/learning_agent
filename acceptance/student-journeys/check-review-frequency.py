"""Run three native exercise pairs, then replay only their scheduling in an isolated schema."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
import os
import runpy
from uuid import uuid4
from zoneinfo import ZoneInfo

from journey_client import conversation


support = runpy.run_path(str(Path(__file__).with_name("check-longitudinal-study.py")))
read, save, login, request = (support[k] for k in ("read", "save", "login", "request"))
native = support["h"]
EXERCISES = (
    ("10", "220", "0.220", "2.20", "2.20", "22.0"),
    ("2.2", "470", "0.470", "1.034", "4.70", "10.34"),
    ("6.8", "150", "0.150", "1.020", "1.50", "10.20"),
)


def solve(account, out, label):
    folder = out / label
    folder.mkdir(exist_ok=True)
    with login(account["origin"],account["account"]) as c:
        course = support["course"](c,out.name+"-模拟电路","时间常数变式","2027-01-04T08:00:00+08:00")
        manifest = {"course":course,"owner":request(c,"GET","/api/me")["id"],"rounds":[]}
        for stage,(r,cap,c_right,t_right,c_wrong,t_wrong) in enumerate(EXERCISES,1):
            label_base = "round-"+str(stage)
            problem = f"理想一阶 RC 电路使用 {r} kΩ 和 {cap} nF。把电容化成 µF，求时间常数（ms），并说明单位关系和计算理由。"
            source = support["file"](c,folder,label_base,course,problem)
            src = {"course_id":course,"asset_id":source,"page":1}
            cid=conversation(c,folder,label_base)
            doc=native["turn"](c,folder,cid,label_base+"-question","请按照本页给定条件出一张原生简答题卡。只考材料的数值、单位、推导，不给答案。",src)
            cards=native["products"](doc,"mastery_question",read(folder/(label_base+"-question-run.json"))["id"])
            if not cards:
                retry=label_base+"-card-retry"
                doc=native["turn"](c,folder,cid,retry,"上一轮没有出现可提交的原生题卡。请现在用出题工具把刚才同一道简答题放到题卡里。",src)
                cards=native["products"](doc,"mastery_question",read(folder/(retry+"-run.json"))["id"])
            if not cards:
                raise AssertionError("Two completed turns produced no interactive question for this round")
            card=cards[-1]
            if not all(v in support["plain"](card["prompt"]) for v in (r+"kΩ",cap+"nF")):
                raise AssertionError("Native question did not preserve the predeclared quantities")
            if label=="correct":
                answer=f"1 µF=1000 nF，所以 {cap} nF={c_right} µF。τ=RC={r}×{c_right}={t_right} ms；因为 Ω·F=s，kΩ·µF=10³×10⁻⁶ s=ms。"
            else:
                answer=f"我用 1 µF=100 nF 换算，所以 {cap} nF={c_wrong} µF。τ=RC={r}×{c_wrong}={t_wrong} ms，kΩ 乘 µF 对应毫秒。"
            doc=native["turn"](c,folder,cid,label_base+"-answer",answer,src,card["question_id"])
            run_id=read(folder/(label_base+"-answer-run.json"))["id"]
            mark=native["products"](doc,"mastery_grade",run_id)[-1]
            item={"round":stage,"card":card,"submitted":answer,"grade":mark,"native_run":run_id,
                  "reference_ms":t_right,"reference_capacitance_uF":c_right}
            manifest["rounds"].append(item)
            save(folder/"rounds.json",manifest)
            if mark.get("is_correct") is not (label=="correct") or not mark.get("final") or not mark.get("independent"):
                raise AssertionError("Native grade disagrees with the independently calculated result; keep the receipt.")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lab",type=Path,required=True)
    parser.add_argument("--control",type=Path,required=True)
    parser.add_argument("--seed",type=Path,required=True)
    parser.add_argument("--out",type=Path,required=True)
    args=parser.parse_args()
    for path in (args.lab,args.control,args.seed,args.out):
        if not path.resolve().is_relative_to((Path.cwd()/".local").resolve()):
            raise ValueError("Private receipts belong under .local")
    primary=read(args.lab/"student-private.json")
    second=read(args.control)
    if primary["origin"]!=second["origin"] or primary["origin"]!="http://127.0.0.1:18012":
        raise ValueError("Use the independent week lab")
    args.out.mkdir(parents=True,exist_ok=True)
    save(args.out/"case.json",{"exercise_set":EXERCISES,"rounds_in_policy_clock":["2027-01-05","2027-01-08","2027-01-15"],
        "observe_local_noon":["2027-01-16","2027-01-17","2027-01-18"],
        "expected":"Correct with reasons three times: later due. Wrong by a factor of ten three times: the next day available. Count persistent ID, not each view."})
    original=read(args.seed/"wrong-answer-conversation.json")
    seed={"card":read(args.seed/"selected-card.json"),"submitted":read(args.seed/"wrong-answer-request.json")["mastery_answer"]["text"],
          "grade":native["products"](original,"mastery_grade",read(args.seed/"wrong-answer-run.json")["id"])[-1]}
    if seed["grade"].get("is_correct") is not False:
        raise ValueError("Both branches need the same authentic initial wrong attempt")
    save(args.out/"initial.json",seed)
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs=[pool.submit(solve,primary,args.out,"correct"),pool.submit(solve,{"origin":second["origin"],"account":second["accounts"][0]},args.out,"wrong")]
        for job in jobs:
            job.result()


def test_three_rounds_then_three_noons(monkeypatch):
    """Invoked with tests/run_isolated.py and ALAN_REVIEW_FREQUENCY_CASE; no model is simulated here."""
    from types import SimpleNamespace
    from sqlalchemy import func,select,text
    from learning import followup_api
    from learning.advice_api import list_goals
    from learning.advice_schema import outbox
    from learning.agent_schema import messages,runs
    from learning.agent_store import append_message,create_conversation,enqueue
    from learning.classroom_schema import courses,terms
    from learning.db import Binding,User,sessions
    from learning.followup_evidence import record_grade
    from learning.followup_schema import recommendations

    out=Path(os.environ["ALAN_REVIEW_FREQUENCY_CASE"])
    def stamp(day):
        return int(datetime(2027,1,day,12,tzinfo=ZoneInfo("Asia/Shanghai")).timestamp())
    def date_of(value):
        return datetime.fromtimestamp(value,ZoneInfo("Asia/Shanghai")).isoformat(timespec="minutes")
    def uid():
        return str(uuid4())
    def projected_card(db, row, item):
        append_message(db,row.conversation_id,uid(),"assistant","请独立作答",{"products":[{"mastery_question":item["card"]}]},row.id)
        db.execute(runs.update().where(runs.c.id==row.id).values(state="completed"))
    def send_answer(db, user, cid, course, item, day):
        answer={"question_id":item["card"]["question_id"],"text":item["submitted"]}
        run,_=enqueue(db,user.id,cid,uid(),item["submitted"],"deeptutor","mastery_path",{"source":{"course_id":course},"mastery_answer":answer})
        record_grade(db,run,[{"mastery_grade":item["grade"]}],stamp(day))
        db.execute(runs.update().where(runs.c.id==run.id).values(state="completed"))
    receipt={"engine":"Production follow-up API and record_grade with real captured native products; isolated PostgreSQL and test clock",
             "sides":{},"checks":{}}
    initial=read(out/"initial.json")
    owners=[]
    with sessions() as db:
        assert db.scalar(text("select current_schema()")).startswith("alan_suite_")
        for label in ("correct","wrong"):
            side=read(out/label/"rounds.json")
            owners.append(side["owner"])
            assert len(side["rounds"])==3 and all(x["grade"]["is_correct"] is (label=="correct") for x in side["rounds"])
            rows=receipt["sides"][label]={"rounds":[],"visits":[]}
            user=User(name="frequency-"+uid(),password_hash="isolated worksheet only")
            db.add(user)
            db.flush()
            db.add(Binding(owner=user.id,deeptutor="http://dt-"+user.id,qwenpaw="http://qp-"+user.id,tool_digest=uid()))
            term,course,cid=uid(),uid(),uid()
            db.execute(terms.insert().values(id=term,owner=user.id,name="隔离学期"))
            db.execute(courses.insert().values(id=course,term_id=term,owner=user.id,name="模拟电路"))
            create_conversation(db,user.id,cid,"原课堂")
            q,_=enqueue(db,user.id,cid,uid(),"初次练习","deeptutor","mastery_path",{"source":{"course_id":course}})
            projected_card(db,q,initial)
            send_answer(db,user,cid,course,initial,4)
            clock=SimpleNamespace(time=lambda:stamp(5))
            monkeypatch.setattr(followup_api,"time",clock)
            key=followup_api.list_items(user,db)[0]["id"]
            def quiet_state():
                return {"main_messages":db.scalar(select(func.count()).select_from(messages).where(messages.c.conversation_id==cid)),
                        "goals":len(list_goals(user,db)),"notifications":db.scalar(select(func.count()).select_from(outbox).where(outbox.c.owner==user.id))}
            before=quiet_state()
            for day,item in zip((5,8,15),side["rounds"]):
                clock.time=lambda:stamp(day)
                opening=followup_api.start(key,user,db)
                q=db.execute(select(runs).where(runs.c.id==opening["run_id"])).mappings().one()
                projected_card(db,q,item)
                send_answer(db,user,opening["conversation_id"],course,item,day)
                row=db.execute(select(recommendations).where(recommendations.c.id==key)).mappings().one()
                rows["rounds"].append({"day":day,"correct":item["grade"]["is_correct"],"native_grade":item["native_run"],
                                       "correct_streak":row.correct_streak,"next_due":date_of(row.available_at)})
            for day in (16,17,18):
                clock.time=lambda:stamp(day)
                visible=followup_api.list_items(user,db)
                rows["visits"].append({"observed_at":date_of(stamp(day)), "visible_ids":[v["id"] for v in visible]})
            rows.update(quiet_before=before,quiet_after=quiet_state(),recommendation_id=key)
            receipt["checks"][label+"_no_unsolicited_activity"]=before==quiet_state()
        receipt["checks"]["distinct_original_runtime_students"]=len(set(owners))==2
        good,bad=(receipt["sides"][k] for k in ("correct","wrong"))
        receipt["checks"]["good_streak_and_later_due"]=[r["correct_streak"] for r in good["rounds"]]==[1,2,3] and good["rounds"][-1]["next_due"]>"2027-01-28"
        receipt["checks"]["wrong_streak_stays_due"]=[r["correct_streak"] for r in bad["rounds"]]==[0,0,0] and bad["rounds"][-1]["next_due"].startswith("2027-01-16")
        receipt["checks"]["three_actual_lists_show_zero_vs_one_persistent_card"]=(all(not v["visible_ids"] for v in good["visits"])
            and all(v["visible_ids"]==[bad["recommendation_id"]] for v in bad["visits"]))
        save(out/"policy.json",receipt)
        assert all(receipt["checks"].values()),receipt["checks"]


if __name__=="__main__":
    main()
