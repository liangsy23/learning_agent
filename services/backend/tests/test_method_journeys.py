"""Cross-device payload and source-boundary checks for the M acceptance rows."""
from types import SimpleNamespace
from uuid import uuid4, UUID

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from learning import exams, workbook, workbook_sync, research_policy
from learning.db import User, sessions


def test_incremental_erase_replay_recovery_and_ownership(accounts,client):
    names, password = accounts
    def login(i):
        client.post("/api/login",json={"name":names[i],"password":password}).raise_for_status()
    login(0)
    key=uuid4().hex
    path="/api/workbook/books/"+key
    stroke={"id":"p1","points":[[1,1,.1],[2,2,.8]],"color":"#2255aa","width":3.0,"mark":False}
    pages=[{"id":"sheet"+str(i),"paper":"dots","strokes":[stroke]} for i in range(10)]
    book={"id":key,"name":"实验","at":0,"pages":pages,"updated":1,"split":32,"courseId":"course",
          "assignment":{"number":"第 2 题","requirement":"75 Ω"}}
    client.put(path,json={"id":key,"book":book,"revision":0,"operation_id":str(uuid4())}).raise_for_status()
    listed=client.get("/api/workbook/books").raise_for_status().json()[0]
    assert listed["number"]=="第 2 题" and listed["courseId"]=="course"
    change={"id":key,"revision":1,"operation_id":str(uuid4()),"fields":{"updated":2},
            "edits":[{"id":"sheet4","remove":["p1"],"events":{"erase":{"removed":[{"stroke":stroke,"index":0}]}}}]}
    assert client.patch(path,json=change).raise_for_status().json()=={"revision":2}
    assert client.patch(path,json=change).json()=={"revision":2}
    assert client.patch(path,json={**change,"fields":{"updated":9}}).status_code==409
    saved=client.get(path).json()["book"]
    assert len(saved["pages"])==10 and saved["pages"][4]["strokes"]==[]
    assert saved["pages"][4]["events"]["erase"]["removed"][0]["stroke"]==stroke
    assert saved["pages"][7]["strokes"]==[stroke]
    assert saved["assignment"]["requirement"]=="75 Ω"
    login(1)
    assert client.patch(path,json=change).status_code==404


def test_mark_within_sentence_and_changed_transcript(monkeypatch):
    item=workbook.Reference(recording_id=uuid4(),segment=0,start_ms=12000)
    monkeypatch.setattr(workbook,"resolve",lambda *a:{"start_ms":10000,"quote":"只改本组负载","lesson_id":str(uuid4())})
    values=iter([[{"start_ms":10000,"end_ms":13500}],None,[{"start_ms":10000,"end_ms":11800}]])
    db=SimpleNamespace(scalar=lambda stmt:next(values))
    assert workbook.evidence_for(db,"owner",[item])[0]["start_ms"]==12000
    with pytest.raises(HTTPException) as e:
        workbook.evidence_for(db,"owner",[item])
    assert e.value.status_code==409


def test_group_record_requires_exact_match(monkeypatch):
    course=str(uuid4())
    lecture=str(uuid4())
    monkeypatch.setattr(workbook,"resolve",lambda *a:{"quote":"第2组要用实验记录中的实际负载","course_id":course,"lesson_id":lecture})
    files=[SimpleNamespace(id=str(uuid4()),name=name,course_id=course) for name in
           ["第12组实验.pdf","第2组上届实验.txt","第2组实验记录.md"]]
    def fetch(q):
        params=q.compile().params
        assert course in params.values() and lecture in params.values() and "owner" in params.values()
        return files
    db=SimpleNamespace(scalars=fetch)
    ref=[workbook.Reference(recording_id=uuid4())]
    assert workbook.find_group_record(db,"owner",ref).name=="第2组实验记录.md"
    slides = workbook.Reference(asset_id=uuid4(), course_id=course)
    assert workbook.find_group_record(db,"owner",[slides,*ref]).name=="第2组实验记录.md"
    assert workbook.find_group_record(db,"owner",[workbook.Reference(asset_id=files[-1].id),*ref]) is None
    files[-1].name = "第二组实验记录.md"
    assert workbook.find_group_record(db,"owner",[slides,*ref]).name=="第二组实验记录.md"
    files[-1].name = "第2组与第3组实验记录.md"
    assert workbook.find_group_record(db,"owner",ref) is None
    files[-1].name = "第2组实验记录.md"
    files.append(SimpleNamespace(id=str(uuid4()),name="第2组实测数据.txt",course_id=course))
    assert workbook.find_group_record(db,"owner",ref) is None


