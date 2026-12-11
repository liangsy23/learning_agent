import asyncio
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select, update

from learning import agent_files, agent_recall, agent_store as store, agent_worker, transfer_review
from learning.agent_schema import events, messages, native_sessions, runs
from learning.db import Binding, User, sessions


def test_review_only_replaces_exact_unambiguous_passages():
    draft = "热阻是热导。τ = 30 s。多个支路一定有多个时间常数。"
    first = {"original": "热阻是热导。", "replacement": "热阻是热导的倒数。"}
    last = {"original": "多个支路一定有多个时间常数。", "replacement": ""}
    apply = lambda changes, text=draft: transfer_review.Review(corrections=changes).apply(text)
    assert apply([last, first]) == "热阻是热导的倒数。τ = 30 s。"
    assert apply([]) == draft
    with pytest.raises(ValueError, match="one location"):
        apply([first], draft + first["original"])
    with pytest.raises(ValueError, match="overlap"):
        apply([first, {**last, "original": "热导。τ = 30 s。"}])


def test_review_retries_invalid_model_output_without_reusing_session(monkeypatch):
    calls = []

    def native(_, owner, session, prompt, schema, trigger, *, session_thinking=None):
        calls.append(session)
        assert session.startswith("alan-internal-transfer-review-") and session_thinking == "off"
        if len(calls) == 1:
            return schema.model_validate_json("<tool call markup>")
        assert "没有通过 JSON 校验" in prompt
        return schema(corrections=[])

    monkeypatch.setattr(transfer_review, "generate", native)
    assert transfer_review.audit("http://qwenpaw", "student", "核对", {}).corrections == []
    assert len(set(calls)) == 2


@pytest.mark.parametrize("result", ["revised", "unavailable", "cancelled"])
def test_transfer_draft_is_not_public_and_next_turn_reads_correction(accounts, monkeypatch, result):
    draft = "未核对旧说法：2 K/W 是每 1 K 的热流。"
    corrected = "热阻 R = ΔT / P = 2 K/W。"
    origin = "http://qwenpaw-transfer-test-" + uuid4().hex

    class Native:
        def __init__(self, ref):
            self.ref = ref

        async def stream(self, *args):
            yield {"kind": "answer", "data": {"text": draft}}
            yield {"kind": "terminal", "data": {"answer": draft, "state": "completed"}}

        async def detail(self):
            return {}

        async def close(self):
            pass

    async def no_files(*args):
        return []

    async def no_recall(*args, **kwargs):
        return None

    cid, key, lease = (str(uuid4()) for _ in range(3))
    with sessions.begin() as db:
        owner = db.scalar(select(User.id).where(User.name == accounts[0][0]))
        db.add(Binding(owner=owner, qwenpaw=origin, deeptutor=origin, tool_digest=uuid4().hex))
        db.flush()
        store.create_conversation(db, owner, cid, "学习迁移复测")
        store.enqueue(db, owner, cid, key, "拿本人做过的一题说明热流对应哪个量。", "qwenpaw", "chat", {})
        db.execute(update(runs).where(runs.c.id == key).values(lease=lease, state="running"))

    def review(url, learner, question, material, practice, earlier, candidate):
        assert url == origin and learner == owner and candidate == draft
        assert practice["mode"] == "transfer"
        with sessions.begin() as db:
            progress = db.execute(select(events.c.kind, events.c.data).where(events.c.run_id == key)).all()
            assert not any(kind == "answer" or draft in str(data) for kind, data in progress)
            if result == "cancelled":
                db.execute(update(runs).where(runs.c.id == key).values(cancel_requested=True))
        if result == "unavailable":
            raise httpx.ReadTimeout("test reviewer timeout")
        return corrected

    monkeypatch.setattr(agent_worker, "QwenPaw", Native)
    monkeypatch.setattr(agent_recall, "recall", no_recall)
    monkeypatch.setattr(agent_recall, "synchronize", no_recall)
    monkeypatch.setattr(agent_files, "capture_files", no_files)
    monkeypatch.setattr(transfer_review, "review_transfer", review)
    asyncio.run(agent_worker.execute(key, lease))
    with sessions() as db:
        final = db.execute(select(runs).where(runs.c.id == key)).mappings().one()
        reply = db.execute(select(messages).where(messages.c.run_id == key, messages.c.role == "assistant")).mappings().first()
        feed = db.scalars(select(events.c.data).where(events.c.run_id == key)).all()
        assert draft not in str(feed)
        if result == "revised":
            assert final.state == "completed" and final.answer == reply.text == corrected
            assert reply.data["transfer_reviewed"]
            ref = db.execute(select(native_sessions).where(native_sessions.c.id == final.native_ref)).mappings().one()
        else:
            assert final.state == ("cancelled" if result == "cancelled" else "failed")
            assert not final.answer and reply is None
            return
    next_run = {**dict(final), "id": str(uuid4()), "text": "按刚才的实际解释继续。", "payload": {}}
    assert corrected in agent_worker.prompt_for(next_run, ref)
