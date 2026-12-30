"""Boundaries of the course review and cross-term source cards."""
from types import SimpleNamespace
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest

from learning import semester as s, study_comparison as pair
from learning.agent_api import TurnInput


def test_plain_lecture_does_not_become_exam_guidance():
    # A lecture with no exam information, a model trying to label it as such,
    # a distant question and an unrelated note. Exact wording must survive.
    text = "设现在有两个等概率的符号。先写信源熵的定义，再分别代入两个符号的概率。"
    row = SimpleNamespace(id="r", starts=1700000000, status="ready",
                          segments=[{"text": text, "start_ms": 1525000}], evidence=[])
    fake = SimpleNamespace(execute=lambda *_: SimpleNamespace(
        mappings=lambda: SimpleNamespace(all=lambda: [row])))
    plan = dict(course="信息论", course_id="info", term="本学期", gaps=[], coverage=[])
    corpus = s.Corpus(fake, "owner", plan, 1800000000000, ZoneInfo("Asia/Shanghai"))
    corpus.lectures()
    assert [x["kind"] for x in corpus.items] == ["课堂摘录"]
    corpus.add("我的提问", "给定条件后为什么熵不会变大？", "9 月 21 日", conversation_id="old", message_id="question")
    corpus.items[-1]["repeat"] = 3
    corpus.add("个人笔记", "互信息", "早期笔记", note_id="n")
    outline = s.Outline(exam=[0,1,1,2,3,9], chapters=[{
        "name":"第一章 熵", "refs":[1,1,0,99], "focus":"等概率符号的熵", "suggestion":"这章你不会，期末必考。"}])
    note, links, names = s.compile_note(plan, str(uuid4()), corpus.items, outline)
    assert "没有核实到明确的考试要求" in note and "必考" not in note and "这章你不会" not in note
    assert "给定条件后" in note and "3 次" in note and "早期笔记" in note and names == ["第一章 熵"]
    assert len(links) == 3 and links[0]["source"]["start_ms"] == 1525000
    assert all(note.count("#alan-" + link["id"] + ")") == 1 for link in links)


def test_no_implicit_writes_or_reuse_of_a_course_decision(monkeypatch):
    catalog={"info": dict(term="本学期", course="信息论与编码基础B", current=True)}
    monkeypatch.setattr(s,"settings",lambda *_:SimpleNamespace(timezone="Asia/Shanghai"))
    monkeypatch.setattr(s,"course_map",lambda *_:catalog)
    monkeypatch.setattr(s,"restricted",lambda *_:False)
    db=SimpleNamespace(scalar=lambda *_:None)
    def plan(text):
        return s.route(db, "owner", uuid4(), TurnInput(id=uuid4(),text=text))
    assert plan("怎么写一份复习提纲？") is None
    assert plan("帮我整理复习提纲。")["state"]=="clarify"
    assert not plan("按信息论整理期末复习提纲，先不要存到笔记里。")["save"]
    assert plan("给信息论做复习提纲，保存到课程笔记。")["save"]
    assert plan("只看这一页，做一页复习提纲。") is None


def test_compared_pair_is_rechecked_when_reopened(monkeypatch):
    owner="test"
    item={"data":{"comparison":{"note_id":"mine","asset_id":"new","image_id":"foreign","subject":"internal"},
                  "context":{"workspace":{"target":{"id":"new","page":2},"title":"课件"},"source":{}}}}
    monkeypatch.setattr(pair, "restricted", lambda *_:False)
    rows=iter([["mine"],[],[],[]])
    db=SimpleNamespace(scalars=lambda q:next(rows))
    pair.project(db,owner,[item])
    assert item["data"]["comparison"]["page"]==2
    assert not {"image_id","subject"} & set(item["data"]["comparison"])
    pair.project(db,owner,[item])
    assert "comparison" not in item["data"]


@pytest.mark.parametrize("text,ok",[("我记得以前写法不一样，是我记错了吗？",True),
                                    ("这次不用看我以前的笔记，只解释本页。",False)])
def test_comparison_needs_permission_and_new_selection(text,ok):
    cmd=SimpleNamespace(text=text,engine="qwenpaw",capability="chat",attachment_ids=[],
        knowledge_ids=[],note_id=None,method_state=None,line_state=None,method=None,
        config={},workspace_ref="current",quoted_message_id=None)
    assert bool(pair.intent(None,"chat",cmd))==ok
    cmd.workspace_ref=None
    assert pair.intent(None,"chat",cmd) is None
