"""Actual API cross-engine chain. Credentials stay outside the repository."""
import json
import math
import os
from pathlib import Path
import re
import time
from urllib.parse import urlparse
from uuid import uuid4

import httpx

credentials = Path(os.environ["ALAN_PARITY_CREDENTIALS"])
config = json.loads(credentials.read_text(encoding="utf8"))
origin = os.environ.get("ALAN_PARITY_ORIGIN", config["origin"])
if urlparse(origin).hostname not in ("127.0.0.1", "localhost", "10.0.2.2"):
    raise SystemExit("Use an explicitly prepared isolated local deployment")
out = Path(os.environ.get("PARITY_OUT", ".local/upstream-parity"))
out.mkdir(parents=True, exist_ok=True)
run_id = "alan-J06-S0-" + time.strftime("%Y%m%dT%H%M%S", time.gmtime())
report = {"case": "J06-S0", "scope": "actual cross-engine conversation and disconnected-reader continuity; not full history import", "turns": [], "status": "running"}
file = out / (run_id + ".json")
cases = [
    ("qwenpaw", "chat", "这是阿蓝独立验收的虚构电路，不联网、不读写文件、不委派。电压增益 G=2.4，输出 Vout=min(G×Vin,6.8 V)，输入 1.25 V。求实际输出，简短解释。", [(3, 1e-8)]),
    ("qwenpaw", "chat", "更正：增益应当是 1.8，其他条件不变。刚才那个输入对应的输出是多少？只给计算和结果。", [(2.25, 1e-8)]),
    ("deeptutor", "chat", "继续刚才同一个实验，输入现在改为 4 V，沿用更正后的增益。实际输出是多少？简短说明上限的作用。", [(6.8, 1e-8)]),
    ("deeptutor", "deep_solve", "现在换一道独立的虚构 RC 电路题。用原生解题模式制定并完成步骤，不联网、不访问私人文件、不创建提醒。理想 RC 低通，电容初始电压为 0，输入在 t=0 从 0 跳变至 5 V，R=1 kΩ，C=1 μF。求电压表达式、时间常数、t=2 ms 时电压，核对初值和终值，给出推导。", [(5*(1-math.exp(-2)), .011)]),
    ("qwenpaw", "chat", "更正刚才那道 RC 题：电阻应为 2 kΩ，其他条件不变。沿用同一题，重新给出时间常数和 t=2 ms 的电压，说明为什么不能沿用旧数值。不要修改文件或创建任务。", [(5*(1-math.exp(-1)), .011)]),
    ("deeptutor", "chat", "继续这个 RC 实验。沿用刚才更正后的电阻，输入阶跃仍为 5 V。初始电流为多少 mA，时间常数为多少 ms？不要修改文件或创建任务。", [(2.5, 1e-8), (2, 1e-8)]),
]


def numbers(text):
    return [float(m[0]) for m in re.finditer(r"(?<![\d.])-?\d+(?:\.\d+)?(?![\d.])", text)]


def checked(response):
    response.raise_for_status()
    return response.json()


try:
    with httpx.Client(base_url=origin, headers={"X-Learning-Client": "1"}, trust_env=False, timeout=180) as client:
        account = config["accounts"][0]
        checked(client.post("/api/login", json=account))
        me = checked(client.get("/api/me"))
        report.update(account=me["name"], owner=me["id"], origin=origin)
        conversation = str(uuid4())
        checked(client.post("/api/agent/conversations", json={"id": conversation, "title": "跨引擎连续实验验收"}))
        report["conversation"] = conversation
        for index, (engine, capability, text, expected) in enumerate(cases, 1):
            key = str(uuid4())
            payload = {"id": key, "engine": engine, "capability": capability, "text": text}
            started = time.monotonic()
            submitted = checked(client.post(f"/api/agent/conversations/{conversation}/turns", json=payload))
            ack_ms = round((time.monotonic() - started)*1000)
            duplicate = checked(client.post(f"/api/agent/conversations/{conversation}/turns", json=payload))
            assert duplicate["id"] == submitted["id"] == key
            reader_closed_early = False
            if index == 1:
                with client.stream("GET", f"/api/agent/runs/{key}/events") as stream:
                    stream.raise_for_status()
                    for line in stream.iter_lines():
                        event = json.loads(line)
                        if event.get("event") == "answer":
                            reader_closed_early = True
                            break
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                state = checked(client.get(f"/api/agent/runs/{key}"))
                if state["state"] in ("completed", "failed", "cancelled", "interrupted", "waiting_input"):
                    break
                time.sleep(.4)
            else:
                raise TimeoutError("Real native execution did not complete within the scenario window")
            answer = state["answer"]
            checks = [{"expected": value, "tolerance": tolerance, "found": any(abs(n-value) <= tolerance for n in numbers(answer))} for value, tolerance in expected]
            event_response = client.get(f"/api/agent/runs/{key}/events")
            event_response.raise_for_status()
            (out / f"{run_id}-turn{index}.ndjson").write_text(event_response.text, encoding="utf8")
            events = [json.loads(line) for line in event_response.text.splitlines() if line.strip()]
            tools = sorted({e["data"]["name"] for e in events if e.get("event") == "tool" and e.get("data", {}).get("name")})
            turn = {"index": index, "id": key, "engine": engine, "capability": capability, "input": text, "answer": answer,
                "ackMs": ack_ms, "elapsedMs": round((time.monotonic()-started)*1000), "state": state["state"], "tools": tools,
                "checks": checks, "duplicateReturnedSameRun": True, "readerClosedEarly": reader_closed_early,
                "semanticReview": "pending", "frontendReview": "pending"}
            report["turns"].append(turn)
            file.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
            print(json.dumps({k: turn[k] for k in ("index", "engine", "capability", "state", "ackMs", "tools", "checks")}, ensure_ascii=False), flush=True)
            assert state["state"] == "completed", state.get("error")
            assert all(c["found"] for c in checks), "Expected result missing; semantic review required"
        detail = checked(client.get(f"/api/agent/conversations/{conversation}"))
        assert len([m for m in detail["messages"] if m["role"] == "user"]) == len(cases)
        assert len([m for m in detail["messages"] if m["role"] == "assistant"]) == len(cases)
        report["canonicalMessageCount"] = len(detail["messages"])
        report["status"] = "checks-passed-review-pending"
except Exception as error:
    report["status"] = "failed"
    report["error"] = str(error)
    raise
finally:
    file.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
