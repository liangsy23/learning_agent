"""Only the workbook's named generic credential for the current Windows user."""
import ctypes as C
from ctypes import wintypes as W
import re
import sys

TARGET = "AlanHomework:OpenAI:api.openai.com"
GENERIC = 1
LOCAL_MACHINE = 2
NOT_FOUND = 1168

class _Credential(C.Structure):
    _fields_ = [
        ("Flags", W.DWORD), ("Type", W.DWORD), ("TargetName", W.LPWSTR),
        ("Comment", W.LPWSTR), ("LastWritten", W.FILETIME),
        ("CredentialBlobSize", W.DWORD), ("CredentialBlob", C.c_void_p),
        ("Persist", W.DWORD), ("AttributeCount", W.DWORD),
        ("Attributes", C.c_void_p), ("TargetAlias", W.LPWSTR), ("UserName", W.LPWSTR),
    ]

_PC = C.POINTER(_Credential)
_adv = C.WinDLL("advapi32",use_last_error=True)
_adv.CredWriteW.argtypes = [_PC,W.DWORD]
_adv.CredWriteW.restype = W.BOOL
_adv.CredReadW.argtypes = [W.LPCWSTR,W.DWORD,W.DWORD,C.POINTER(_PC)]
_adv.CredReadW.restype = W.BOOL
_adv.CredFree.argtypes = [C.c_void_p]
_adv.CredFree.restype = None

def valid(value):
    return isinstance(value,str) and re.fullmatch(r"sk-[!-~]{16,997}",value) is not None

def read():
    p = _PC()
    if not _adv.CredReadW(TARGET,GENERIC,0,C.byref(p)):
        err=C.get_last_error()
        if err==NOT_FOUND: return ""
        raise OSError(err,"Credential Manager unavailable")
    try:
        item=p.contents
        n=item.CredentialBlobSize
        if item.Persist != LOCAL_MACHINE or n<2 or n>2000 or n%2:
            raise ValueError("Unsupported credential")
        value=C.string_at(item.CredentialBlob,n).decode("utf-16-le")
        if not valid(value): raise ValueError("Invalid credential")
        return value
    finally:
        if p.contents.CredentialBlobSize:
            C.memset(p.contents.CredentialBlob,0,p.contents.CredentialBlobSize)
        _adv.CredFree(p)

def save(value):
    if not valid(value): raise ValueError("Invalid key format")
    buf=C.create_unicode_buffer(value)
    try:
        item=_Credential(Type=GENERIC,TargetName=TARGET,UserName="OPENAI_API_KEY",
                         Comment="阿蓝作业本 · api.openai.com",Persist=LOCAL_MACHINE,
                         CredentialBlobSize=len(value)*2,CredentialBlob=C.addressof(buf))
        if not _adv.CredWriteW(C.byref(item),0):
            raise OSError(C.get_last_error(),"Credential write failed")
    finally:
        C.memset(C.addressof(buf),0,C.sizeof(buf))
    if read()!=value: raise ValueError("Credential verification failed")

def configure():
    import tkinter as tk
    from tkinter import messagebox
    try: C.windll.user32.SetProcessDPIAware()
    except Exception: pass
    root=tk.Tk()
    root.withdraw()
    root.title("阿蓝作业本  ·  Windows 凭据管理器")
    root.resizable(False,False)
    root.configure(bg="#ffffff")
    font="Microsoft YaHei UI"
    ok=False
    def close():
        entry.delete(0,tk.END)
        root.destroy()
    def write_now(event=None):
        nonlocal ok
        value=entry.get().strip()
        if not valid(value):
            status.configure(text="请粘贴完整的 OpenAI API Key，检查前后是否有多余文字。")
            return
        try:
            if read() and not messagebox.askyesno("更新凭据","要更新本机已保存的阿蓝 OpenAI 密钥吗？",parent=root):
                return
            save(value)
        except Exception:
            status.configure(text="Windows 无法写入或核对凭据。请检查凭据管理器是否可用。")
            return
        finally:
            value=""
        ok=True
        close()
    def label(text,size,color,bold=False,**kwargs):
        w=tk.Label(root,text=text,bg="white",fg=color,anchor="w",justify="left",
                   font=(font,size,"bold" if bold else "normal"))
        w.pack(anchor="w",padx=30,**kwargs)
        return w
    label("阿蓝作业本   /   OPENAI",10,"#2557c4",True,pady=(25,5))
    label("保存到 Windows 凭据管理器",17,"#142544",True)
    label("仅供本机当前 Windows 账户使用。密钥不会传给安卓设备。",10,"#50627f",pady=(9,15))
    label("OpenAI API Key",10,"#162c52",True,pady=(0,5))
    entry=tk.Entry(root,font=("Segoe UI",13),width=44,show="●",exportselection=False,
                   relief="flat",bg="#f4f7ff",highlightthickness=1,
                   highlightbackground="#b7c7e0",highlightcolor="#255bd4")
    entry.pack(fill="x",padx=30,ipady=9)
    for action in ("<<Copy>>","<<Cut>>","<Control-c>","<Control-x>"):
        entry.bind(action,lambda e:"break")
    status=label("可用 Ctrl + V 粘贴。保存时只在本机核对，在线请求另行确认。",9,"#526686",pady=(9,18))
    row=tk.Frame(root,bg="white")
    row.pack(fill="x",padx=30,pady=(0,26))
    tk.Button(row,text="保存并关闭",font=(font,11,"bold"),command=write_now,
              bg="#245bd7",fg="white",relief="flat",cursor="hand2",padx=22,pady=7).pack(side="right")
    tk.Button(row,text="取消",font=(font,11),command=close,bg="#edf1f8",fg="#203457",
              relief="flat",padx=16,pady=7).pack(side="right",padx=12)
    root.report_callback_exception=lambda *_: status.configure(text="操作未完成，请重试。")
    root.protocol("WM_DELETE_WINDOW",close)
    root.bind("<Return>",write_now)
    root.bind("<Escape>",lambda e:close())
    root.update_idletasks()
    root.geometry("+%d+%d"%((root.winfo_screenwidth()-root.winfo_reqwidth())//2,
                            (root.winfo_screenheight()-root.winfo_reqheight())//2))
    root.deiconify()
    root.attributes("-topmost",True)
    root.after(250,entry.focus_force)
    root.after(2000,lambda:root.attributes("-topmost",False))
    root.mainloop()
    return ok

if __name__=="__main__":
    try:
        if "--status" in sys.argv:
            print("CONFIGURED" if read() else "NOT_CONFIGURED")
            code=0
        else:
            code=0 if configure() else 2
    except Exception:
        if sys.stdout: print("VAULT_ERROR")
        code=1
    raise SystemExit(code)
