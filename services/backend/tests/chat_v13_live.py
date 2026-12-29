"""Isolated QA only. Run inside a backend container with its own disposable PG.

ALAN_CHAT_QA_LAB=1 python tests/chat_v13_live.py [--teaching]
The app, worker, prompt, gateway, model, answer persistence and API are real.
The native chat daemon and its memory/jobs are replaced by a stateless adapter.
Only aggregate checks are printed. No raw prompts, credentials or model output.
"""
import argparse
import asyncio
import json
import logging
from math import sqrt
from io import BytesIO
import os
from pathlib import Path
import re
import secrets
import sys
import time
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import update

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from learning import agent_store, agent_worker, terra
from learning.agent_schema import runs
from learning.auth import hasher
from learning.db import Binding, User, sessions
from learning.main import app

SAMPLES = [17, 42, 73, 91, 34, 73, 86, 8, 32, 47, 21, 5]
EXPECTED = sqrt(sum(n*n for n in SAMPLES)/len(SAMPLES))
CHECKS = {}
METRICS = []
TOOL = {"type":"function","name":"sample_rms","description":"对给定的样本求均方根。",
    "parameters":{"type":"object","properties":{"samples":{"type":"array","items":{"type":"number"}}},
                  "required":["samples"],"additionalProperties":False},"strict":True}


async def empty(*args, **kwargs):
    return []


class Gateway:
    """Use the configured private gateway only, never the fake daemon origins."""
    def __init__(self, ref):
        self.ref = ref

    async def close(self):
        pass

    async def detail(self):
        return {}

    async def stream(self, run, prompt, recover):
        assert not recover and run["engine"] == "qwenpaw"
        dest, model, token = terra.target(run["owner"])
        effort = run["payload"].get("reasoning_effort")
        case = "image" if run.get("native_images") else "rms" if "均方根" in run["text"] else "teaching"
        content = [{"type":"input_text","text":prompt}]
        for image in run.get("native_images", []):
            assert image["image_url"].startswith("data:image/")
            content.append({"type":"input_image","image_url":image["image_url"]})
        inputs = [{"role":"user","content":content}]
        async with httpx.AsyncClient(trust_env=False, timeout=180,
                headers={"Authorization":"Bearer "+token}) as cli:
            for i in range(2):
                body = {"model":model,"input":inputs,"store":False,
                        "reasoning":{"effort":"high" if effort=="high" else "medium"}}
                if case=="rms":
                    body["tools"]=[TOOL]
                start = time.monotonic()
                response = await cli.post(dest.copy_with(path="/v1/responses"), json=body)
                rec = {"case":case,"http":response.status_code,"elapsed":round(time.monotonic()-start,2)}
                METRICS.append(rec)
                response.raise_for_status()
                data=response.json()
                usage=data.get("usage") or {}
                rec.update(model_matched=str(data.get("model","")).startswith(model),
                    input=usage.get("input_tokens"),cached=(usage.get("input_tokens_details") or {}).get("cached_tokens"),
                    output=usage.get("output_tokens"))
                assert data.get("status")=="completed"
                calls=[v for v in data["output"] if v.get("type")=="function_call"]
                if not calls:
                    text="".join(part["text"] for item in data["output"] if item.get("type")=="message"
                        for part in item["content"] if part.get("type")=="output_text")
                    assert text
                    yield {"kind":"terminal","data":{"state":"completed","answer":text}}
                    return
                assert i==0 and case=="rms" and len(calls)==1
                call=calls[0]
                assert call["name"]=="sample_rms"
                args=json.loads(call["arguments"])
                assert args["samples"]==SAMPLES
                value=sqrt(sum(n*n for n in args["samples"])/len(args["samples"]))
                inputs.extend(v for v in data["output"] if v.get("type")!="reasoning")
                inputs.append({"type":"function_call_output","call_id":call["call_id"],"output":str(value)})
                CHECKS["actual_rms_tool_call"]=True
                yield {"kind":"tool","data":{"name":"sample_rms","state":"success"}}
        raise ValueError("Incomplete answer")


