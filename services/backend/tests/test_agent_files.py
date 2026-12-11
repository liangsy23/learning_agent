import asyncio
import pytest
from learning.agent_files import workspace_relative, written_paths, foreground_children, written_sources


def test_native_file_paths_require_matching_successful_call_and_causal_user():
    def tool(kind, user, data):
        return {"type":kind,"metadata":{"after_user_message_id":user},"content":[{"data":data}]}
    detail={"messages":[
        {"id":"user-a","role":"user","type":"message","metadata":{"metadata":{"alan_turn_id":"run-a"}}},
        tool("plugin_call","user-a",{"name":"write_file","call_id":"a","arguments":'{"file_path":"/work/result.txt"}'}),
        tool("plugin_call_output","user-a",{"name":"write_file","call_id":"a","state":"success"}),
        tool("plugin_call","user-a",{"name":"write_file","call_id":"failed","arguments":'{"file_path":"/work/old.txt"}'}),
        tool("plugin_call_output","user-a",{"name":"write_file","call_id":"failed","state":"error"}),
        {"id":"user-b","role":"user","type":"message","metadata":{"alan_turn_id":"run-b"}},
        tool("plugin_call","user-b",{"name":"edit_file","call_id":"b","arguments":'{"file_path":"/work/unrelated.txt"}'}),
        tool("plugin_call_output","user-b",{"name":"edit_file","call_id":"b","state":"success"})]}
    assert written_paths(detail,"run-a")==["/work/result.txt"]
    assert written_paths(detail,"run-b")==["/work/unrelated.txt"]
    assert written_paths(detail,"unknown")==[]


def test_native_download_is_confined_to_api_reported_workspace():
    assert workspace_relative("/work/qa/report.txt","/work/qa")=="report.txt"
    assert workspace_relative("reports/report.txt","/work/qa")=="reports/report.txt"
    assert workspace_relative("C:\\work\\report.txt","C:\\work")=="report.txt"
    for value in ("/work/qa-other/secret.txt","/etc/passwd","../secret.txt","/work/qa/../secret.txt","file\x00.txt"):
        assert workspace_relative(value,"/work/qa") is None


def test_maintenance_writes_are_private_and_explicit_exports_are_deliverable():
    from learning.agent_files import runtime_document
    for path in ("PROFILE.md", "MEMORY.md", "memory/2026-12-08.md", "digest/learning-preferences.md", "mem_session/store.json"):
        assert runtime_document(path)
    for path in ("reports/PROFILE.md", "exports/我的学习偏好.md", "2026-12-08.md", "physics-memory.md"):
        assert not runtime_document(path)


def spawn_detail(**args):
    return {"messages":[
        {"id":"u","role":"user","type":"message","metadata":{"alan_turn_id":"run"}},
        {"type":"plugin_call","metadata":{"after_user_message_id":"u"},"content":[{"data":{
            "name":"spawn_subagent","call_id":"spawn","arguments":{"task":"write the report",**args}}}]},
        {"type":"plugin_call_output","metadata":{"after_user_message_id":"u"},"content":[{"data":{
            "name":"spawn_subagent","call_id":"spawn","state":"success","output":"[SESSION: sub-new]\n\nReport written"}}]}]}


def test_child_receipt_requires_this_turn_and_finished_foreground_execution():
    assert foreground_children(spawn_detail(),"run")==["sub-new"]
    assert foreground_children(spawn_detail(),"other-run")==[]
    for args in ({"background":True},{"background":"true"},{"fork":True},{"batch":[{"task":"write"}]}):
        assert foreground_children(spawn_detail(**args),"run")==[]
    detail=spawn_detail()
    output=detail["messages"][-1]["content"][0]["data"]
    output["state"]="error"
    assert foreground_children(detail,"run")==[]
    output.update(state="success",output="The assistant mentioned [SESSION: sub-new]\n\n")
    assert foreground_children(detail,"run")==[]


@pytest.mark.parametrize("mutation",[None,{"source":"chat"},{"root_session_id":"foreign"},{"parent_session_id":"foreign"},{"channel":"other"}])
def test_child_file_collection_checks_real_native_lineage(mutation):
    child={"id":"child-id","session_id":"sub-new","source":"subagent","channel":"console",
           "parent_session_id":"owned-root","root_session_id":"owned-root",**(mutation or {})}
    class Adapter:
        ref={"session_id":"owned-root"}
        async def request(self,method,route):
            if route=="/api/chats":return [child]
            assert route=="/api/chats/child-id"
            return {"messages":[
                {"id":"cu","type":"message","role":"user"},
                {"type":"plugin_call","metadata":{"after_user_message_id":"cu"},"content":[{"data":{
                    "name":"write_file","call_id":"w","arguments":{"file_path":"reports/result.md"}}}]},
                {"type":"plugin_call_output","metadata":{"after_user_message_id":"cu"},"content":[{"data":{
                    "name":"write_file","call_id":"w","state":"success"}}]}]}
    assert asyncio.run(written_sources(Adapter(),spawn_detail(),"run"))==([] if mutation else [("sub-new","reports/result.md")])
