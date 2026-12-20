"""Structured activities must scope tools per request, never toggle the agent."""
import json
from contextlib import contextmanager
from pydantic import BaseModel
from learning import runtime_json


def test_structured_generation_keeps_its_native_tool_deny_all_scope(monkeypatch):
    seen=[]
    class Result(BaseModel):answer:str
    class Response:
        def raise_for_status(self):pass
        def iter_lines(self):
            yield 'data: '+json.dumps({'status':'completed','output':[{'type':'message','role':'assistant','content':[{'type':'text','text':'{"answer":"3.2 V"}'}]}]})
    class Native:
        def __init__(self,*args,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        @contextmanager
        def stream(self,method,path,*,json):
            assert method=='POST' and path=='/api/console/chat'
            seen.append(json);yield Response()
        def get(self,*args,**kwargs):raise AssertionError('No global tool-state gate')
        def put(self,*args,**kwargs):raise AssertionError('Do not toggle interactive tools')
    monkeypatch.setattr(runtime_json.httpx,'Client',Native)
    result=runtime_json.generate('http://native','owner','study-1','prepared evidence',Result,'workspace')
    assert result.answer=='3.2 V'
    assert seen[0]['request_context']=={'source':'workspace','subagent_allowed_tools':[],'subagent_skills':[]}
    assert seen[0]['user_id']=='owner' and seen[0]['session_id']=='study-1'
    image = {"type": "image", "image_url": "data:image/png;base64,dGVzdA=="}
    runtime_json.generate('http://native','owner','study-2','photo',Result,'workspace',images=[image])
    assert seen[1]['input'][0]['content'] == [{'type':'text','text':'photo'},image]
    assert seen[1]['request_context']==seen[0]['request_context']