def run(teaching):
    if not __debug__ or os.getenv("ALAN_CHAT_QA_LAB") != "1":
        raise RuntimeError("Run only in the isolated chat QA database")
    logging.disable(logging.CRITICAL)
    name="qachat-"+secrets.token_hex(6)
    password=secrets.token_hex(24)
    with sessions.begin() as db:
        db.add(User(name=name,password_hash=hasher.hash(password)))
    with TestClient(app,base_url="http://127.0.0.1",headers={"X-Learning-Client":"1"}) as client:
        owner=client.post("/api/login",json={"name":name,"password":password}).raise_for_status().json()["id"]
        os.environ["ALAN_TERRA_USERS"]=owner
        assert terra.target(owner)
        with sessions.begin() as db:
            db.add(Binding(owner=owner,qwenpaw="http://127.0.0.1:1/chat/"+owner,
                deeptutor="http://127.0.0.1:1/research/"+owner,tool_digest=uuid4().hex))
        cid=client.post("/api/agent/conversations",json={}).raise_for_status().json()["id"]
        base="/api/agent/conversations/"+cid
        def ask(text,**extra):
            key,lease=str(uuid4()),str(uuid4())
            body=dict(id=key,text=text,config={"auto_route":False},view_id="lab",focus_epoch=1,**extra)
            for _ in range(2):
                assert client.post(base+"/turns",json=body).raise_for_status().json()["id"]==key
            with sessions.begin() as db:
                assert db.execute(update(runs).where(runs.c.id==key,runs.c.owner==owner,runs.c.state=="queued")
                    .values(lease=lease,state="running",lease_until=agent_store.now_ms()+400000)).rowcount==1
            with patch.object(agent_worker,"QwenPaw",Gateway), \
                    patch("learning.agent_schedules.collect_schedule_results",empty), \
                    patch("learning.agent_recall.recall",empty),patch("learning.agent_recall.synchronize",empty):
                asyncio.run(agent_worker.execute(key,lease))
            state=client.get("/api/agent/runs/"+key).raise_for_status().json()
            assert state["state"]=="completed"
            history=client.get(base).raise_for_status().json()["messages"]
            items=[m for m in history if m.get("run_id")==key]
            assert len(items)==2 and items[-1]["role"]=="assistant"
            reply=items[-1]
            assert not re.search(r"<think|<analysis|run_id[:=]|agent_id[:=]|Traceback",reply["text"],re.I)
            return reply
        image=Image.new("RGB",(850,240),"white")
        draw=ImageDraw.Draw(image)
        draw.text((40,75),"A: 12.75 V    B:",font=ImageFont.load_default(size=64),fill="black")
        draw.rectangle((555,68,826,160),fill="gray")
        buf=BytesIO()
        image.save(buf,format="PNG")
        asset=client.post("/api/files?name=board.png",content=buf.getvalue()).raise_for_status().json()
        hint=ask("先读出图中 A 的电压；B 若被遮挡就说看不清。已知 A 接 5 欧电阻，如何求电流？只给一个线索，不给最终电流。",
            help_level="light",reasoning_effort="high",attachment_ids=[asset["id"]])
        prefs=hint["data"]["preferences"]
        CHECKS.update(saw_decimal="12.75" in hint["text"],
            acknowledged_obscured=bool(re.search("看不清|不清楚|遮|无法|挡住|辨认不出",hint["text"])),
            withheld_current="2.55" not in hint["text"],light_and_high=prefs["help_level"]=="light" and prefs["reasoning_effort"]=="high")
        CHECKS["actual_rms_tool_call"]=False
        answer=ask("直接给完整解法。先写均方根公式，再调用计算工具核实以下样本的均方根，给出保留三位小数的结果："+str(SAMPLES),
            help_level="light",method="socratic")
        CHECKS.update(solved=f"{EXPECTED:.3f}" in answer["text"],
            left_guidance=answer["data"]["preferences"]["help_level"]=="deep")
        if teaching:
            lesson=ask("用费曼式提问让我复述刚才的步骤。先只问一句，不要代我回答。",quoted_message_id=hint["id"])
            CHECKS.update(feynman=lesson["data"]["preferences"].get("method")=="feynman",
                asked_question=bool(re.search("[?？]",lesson["text"])))
            # The mobile and web Feynman form both send this stable session identity.
            practice={"kind":"feynman","session_id":str(uuid4())}
            first=ask("换个话题，我来用费曼法讲电压波。我认为反射波方向反了，所以电压的极性一定翻转。请用反例检验我的说法。",method="feynman",method_state={**practice,"step":1})
            again=ask("我修正一下。传播方向反了，电压极性却取决于负载相对特性阻抗的大小。请按原来那组数据再核对。",method="feynman",method_state={**practice,"step":2})
            def same_examples(turn):
                text=turn["text"]
                return all(re.search(r"(?<!\d)"+value+r"(?!\d)", text) for value in ("50","100","25"))
            CHECKS.update(first_examples=same_examples(first),
                          reused_examples=same_examples(again),
                          checked_both_signs=bool(re.search("正|同相|不翻转|不反相",again["text"])) and
                              bool(re.search("负值|为负|反相|负号|反极性|反向|负的|翻转|反号|倒相|[−-].*?1",again["text"])))
        other=client.post(base+"/turns",json={"id":str(uuid4()),"view_id":"lab","focus_epoch":1,
                    "engine":"deeptutor","capability":"visualize","text":"以此图为依据","attachment_ids":[asset["id"]]})
        CHECKS["unsupported_image_rejected"]=other.status_code==422
    CHECKS["no_duplicate_or_debug"]=True


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--teaching",action="store_true")
    try:
        run(parser.parse_args().teaching)
    except Exception as exc:
        tb=sys.exc_info()[-1]
        while tb.tb_next and tb.tb_next.tb_frame.f_code.co_filename==__file__:
            tb=tb.tb_next
        CHECKS.update(failure_type=type(exc).__name__,stopped_at_line=tb.tb_lineno)
    print(json.dumps({"checks":CHECKS,"requests":METRICS},ensure_ascii=False))
    sys.exit(0 if all(v is True for v in CHECKS.values()) and METRICS and all(r["model_matched"] for r in METRICS) else 1)
