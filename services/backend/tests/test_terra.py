import pytest
from fastapi import HTTPException
from learning import terra, terra_gateway as gateway


def test_gateway_owner_and_destination(monkeypatch,tmp_path):
    token = tmp_path/"token"
    token.write_text("a"*64)
    monkeypatch.setenv("ALAN_TERRA_USERS", "a,b")
    monkeypatch.setenv("ALAN_TERRA_TOKEN_FILE", str(token))
    monkeypatch.setenv("ALAN_TERRA_BASE_URL","http://172.19.0.1:18562/v1")
    assert terra.target("c") is None
    assert terra.target("a")[1] == "gpt-6.1-terra"
    for persona, task in (("exam-author", "exam"), ("study-check", "study-check"),
                          ("transfer-review", "transfer-review")):
        session = "alan-internal-" + task + "-123"
        assert terra.enabled(terra.structured_owner(persona + "-a", session))
        assert not terra.enabled(terra.structured_owner(persona + "-c", session))
        assert not terra.enabled(terra.structured_owner(persona + "-a", "other"))
    assert terra.structured_owner("a", "other") == "a"
    for url in ("http://example.org:1234/", "http://user@127.0.0.1:8000", "http://127.0.0.1:8000/other"):
        monkeypatch.setenv("ALAN_TERRA_BASE_URL", url)
        with pytest.raises(HTTPException):
            terra.target("a")


def test_compatibility_and_native_tools():
    body = gateway.chat_request({"model":terra.MODEL,"temperature":0,"max_tokens":1024,
            "messages":[{"role":"user","content":[{"type":"image_url","image_url":{"url":"data:image/jpeg;base64,dGVzdA=="}}]}],
            "response_format":{"type":"json_object"}})
    assert not body["store"] and body["text"]["format"]["type"] == "json_object"
    assert body["input"][0]["content"][0]["type"] == "input_image"
    assert "max_tokens" not in body
    native = gateway.normalize({"model":terra.MODEL,"stream":True,"tools":[{"type":"function","name":"find_page"}],
                                "reasoning":{"effort":"high"},"store":True})
    assert native["stream"] and native["tools"][0]["name"] == "find_page" and not native["store"]
    with pytest.raises(HTTPException):
        gateway.normalize({"model":"unsupported"})
    with pytest.raises(HTTPException):
        gateway.chat_result({"status":"incomplete","output":[]})


def test_search_preserves_real_source_urls_only():
    result = {"output": [
        {"type":"web_search_call", "status":"completed", "action":{"sources":[
            {"url":"https://example.org/doc"}, {"url":"javascript:bad"},
            {"url":"https://example.org/doc"}, {"url":"https://example.net/other"}
        ]}},
        {"type":"message","content":[{"type":"output_text","annotations":[
            {"type":"url_citation","title":"Made up","url":"https://unknown.invalid/"},
            {"type":"url_citation","title":"Lecture","url":"https://example.org/doc"}
        ]}]}
    ]}
    assert gateway.search_sources(result) == [
        {"url":"https://example.org/doc","title":"Lecture"},
        {"url":"https://example.net/other","title":"example.net"},
    ]
    result["output"][0]["status"] = "failed"
    assert gateway.search_sources(result) == []
