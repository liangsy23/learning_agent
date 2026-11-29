"""Real upstream services with the pinned upstream's offline OpenAI protocol fixture."""

import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import threading
from http.server import ThreadingHTTPServer

from verify_deployment import verify

ROOT = Path(__file__).resolve().parents[1]
UP = Path(os.environ.get("LAB_UPSTREAM", "/workspace/integration-upstream"))
sys.path.insert(0, str(UP / "QwenPaw/tests/integration"))
from helpers import MockLLMHandler, register_mock_provider

# Reuse process cleanup, free-port selection and readiness checks from the source audit.
sys.path.insert(0, str(ROOT / "integration-research/lab"))
from run import start, free_url, Api


class OfflineModel(MockLLMHandler):
    def log_message(self, *args):
        pass

    def _stream_completion(self):
        data = self._read_body()
        results = [
            m["content"] for m in data.get("messages", []) if m["role"] == "tool"
        ]
        if results:
            raw = results[-1]
            if isinstance(raw, list):
                raw = " ".join(x.get("text", "") for x in raw)
            obj, _ = json.JSONDecoder().raw_decode(raw[raw.index('{"subject"') :])
            self.server.receipts.append(obj)
            return self._stream_text(json.dumps(obj))
        if "foundation_probe" in [t["function"]["name"] for t in data.get("tools", [])]:
            return self._stream_tool_call()
        return self._stream_text("ready")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--backend", default="http://127.0.0.1:8010")
    args = p.parse_args()
    with ExitStack() as stack:
        work = Path(
            stack.enter_context(tempfile.TemporaryDirectory(prefix="phase1-upstream-"))
        )
        dt, qp = free_url(), free_url()
        password, ticket = secrets.token_urlsafe(24), secrets.token_urlsafe(40)
        name = "probe-" + secrets.token_hex(6)
        base_env = {
            k: v
            for k, v in os.environ.items()
            if k
            in {
                "PATH",
                "HOME",
                "LANG",
                "LC_ALL",
                "SSL_CERT_FILE",
                "HTTP_PROXY",
                "HTTPS_PROXY",
                "http_proxy",
                "https_proxy",
            }
        }
        env = dict(
            base_env,
            TOOL_TICKET=ticket,
            LEARNING_BACKEND=args.backend,
            DEEPTUTOR_HOME=str(work / "dt"),
            QWENPAW_DEPENDENCY_STATE_DIR=str(work / "dependency"),
            QWENPAW_WORKING_DIR=str(work / "qp"),
            QWENPAW_SECRET_DIR=str(work / "secret"),
            QWENPAW_BACKUP_DIR=str(work / "backup"),
            XDG_CACHE_HOME=str(work / "cache"),
            QWENPAW_RUNNING_IN_CONTAINER="true",
            NO_PROXY="127.0.0.1,localhost",
        )

        def admin(*params):
            return subprocess.check_output(
                [sys.executable, "-m", "learning.admin", *params],
                cwd=ROOT / "services/backend",
                env=dict(os.environ, ACCOUNT_PASSWORD=password, TOOL_TICKET=ticket),
                text=True,
            ).strip()

        owner = admin("create-user", name)
        env["LEARNING_SUBJECT"] = owner
        admin("bind", name, qp, dt)
        (work / "dt").mkdir()
        start(
            stack,
            "dt",
            [
                os.getenv("LAB_DT_PYTHON", "/tmp/int-dt/bin/python"),
                "-m",
                "uvicorn",
                "deeptutor.api.main:app",
                "--port",
                dt.rsplit(":", 1)[1],
            ],
            work,
            dict(
                base_env,
                DEEPTUTOR_HOME=str(work / "dt"),
                PYTHONPATH=str(UP / "DeepTutor"),
            ),
            dt,
            "/health/ready",
        )
        start(
            stack,
            "qp",
            [
                os.getenv("LAB_QP_PYTHON", "/tmp/int-qp/bin/python"),
                "-m",
                "qwenpaw",
                "app",
                "--host",
                "127.0.0.1",
                "--port",
                qp.rsplit(":", 1)[1],
            ],
            work,
            env,
            qp,
            "/api/healthz",
        )
        api = Api(qp)
        api.api_request(
            "POST",
            "/api/plugins/install",
            json={"source": str(ROOT / "integrations/qwenpaw")},
        )
        model = ThreadingHTTPServer(("127.0.0.1", 0), OfflineModel)
        model.tool_call_name = "foundation_probe"
        model.receipts = []
        threading.Thread(target=model.serve_forever, daemon=True).start()
        stack.callback(model.server_close)
        stack.callback(model.shutdown)
        register_mock_provider(api, f"http://127.0.0.1:{model.server_port}/v1")
        report = verify(args.backend, name, password)
        assert report["backend_callback_receipts"] == model.receipts
        assert all(r["subject"] == owner for r in model.receipts)
        print(json.dumps({"model": "local scripted provider", **report}))


if __name__ == "__main__":
    main()
