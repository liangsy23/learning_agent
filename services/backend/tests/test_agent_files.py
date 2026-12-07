from learning.agent_files import workspace_relative, written_paths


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