def test_exam_stable_handwriting_assistance_and_partial_review(accounts,monkeypatch):
    def fake(db,owner,task,evidence,schema):
        if schema==exams.Paper:
            return schema(questions=[
                {"prompt":"选出两项","options":["一","二","三"],"multiple":True,"hint":"两项",
                 "criteria":[{"description":"A、C","points":2}]},
                {"prompt":"解释原因","hint":"检查极性","explanation":"电压方向","subjective":True,
                 "criteria":[{"description":"判断极性","points":2}]}])
        if schema == exams.ChoiceReview:
            assert [q["number"] for q in evidence["questions"]] == [1]
            return schema(items=[dict(number=1, options=["一", "二", "三"], letters=["A", "C"], explanation="组合 A、C")])
        assert "strokes" not in str(evidence)
        return schema(items=[{"earned":[False],"feedback":"错误"},{"earned":[False],"feedback":"需要核对"}],next_step="检查")
    monkeypatch.setattr(exams,"model",fake)
    with sessions() as db:
        users=[SimpleNamespace(id=db.scalar(select(User.id).where(User.name==n))) for n in accounts[0]]
        user=users[0];key=uuid4()
        paper=exams.create(exams.Create(id=key,topic="实验",minutes=15),user,db)
        one,two=paper["question_data"];qid=UUID(two["id"])
        assert one["multiple"] and len(one["options"])==3 and "criteria" not in str(paper)
        assert "电压方向" not in str(paper)
        request=exams.Ink(revision=0,strokes=[[[0,.1],[.7,.6]]])
        assert exams.ink(key,qid,request,user,db)["ink_revision"]==1
        assert exams.ink(key,qid,request,user,db)["ink_revision"]==1
        with pytest.raises(HTTPException) as stale:
            exams.ink(key,qid,exams.Ink(revision=0,strokes=[]),user,db)
        assert stale.value.status_code==409
        assert exams.help_question(key,qid,exams.Help(kind="hint"),user,db)["help"]=={"hint":"检查极性"}
        exams.save_draft(key,exams.Draft(revision=0,answers=["A、C",""]),user,db)
        with pytest.raises(HTTPException) as denied:
            exams.help_question(key,qid,exams.Help(kind="solution"),users[1],db)
        assert denied.value.status_code==404
        paper=exams.submit(key,user,db)
        first,second=paper["result"]["items"]
        assert second["question_id"]==str(qid) and second["pending"] and second["assisted"] and not first["assisted"]
        assert paper["question_data"][1]["strokes"]==[[[0,.1],[.7,.6]]]
        assert second["explanation"]=="电压方向"
        assert first["correct_answer"]=="A、C" and first["points"]==2
        with pytest.raises(HTTPException) as sealed:
            exams.help_question(key,qid,exams.Help(kind="solution"),user,db)
        assert sealed.value.status_code==409


def test_research_progress_is_from_tools_and_redacted():
    logs=[("tool",{"name":"web_fetch","state":"failed","metadata":{"url":"https://reading.test/path?q=private"}}),
          ("tool",{"name":"web_search","state":"done","metadata":{"secret":"forbidden"}}),
          ("status",{"phase":"research"})]
    db=SimpleNamespace(execute=lambda q:SimpleNamespace(all=lambda:logs))
    result=research_policy.visible_progress(db,dict(id=str(uuid4()),owner="local",state="running",
        payload=dict(research_scope="web",source={"asset_id":"x","page":18})))
    assert result["stage"]=="research" and result["materials"]==["课件第 18 页"]
    assert result["tools"][0]["status"]=="检索返回，待核实"
    assert result["tools"][1]["status"]=="失败" and result["tools"][1]["host"]=="reading.test"
    assert "private" not in str(result) and "forbidden" not in str(result)


def test_research_private_anchors_ignore_text_and_untrusted_links():
    from learning.research_policy import local_materials
    links = local_materials({"source":{"asset_id":"sheet","page":18,"recording_id":"voice","segment":12},
        "attachments":[{"id":"lab","name":"第 2 组实验记录.xlsx","url":"https://example.invalid/"}, {"id":"sheet"}],
        "research_topic":"【本课依据99】"})
    assert [link["marker"] for link in links]==["【本课依据1】","【本课依据2】","【本课依据3】"]
    assert links[0]["source"]["page"]==18 and "recording_id" not in links[0]["source"]
    assert links[1]["source"]["segment"]==12 and "asset_id" not in links[1]["source"]
    assert links[2]["source"]["asset_id"]=="lab" and "url" not in links[2]["source"]
    assert not local_materials({"research_topic":"【本课依据1】"})


def test_exam_multiple_pages_bind_each_question_to_its_authorized_origin(monkeypatch):
    monkeypatch.setattr(exams,"resolve",lambda db, owner, source: {"page":source.page,"excerpt":"内容"})
    asset=uuid4()
    materials,origins=exams.exam_material(None, "student", exams.Source(asset_id=asset,page=8), "第 2、6 页各一道计算")
    assert [v["page"] for v in materials]==[2,6]
    q=exams.Question(prompt="题目",source_page=6,criteria=[{"description":"验算","points":3}])
    saved=exams.private_question(q,origins)
    assert saved["origin"]["asset_id"]==str(asset) and saved["origin"]["page"]==6
    assert exams.details(SimpleNamespace(source=None,paper=[{},saved]),1,saved)["source"]==saved["origin"]
    with pytest.raises(HTTPException):
        exams.private_question(q.model_copy(update={"source_page":8}),origins)
    assert exams.page_scope("第9章，第1页和第3至5页")==[1,3,4,5]
    with pytest.raises(HTTPException):
        exams.page_scope("第1至200页")
