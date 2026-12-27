"""Run C's isolated Windows workspace. Stop the processes with Ctrl+C."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import time
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
WEB = ROOT / "apps/web"
PG = LOCAL / "node_modules/@embedded-postgres/windows-x64/native/bin"
DT = Path(os.environ.get("LOCALAPPDATA", LOCAL)) / "alan-c-workspace"
PYTHON = ROOT / ".venv/Scripts/python.exe"
TUTOR = DT / "dt/Scripts/python.exe"
http = build_opener(ProxyHandler({}))


def run(*args, **kwargs):
    subprocess.run(args, check=True, **kwargs)


def install():
    npm = shutil.which("npm.cmd")
    if not npm:
        raise RuntimeError("Install Node.js with npm first.")
    if int(subprocess.check_output(["node", "-p", "process.versions.node.split('.')[0]"])) < 22:
        raise RuntimeError("Install Node.js 24 (or a recent 22.x release).")
    LOCAL.mkdir(exist_ok=True)
    if not PYTHON.is_file():
        run(sys.executable, "-m", "venv", ROOT / ".venv")
    run(PYTHON, "-m", "pip", "install", "-r", "services/backend/requirements.txt")
    if not TUTOR.is_file():
        run(sys.executable, "-m", "venv", DT / "dt")
    run(PYTHON, "-m", "pip", "--python", TUTOR, "install", "deeptutor[server,reading,co-writer]==1.7.7")
    for prefix, package, version in (
        (LOCAL, "@embedded-postgres/windows-x64", "17.12.0-beta.19"),
        (DT / "office-wasm", "@matbee/libreoffice-converter", "2.7.2"),
    ):
        prefix.mkdir(parents=True, exist_ok=True)
        meta = prefix / "node_modules" / package / "package.json"
        if meta.is_file() and json.loads(meta.read_text("utf8"))["version"] == version:
            continue
        run(npm, "--prefix", prefix, "install", "--no-save", "--ignore-scripts", "--no-audit",
            "--no-fund", f"{package}@{version}", cwd=prefix)
    run(npm, "ci", "--no-audit", "--no-fund", cwd=WEB)


def secret(name):
    path = LOCAL / name
    if not path.exists():
        path.write_text(secrets.token_hex(24), encoding="ascii")
    return path.read_text(encoding="ascii").strip()


def serve(stack, name, python, target, port, env, check):
    command = [python, "-m", "uvicorn", target, "--host", "127.0.0.1", "--port", str(port), "--no-access-log"]
    start(stack, name, command, port, env, check)


def start(stack, name, command, port, env, check):
    log = stack.enter_context((LOCAL / (name+".log")).open("ab"))
    proc = subprocess.Popen(command, cwd=ROOT/"dev", env=env, stdout=log, stderr=log)
    def stop():
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=15)
    stack.callback(stop)
    for _ in range(180):
        if proc.poll() is not None:
            break
        try:
            with http.open(f"http://127.0.0.1:{port}"+check, timeout=2) as response:
                if response.status == 200:
                    return
        except OSError:
            time.sleep(.5)
    raise RuntimeError(f"{name} did not start. Check {log.name}")


def configure_ocr(env):
    binary = shutil.which("tesseract")
    if not binary:
        return
    # Tesseract 3 on Windows needs the parent of tessdata. Newer builds find it directly.
    for prefix in (None, str(Path(binary).parent) + os.sep):
        probe = env if not prefix else dict(env, TESSDATA_PREFIX=prefix)
        try:
            check = subprocess.run([binary, "--list-langs"], env=probe, timeout=5,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        except (OSError, subprocess.TimeoutExpired):
            return
        if {b"chi_sim", b"eng"}.issubset(check.stdout.splitlines()):
            if prefix:
                env["TESSDATA_PREFIX"] = prefix
            env["ALAN_SLIDE_OCR"] = "1"
            print("Local Chinese/English OCR available.", flush=True)
            return


def backend_env(password):
    return dict(os.environ, PYTHONUTF8="1", PYTHONPATH=str(ROOT/"services/backend"),
                COOKIE_SECURE="false", FILE_ROOT=str(LOCAL/"files"),
                DATABASE_URL=f"postgresql+psycopg://alan:{password}@127.0.0.1:55437/postgres")


def test(*, model=False):
    try:
        with http.open("http://127.0.0.1:18081/health/ready", timeout=3) as reply:
            if json.load(reply).get("status") != "ready":
                raise RuntimeError("Backend is not ready.")
    except OSError as exc:
        raise SystemExit("Start python dev/local.py in another terminal first.") from exc
    if model:
        run(shutil.which("npm.cmd"), "test", "--", "--reporter=list", cwd=WEB,
            env=dict(os.environ, ALAN_TEST_MODEL="1", ALAN_TEST_PREVIEW="0"))
        return
    password = (LOCAL / "pg-password").read_text(encoding="ascii").strip()
    run(PYTHON, "-m", "unittest", "discover", "-s", "services/backend/tests", "-p", "test_c_workspace.py", "-v",
        env=backend_env(password))
    npm = shutil.which("npm.cmd")
    run(npm, "run", "typecheck", cwd=WEB)
    run(npm, "run", "build", cwd=WEB)
    run(npm, "test", "--", "--reporter=list", cwd=WEB,
        env=dict(os.environ, ALAN_TEST_PREVIEW="1"))


def main():
    os.chdir(ROOT)
    if os.name != "nt":
        raise SystemExit("Use the regular backend and Web commands on non-Windows systems.")
    if sys.argv[1:] in (["--test"], ["--test-model"]):
        test(model=sys.argv[1] == "--test-model")
        return
    import qwen
    if sys.argv[1:] not in ([], ["--install"], ["--install-model"], ["--install-vision"], ["--no-model"]):
        raise SystemExit("Usage: python dev/local.py [--install | --install-model | --install-vision | --no-model | --test | --test-model]")
    model = (not sys.argv[1:] and not os.getenv("ALAN_LOCAL_QWENPAW")
             and qwen.MODEL.is_file() and qwen.SERVER.is_file())
    if sys.argv[1:] == ["--install-vision"]:
        qwen.install_vision()
        return
    ports = [18081, 18082, 5173]
    if model or sys.argv[1:] == ["--install-model"]:
        ports.extend((18084, 18085))
        if model and not os.getenv("ALAN_VISION_URL") and (qwen.CACHE / "vl/mmproj-F16.gguf").exists():
            ports.append(18086)
    for port in ports:
        with socket.socket() as sock:
            sock.settimeout(.3)
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                raise SystemExit(f"Port {port} is already in use. Stop the old local workspace before restarting.")
    if sys.argv[1:] == ["--install-model"]:
        qwen.install()
        return
    if sys.argv[1:] == ["--install"]:
        install()
        return
    if not all(p.exists() for p in (PYTHON,TUTOR,PG/"initdb.exe",WEB/"node_modules/vite")):
        raise SystemExit("Run python dev/local.py --install first.")
    if not shutil.which("soffice") and not (DT / "office-wasm/node_modules/@matbee/libreoffice-converter").is_dir():
        raise SystemExit("Missing slide renderer. Run python dev/local.py --install first.")
    key = secret("dt-key")
    data = LOCAL/"data"
    password = secret("pg-password")
    if not data.exists():
        run(PG/"initdb.exe","-D",data,"-U","alan","--locale=C","--encoding=UTF8",
            "--auth=scram-sha-256","--pwfile",LOCAL/"pg-password")
    with ExitStack() as stack:
        control = [PG/"pg_ctl.exe","-D",data]
        if subprocess.run([*control,"status"],stdout=subprocess.DEVNULL).returncode:
            run(*control,"-l",LOCAL/"postgres.log","-o","-h 127.0.0.1 -p 55437","-w","start")
            stack.callback(run,*control,"-m","fast","-w","stop")
        env = dict(os.environ, PYTHONUTF8="1",ALAN_LOCAL_WORKSPACE_KEY=key)
        env.pop("ALAN_VISION_KEY", None)
        backend = backend_env(password)
        backend["ALAN_LOCAL_WORKSPACE_KEY"] = key
        backend.pop("ALAN_LOCAL_MODEL_KEY", None)
        configure_ocr(backend)
        vision = qwen.CACHE / "vl"
        weights = vision / "Qwen3-VL-2B-Instruct-Q4_K_M.gguf"
        projector = vision / "mmproj-F16.gguf"
        if model and not backend.get("ALAN_VISION_URL") and weights.exists() and projector.exists():
            backend.update(ALAN_VISION_URL="http://127.0.0.1:18086/v1/chat/completions",
                           ALAN_VISION_KEY=secret("vision-key"), ALAN_VISION_MODEL="Qwen3-VL-2B-Instruct")
            start(stack, "vision", [qwen.SERVER, "--offline", "--host", "127.0.0.1", "--port", "18086",
                  "--api-key-file", LOCAL / "vision-key", "-m", weights, "--mmproj", projector,
                  "-a", backend["ALAN_VISION_MODEL"], "-c", "4096", "-np", "1", "-ngl", "12",
                  "-t", "6", "--no-webui", "--log-disable"], 18086, os.environ, "/health")
        env.pop("ALAN_LOCAL_EMBEDDING_KEY", None)
        if model:
            backend["ALAN_LOCAL_MODEL_KEY"] = secret("model-key")
            backend.setdefault("ALAN_MATERIAL_CHARS", "4200")
            start(stack, "qwen", qwen.command(LOCAL / "model-key"), 18084, env, "/health")
            print("Local Qwen is ready on loopback.", flush=True)
            if qwen.EMBEDDING.is_file():
                env["ALAN_LOCAL_MODEL_KEY"] = backend["ALAN_LOCAL_MODEL_KEY"]
                env["ALAN_LOCAL_EMBEDDING_KEY"] = secret("embedding-key")
                env["DEEPTUTOR_BRIDGE_KEY"] = backend["DEEPTUTOR_BRIDGE_KEY"] = secret("bridge-key")
                start(stack, "bge", qwen.command(LOCAL / "embedding-key", embedding=True), 18085, os.environ, "/health")
        serve(stack,"deeptutor",TUTOR,"local_deeptutor:app",18082,
              dict(env, DEEPTUTOR_HOME=str(DT), OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="2",
                   MKL_NUM_THREADS="1", RAYON_NUM_THREADS="2"), "/"+key+"/api/documents")
        run(PYTHON, "dev/init_local.py", env=backend)
        serve(stack,"backend",PYTHON,"local_backend:app",18081,backend,"/health/ready")
        print("http://127.0.0.1:5173/courses  |  workspace  |  password file:",LOCAL/"login-password",flush=True)
        run(shutil.which("npm.cmd"),"run","dev","--","--port","5173","--strictPort",cwd=WEB,
            env=dict({k:v for k,v in os.environ.items() if k != "ALAN_VISION_KEY"},
                     ALAN_BACKEND="http://127.0.0.1:18081"))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
