"""Serial local benchmark. Use with ALAN_USAGE_FILE and a private test workspace only."""
import json
from pathlib import Path
import time
from uuid import uuid4
import httpx
import sys
import os

root = Path(__file__).resolve().parents[1] / ".local"
log = Path(os.environ.get("ALAN_USAGE_FILE", root / "usage-visual.jsonl"))
report = root / "study-samples.jsonl"
client = httpx.Client(base_url="http://127.0.0.1:18081/api/", headers={"X-Learning-Client":"1"}, trust_env=False, timeout=250)
def read(name):
    return (root/name).read_text("utf-8").strip()


def call(url, data=None):
    response = client.get(url) if data is None else client.post(url, json=data)
    if not response.is_success:
        raise ValueError(str(response.status_code) + str(response.json().get("detail", ""))[:80])
    return response.json()


def run(label, action):
    start = time.monotonic()
    offset = log.stat().st_size if log.exists() else 0
    value = None
    try:
        value = action()
    except Exception as exc:
        print(label, str(exc)[:100], flush=True)
    rows = []
    if log.exists():
        with log.open("rb") as f:
            f.seek(offset)
            rows = [json.loads(line) for line in f]
    rows = [r for r in rows if r["operation"] != "vision"]
    elapsed = round(time.monotonic()-start, 3)
    result = {"label":label,"ok":value is not None,"wall":elapsed,"calls":rows}
    with report.open("a", encoding="utf8") as f:
        f.write(json.dumps(result)+"\n")
    print(label, result["ok"], elapsed, len(rows), flush=True)
    return value


def rag(kb, question):
    cid = str(uuid4())
    call("agent/conversations", {"id":cid})
    task = call(f"agent/conversations/{cid}/turns", {"id":str(uuid4()), "engine":"qwenpaw",
                "text":question, "capability":"chat", "knowledge_ids":[kb]})
    for _ in range(500):
        state = call("agent/runs/" + task["id"])
        if state["state"] in ("failed","cancelled","waiting","interrupted"):
            raise ValueError(state["state"])
        if state["state"] in ("completed","succeeded","done"):
            return state
        time.sleep(.35)
    raise TimeoutError


if __name__ == "__main__":
    for _ in range(300):
        try:
            if client.get("http://127.0.0.1:18081/health/ready").is_success:
                break
        except httpx.HTTPError:
            pass
        time.sleep(1)
    client.post("login", json={"name":"workspace", "password":read("login-password")}).raise_for_status()
    assert call("me").get("local_model")
    aid = sys.argv[1]
    topic = "第一类边界条件给定边界温度，第二类边界条件给定热流。"
    endpoint = "workspace/activities"
    for i in range(int(os.getenv("ALAN_TEST_REPEATS", "1"))):
        s = {"asset_id":aid,"page":2}
        run("PDF原页文字", lambda: call("workspace/materials/"+aid+"?page=2"))
        run("PPT原页文字", lambda: call("workspace/materials/"+sys.argv[2]+"?page=8"))
        run("工作空间读取", lambda: call("workspace/notes"))
        for mode in ["纠错","润色","精简","扩写","通俗解释"]:
            run(mode,lambda: call("workspace/selection-edit", {"text":topic,"mode":mode}))
        for kind in ["layers","graph","socratic","quiz","worked","flashcards","contrast","review","lab","recall"]:
            def create():
                return call(endpoint, {"id":str(uuid4()),"source":s,"kind":"quiz" if kind=="recall" else kind,"recall":kind=="recall"})
            card = run(kind, create)
            if not card:
                continue
            url = endpoint+"/"+card["id"]
            if kind=="socratic":
                run("苏格拉底追问",lambda:call(url+"/reply",{"turn":0,"text":topic}))
            if kind=="quiz":
                graded = run("交卷判分",lambda:call(url+"/answer",{"choice":0,"reason":"我判断这是给定温度的情形。"}))
                if graded:
                    run("练习反馈",lambda:call(url+"/coaching",{}))
        if len(sys.argv)>3:
            run("DeepTutor检索问答",lambda:rag(sys.argv[3],"第一类和第二类边界条件有什么区别？请依据资料简要说明。"))
    client.post("logout").raise_for_status()
