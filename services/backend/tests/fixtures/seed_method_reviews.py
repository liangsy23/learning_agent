"""Fixtures for MethodReview15Test and MethodReport16Test. No network or queued work.

Only for the existing local QA13 database and its isolated login file. Run after
the QA account is seeded, with the existing 17613 development environment.
Existing data is unchanged by default. --reset-handwritten resets only the two
QA15 papers, and --reset-cross only the QA17 cross-client paper. All three
are identified with fixture-specific paper IDs, owner and question IDs.
"""
import argparse
import os,sys,time
from io import BytesIO
from pathlib import Path
from uuid import uuid4,uuid5,NAMESPACE_URL
from pypdf import PdfWriter
from pypdf.generic import NameObject,DictionaryObject,DecodedStreamObject
from sqlalchemy import select,update,insert
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from learning.db import User,Asset,sessions
from learning.exam_schema import exams
from learning.exams import Paper
from learning.agent_schema import conversations,runs,messages,method_cards
from learning.workspace_methods import record

if __name__!="__main__" or not __debug__:
    raise RuntimeError("Run directly without disabling fixture checks")
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("--reset-handwritten",action="store_true")
parser.add_argument("--reset-cross",action="store_true")
args=parser.parse_args()
root=Path(os.environ["FILE_ROOT"]).resolve()
base=root.parent
assert root.name=="ws13-files" and os.environ["TEST_BACKEND"].rstrip("/")=="http://127.0.0.1:17613"
assert base.name=="ws12" and root.is_dir() and (base/"qa13.local").is_file()
account=(base/"qa13.local").read_text("utf-8").splitlines()[0]
now=int(time.time())
title="三次反射与两轮讲述 QA15"
cid="05bb13a7-835a-41cb-9102-7cf64114d7aa"
writer=PdfWriter()
for index in range(1,20):
    page=writer.add_blank_page(width=400,height=520)
    font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Helvetica")})
    page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
    content=DecodedStreamObject()
    content.set_data(f"BT /F1 18 Tf 25 400 Td (Line reflection - QA page {index}) Tj ET".encode("ascii"))
    page[NameObject("/Contents")]=writer._add_object(content)
