"""Full report loading must be owned, unambiguous, and preserve native imports."""
from uuid import uuid4
from sqlalchemy import select
from learning.db import User, sessions
from learning.agent_store import create_conversation, append_message
from learning.agent_context import report_catalog, prepare_report


def test_report_context_ownership_ambiguity_and_explicit_reading(accounts):
    names,_=accounts
    with sessions.begin() as db:
        owner=db.scalar(select(User.id).where(User.name==names[0]))
        other=db.scalar(select(User.id).where(User.name==names[1]))
        cid=str(uuid4());create_conversation(db,owner,cid,'报告上下文验收')
        first=str(uuid4());body='# 完整实验\n\n开头\n\n'+'中间材料。'*4000+'\n\n最后：先补偿探头，再交叉核验，最后标定元件。'
        # Imported products need not have 阿蓝's capability field.
        data={'engine':'deeptutor','products':[{'research_report':{'partial':False}}]}
        append_message(db,cid,first,'assistant',body,data)
        run={'owner':owner,'conversation_id':cid,'text':'请完整阅读这份研究报告，最后建议是什么？'}
        result=prepare_report(db,run)
        assert result['complete'] and result['message_id']==first
        assert result['markdown'].endswith('最后：先补偿探头，再交叉核验，最后标定元件。')
        assert len(result['markdown'])>12000
        assert report_catalog(db,cid)[0]['message_id']==first
        assert prepare_report(db,{**run,'owner':other}) is None
        assert prepare_report(db,{**run,'text':'你好'}) is None
        append_message(db,cid,str(uuid4()),'assistant','# 另一份报告\n内容',data)
        assert prepare_report(db,run) is None
