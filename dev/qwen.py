"""Install the pinned Windows CPU/Vulkan runtime in the workspace cache."""
import hashlib
import os
from http.client import HTTPException
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess
from urllib.request import urlopen
from zipfile import ZipFile

CACHE = Path(os.environ["LOCALAPPDATA"]) / "alan-c-workspace/llm"
MODEL = CACHE / "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
EMBEDDING = CACHE / "bge-small-zh-v1.5-f16.gguf"
SERVER = CACHE / "b10000/llama-server.exe"
ARCHIVE = CACHE / "llama-b10000-bin-win-vulkan-x64.zip"
WEIGHTS = "https://modelscope.cn/models/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/master/"
RELEASE = "https://github.com/ggml-org/llama.cpp/releases/download/b10000/"


def download(path, expected, *sources):
    if path.exists():
        with path.open("rb") as cached:
            if hashlib.file_digest(cached, "sha256").hexdigest() == expected:
                return
        raise RuntimeError(f"Invalid cached file: {path}. Move it aside and run --install-model again.")
    print("Downloading", path.name, flush=True)
    # Only install a complete file matching the pinned digest, including from a mirror.
    with TemporaryDirectory(dir=path.parent) as folder:
        temp = Path(folder) / path.name
        for url in sources:
            digest = hashlib.sha256()
            try:
                with urlopen(url + path.name, timeout=90) as src, temp.open("wb") as dest:
                    while chunk := src.read(1024 * 1024):
                        dest.write(chunk)
                        digest.update(chunk)
            except (OSError, HTTPException) as exc:
                print("Download failed:", type(exc).__name__, flush=True)
                continue
            if digest.hexdigest() == expected:
                temp.replace(path)
                return
            print("Checksum mismatch:", path.name, flush=True)
        raise RuntimeError(f"Could not verify {path.name}. Check your connection and available disk space.")


def install():
    CACHE.mkdir(parents=True, exist_ok=True)
    download(ARCHIVE, "912609dc57a19c497bf98fd7d8537ae4f756fe430b560ee0533d7142f96a4cc8",
             RELEASE, "https://gh-proxy.com/" + RELEASE)
    with ZipFile(ARCHIVE) as archive:
        archive.extractall(SERVER.parent)
    download(MODEL, "3605803b982cb64aead44f6c1b2ae36e3acdb41d8e46c8a94c6533bc4c67e597",
             WEIGHTS, "https://hf-mirror.com/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/")
    embedding = "CompendiumLabs/bge-small-zh-v1.5-gguf/resolve/main/"
    download(EMBEDDING, "ab9b81d9cd329c712eee379cf0068eabe6a5e2a01d0def61535eba9384085e2c",
             "https://huggingface.co/" + embedding, "https://hf-mirror.com/" + embedding)
    print("Local models verified.", MODEL.name, EMBEDDING.name)


def install_vision():
    if not SERVER.exists() or not MODEL.exists():
        raise SystemExit("Install the local runtime first: python dev/local.py --install-model")
    folder = CACHE / "vl"
    folder.mkdir(exist_ok=True)
    source = "https://modelscope.cn/models/unsloth/Qwen3-VL-2B-Instruct-GGUF/resolve/master/"
    download(folder / "Qwen3-VL-2B-Instruct-Q4_K_M.gguf",
             "858fcf2a39dc73b26dd86592cb0a5f949b59d1edb365d1dea98e46b02e955e56", source)
    download(folder / "mmproj-F16.gguf",
             "cd5a851d3928697fa1bd76d459d2cc409b6cf40c9d9682b2f5c8e7c6a9f9630f", source)
    print("Local vision weights verified.")


def command(key_file, *, embedding=False):
    base = [SERVER, "--offline", "--host", "127.0.0.1", "--api-key-file", key_file,
            "--no-webui", "--no-slots", "--log-disable", "--cache-ram", "0", "-np", "1"]
    if embedding:
        return [*base, "-m", EMBEDDING, "-a", "BAAI/bge-small-zh-v1.5", "--port", "18085",
                "-dev", "none", "-ngl", "0", "-t", "2", "--embedding", "--pooling", "cls",
                "-c", "512", "-b", "512", "-ub", "512"]
    devices = subprocess.check_output([SERVER, "--list-devices"], stderr=subprocess.STDOUT, text=True, errors="replace")
    # Leave room for the desktop and renderer on an 8 GiB laptop GPU.
    gpu = next((line.split(":")[0].strip() for line in devices.splitlines()
                if line.strip().startswith("Vulkan") and "NVIDIA" in line), None)
    return [*base, "-m", MODEL, "-a", "qwen3-4b-instruct-2507", "--port", "18084",
            "-dev", gpu or "none", "-ngl", "16" if gpu else "0", "-t", "6",
            "-c", "8192", "-b", "512", "-ub", "128", "-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0"]
