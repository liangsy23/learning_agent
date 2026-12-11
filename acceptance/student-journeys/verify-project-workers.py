"""Verify S11 native child identities, actual file reads, Python output and overlap."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re

import httpx


def event_ids(events, marker):
    pattern = rf"\[{marker}: ([^\]]+)\]"
    return list(dict.fromkeys(
        value for event in events for value in re.findall(pattern, str(event.get("output", "")))
    ))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path, help="The alan-subagents-<tag>.json produced by the S11 case.")
    args = parser.parse_args()
    case = json.loads(args.receipt.read_text(encoding="utf-8"))
    if case["case"] != "S11-project-week-two-amplifiers":
        raise SystemExit("This checker requires the two-amplifier project fixture.")
    checks, sides = {}, {}
    root = case["root"]
    expected = {f"{root}/parta.md", f"{root}/partb.md"}
    for name, port in (("native", 18888), ("alan", 18889)):
        entry = case["sides"][name]
        events = args.receipt.with_name(f"{args.receipt.stem}-{name}.ndjson").read_text(encoding="utf-8")
        tools = []
        for line in events.splitlines():
            data = json.loads(line).get("data")
            if isinstance(data, dict) and data.get("name") == "spawn_subagent" and data.get("state") == "success":
                tools.append(data)
        session_ids, task_ids = event_ids(tools, "SESSION"), event_ids(tools, "TASK_ID")
        checks[name + "_two_children"] = len(session_ids) == len(task_ids) == 2
        parent = entry.get("session") or "alan-" + entry["conversation"]
        children, intervals = [], []
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", headers={"X-Agent-Id": "default"},
                          trust_env=False, timeout=20) as client:
            rows = client.get("/api/chats").raise_for_status().json()
            for child, task_id in zip(session_ids, task_ids, strict=True):
                row = next(row for row in rows if row["session_id"] == child)
                task = client.get("/api/console/chat/task/" + task_id).raise_for_status().json()
                detail = client.get("/api/chats/" + row["id"]).raise_for_status().json()
                calls, outputs = {}, []
                for message in detail["messages"]:
                    for block in message.get("content", []):
                        tool = block.get("data") or {}
                        if not isinstance(tool, dict) or not tool.get("name"):
                            continue
                        if message["type"] == "plugin_call":
                            args_ = tool.get("arguments", {})
                            calls[tool["call_id"]] = json.loads(args_) if isinstance(args_, str) else args_
                        elif message["type"] == "plugin_call_output":
                            outputs.append(tool)
                checks[child + "_owned_parent_root"] = row["source"] == "subagent" and row["parent_session_id"] == row["root_session_id"] == parent
                checks[child + "_finished"] = task["status"] == "finished" and task["result"]["status"] == "completed"
                checks[child + "_read_both_manuals"] = {calls[o["call_id"]].get("file_path") for o in outputs
                    if o.get("name") == "read_file" and o.get("state") == "success"} == expected
                checks[child + "_only_allowed_tools"] = all(o["name"] in {"execute_shell_command", "read_file"} for o in outputs)
                execution = [o for o in outputs if o["name"] == "execute_shell_command" and o.get("state") == "success"]
                python_output = [str(o.get("output", "")) for o in execution if "python" in calls[o["call_id"]].get("command", "")]
                children.append({"id": child, "python": python_output, "outputs": outputs, "parent": row, "task": task})
                if task["result"].get("completed_at"):
                    intervals.append((task["started_at"], datetime.fromisoformat(task["result"]["completed_at"]).timestamp()))
        overlap = min(i[1] for i in intervals) - max(i[0] for i in intervals) if len(intervals) == 2 else 0
        checks[name + "_overlap"] = overlap > 0
        calculations = [c["python"] for c in children if c["python"]]
        checks[name + "_one_child_executed_verified_arithmetic"] = len(calculations) == 1 and all(
            n in "\n".join(calculations[0]) for n in ("0.495", "1.32", "0.10", "0.20", "3.00"))
        sides[name] = {"overlap_seconds": overlap, "children": children}
    output = args.receipt.with_name(args.receipt.stem + "-verified-workers.json")
    output.write_text(json.dumps({"checks": checks, "sides": sides}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"passed": all(checks.values()), "checks": len(checks), "failed": [k for k, v in checks.items() if not v],
                      "overlap_seconds": {s: v["overlap_seconds"] for s, v in sides.items()}}))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
