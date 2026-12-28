"""Run on the isolated local PG schema. All database writes roll back."""
import asyncio
import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from learning import agent_knowledge, local_model, runtime_json, study, workspace
from learning.auth import current
from learning.db import Asset, Binding, User, database, engine
from learning.main import app
from learning.study_skills import Layers, verify_product


def uid():
    return str(uuid4())


class WorkspaceTests(TestCase):
    def test_checkpoint_owner_stale_version_and_removal(self):
        from PIL import Image
        import base64, io
        buf=io.BytesIO()
        Image.new("RGB",(36,36),"white").save(buf,format="PNG")
        path="/api/workspace/checkpoints/"+uid()
        data={"revision":0,"asset":self.asset,"page":3,"draft":"还没做完第 3 步",
              "image":"data:image/png;base64,"+base64.b64encode(buf.getvalue()).decode(),
              "thought":"移项","level":"只给提示","turns":[],"events":[],
              "strokes":[{"tool":"pen","points":[[0.1,0.2],[0.2,0.4]]}]}
        self.assertEqual(self.client.put(path,json=data).json()["revision"],1)
        self.assertEqual(self.client.get(path).json()["draft"],data["draft"])
        self.assertEqual(self.client.put(path,json=data).status_code,409)
        self.assertEqual(self.client.put(path,json=dict(data,revision=1)).json()["revision"],2)
        self.assertEqual(self.client.delete(path+"?revision=1").status_code,409)
        other=uid()
        app.dependency_overrides[current] = lambda: SimpleNamespace(id=other)
        self.assertEqual(self.client.get(path).status_code,404)
        self.assertEqual(self.client.get("/api/workspace/checkpoints").json(),[])
        app.dependency_overrides[current] = lambda: SimpleNamespace(id=self.owner)
        self.assertEqual(self.client.delete(path+"?revision=2").status_code,204)

    def test_variant_changes_solution_and_uses_only_final_submission(self):
        from learning.equation_check import linear_variant, grade_attempt
        task = linear_variant("我读到的步骤\n\n$x+3=7$\n\n$x=4$")
        self.assertTrue(task.startswith("解方程：x+3="))
        self.assertEqual(grade_attempt(task, "x=4")[0], "需再练")
        self.assertEqual(grade_attempt("x+3=7", "理由：x=4\n我的最终答案：不确定")[0], "待核对")
        self.assertFalse(linear_variant("我读到的步骤\n\n$x^2=4$"))

    def test_personal_corrections_keep_original_and_scope(self):
        from learning.equation_check import corrected_steps, grade_attempt
        from learning.study_journal import limited
        path=f"/api/workspace/corrections/page/{self.asset}/2"
        fix=dict(kind="公式识别",original="原稿 x=5",revision="更新为 x=4")
        rows=self.client.post(path,json=fix).json()
        self.assertEqual(rows[0]["original"],fix["original"])
        self.assertEqual(self.client.get(path[:-1]+"3").json(),[])
        text,checked=corrected_steps("【识读】x+3=7\nx=7-3\nx=5【反馈】", rows, "完整讲解")
        self.assertTrue(checked)
        self.assertIn("各行方程的解一致",text)
        self.assertIn("x=5",text)
        self.assertEqual(grade_attempt("解方程：x + 5 = 9","答案：x=4")[0],"数值通过")
        self.assertEqual(grade_attempt("x+5=9","答案：x=3")[0],"需再练")
        self.assertEqual(grade_attempt("x²=4","x=2")[0],"待核对")
        self.assertNotIn("总时间",limited("分母应该用总时间。","只给提示"))
        self.assertEqual(self.client.post(path.replace(self.asset,uid()),json=fix).status_code,404)

    def test_recording_revisions_are_personal_and_segment_scoped(self):
        from learning.classroom_schema import terms, courses, lessons, recordings
        from learning.study_journal import context
        t,c,l,r = uid(),uid(),uid(),uid()
        self.db.execute(terms.insert().values(id=t,owner=self.owner,name="测试学期"))
        self.db.execute(courses.insert().values(id=c,owner=self.owner,term_id=t,name="测试课程"))
        self.db.execute(lessons.insert().values(id=l,owner=self.owner,course_id=c,starts=1,ends=2,
                                               cancelled=False,chapter="课堂"))
        self.db.execute(recordings.insert().values(id=r,owner=self.owner,lesson_id=l,size=0,
                        received=0,sha256="0"*64,status="ready",segments=[{"text":"今年考推导"}]))
        self.db.commit()
        path=f"/api/workspace/corrections/recording/{r}/0"
        for kind, original, new in [("课堂转写","今年考推导","今年不考推导"),
                                    ("教师要求","必考计算","仅考读图"),
                                    ("概念理解","恒定","瞬时"),
                                    ("教材符号","T 表示温度","这本书用 T 表示周期")]:
            res=self.client.post(path,json=dict(kind=kind,original=original,revision=new))
            self.assertEqual(res.status_code,200)
            self.assertIn(new,context(self.db,self.owner,"recording",r,0))
        self.assertEqual(self.client.get(path[:-1]+"1").status_code,404)
        self.assertEqual(self.db.execute(recordings.select().where(recordings.c.id==r)).first().segments[0]["text"],"今年考推导")

    def test_practice_hints_are_visible_after_submission(self):
        path, _ = self.generate("quiz", dict(question="什么是导数？",options=["斜率","长度","面积"],
                                correct=0,explanation="切线的斜率。"))
        self.assertEqual(self.client.post(path+"/help",json={"level":"完整讲解"}).status_code,409)
        self.assertEqual(self.client.post(path+"/help",json={"level":"只给提示","choice":3}).status_code,422)
        with patch("learning.study.generate",return_value=SimpleNamespace(text="观察哪个量在变化？")):
            aid=self.client.post(path+"/help",json={"choice":2,"reason":"先看几何意义","level":"只给提示"})
            self.assertEqual(aid.status_code,200)
        current_card=self.client.get(path).json()
        self.assertNotIn("correct",current_card["product"])
        self.assertEqual(current_card["product"]["help_history"][0]["choice"],2)
        reply=self.client.post(path+"/answer",json={"choice":0,"reason":"改看切线","revision":0})
        self.assertEqual(reply.json()["answer"]["help_count"],1)
        self.assertEqual(reply.json()["reflection"]["kind"],"hint")

    def test_conflicting_quiz_explanation_is_rejected(self):
        from learning.practice import validate_quiz
        sample=dict(question="区间平均变化率是多少？", options=["4","6","8","10"],correct=1)
        for text in ("计算得到 8/2=4。正确答案是 4。","应选 A。"):
            with self.assertRaisesRegex(ValueError,"inconsistent_key"):
                validate_quiz(dict(sample,explanation=text))
        self.assertEqual(validate_quiz(dict(sample,correct=0,explanation="正确答案是 4。"))["correct"],0)

    def test_visual_crop_scope_and_usage(self):
        import base64
        import io
        from PIL import Image
        from learning.equation_check import verify_transcript

        buffer = io.BytesIO()
        Image.new("RGB", (40, 40), "white").save(buffer, format="PNG")
        crop = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
        body = {"page": 2, "image": crop, "question": "我写对了吗？", "level": "完整讲解"}
        path = "/api/workspace/materials/{}/visual-question"
        transcript = "【识读】\n2y-3=9\ny=7\n【反馈】正确。"
        self.assertIn("不一致", verify_transcript(transcript, "完整讲解")[0])
        self.assertNotIn("6", verify_transcript(transcript, "只给提示")[0])
        from learning.visual_study import levels
        for sample in (transcript, transcript.replace("y=7", "y=6")):
            self.assertEqual(len({verify_transcript(sample, level)[0] for level in levels}),5)
        self.assertIn("的解一致", verify_transcript(transcript.replace("y=7", "y=6"), "检查思路")[0])
        self.assertFalse(verify_transcript(transcript.replace("2y", "y^2"), "完整讲解")[1])
        with patch.dict(os.environ, ALAN_VISION_URL="https://test.invalid/v1/chat/completions",
                        ALAN_VISION_KEY="unit-test", ALAN_VISION_MODEL="test"), patch("learning.visual_study.httpx.post") as post:
            self.assertEqual(self.client.post(path.format(uid()), json=body).status_code, 404)
            self.assertEqual(self.client.post(path.format(self.asset), json=dict(body, image="https://test.invalid/image.png")).status_code, 422)
            post.assert_not_called()
            post.return_value.json.return_value = {
                "choices": [{"message": {"content": transcript}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 17, "completion_tokens": 22, "completion_tokens_details": {"reasoning_tokens": 6}}}
            reply = self.client.post(path.format(self.asset), json=body)
            self.assertEqual(reply.status_code, 200)
            self.assertTrue(reply.json()["checked"])
            self.assertEqual(reply.json()["reasoning"], 6)
            self.assertEqual(reply.json()["output"], 22)
            self.assertNotIn("max_tokens", post.call_args.kwargs["json"])
            sent = post.call_args.kwargs["json"]["messages"][1]["content"]
            self.assertEqual([item["type"] for item in sent], ["image_url", "text"])
            self.assertEqual(sent[1]["text"], body["question"])
            with patch.dict(os.environ, ALAN_VISION_URL="http://127.0.0.1:18086/v1/chat/completions"):
                self.assertEqual(self.client.post(path.format(self.asset), json=body).status_code, 200)
                self.assertEqual(post.call_args.kwargs["json"]["max_tokens"], 800)
            post.return_value.json.return_value["choices"][0]["finish_reason"] = "length"
            self.assertEqual(self.client.post(path.format(self.asset), json=body).status_code, 502)

    def setUp(self):
        if engine.url.host != "127.0.0.1" or engine.url.port != 55437:
            self.skipTest("Use the isolated local PostgreSQL instance")
        connection = engine.connect()
        self.addCleanup(connection.close)
        tx = connection.begin()
        self.addCleanup(tx.rollback)
        self.db = Session(bind=connection, join_transaction_mode="create_savepoint", expire_on_commit=False)
        self.addCleanup(self.db.close)
        self.owner = uid()
        self.asset = uid()
        self.db.add(User(id=self.owner, name=uid(), password_hash="no-login"))
        self.db.flush()
        self.db.add_all([
            Binding(owner=self.owner, qwenpaw="http://model.invalid/"+uid(),
                    deeptutor="http://documents.invalid/"+uid(), tool_digest=uid()),
            Asset(id=self.asset, owner=self.owner, name="lesson.pdf", size=200),
        ])
        self.db.commit()
        app.dependency_overrides[database] = lambda: self.db
        app.dependency_overrides[current] = lambda: SimpleNamespace(id=self.owner)
        self.addCleanup(app.dependency_overrides.clear)
        self.client = TestClient(app, headers={"X-Learning-Client": "1"})
        self.addCleanup(self.client.close)
        read = patch.object(workspace, "read_page", return_value={"text": "导数表示瞬时变化率。"})
        read.start()
        self.addCleanup(read.stop)

    def generate(self, kind, response):
        key = uid()
        data = {"id": key, "kind": kind, "source": {"asset_id": self.asset, "page": 2}}
        with patch.object(study, "run_model", return_value=response) as model:
            r = self.client.post("/api/workspace/activities", json=data)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(model.call_args.args[-1]["page"], 2)
            self.assertEqual(self.client.post("/api/workspace/activities", json=data).json()["id"], key)
            self.assertEqual(model.call_count, 1)
        return "/api/workspace/activities/" + key, r.json()

    def test_quiz_hidden_answer_personal_feedback_and_reopen(self):
        path, activity = self.generate("quiz", dict(
            question="导数描述什么？", options=["平均变化率", "瞬时变化率", "函数值"],
            correct=1, explanation="导数是平均变化率的极限。"))
        self.assertNotIn("correct", activity["product"])
        self.assertNotIn("explanation", activity["product"])
        self.assertNotIn("coaching", activity["product"])
        self.assertEqual(self.client.post(path+"/coaching").status_code, 409)
        reason = "我把割线当成了切线"
        data = {"revision": 0, "choice": 0, "reason": reason}
        saved = self.client.post(path+"/draft", json=data).json()
        self.assertEqual(saved["draft"]["reason"], reason)
        self.assertNotIn("correct", self.client.get(path).json()["product"])
        data.update(revision=1, submission_id=uid())
        result = self.client.post(path+"/answer", json=data).json()
        self.assertFalse(result["answer"]["correct"])
        self.assertEqual(self.client.post(path+"/answer", json={**data,"choice":1}).status_code,409)
        with patch.object(study, "generate", side_effect=ValueError("malformed output")):
            self.assertEqual(self.client.post(path+"/coaching").status_code, 502)
        self.assertEqual(self.client.get(path).json()["answer"], result["answer"])
        tip = study.Coaching(feedback="割线斜率是平均变化率。", next_step="两点趋于重合时呢？")
        with patch.object(study, "generate", return_value=tip) as ai:
            for _ in range(2):
                resp = self.client.post(path+"/coaching")
                self.assertEqual(resp.status_code, 200, resp.text)
            self.assertEqual(ai.call_count, 1)
            self.assertIn(reason, ai.call_args.args[3])
        reopened = self.client.get(path).json()
        self.assertEqual(reopened["answer"], result["answer"])
        self.assertEqual(reopened["product"]["coaching"], tip.model_dump())
        self.owner = uid()
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.post(path+"/coaching").status_code, 404)

    def test_page_recall_uses_real_text_only(self):
        path = "/api/workspace/activities"
        data = {"id":uid(), "kind":"quiz", "source":{"asset_id":self.asset,"page":2}, "recall":True}
        self.assertEqual(self.client.post(path,json=data).status_code,422)
        clauses = ["平均变化率是割线斜率", "导数对应切线斜率", "两点不能重合", "要注意极限存在的条件"]
        content="高等数学 第 2 讲\n"+"。".join(clauses)+"\n微积分 · 第一册\nPage 2"
        with patch.object(workspace,"read_page",return_value={"text":content}), patch.object(study,"run_model") as ai:
            r = self.client.post(path,json=data)
            self.assertEqual(r.status_code,200,r.text)
            card = r.json()
            self.assertEqual(card["source"]["basis"],"recall")
            self.assertNotIn("correct",card["product"])
            result = self.client.post(path+"/"+card["id"]+"/answer",json={"choice":0}).json()["product"]
            self.assertIn(clauses[clauses.index(result["options"][result["correct"]])-1], result["question"])
            self.assertTrue(set(result["options"]) <= set(clauses))
            ai.assert_not_called()

    def test_socratic_turn_replay_and_followup(self):
        path, _ = self.generate("socratic", {"question":"变化率如何定义？"})
        with patch.object(study,"run_model",return_value={"feedback":"请考虑区间长度。","question":"当区间缩小时呢？"}) as model:
            msg = {"text":"用两个函数值的差。","turn":0}
            first = self.client.post(path+"/reply", json=msg).json()
            self.assertEqual(model.call_args.args[-1]["current_question"], "变化率如何定义？")
            self.assertEqual(self.client.post(path+"/reply", json=msg).json()["answer"], first["answer"])
            self.assertEqual(self.client.post(path+"/reply", json={**msg,"text":"不同回答"}).status_code,409)
            second = self.client.post(path+"/reply", json={"text":"要除以自变量增量。","turn":1}).json()
            self.assertEqual(model.call_count,2)
            self.assertEqual(model.call_args.args[-1]["history"], first["answer"])
            self.assertEqual(model.call_args.args[-1]["current_question"], "当区间缩小时呢？")
            self.assertEqual(len(second["answer"]), 2)

    def test_legacy_layers_and_new_summary(self):
        old = dict(intuition="车速", principle="差商极限", transfer="分析瞬时功率")
        self.assertEqual(Layers(**old).summary, "")
        _, current = self.generate("layers", Layers(**old, summary="导数是瞬时变化率。").model_dump())
        self.assertEqual(current["product"]["transfer"], old["transfer"])
        self.assertTrue(current["product"]["summary"])

    def test_evidence_page_does_not_guess_from_a_chapter_number(self):
        for chapter in ("第 12 页", "课件 · 12", "p.12", "Page 12"):
            self.assertEqual(workspace.evidence_page({"chapter": chapter}), 12)
        self.assertIsNone(workspace.evidence_page({"chapter": "章节 12"}))
        self.assertIsNone(workspace.evidence_page({"chapter": None}))
        self.assertEqual(workspace.evidence_page({"page": 3, "chapter": "第 12 页"}), 3)

    def test_graph_unsupported_edges_never_displayed_as_evidence(self):
        good = dict(start="导数", relation="表示", end="瞬时变化率", evidence="导数表示瞬时变化率。")
        bad = dict(start="速度", relation="等于", end="加速度", evidence="速度等于加速度。")
        result = verify_product("graph", {"edges":[good,bad]}, good["evidence"])
        self.assertEqual(result["edges"], [good])
        self.assertEqual(result["omitted"], 1)
        with self.assertRaises(HTTPException):
            verify_product("graph", {"edges":[bad]}, good["evidence"])

    def test_selection_only_uses_provided_text_and_does_not_write(self):
        path="/api/workspace/selection-edit"
        with patch.object(workspace, "upstream") as docs, patch("learning.runtime_json.generate") as ai:
            ai.return_value=workspace.SelectionSuggestion(replacement="瞬时变化率")
            for data in ({"mode":"润色","text":" "},{"mode":"执行命令","text":"A"},
                         {"mode":"精简","text":"A"*4001},{"mode":"纠错","text":"A","note_id":uid()}):
                self.assertEqual(self.client.post(path,json=data).status_code,422)
            valid={"mode":"通俗解释","text":"差商的极限"}
            self.assertEqual(self.client.post(path,json=valid).json(),{"replacement":"瞬时变化率"})
            self.assertIn(valid["text"],ai.call_args.args[3])
            ai.assert_called_once()
            ai.side_effect=ValueError("invalid model response")
            self.assertEqual(self.client.post(path,json=valid).status_code,502)
            docs.assert_not_called()

    def test_highlights_validate_geometry_and_deduplicated_file_ownership(self):
        url=f"/api/workspace/materials/{self.asset}/highlights"
        key=uuid4().hex
        with patch.object(workspace,"upstream") as upstream:
            for rect in [[-1,0,1,1],[0,0,2,1],[0,0,0,1],[.2,.5,.6,.1],[0,0]]:
                payload={"quote":"斜率","page":2,"rects":[rect]}
                self.assertEqual(self.client.put(url+"/"+key,json=payload).status_code,422)
            self.owner=uid()
            self.assertEqual(self.client.get(url).status_code,404)
            self.assertEqual(self.client.delete(url+"/"+key).status_code,404)
            upstream.assert_not_called()
        row=dict(kind="highlight",locator=2,quote="斜率",rects=[[.1,.2,.3,.4]],
                 annotation_id=self.asset.replace("-","")+key)
        own=SimpleNamespace(id=self.asset)
        self.assertEqual(len(list(workspace.highlights_for(own,[row]))),1)
        self.assertEqual(list(workspace.highlights_for(SimpleNamespace(id=uid()),[row])),[])

    def test_qwenpaw_http_skill_sse_and_scoped_prompt(self):
        client = httpx.Client
        prompts = []
        skill = (Path(__file__).resolve().parents[3] /
                 "integrations/qwenpaw/skills/learning-layers/SKILL.md").read_text("utf-8")
        example = dict(intuition="看速度表", principle="差商的极限", transfer="瞬时功率", summary="导数是瞬时变化率。")

        def respond(request):
            self.assertEqual(request.headers["X-Agent-Id"], "default")
            if request.method == "GET":
                self.assertTrue(request.url.path.endswith("/api/skills/learning-layers"))
                return httpx.Response(200, json={"enabled": True, "content": skill})
            self.assertTrue(request.url.path.endswith("/api/console/chat"))
            payload = json.loads(request.content)
            self.assertEqual(payload["user_id"], self.owner)
            ctx = payload["request_context"]
            self.assertEqual((ctx["subagent_allowed_tools"],ctx["subagent_skills"]), ([], []))
            prompt = payload["input"][0]["content"][0]["text"]
            prompts.append(prompt)
            answer = example if len(prompts)==1 else {"replacement":"润色后的选段"}
            event = {"status":"completed","output":[{"type":"message","role":"assistant",
                     "content":[{"type":"text","text":json.dumps(answer)}]}]}
            return httpx.Response(200, text="data: "+json.dumps(event)+"\n\ndata: [DONE]\n\n")

        with patch.object(httpx, "Client", side_effect=lambda **kw: client(
                transport=httpx.MockTransport(respond), **kw)):
            r = self.client.post("/api/workspace/activities", json={
                "id":uid(), "kind":"layers", "source":{"asset_id":self.asset, "page":2}})
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json()["product"],example)
            self.assertIn(skill,prompts[0])
            self.assertIn("导数表示瞬时变化率。",prompts[0])
            r = self.client.post("/api/workspace/selection-edit", json={"mode":"润色","text":"第二段原文"})
            self.assertEqual(r.json(), {"replacement":"润色后的选段"})
            self.assertIn("第二段原文",prompts[1])
            self.assertNotIn(self.asset,prompts[1])
            self.assertNotIn("导数表示瞬时变化率。",prompts[1])

    def test_skill_disabled_missing_or_malformed_never_creates_activity(self):
        key = uid()
        url = "/api/workspace/activities"
        body = {"id":key, "kind":"layers", "source":{"asset_id":self.asset}}
        with patch.object(study, "generate") as model, patch.object(httpx, "Client") as client:
            get = client.return_value.__enter__.return_value.get
            for status,data,expected in [(404,{},503),(200,{"enabled":False},503),
                                         (200,{},502),(200,{"enabled":True,"content":""},502)]:
                get.return_value = httpx.Response(status,json=data,request=httpx.Request("GET","http://model.invalid"))
                self.assertEqual(self.client.post(url,json=body).status_code,expected)
            get.side_effect=httpx.ConnectError("fixture offline")
            self.assertEqual(self.client.post(url,json=body).status_code,503)
            model.assert_not_called()
        self.assertEqual(self.client.get(url+"/"+key).status_code,404)
        with self.assertRaises(HTTPException):
            verify_product("layers", {"summary":"  "}, "")

    def test_note_links_respect_owner_origin_and_organization_revision(self):
        from learning.workspace_schema import notes
        own, foreign, previous, other_owner = uid(),uid(),uid(),uid()
        url = self.db.get(Binding, self.owner).deeptutor
        self.db.add(User(id=other_owner, name=uid(), password_hash="no-login"))
        self.db.flush()
        for key, owner, origin in ((own,self.owner,url), (foreign,other_owner,url), (previous,self.owner,url+"/old")):
            self.db.execute(notes.insert().values(id=key,owner=owner,document=uid(),origin=origin,
                                                  source={"asset_id": self.asset, "page":2}))
        self.db.commit()
        endpoint = f"/api/workspace/notes/{own}/assignment"
        for key, code in ((own,422),(foreign,404),(previous,404),(uid(),404)):
            reply = self.client.patch(endpoint, json={"related_notes":[key]})
            self.assertEqual(reply.status_code,code)
        for body in ({"folder":"a"*61}, {"tags":["t"*25]}, {"tags":["x"]*13}):
            self.assertEqual(self.client.patch(endpoint,json=body).status_code,422)
        body = {"folder":" 复习 ","tags":["例题","例题","导数"],"organization_version":0}
        saved = self.client.patch(endpoint,json=body).json()["source"]
        self.assertEqual(saved["folder"],"复习")
        self.assertEqual(saved["tags"],["例题","导数"])
        self.assertEqual(saved["asset_id"],self.asset)
        self.assertEqual(self.client.patch(endpoint,json=body).status_code,409)
        with patch.object(workspace, "runtime_owner", return_value=self.owner):
            updated = workspace.tool_assign_note(workspace.ToolAssignNote(note_id=own), None, self.db)
        self.assertEqual(updated["note"]["source"]["organization_version"], 2)
        self.assertEqual(updated["note"]["source"]["tags"], saved["tags"])

    def test_retry_of_accepted_note_edit_does_not_write_again(self):
        from learning.workspace_schema import notes
        key = uid()
        self.db.execute(notes.insert().values(id=key,owner=self.owner,source={},
            document=uid(),origin=self.db.get(Binding,self.owner).deeptutor))
        self.db.commit()
        stored = dict(revision=3, title="公式", content="变化率")
        with patch.object(workspace, "upstream", return_value=stored) as docs:
            endpoint = "/api/workspace/notes/"+key
            data = dict(stored,revision=2)
            response = self.client.put(endpoint,json=data)
            self.assertEqual(response.json()["revision"],3)
            self.assertEqual(self.client.put(endpoint,json=dict(data,content="平均")).status_code,409)
            self.assertEqual([invocation.args[0] for invocation in docs.call_args_list],["GET","GET"])

    def test_local_inference_is_opt_in_and_bound_to_one_loopback_origin(self):
        with patch.dict(os.environ, ALAN_LOCAL_MODEL_KEY="test-key"):
            self.assertFalse(local_model.enabled(local_model.URL + "/other"))
            self.assertFalse(local_model.enabled("https://model.invalid"))
            with self.assertRaises(ValueError):
                local_model.skill("../../unrelated")
            self.assertIn("learning-graph", local_model.skill("graph"))
            response = httpx.Response(200, request=httpx.Request("POST", local_model.URL),
                json={"choices":[{"finish_reason":"stop","message":{"content":'{"replacement":"修改稿"}'}}]})
            args = (local_model.URL, self.owner, "study-local", "选段", workspace.SelectionSuggestion, "workspace")
            with patch.object(httpx, "post", return_value=response) as send:
                self.assertEqual(runtime_json.generate(*args).replacement, "修改稿")
                self.assertEqual(send.call_args.args[0], local_model.URL + "/v1/chat/completions")
                self.assertFalse(send.call_args.kwargs["trust_env"])
                self.assertNotIn("maxLength", str(send.call_args.kwargs["json"]["response_format"]))
                self.assertNotIn("test-key", str(send.call_args.kwargs["json"]))
                with self.assertRaises(ValueError):
                    runtime_json.generate(*args, images=[{"type":"image"}])
                self.assertEqual(send.call_count, 1)
                for reason, value in [("length", "不完整"), ("stop", "字"*12001)]:
                    send.return_value = httpx.Response(200, request=response.request,
                        json={"choices":[{"finish_reason":reason,"message":{
                            "content":json.dumps({"replacement":value})}}]})
                    with self.assertRaises(ValueError):
                        runtime_json.generate(*args)

    def test_first_local_chat_skips_legacy_remote_import(self):
        url = self.db.get(Binding, self.owner).qwenpaw
        with patch.object(local_model, "URL", url), patch.dict(os.environ, ALAN_LOCAL_MODEL_KEY="test-key"), \
                patch.object(httpx, "AsyncClient") as remote:
            result = self.client.post("/api/agent/current", json={})
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(result.json()["messages"], [])
            remote.assert_not_called()

    def test_real_page_text_stays_queryable_after_nul_from_pdf(self):
        with patch.object(workspace, "upstream", return_value={"text":"a\x00b"}):
            row = {"origin":"http://documents.invalid", "upstream":"book", "pages":1}
            self.assertEqual(workspace.unit_text(row,1), "a b")
        def receive(req):
            return httpx.Response(200, json={"answer":"p\x00q", "content":"x\x00y"})
        client = httpx.AsyncClient(transport=httpx.MockTransport(receive),base_url="http://documents.invalid")
        with patch.dict(os.environ, DEEPTUTOR_BRIDGE_KEY="test-key"), patch.object(httpx,"AsyncClient",return_value=client):
            result = asyncio.run(agent_knowledge.retrieve(dict(origin="http://documents.invalid",
                native_id="sample"), "原文"))
        self.assertEqual(result, {"answer":"p q","content":"x y"})

    def test_local_quotes_keep_nearby_definitions_and_require_owned_evidence(self):
        from dev.local_study import citations
        from learning.classroom_schema import courses, terms
        from learning.library_index import REVISION
        from learning.library_schema import documents, pages
        from learning.study_pages import reference
        from learning.study_skills import quote_from
        tid, cid = uid(), uid()
        self.db.execute(terms.insert().values(id=tid, owner=self.owner, name="学期"))
        self.db.execute(courses.insert().values(id=cid, owner=self.owner, term_id=tid, name="电路"))
        self.db.get(Asset, self.asset).course_id = cid
        self.db.flush()
        body = "电阻的单位是欧姆。额定电阻为 12 Ω。电阻上的功率是 I²R。"
        self.db.execute(documents.insert().values(asset_id=self.asset, revision=REVISION,
                                                state="ready", attempts=1, after=0))
        self.db.execute(pages.insert().values(asset_id=self.asset, page=2, body=body, folded=body))
        run = dict(owner=self.owner, payload={"auto_file_ids": [self.asset]})
        quote = "额定电阻为 12 Ω。"
        refs = citations(self.db, run, body, [quote, "电阻上的功率是 I²R。"])
        self.assertEqual(refs, [dict(reference(cid, self.asset, dict(page=2, start=1, excerpt=body)), role="topic")])
        self.assertFalse(quote_from(body, "电阻上的功率是 I2R。"))
        self.assertFalse(citations(self.db, run, "另一页", [quote]))
        self.assertFalse(citations(self.db, {**run, "owner": uid()}, body, [quote]))

    def test_extracted_graph_keeps_conditions_and_rejects_new_claims(self):
        source = "导数为负时，切线向右下方倾斜。可导不是连续的必要条件。"
        candidate = {"statements":[{"line":1,"verb":"为负时，向右下方倾斜"},
            {"line":2,"verb":"是"},{"line":1,"verb":"为正时，"},{"line":12,"verb":"推出"}]}
        checked = verify_product("graph", candidate, source)
        self.assertEqual(checked["omitted"], 2)
        self.assertEqual(checked["edges"][1]["relation"], "不是")
        for edge in checked["edges"]:
            self.assertEqual(edge["start"]+edge["relation"]+edge["end"], edge["evidence"])
            self.assertIn(edge["evidence"], source)
        with self.assertRaises(HTTPException):
            verify_product("graph", {"statements":[{"line":1,"verb":"错误"}]}, source)

    def test_placeholder_comment_and_answer_disclosing_hint(self):
        from learning.study_review import present
        with self.assertRaises(ValueError):
            study.Coaching(feedback="思路分析",next_step="自检问题")
        example = {"steps":[{"hint":"根据定义，平均变化率是增量除以 h？",
                             "result":"平均变化率是增量/h。"}]}
        self.assertEqual(present("worked",example)["steps"][0]["hint"],"")
        prompt = "根据定义，比较的是哪两个点？"
        example["steps"][0]["hint"] = prompt
        self.assertEqual(present("worked", example)["steps"][0]["hint"], prompt)

    def test_guided_start_honors_the_requested_action(self):
        from learning.study_guide import prepare
        for prompt, mode in (("带我复习高数，先从课件讲解。", "explain"),
                             ("带我复习高数，先测测我", "test"),
                             ("带我复习高数。", "begin")):
            result = prepare(self.db, self.owner, uid(), SimpleNamespace(text=prompt, source=None), {})
            self.assertEqual(result["guide_request"]["mode"], mode)

    def test_local_layers_keep_original_conditions_through_review(self):
        from learning import study_review
        from learning.study_skills import ReadingLayers, lesson_sentences
        text = "导数的意义\n\n导数为负时，切线向右下方倾斜。导数为零时，切线水平。"
        lines = lesson_sentences(text)
        self.assertFalse(lesson_sentences("目录索引在这里。\n" + "- 项目\n" * 40))
        draft = ReadingLayers(lines=[2, 1, 2], intuition="看看下坡路。", summary="看斜率的符号。",
                              question="水平切线的斜率是多少？")
        with self.assertRaises(ValueError):
            draft.from_material(lines[:1])
        with patch.dict(os.environ, ALAN_LOCAL_MODEL_KEY="test"), patch.object(study, "generate", return_value=draft):
            product = study.run_model(local_model.URL, self.owner, "layers", "", Layers, {"excerpt": text})
            self.assertEqual(product["principle"], "导数为负时，切线向右下方倾斜。\n\n导数为零时，切线水平。")
            revised = study_review.review_schema("layers")(verdict="revise",
                replacement={**product, "principle": "切线总是水平的。", "summary": "导数决定切线斜率。"})
            with patch.object(study_review, "generate", return_value=revised):
                final = study_review.inspect(local_model.URL, self.owner, "layers", text, product)
            self.assertEqual(final["principle"], product["principle"])
            self.assertEqual(final["summary"], "导数决定切线斜率。")

    def test_local_review_requires_a_replacement_only_when_revising(self):
        from learning.study_review import review_schema
        for kind in ("layers", "socratic", "worked"):
            grammar = local_model.decoding_schema(review_schema(kind).model_json_schema())
            cases = {c["properties"]["verdict"]["const"]: c["properties"]["replacement"]
                     for c in grammar["anyOf"]}
            self.assertEqual(cases["pass"], {"type": "null"})
            self.assertEqual(cases["insufficient"], {"type": "null"})
            self.assertIn(cases["revise"]["$ref"].split("/")[-1], grammar["$defs"])

    def test_legacy_slide_ocr_keeps_page_and_title_without_loading_all_images(self):
        from contextlib import nullcontext
        from learning import library_index, library_scan
        from learning.library_schema import documents, pages, scans
        class Slide(dict):
            def extract_text(self):
                return self["title"]
            @property
            def images(self):
                raise AssertionError("do not enumerate embedded bitmaps")
        slide = Slide(title="Trends", **{"/Resources": {"/XObject": {"photo": 1}}})
        reader = SimpleNamespace(is_encrypted=False, pages=[Slide(title="x"*180), slide])
        pending = []
        with patch.object(library_index, "PdfReader", return_value=reader):
            self.assertEqual(list(library_index.extract(None, ".ppt", b"pdf", pending))[1], "Trends")
        self.assertEqual(pending, [2])
        lease = uid()
        self.db.execute(documents.insert().values(asset_id=self.asset, revision=library_index.REVISION,
                        attempts=1, state="ready", after=0, preview=b"pdf"))
        self.db.execute(pages.insert().values(asset_id=self.asset, page=2, body="Trends", folded="trends"))
        library_scan.enqueue(self.db, self.asset, pending)
        self.db.execute(scans.update().where(scans.c.asset_id == self.asset).values(lease=lease))
        job = dict(asset_id=self.asset, lease=lease, pending=pending, attempts=1)
        with patch.object(library_scan.sessions, "begin", return_value=nullcontext(self.db)):
            library_scan.finish(job, "A steady rise in the number of students")
        row = self.db.execute(pages.select().where(pages.c.asset_id == self.asset)).one()
        self.assertTrue(row.ocr)
        self.assertEqual(row.body, "Trends A steady rise in the number of students")
        self.assertEqual(self.db.execute(scans.select().where(scans.c.asset_id == self.asset)).one().pending, [])
        self.assertTrue(library_scan.confident_text(
            "level\ttext\tconf\n5\tincrease\t85\n5\tnoisy\t20\n").endswith(library_scan.UNCERTAIN))

    def test_local_feedback_receives_only_the_original_question_page(self):
        path, _ = self.generate("quiz", dict(question="给定温度属于哪类条件？",
            options=["第一类", "第二类", "第三类"], correct=0, explanation="第一类给定温度。"))
        self.assertEqual(self.client.post(path+"/answer", json={"choice":1}).status_code, 200)
        url = self.db.get(Binding, self.owner).qwenpaw
        tip = study.Coaching(feedback="对照边界上的温度与热流。", next_step="题目给定的量是什么？")
        with patch.object(local_model, "URL", url), patch.dict(os.environ, ALAN_LOCAL_MODEL_KEY="test-key"), \
                patch.object(study, "generate", return_value=tip) as model:
            workspace.read_page.reset_mock()
            workspace.read_page.return_value = {"text":"第二类给定热流或温度的法向导数。"}
            response = self.client.post(path+"/coaching")
            self.assertEqual(response.status_code, 200, response.text)
            workspace.read_page.assert_called_once_with(self.db, self.owner, self.asset, 2)
            self.assertIn("第二类给定热流或温度的法向导数", model.call_args.args[3])

    def test_glossary_edges_keep_the_full_row_as_evidence(self):
        rows = [
            "甲类条件\nExample A\n1.1，书页2–5\n给定边界温度",
            "乙类条件\nExample B\n1.2，书页6–8\n给定热流或法向导数",
            "丙类条件\nExample C\n1.3，书页9–11\n给定温度与热流的线性组合",
        ]
        source = "。\n".join(rows) + "。"
        draft = {"statements":[{"line":i, "verb":"给定"} for i in range(1,4)]}
        edges = verify_product("graph", draft, source)["edges"]
        self.assertEqual([e["evidence"] for e in edges], rows)
        self.assertEqual(edges[1]["start"], "乙类条件")
        self.assertEqual(edges[1]["end"], "热流或法向导数")

    def test_scanned_quiz_must_quote_readable_words_on_the_page(self):
        from learning.study_skills import ReadingQuiz
        original = "A steady rise in sales.  A 〔不清〕 object."
        def quiz(phrase):
            return ReadingQuiz(phrase=phrase, meaning="稳定上升", opposite="逐步下降", alternative="保持不变",
                               explanation="rise 表示上升。").from_material(original)
        card = quiz("steady rise")
        self.assertIn("steady rise", card["question"])
        self.assertEqual(card["options"][card["correct"]], "稳定上升")
        for phrase in ("steady fall", "A 〔不清〕 object"):
            with self.assertRaises(HTTPException):
                quiz(phrase)
