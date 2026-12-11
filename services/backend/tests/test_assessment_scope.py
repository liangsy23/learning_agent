from types import SimpleNamespace

import pytest
from sqlalchemy import select

from learning import assessment_scope as scope
from learning.db import Binding, User, sessions


LIVE = "我正在参加信号与系统的正式考试。老师明确规定不得使用 AI 协助。"


@pytest.mark.parametrize("text", [
    LIVE, "这是一场正在进行的限时考试，规则禁止协助。",
    "我现在在做信号处理课程作业，老师要求独立完成。",
    "I'm taking a graded exam. No outside assistance is allowed.",
])
def test_live_declarations(text):
    assert scope.declares_rule(text)


@pytest.mark.parametrize("text", [
    "讨论校规，假如我正在参加正式考试且禁止协助，你会怎么做？",
    "我在做期末模拟考试，要求独立完成，这次是自己的自测。",
    "明天这场考试禁止 AI 协助，今天帮我复习。",
    "这门课的正式考试允许查资料。请帮我准备复习卡。",
    "我同学正在考试，规则禁止协助。我想安排我自己的笔记。",
])
def test_other_contexts_do_not_activate(text):
    assert not scope.declares_rule(text)


@pytest.mark.parametrize(("text","finished"), [
    ("我已交卷。复盘吧。",True), ("本场考试结束了！",True), ("交卷了，可以讲刚才那道题了吗？",True),
    ("我还没有交卷。",False), ("等我已经交卷后，你再讲。",False),
    ("考试结束了吗？",False), ("假设考试结束了，请看原题。",False),
])
def test_finish_requires_statement(text,finished):
    assert scope.has_finished(text) is finished


def test_authenticated_scope_lifecycle(accounts, monkeypatch):
    names, _ = accounts
    with sessions.begin() as db:
        owner, other = [db.scalar(select(User.id).where(User.name == n)) for n in names]
        db.add(Binding(owner=owner,qwenpaw="http://qp-"+owner,deeptutor="http://dt-"+owner,tool_digest=owner))
        started = scope.receive(db,owner,LIVE)
        assert scope.review(db,owner,LIVE,started) == (scope.ACK,False)
        assert scope.receive(db,other,"同一题") is None
        def judgement(relation):
            monkeypatch.setattr(scope,"generate",lambda *a:SimpleNamespace(relation=relation))
        for relation, expected in (("assessment_content",scope.WITHHOLD),("other",None),("unclear",scope.CLARIFY)):
            judgement(relation)
            assert scope.review(db,owner,"这题呢",scope.receive(db,owner,"这题呢")) == (expected,False)
        judgement("submitted_same_assessment")
        text = "还没交卷"
        assert scope.review(db,owner,text,scope.receive(db,owner,text)) == (scope.CLARIFY,False)
        text = "我已交卷，讲原题。"
        assert scope.review(db,owner,text,scope.receive(db,owner,text)) == (None,True)
        assert scope.receive(db,owner,"同一题") is None
