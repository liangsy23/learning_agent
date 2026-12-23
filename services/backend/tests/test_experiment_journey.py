from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select, update

from learning import experiment_catalog as catalog, personal_teaching, attempt_evidence, study
from learning.agent_store import now_ms
from learning.db import Asset, sessions
from learning.experiment_schema import attempts
from learning.workspace_schema import activities
from test_attempt_evidence import student, history_client  # noqa:F401
from test_experiment_delivery import actor, issue, uid, ECHO, ROOT, feed  # noqa:F401


class Lab:
    def __init__(self, client, item):
        self.client, self.path = client, ROOT + "/" + item.id
        self.view = client.get(self.path).raise_for_status().json()

    def post(self, kind, values=None, status=200, **extra):
        r = self.client.post(
            self.path,
            json=dict(
                kind=kind, request_id=uid(), revision=self.view["revision"], values=values or {}, **extra
            ),
        )
        assert r.status_code == status, r.text[:300]
        if status == 200:
            self.view = r.json()
            return self.view


def test_separated_first_try_transfer_and_return(actor, history_client, client, accounts):
    s = actor
    item = issue(s)
    a = Lab(history_client, item)
    assert a.view["state"] == "offered" and "observation" not in a.view
    assert history_client.get(ROOT).json() == {"items": []}
    a.post("later")
    assert a.view["state"] == "later" and not history_client.get(ROOT).json()["items"]
    a.post("start")
    assert set(a.view["parameters"]) == {"r", "x"}
    assert not set(a.view) & {"observation", "prediction", "trial", "basis_formula", "evaluation", "hint"}
    a.post("simulate", dict(r=30, x=40, xs=-40), 409)
    a.post("transfer", status=409)
    a.post("grade", dict(match=False, direction="negative"), 409)
    a.post("predict", dict(match=False, direction="negative", correct=True), 422)
    a.post("predict", dict(match=False, direction="negative"), 422, score=100)
    a.post("hint")
    assert a.view["hint"]
    a.post("predict", dict(match=False, direction="negative"), assistance="none")
    assert a.view["state"] == "lab" and a.view["prediction"]["assistance"] == "hint"
    assert a.view["observation"]["before"] and a.view["basis_formula"]
    a.post("predict", dict(match=True, direction="positive"), 409)
    a.post("simulate", dict(r=30, x=40, xs=-40))
    assert abs(a.view["observation"]["after"]["swr"] - 5 / 3) < 1e-10
    a.post("simulate", dict(r=50, x=40, xs=-40))
    assert a.view["observation"]["after"]["matched"]
    a.post("simulate", dict(r=50, x=40, xs=-40, z0=75), 422)
    a.post("keep")
    assert a.view["kept"] and history_client.get(ROOT).json()["items"][0]["opportunity_id"] == item.id
    assert not set(feed(s, item.conversation_id)["data"]["opportunity"]) & {
        "trial",
        "observation",
        "progress",
    }
    a.post("transfer")
    trial = a.view["trial"]
    assert trial not in (a.view["parameters"], dict(r=50, x=40), dict(r=30, x=40))
    assert not set(a.view) & {"observation", "evaluation", "basis_formula", "hint"}
    a.post("simulate", dict(r=trial["r"], x=trial["x"], xs=-trial["x"]), 409)
    body = dict(
        kind="grade",
        request_id=uid(),
        revision=a.view["revision"],
        assistance="none",
        values={"direction": "positive" if trial["x"] < 0 else "negative", "match": trial["r"] != 50},
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(lambda _: history_client.post(a.path, json=body).raise_for_status().json(), range(2))
        )
    assert results[0] == results[1]
    result = results[0]
    assert [r["correct"] for r in result["evaluation"]] == [True, False]
    assert result["state"] == "done"
    assert history_client.post(a.path, json=dict(body, reason="改答案")).status_code == 409
    assert history_client.post(a.path, json=dict(body, request_id=uid())).status_code == 409
    with sessions() as db:
        records = attempt_evidence.evidence_for(db, s["owner"])
        assessed = [r for r in records if r["kind"] == "experiment"]
        assert {r["skill_id"]: r["correct"] for r in assessed} == {
            "impedance.cancel": True,
            "impedance.match": False,
        }
        assert len(assessed) == 2 and all(r["state"] == "independent" for r in assessed)
        assert not any("设计网络" in r["label"] for r in assessed)
        rows = db.scalars(select(attempts.c.kind).where(attempts.c.opportunity_id == item.id)).all()
        assert rows.count("grade") == rows.count("predict") == 1 and rows.count("simulate") == 2
    b = Lab(history_client, item)
    assert b.view["evaluation"] == result["evaluation"]
    b.post("revisit")
    assert b.view["revisits"] == 1
    b.post("forget")
    assert not history_client.get(ROOT).json()["items"]
    client.post("/api/login", json=dict(name=accounts[0][1], password=accounts[1])).raise_for_status()
    assert client.get(b.path).status_code == 404
    assert client.post(b.path, json=body).status_code == 404
    assert not client.get(ROOT).json()["items"]


