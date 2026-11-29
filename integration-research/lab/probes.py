from datetime import datetime, timedelta, timezone
import time


def native_timer(api):
    # Internal timer signal. Notifications to learners use the business outbox.
    at = (datetime.now(timezone.utc) + timedelta(seconds=4)).isoformat()
    spec = {
        "name": "lesson-L08-ready",
        "schedule": {"type": "once", "run_at": at},
        "task_type": "text",
        "text": "L08: internal timer fired",
        "dispatch": {
            "type": "channel",
            "channel": "console",
            "target": {"user_id": "scheduler", "session_id": "clock-L08"},
        },
    }
    job = api.api_request("POST", "/api/cron/jobs", json=spec).json()["id"]
    for _ in range(100):
        rows = api.api_request("GET", f"/api/cron/jobs/{job}/history").json()
        if rows:
            assert (
                len(rows) == 1
                and rows[0]["trigger"] == "scheduled"
                and rows[0]["status"] == "success"
            ), rows
            return job, rows[0]
        time.sleep(0.2)
    raise TimeoutError("Native scheduled trigger")


def transport(http, route, c):
    body = {
        "user_id": "A",
        "session_id": "stream-check",
        "input": [
            {
                "role": "user",
                "type": "message",
                "content": [{"type": "text", "text": "查询学习证据"}],
            }
        ],
    }
    stream = c["dt"] + "/lab/stream" if route == "A" else c["qp"] + "/api/console/chat"
    with http.stream("POST", stream, json=body, headers=c["hdr"]) as response:
        response.raise_for_status()
        events = [line for line in response.iter_lines() if line.startswith("data:")]
    assert len(events) > 1 and "00:12:40" in "".join(events)
    body["session_id"] = "cancel-check"
    body["input"][0]["content"][0]["text"] = "DELAY_CANCEL"
    submit = (
        c["dt"] + "/lab/preview" if route == "A" else c["qp"] + "/api/console/chat/task"
    )
    response = http.post(submit, json=body, headers=c["hdr"])
    response.raise_for_status()
    task = response.json()["task_id"]
    assert c["delay"].wait(12), "Mock has not started cancellable turn"
    stop = c["dt"] + "/lab/stop" if route == "A" else c["qp"] + "/api/console/chat/stop"
    result = http.post(stop, params={"chat_id": "cancel-check"}, headers=c["hdr"])
    result.raise_for_status()
    assert result.json()["stopped"], result.text
    for _ in range(50):
        state = http.get(c["qp"] + "/api/console/chat/task/" + task).json()
        if state["status"] == "finished":
            break
        time.sleep(0.2)
    assert state["status"] == "finished", state
    return {
        "sse_events": len(events),
        "stopped": True,
        "cancel_terminal": state["result"].get("status"),
        "cancel_error": state["result"].get("error"),
    }
