"""Official OpenAI only. Read the named Windows credential only on the PC."""
from __future__ import annotations
import base64
import contextlib
import http.client
import json
import os
import re
import select
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0,str(HERE.parent))
import win_vault
METER=None
WORK = HERE.parents[3].parent.parent / "work" / "emu"
ADB = WORK / "sdk" / "platform-tools" / "adb.exe"
PACKAGE = "dev.learning.alan.homework"
MODEL = "gpt-6-luna"
MAX_COMPLETION = 1200
PIN = "a168c6e7eaf72fd3fdef1409ffcfb41cc5d439b8c4b71dc4b6b37ffb82bcc56f"
RELEASE_107 = "e10e6846c203e4a9f839e90ecc49b7ed7d0b31ddfd5f4a8399a9d349f6820d51"
RELEASE_106 = "004649416166b08b600caf864bfcb5534c71d05590a682ac3e1400d0ea44332b"
# These signed local releases use the same grading protocol.
RELEASE_105 = "7b643afb1995b81327286e503f1f00a61cfd26d6b9e699f22adf46bf673da62c"
RELEASE_104 = "3c97a52e6b0050ffaa8dd5a2fe94afe7a958983505480fdf9fe433f74033db79"
MAX_LINE = 16_000_000
ADB_BASE = [str(ADB), "-P", "5049"]
ADB_ARGS = ADB_BASE + ["-s", "emulator-5586"]
USB = False
HOST = "api.openai.com"
PATH = "/v1/chat/completions"

class SafeError(Exception):
    """Only developer-authored, non-sensitive errors cross the app boundary."""

def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

def payload(prompt, images):
    if not isinstance(prompt,str) or not prompt.strip() or len(prompt)>5000:
        raise SafeError("请缩短提问后重试。")
    if not isinstance(images,list) or len(images)>2:
        raise SafeError("请核对截图数量。最多两张。")
    content = [{"type":"text","text":prompt}]
    for uri in images:
        if not isinstance(uri,str) or len(uri)>8_000_000 or not uri.startswith("data:image/jpeg;base64,"):
            raise SafeError("仅接受当前作业本的截图。")
        try:
            raw=base64.b64decode(uri.split(",",1)[1],validate=True)
            if not raw.startswith(b"\xff\xd8\xff") or not raw.endswith(b"\xff\xd9"):
                raise ValueError
        except ValueError:
            raise SafeError("截图格式无效。") from None
        content.append({"type":"image_url","image_url":{"url":uri}})
    return {"model":MODEL,"messages":[{"role":"user","content":content if images else prompt}],
            "reasoning_effort":"low","max_completion_tokens":MAX_COMPLETION,"stream":False,"store":False}

def ask(key, prompt, images, grade=False, recheck=False):
    if not key:
        raise SafeError("电脑还在等待保险库授权，本次没有发送。")
    request=payload(prompt,images)
    if recheck:
        if grade or len(images)!=1: raise SafeError("复查需要单独发送一步的截图。")
        from grading_schema import format_for_recheck
        request["response_format"]=format_for_recheck()
    elif grade:
        if not images: raise SafeError("批改需要作答截图。")
        from grading_schema import format_for_grading
        request["response_format"]=format_for_grading()
    body=encode(request)
    # http.client follows no redirects, sends no retries and uses platform TLS validation.
    conn=http.client.HTTPSConnection(HOST,timeout=95)
    try:
        conn.request("POST",PATH,body=body,headers={"Authorization":"Bearer "+key,
                                                     "Content-Type":"application/json"})
        response=conn.getresponse()
        status=response.status
        if status!=200 and METER is not None and METER.count<2:
            diagnostic={}
            with contextlib.suppress(Exception): diagnostic=json.loads(response.read(16384))
            with contextlib.suppress(Exception): METER.record(status,diagnostic,len(images))
        if status in (401,403): raise SafeError("请核对保险库授权和模型使用权限。")
        if status in (400,404): raise SafeError("当前项目不支持此模型或请求参数。未更换模型。")
        if status==429: raise SafeError("额度不足或达到限流，请查看官方用量。")
        if status!=200: raise SafeError("接口返回 "+str(status)+"，未自动重试。")
        packet=response.read(2_000_001)
        if len(packet)>2_000_000: raise SafeError("回答异常过长，请先核对用量。")
        parsed=json.loads(packet)
        if METER is not None:
            with contextlib.suppress(Exception): METER.record(status,parsed,len(images))
        choice=parsed["choices"][0]
        text=choice.get("message",{}).get("content")
        limited=choice.get("finish_reason")=="length"
        if not isinstance(text,str) or not text.strip():
            raise SafeError("回答已达上限，请缩小选区并核对用量。" if limited else "未收到正文，请先核对用量。")
        usage=parsed.get("usage") or {}
        result={"text":text.strip().replace(key,"••••"),"limited":limited}
        for field,name in (("prompt_tokens","input"),("completion_tokens","output")):
            value=usage.get(field)
            if type(value) is int and value>=0: result[name]=value
        return result
    finally:
        conn.close()

