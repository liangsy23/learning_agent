"""Run isolated with py -3.14 -I -B apps/tablet/tests/test_vault_offline.py -v."""
import contextlib
import http.client
import importlib.util
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import unittest
from unittest.mock import patch


BRIDGE = (Path(__file__).resolve().parents[1] /
          "desktop/vault_bridge.py")
TEST_KEY = "offline-test-sentinel"
REQUEST_ID = "84125f62-0187-4260-a965-c8d26eb9ef0d"
QUESTION = "计算 2 + 3"
# Synthetic 1x1 white JPEG, generated in memory. No runtime Pillow dependency.
JPEG = ("data:image/jpeg;base64,"
        "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRof"
        "Hh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAAB"
        "AAAAAAAAAAAAAAAAAAAAB//EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8Af3//2Q==")


def packet(text=" 答案是 5 ", finish="stop", **fields):
    choice = {"message": {"content": text}, "finish_reason": finish}
    return json.dumps({"choices": [choice], **fields}).encode("utf-8")


class OfflineBridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Replace the whole mapping, without copying or reading the real environment.
        cls.enterClassContext(patch.object(os, "environ", {}))
        cls.blocked = [
            cls.enterClassContext(patch.object(module, attr, side_effect=AssertionError(attr)))
            for module, attr in ((socket, "socket"), (socket, "create_connection"),
                                 (socket, "getaddrinfo"), (subprocess, "Popen"))
        ]
        cls.https = cls.enterClassContext(patch.object(http.client, "HTTPSConnection"))
        spec = importlib.util.spec_from_file_location("tested_vault_bridge", BRIDGE)
        cls.bridge = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.bridge)

    def setUp(self):
        self.https.reset_mock(return_value=True, side_effect=True)
        self.conn = self.https.return_value
        self.response = self.conn.getresponse.return_value
        self.response.status = 200
        self.response.read.return_value = packet()
        self.log = io.StringIO()
        self.enterContext(contextlib.redirect_stdout(self.log))
        self.enterContext(contextlib.redirect_stderr(self.log))

    def tearDown(self):
        for blocked in self.blocked:
            blocked.assert_not_called()
        self.assertEqual(self.log.getvalue(), "")

    def handle(self, key=TEST_KEY, **overrides):
        req = {"kind": "ask", "id": REQUEST_ID, "prompt": QUESTION, "images": []}
        return self.bridge.handle(key, req | overrides)

    def assert_safe_failure(self, result):
        self.assertEqual(set(result), {"id", "ok", "error"})
        self.assertEqual(result["id"], REQUEST_ID)
        self.assertIs(result["ok"], False)
        self.assertTrue(result["error"].strip())
        for sensitive in (TEST_KEY, QUESTION, "raw-provider-body", JPEG):
            self.assertNotIn(sensitive, result["error"])

    def assert_one_request(self):
        self.https.assert_called_once_with("api.openai.com", timeout=95)
        self.conn.request.assert_called_once()
        self.conn.close.assert_called_once()
        call = self.conn.request.call_args
        self.assertEqual(call.args, ("POST", "/v1/chat/completions"))
        self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer " + TEST_KEY)
        self.assertNotIn(TEST_KEY.encode(), call.kwargs["body"])
        return json.loads(call.kwargs["body"])

    def test_no_key_no_connection(self):
        for key in (None, ""):
            with self.assertRaises(self.bridge.SafeError):
                self.bridge.ask(key, QUESTION, [JPEG])
            self.assert_safe_failure(self.handle(key=key, images=[JPEG]))
        self.https.assert_not_called()

    def test_official_endpoint_low_cost_request_and_usage(self):
        self.response.read.return_value = packet(
            finish="length", usage={"prompt_tokens": 81, "completion_tokens": 37})
        self.assertEqual(self.handle(images=[JPEG, JPEG]), {
            "ok": True, "id": REQUEST_ID, "text": "答案是 5",
            "input": 81, "output": 37, "limited": True})
        image = {"type": "image_url", "image_url": {"url": JPEG}}
        content = [{"type": "text", "text": QUESTION}, image, image]
        self.assertEqual(self.assert_one_request(), {
            "model": "gpt-6-luna", "reasoning_effort": "low",
            "max_completion_tokens": 1200, "stream": False, "store": False,
            "messages": [{"role": "user", "content": content}]})
        self.response.read.assert_called_once_with(2_000_001)

    def test_one_step_recheck_strict_schema_single_crop_and_meter(self):
        answer = json.dumps({"observed": "$I=e-2$", "status": "correct", "reason": "代入正确。"})
        usage = {"prompt_tokens": 330, "completion_tokens": 74}
        self.response.read.return_value = packet(answer, usage=usage)
        with patch.object(self.bridge, "METER") as meter:
            self.assertEqual(self.handle(recheck=True, grade=False, images=[JPEG]), {
                "id": REQUEST_ID, "ok": True, "text": answer,
                "limited": False, "input": 330, "output": 74})
            meter.record.assert_called_once_with(200, json.loads(self.response.read.return_value), 1)
        body = self.assert_one_request()
        self.assertEqual(body["messages"], [{"role": "user", "content": [
            {"type": "text", "text": QUESTION},
            {"type": "image_url", "image_url": {"url": JPEG}}]}])
        self.assertEqual(body["model"], "gpt-6-luna")
        self.assertEqual(body["max_completion_tokens"], 1200)
        self.assertEqual(body["reasoning_effort"], "low")
        self.assertIs(body["store"], False)
        self.assertEqual(body["response_format"]["type"], "json_schema")
        schema = body["response_format"]["json_schema"]
        self.assertEqual(schema["name"], "workbook_recheck")
        self.assertIs(schema["strict"], True)
        self.assertEqual(schema["schema"], {
            "type": "object", "required": ["observed", "status", "reason"],
            "additionalProperties": False, "properties": {
                "observed": {"type": "string"},
                "status": {"type": "string", "enum": ["correct", "incorrect", "uncertain"]},
                "reason": {"type": "string"}}})

    def test_recheck_rejects_mixed_modes_invalid_images_and_oversized_prompt(self):
        req = dict(recheck=True, images=[JPEG])
        for invalid in (dict(images=[]), dict(images=[JPEG, JPEG]), dict(images=["not-a-jpeg"]),
                        dict(grade=True), dict(grade=1), dict(recheck="true"),
                        dict(prompt="x"*5001)):
            with self.subTest(fields=list(invalid)):
                self.assert_safe_failure(self.handle(**(req | invalid)))
        self.https.assert_not_called()

    def test_grade_and_followup_unchanged_after_adding_recheck(self):
        self.assertTrue(self.handle(grade=True, recheck=False, images=[JPEG, JPEG])["ok"])
        schema = self.assert_one_request()["response_format"]["json_schema"]
        self.assertEqual(schema["name"], "workbook_grade")
        self.assertEqual(set(schema["schema"]["required"]), {"status", "summary", "mistakes"})
        self.https.reset_mock()
        self.assertTrue(self.handle(grade=False, recheck=False)["ok"])
        body = self.assert_one_request()
        self.assertNotIn("response_format", body)
        self.assertEqual(body["messages"], [{"role":"user", "content": QUESTION}])

    def test_usage_missing_partial_zero_or_invalid(self):
        for fields, expected in [
            ({}, {}), ({"usage": None}, {}), ({"usage": {}}, {}),
            ({"usage": {"prompt_tokens": 0}}, {"input": 0}),
            ({"usage": {"completion_tokens": 15}}, {"output": 15}),
            ({"usage": {"prompt_tokens": False, "completion_tokens": -1}}, {}),
            ({"usage": {"prompt_tokens": "6", "completion_tokens": 0.2}}, {}),
        ]:
            with self.subTest(fields=fields):
                self.response.read.return_value = packet(**fields)
                self.assertEqual(self.bridge.ask(TEST_KEY, QUESTION, []),
                                 {"text": "答案是 5", "limited": False} | expected)

    def test_prompt_limit_including_spaces(self):
        prompt = "题" * 5000
        self.assertTrue(self.handle(prompt=prompt)["ok"])
        self.assertEqual(self.assert_one_request()["messages"], [{"role": "user", "content": prompt}])
        self.https.reset_mock()
        for bad in (None, 55, "", "\n ", prompt + "题", prompt + " ", " " * 5000 + "题"):
            self.assert_safe_failure(self.handle(prompt=bad))
        self.https.assert_not_called()

    def test_only_zero_to_two_inline_jpegs(self):
        self.assertEqual(len(self.bridge.payload(QUESTION, [JPEG])["messages"][0]["content"]), 2)
        for bad in (None, JPEG, {}, [None], [JPEG] * 3, ["https://example.invalid/a.jpg"],
                    [JPEG, "http://127.0.0.1/pic"], ["file:///sensitive"],
                    [JPEG.replace("jpeg", "png")], ["data:image/jpeg;base64,***"],
                    ["data:image/jpeg;base64,YWJj"], [JPEG + "a" * 8_000_000]):
            self.assert_safe_failure(self.handle(images=bad))
        self.https.assert_not_called()

    def test_http_errors_no_redirect_no_retry_no_body_exposure(self):
        for status in (301, 302, 307, 400, 401, 403, 404, 429, 500, 503):
            with self.subTest(status=status):
                self.https.reset_mock()
                self.response.status = status
                self.response.read.return_value = (TEST_KEY + "raw-provider-body").encode()
                self.assert_safe_failure(self.handle())
                self.assert_one_request()
                self.response.read.assert_not_called()

    def test_bad_responses_no_retry(self):
        for raw in (b"raw-provider-body", b"x" * 2_000_001, b"{}", b'{"choices":[]}',
                    packet(""), packet(None, "length"), packet([])):
            with self.subTest(length=len(raw)):
                self.https.reset_mock()
                self.response.read.return_value = raw
                self.assert_safe_failure(self.handle())
                self.assert_one_request()

    def test_network_exceptions_are_safe_without_retry(self):
        for method in (self.conn.request, self.conn.getresponse, self.response.read):
            with self.subTest(method=method):
                self.https.reset_mock()
                method.side_effect = TimeoutError(TEST_KEY + "raw-provider-body" + QUESTION)
                self.assert_safe_failure(self.handle())
                self.assert_one_request()
                method.side_effect = None

    def test_echoed_secret_is_masked(self):
        self.response.read.return_value = packet("答案 " + TEST_KEY)
        result = self.handle()
        self.assertTrue(result["ok"])
        self.assertNotIn(TEST_KEY, json.dumps(result))
        self.assert_one_request()

    def test_unsupported_messages_are_rejected_before_billing(self):
        for bad in ({"kind": "hello"}, {"id": ""}, {"id": "wrong"}, {"id": None}):
            with self.assertRaises(ValueError):
                self.handle(**bad)
        self.https.assert_not_called()

    def test_child_environment_does_not_inherit_secrets(self):
        fake = {"OPENAI_API_KEY": TEST_KEY, "other_secret": TEST_KEY,
                "HTTP_PROXY": TEST_KEY, "SystemRoot": r"C:\Windows",
                "ADB_SERVER_SOCKET": "tcp:example.invalid:5555"}
        with patch.object(os, "environ", fake):
            child = self.bridge.child_env()
        self.assertEqual(child, {
            "SystemRoot": r"C:\Windows", "ANDROID_USER_HOME": str(BRIDGE.parents[3].parent.parent / "work/emu/profile"),
            "ANDROID_ADB_SERVER_PORT": "5049", "ADB_SERVER_SOCKET": "tcp:127.0.0.1:5049"})


if __name__ == "__main__":
    unittest.main()