raw=BytesIO()
writer.write(raw)
with sessions.begin() as db:
    assert db.get_bind().url.host in {"localhost","127.0.0.1","::1"}
    owner=db.scalar(select(User.id).where(User.name==account))
    assert owner and db.scalar(select(exams.c.id).where(exams.c.owner==owner,exams.c.topic=="模拟测验"))
    key=lambda s:str(uuid5(NAMESPACE_URL,"qa15/"+str(owner)+"/"+s))
    pdf=key("reflection-source")
    filename="QA15-reflection.pdf"
    asset=db.get(Asset,pdf)
    if not asset:
        with (root/pdf).open("xb") as output:output.write(raw.getvalue())
        db.add(Asset(id=pdf,owner=owner,name=filename,size=len(raw.getvalue())))
        db.flush()
    else:
        assert asset.owner==owner and asset.name==filename and (root/pdf).is_file()
    ref=lambda page:dict(asset_id=pdf,name=filename,page=page)
    p=Paper(questions=[
        dict(prompt="画入射脉冲，标出坐标原点。",hint="先定正方向",explanation="坐标原点取在线路入口。",criteria=[dict(description="原点标记",points=3)]),
        dict(prompt="特性阻抗 50 Ω，负载 25 Ω，入射电压 3 V，求反射电压。",hint="先列反射系数",explanation="先求系数，再乘入射电压，结果为负一伏。",criteria=[dict(description="极性判断",points=4)]),
    ])
    def seed(topic,expired=False,cross=False):
        q=[dict(id=key(topic+str(i)),origin=ref([2,6][i]),**question.model_dump()) for i,question in enumerate(p.questions)]
        if not cross:q[0].update(strokes=[[[.1,.5],[.35,.5],[.35,.2],[.55,.2],[.55,.5]]],ink_revision=1)
        values=dict(started_at=now-1900 if expired else now,ends_at=now-100 if expired else now+1800,topic=topic,minutes=30,
            revision=0,answers=["",""],paper=q,result=None,calibration=None,state="active",source=ref(2))
        old=db.execute(select(exams).where(exams.c.id==key(topic))).mappings().first()
        if old:
            assert old.owner==owner and old.topic==topic
            assert [item["id"] for item in old.paper]==[item["id"] for item in q]
            if (args.reset_cross if cross else args.reset_handwritten):
                assert old.answers==["",""] and old.source==ref(2)
                db.execute(update(exams).where(exams.c.owner==owner,exams.c.id==old.id).values(**values))
        else:db.execute(insert(exams).values(id=key(topic),owner=owner,**values))
    seed("手写复盘 QA15")
    seed("离线到时 QA15",True)
    seed("双端手写 QA17",cross=True)
    current=db.execute(select(conversations).where(conversations.c.id==cid)).mappings().first()
    if current:
        assert current.owner==owner and current.title==title
    else:
        start=(now-86400)*1000
        db.execute(insert(conversations).values(id=cid,owner=owner,title=title,created=start,updated=start,archived=False))
        counter=0
        for kind,words in [
            ("socratic",["我的判断从传播方向出发。","我改用阻抗差判断。"]),
            ("feynman",["第一稿说向左就一定为负。","修订稿把传播方向与电压极性分开。"]),
            ("wave",["核对第一份快照","核对第二份快照","核对第三份快照"])]:
            for step,text in enumerate(words,1):
                counter+=10
                state=dict(kind=kind,session_id=key(kind),step=step)
                if kind=="wave":
                    state=dict(kind="wave",z0=50,zl=[100,25,50][step-1],voltage=3,phase=step*.17,origin="第八题原始负载 75 Ω")
                context={"method_state":state}
                if kind=="feynman":context["source"]=ref(17+step)
                question=key(kind+str(step))
                assistant="对照用的助手回复，不计入学生原话。"
                db.execute(insert(runs).values(id=question,conversation_id=cid,owner=owner,text=text,
                    engine="qwenpaw",capability="chat",payload=dict(context,method=kind),fingerprint="0"*64,
                    state="completed",created=start+counter,updated=start+counter+1,native_seq=0,
                    dispatched=True,attempts=1,answer=assistant,error="",cancel_requested=False,lease_until=0))
                for i,(role,value,data) in enumerate([("user",text,dict(context=context)),("assistant",assistant,{})]):
                    db.execute(insert(messages).values(id=str(uuid4()),conversation_id=cid,run_id=question,
                        role=role,text=value,data=data,created=start+counter+i))
                if kind!="wave":record(db,db.execute(select(runs).where(runs.c.id==question)).mappings().one())
        db.execute(update(method_cards).where(method_cards.c.owner==owner,method_cards.c.conversation_id==cid).values(status="done"))

    # A separate, archived-in-time fixture avoids changing the message order
    # or chat selection of the QA15 tests. No additional local files required.
    rid="7f86e659-fa18-4c88-bb61-7bc24951a2ae"
    label="研究与图形对照 QA16"
    report=db.execute(select(conversations).where(conversations.c.id==rid)).mappings().first()
    if report:
        assert report.owner==owner and report.title==label
    else:
        stamp=(now-2*86400)*1000
        db.execute(insert(conversations).values(id=rid,owner=owner,title=label,created=stamp,updated=stamp,archived=False))
        html="""<!doctype html><meta name="viewport" content="width=device-width"><button id="load" onclick="this.textContent='负载改为25Ω'">负载75Ω</button>"""
        svg='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 80"><path d="M0 60 H60 V20 H120 V60 H280" stroke="blue" stroke-width="3" fill="none"/><text x="130" y="30">QA16 pulse</text></svg>'
        visual=lambda typ,data,label:dict(visualization=dict(schema_version="deeptutor.visualization/v1",
            render_type=typ,payload={"data":data},presentation={"title":label}))
        samples=[visual("svg",svg,"正脉冲 QA16"),visual("html",html,"负载按钮 QA16")]
        md="# 反射方向与电压极性 QA16\n\n特性阻抗 50 Ω，负载 75 Ω，入射电压 3 V。"
        md+="\n\n".join(f"\n\n第 {i} 段。先核实阻抗条件，再判断反射方向与电压极性。" for i in range(1,18))
        md+="\n\n## 回看实验原页\n\n第 6 页的原始条件表明反射电压为 0.6 V。【本课依据1】"
        md+="\n\n".join(f"\n\n第 {i} 段。对比波形时使用同一方向和电压参考。" for i in range(18,36))
        md+='\n\n<details id="references"><ol><li><a href="https://qa16.invalid/fixture">仅供隔离测试</a></li></ol></details>'
        data=dict(products=[dict(research_report={"topic":"反射方向与电压极性 QA16","partial":True})],
            research_from=key("qa16-plan"),research_state="completed",research_origin=ref(6),
            research_outline_items=[dict(title="判断极性")],
            research_progress=dict(stage="整理报告",scope="course",effort="high",materials=[filename],
                tools=[dict(host="first.invalid",status="成功"),dict(host="second.invalid",status="失败")]))
        for i,(text,value) in enumerate([("两种图形对照",dict(products=samples)),(md,data)]):
            run_id=key("qa16-run-"+str(i))
            db.execute(insert(runs).values(id=run_id,conversation_id=rid,owner=owner,text="合成展示资料",
                engine="deeptutor",capability="deep_research" if i else "visualize",payload=dict(source=ref(6)),
                fingerprint="1"*64,state="completed",created=stamp+i,updated=stamp+i,native_seq=0,
                dispatched=True,attempts=1,answer=text,error="",cancel_requested=False,lease_until=0))
            db.execute(insert(messages).values(id=key("qa16-msg-"+str(i)),conversation_id=rid,run_id=run_id,
                role="assistant",text=text,data=value,created=stamp+i))
print("QA15/16 isolated fixtures ready")