def handle(key, req):
    ident=req.get("id")
    if req.get("kind")!="ask" or not isinstance(ident,str) or not re.fullmatch(r"[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}",ident):
        raise ValueError
    try:
        if type(req.get("grade",False)) is not bool or type(req.get("recheck",False)) is not bool:
            raise SafeError("请检查批改或复查模式。")
        data=ask(key,req.get("prompt"),req.get("images"),
                 grade=req.get("grade",False),recheck=req.get("recheck",False))
        return {"id":ident,"ok":True,**data}
    except SafeError as exc:
        return {"id":ident,"ok":False,"error":str(exc)}
    except Exception:
        return {"id":ident,"ok":False,"error":"连接或响应异常。未重试，请先核对用量。"}

def child_env():
    return {k:v for k,v in os.environ.items() if k.upper() in {
        "COMSPEC","SYSTEMROOT","WINDIR","TEMP","TMP","USERPROFILE","APPDATA","LOCALAPPDATA",
        "PATH","PATHEXT","PROCESSOR_ARCHITECTURE","NUMBER_OF_PROCESSORS","PROGRAMFILES",
        "PROGRAMFILES(X86)","PROGRAMDATA","SYSTEMDRIVE","HOMEDRIVE","HOMEPATH","OS"
    }} | {"ANDROID_USER_HOME":str(WORK/"profile"),"ANDROID_ADB_SERVER_PORT":"5049",
          "ADB_SERVER_SOCKET":"tcp:127.0.0.1:5049"}

def adb(*args):
    return subprocess.check_output(ADB_ARGS+list(args),env=child_env(),stderr=subprocess.DEVNULL,
             stdin=subprocess.DEVNULL,timeout=12,creationflags=subprocess.CREATE_NO_WINDOW).decode().strip()

def select_usb():
    # Explicit USB mode only. ADB -d refuses ambiguous device selection.
    global ADB_ARGS, USB
    ADB_ARGS=ADB_BASE+["-d"]
    serial=adb("get-serialno")
    if (not re.fullmatch(r"[A-Za-z0-9._-]{1,128}",serial)
            or serial.lower()=="unknown" or serial.startswith("emulator-")):
        raise ValueError
    ADB_ARGS=ADB_BASE+["-s",serial]
    USB=True

def verify_device():
    if USB:
        if adb("get-state")!="device": raise ValueError
    elif adb("emu","avd","name").splitlines()[0].strip()!="AlanHomework35":
        raise ValueError
    path=adb("shell","pm","path",PACKAGE).removeprefix("package:")
    if not re.fullmatch(r"/data/app/[-a-zA-Z0-9~_+=./]+/base\.apk",path): raise ValueError
    if adb("shell","sha256sum",path).split()[0] not in (PIN, RELEASE_107, RELEASE_106, RELEASE_105, RELEASE_104): raise ValueError
    if not adb("shell","pidof",PACKAGE).isdigit(): raise ValueError

