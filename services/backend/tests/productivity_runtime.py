"""Opt-in native integration using one new test-only QwenPaw and DeepTutor pair.

The dedicated runtime has its local study plugin and provider configured by
the operator. No callback ticket or API credential is supplied by this script.
"""

import argparse
import json
import os
import secrets
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from productivity_boundary import logged_in, turn
from productivity_fixture import build_course, require_lab, seed_student
from sqlalchemy import select

from learning.auth import hasher
from learning.db import Binding, User, sessions


def create_student(root, owner, agent, tutor):
    if root.resolve().is_relative_to(Path(__file__).resolve().parents[3]):
        raise SystemExit("Use a new private data directory outside the checkout.")
    root.mkdir(exist_ok=False, parents=True, mode=0o700)
    name = "demo-native-" + uuid4().hex[:8]
    password = secrets.token_urlsafe(24)
    (root / "password").write_text(password)
    with sessions.begin() as db:
        if db.get(User, owner) or db.scalar(
            select(Binding.owner).where((Binding.qwenpaw == agent) | (Binding.deeptutor == tutor))
        ):
            raise SystemExit("Use separate unused test services and an unused demo UUID.")
        db.add(User(id=owner, name=name, password_hash=hasher.hash(password)))
    with httpx.Client(
        base_url=os.environ["TEST_BACKEND"], headers={"X-Learning-Client": "1"}, trust_env=False, timeout=60
    ) as client:
        record = seed_student(client, name, password, "independent", build_course())
    assert record["owner"] == owner
    with sessions.begin() as db:
        # No shell tools or callback permissions are needed for a structured transformation.
        db.add(
            Binding(
                owner=owner,
                qwenpaw=agent,
                deeptutor=tutor,
                tool_digest=sha256(secrets.token_bytes(32)).hexdigest(),
            )
        )
    student = dict(record, name=name)
    (root / "student.json").write_text(json.dumps(student))
    return student


def practice(api, s):
    course = "classroom/lessons/" + s["lesson"]
    sources = [
        {"role": role, "material_id": s["files"][role], "file_revision": s["files"][role]}
        for role in ("primary", "slides", "supplement", "homework")
    ]
    api.put(course + "/reading", json={"revision": 0, "sources": sources}).raise_for_status()
    mark = str(uuid4())
    asset = s["files"]["slides"]
    api.put(
        course + "/marks",
        json={
            "mark_id": mark,
            "recording_id": s["recording"],
            "offset_ms": 59500,
            "material_id": asset,
            "file_revision": asset,
            "page": 13,
        },
    ).raise_for_status()
    path = "classroom/marks/" + mark
    route = api.post(path + "/route", json={}).raise_for_status().json()
    check = next(a for a in route["practice"] if a["action"] == "read")
    body = {
        "kind": "quiz",
        "version": route["version"],
        "request_id": str(uuid4()),
        "action": "read",
        "link_id": check["link_id"],
    }
    result = api.post(path + "/action", json=body, timeout=125).raise_for_status().json()
    again = api.post(path + "/action", json=body).raise_for_status().json()
    assert result == again
    quiz = api.get("workspace/activities/" + result["activity_id"]).raise_for_status().json()
    assert quiz["source"]["asset_id"] == s["files"]["homework"] and quiz["source"]["page"] == 2
    product = quiz["product"]
    assert "correct" not in product and "explanation" not in product
    assert len(product["options"]) in (3, 4) and any(
        t in product["question"] for t in ("电抗", "阻抗", "圆图")
    )
    print(
        "PASS native quiz via Backend -> QwenPaw -> model, one activity,",
        len(product["options"]),
        "options, key hidden, assignment page 2",
    )


def experiment(api, s):
    from learning import experiment_catalog, experiment_worker
    from learning.experiment_schema import opportunities

    if os.getenv("LEARNING_EXPERIMENT_MODEL", "").lower() != "true":
        raise RuntimeError("Enable the optional experiment model for this test process")
    api.put("advice/settings", json={"quiet_from": 0, "quiet_to": 0}).raise_for_status()
    _, reply = turn(api, s, "这道题已经做完，我想自己验证串联电抗是不是就能匹配。")
    pending = reply["data"]["opportunity"]
    assert pending["state"] == "pending" and pending["message_id"] == reply["id"]
    key = pending["opportunity_id"]
    assert experiment_worker.run_once(key)
    with sessions() as db:
        item = (
            db.execute(
                select(opportunities).where(opportunities.c.owner == s["owner"], opportunities.c.id == key)
            )
            .mappings()
            .one()
        )
    assert item.state == "offered" and item.template == "impedance"
    assert item.plan["origin"] == "model", "Rule fallback does not verify the model"
    assert experiment_catalog.preflight(item.template, item.plan["parameters"])
    view = api.get("agent/opportunities/" + key).raise_for_status().json()
    assert view["state"] == "offered" and view["focus"] == item.plan["focus"]
    assert not set(view) & {"parameters", "trial", "evaluation", "observation"}
    print("PASS native asynchronous experiment, model-selected validated parameters, prediction hidden")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--subject-file", type=Path, required=True)
    parser.add_argument("--agent-port", type=int, default=15506)
    parser.add_argument("--reader-port", type=int, default=15507)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--teaching", action="store_true")
    mode.add_argument("--experiment", action="store_true")
    args = parser.parse_args()
    require_lab()
    if not __debug__ or os.getenv("ALAN_LIVE_SYNTHETIC") != "1":
        raise RuntimeError("Enable the explicit live synthetic test")
    owner = str(UUID(args.subject_file.read_text().strip()))
    agent, tutor = [f"http://127.0.0.1:{port}" for port in (args.agent_port, args.reader_port)]
    assert agent != tutor
    data = args.data / "student.json"
    if data.is_file():
        s = json.loads(data.read_text())
        with sessions() as db:
            binding = db.get(Binding, owner)
            assert binding and (binding.qwenpaw, binding.deeptutor) == (agent, tutor)
            user = db.get(User, owner)
            assert s["owner"] == owner and user.name == s["name"] and user.name.startswith("demo-native-")
    else:
        s = create_student(args.data, owner, agent, tutor)
    with logged_in(args.data, s) as api:
        if args.experiment:
            experiment(api, s)
        elif args.teaching:
            _, msg = turn(api, s)
            view = api.get("agent/teaching/" + msg["run_id"]).raise_for_status().json()
            assert view["stage"] == "skip" and len(view["records"]) == 2 and "opportunity" not in msg["data"]
            print("PASS native agent, review and evidence-based start, no extra card")
        else:
            practice(api, s)


if __name__ == "__main__":
    main()