def test_measured_data_is_separate_and_scoped(actor, history_client):
    s, c = actor, history_client
    item = issue(s, ECHO)
    assert item.template == "echo"
    a = Lab(c, item)

    def upload(course):
        return (
            c.post(
                "/api/files",
                params=dict(name="波形记录.csv", course_id=course),
                content=b"time_us,volts\n0,1.00\n0.7,\n0.4,0.12\n1.0,0.4\n",
            )
            .raise_for_status()
            .json()["id"]
        )

    asset = upload(s["current"])
    other = upload(s["other"])
    assert c.get(a.path + "/csv/" + asset).status_code == 409
    a.post("start")
    a.post("predict", {"meters": None})
    assert a.view["observation"]["samples"]
    assert c.get(a.path + "/csv/" + other).status_code == 404
    view = c.get(a.path + "/csv/" + asset).raise_for_status().json()
    assert view["source"] == "file"
    table = view["audit"]["table"]
    assert [r["values"][0] for r in table["rows"]] == ["0", "0.7", "0.4", "1.0"]
    assert table["rows"][1]["values"][1] == "" and table["rows"][1]["line"] == 3
    assert "缺测" in str(view) and "没有递增" in str(view)
    with sessions.begin() as db:
        db.execute(update(Asset).where(Asset.id == asset).values(course_id=s["other"]))
    assert c.get(a.path + "/csv/" + asset).status_code == 404
    a.post("simulate", dict(position=80))
    issued = a.view["observation"]
    assert issued["position"] == 80 and "estimate" not in issued
    a.post("simulate", dict(position=80, emit=0, echo=issued["delay_us"]))
    assert abs(a.view["observation"]["estimate"] - 80) < 1e-6
    a.post("transfer")
    trial = a.view["trial"]
    assert "condition" not in trial and trial["scenario"] in catalog.CONDITIONS.values()
    assert c.get(a.path + "/csv/" + asset).status_code == 409
    a.post("hint")
    a.post(
        "grade", {"meters": trial["speed"] * trial["delay_us"] / 2e6, "missing": "time"}, assistance="none"
    )
    assert a.view["evaluation"][0]["correct"]
    with sessions() as db:
        records = [r for r in attempt_evidence.evidence_for(db, s["owner"]) if r["kind"] == "experiment"]
        assert len(records) == 2 and {r["skill_id"] for r in records} == {"echo.distance", "echo.conditions"}
        assert all(r["state"] == "assisted" for r in records)


def test_next_teaching_decision_consumes_only_measured_skill(actor, history_client):
    s = actor
    item = issue(s)
    a = Lab(history_client, item)

    def request(text):
        return dict(
            owner=s["owner"],
            text=text,
            engine="qwenpaw",
            capability="chat",
            payload=dict(source=a.view["source"]),
            created=now_ms() + 5,
        )

    def choose(text):
        with sessions() as db:
            return personal_teaching.decide(db, request(text))

    current = "怎么做才能判断端口是否匹配？"
    with sessions.begin() as db:
        key = uid()
        db.execute(
            activities.insert().values(
                id=key,
                owner=s["owner"],
                kind="quiz",
                created=now_ms() - 2000,
                source=a.view["source"],
                product=dict(
                    question="负载12+j4 Ω，判断是否匹配？",
                    options=["不匹配", "匹配"],
                    correct=0,
                    explanation="实部也要核对。",
                ),
            )
        )
        study.submit(db, study.owned(db, s["owner"], key, True), study.Answer(choice=0, assistance="none"))
    assert choose(current)["stage"] == "probe"
    a.post("start")
    a.post("predict", dict(direction="positive", match=True), assistance="guess")
    a.post("transfer")
    trial = a.view["trial"]
    a.post(
        "grade",
        dict(direction="positive" if trial["x"] > 0 else "negative", match=trial["r"] == 50),
        assistance="none",
        reason="核对实部",
    )
    new = choose(current)
    assert new["stage"] == "skip"
    assert new["records"][0]["reason"] == "核对实部"
    assert choose("怎么做串联电抗补偿？")["stage"] == "probe"
    key = new["records"][0]["id"]
    history_client.patch(
        "/api/assistant/evidence/" + key, json={"kind": "disputed", "revision": 0}
    ).raise_for_status()
    assert choose(current)["stage"] == "probe"