def send(stream, msg):
    stream.write(encode(msg)+b"\n")
    stream.flush()

def recv(stream, limit=MAX_LINE):
    line=stream.readline(limit+1)
    if not line.endswith(b"\n") or len(line)>limit: raise EOFError
    return json.loads(line)

@contextlib.contextmanager
def active_link(ready):
    # Keep just the established connection, never a persistent listening port.
    verify_device()
    port=adb("forward","tcp:0","localabstract:"+PACKAGE+".vault.v1")
    if not port.isdigit(): raise ValueError
    with contextlib.ExitStack() as stack:
        try:
            sock=stack.enter_context(socket.create_connection(("127.0.0.1",int(port)),timeout=6))
        finally:
            adb("forward","--remove","tcp:"+port)
        stream=stack.enter_context(sock.makefile("rwb"))
        send(stream,{"kind":"hello","ready":ready})
        if recv(stream,4096)!={"kind":"ready"}: raise EOFError
        sock.settimeout(None)
        yield stream,sock

def run(configured):
    # Only one worker can own the app connection. A new authorized worker
    # can replace an idle worker started before the vault was unlocked.
    import msvcrt
    folder=WORK/("vault-usb" if USB else "vault-link")
    folder.mkdir(exist_ok=True)
    switch=folder/"activate"
    if configured: switch.touch()
    watch=switch.stat().st_mtime_ns if switch.exists() else 0
    with (folder/"owner.lock").open("ab") as lock:
        for _ in range(10):
            try:
                msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
                break
            except OSError:
                if not configured:return
                time.sleep(0.6)
        else:
            if sys.stdout: print("LINK_ALREADY_IN_USE",flush=True)
            return
        start=time.monotonic()
        seen=set()
        for attempt in range(12):
            try:
                with active_link(configured) as (stream,sock):
                    if sys.stdout: print("LINK_READY" if configured else "LINK_WAITING_FOR_CREDENTIAL",flush=True)
                    while True:
                        while not select.select([sock],[],[],0.5)[0]:
                            if switch.exists() and switch.stat().st_mtime_ns!=watch: return
                        if not configured: return
                        req=recv(stream)
                        if not isinstance(req,dict): raise ValueError
                        ident=req.get("id")
                        if ident in seen: raise ValueError
                        seen.add(ident)
                        # No credential is retained between requests.
                        try: response=handle(win_vault.read(),req)
                        except (OSError,ValueError):
                            response={"ok":False,"id":ident,"error":"请检查 Windows 凭据管理器。本次未完成。"}
                        send(stream,response)
            except (OSError,EOFError,ValueError,subprocess.SubprocessError,IndexError):
                if time.monotonic()-start>60: return
                time.sleep(1.5)
        if sys.stdout: print("LINK_NOT_AVAILABLE",flush=True)

def main():
    global METER
    os.environ.pop("OPENAI_API_KEY",None)
    if "--setup" in sys.argv and not win_vault.configure(): return 2
    if "--test-usage" in sys.argv and "--usb" not in sys.argv:
        from usage_meter import TestMeter
        audit=WORK/("usage-"+PIN[:12])
        audit.mkdir(exist_ok=True)
        METER=TestMeter(audit)
    key=bool(win_vault.read())
    if "--usb" in sys.argv:
        if not key:
            print("LINK_WAITING_FOR_CREDENTIAL")
            return 3
        select_usb()
    elif "--launch" in sys.argv:
        start=HERE.parents[4]/"在电脑上打开阿蓝作业本.cmd"
        result=subprocess.run([os.environ["COMSPEC"],"/d","/c",str(start)],
                cwd=WORK,env=child_env(),stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                timeout=240,creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:return 2
    run(key)
    return 0

if __name__=="__main__":
    try: status=main()
    except KeyboardInterrupt:
        status=0
    except Exception:
        if sys.stdout: print("LINK_UNAVAILABLE",flush=True)
        status=1
    raise SystemExit(status)
