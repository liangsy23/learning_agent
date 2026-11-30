import { StudyWorkspace, type StudySource } from "./StudyWorkspace";
import { Advice } from "./Advice";
import { Assistant } from "./Assistant";
import { Classroom } from "./Classroom";
import { useState, useEffect, type FormEvent, type MouseEvent } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

type User = { id: string; name: string };
type Asset = { id: string; name: string; size: number };
type Screen = "chat" | "courses" | "workspace" | "advice";

class ApiError extends Error {
  constructor(readonly status: number, readonly detail: unknown) {
    super(typeof detail === "string" ? detail : "请求失败，请重试");
  }
}

async function request(path: string, init: RequestInit = {}) {
  const headers = new Headers(init.headers);
  headers.set("X-Learning-Client", "1");
  const response = await fetch("/api/" + path, { ...init, headers });
  if (!response.ok) {
    const details = await response.json().catch(() => ({}));
    throw new ApiError(response.status, details.detail);
  }
  return response.status === 204 ? null : response.json();
}

function errorMessage(error: unknown) {
  return error instanceof ApiError ? error.message : "连接中断，请重试";
}

const paths: Record<Screen, string> = {
  chat: "/", courses: "/courses", workspace: "/workspace", advice: "/advice",
};

function readScreen(): Screen {
  if (location.pathname === paths.courses) return "courses";
  if (location.pathname === paths.workspace) return "workspace";
  if (location.pathname === paths.advice) return "advice";
  return "chat";
}

function readSource(): StudySource {
  const params = new URLSearchParams(location.search);
  const id = (key: string) => {
    const value = params.get(key);
    return value && /^[\da-f-]{36}$/i.test(value) ? value : undefined;
  };
  const number = (key: string, minimum: number) => {
    const value = params.get(key);
    if (!value || !/^\d+$/.test(value)) return undefined;
    const n = Number(value);
    return Number.isSafeInteger(n) && n >= minimum ? n : undefined;
  };
  return {
    recording_id: id("recording"),
    segment: number("segment", 0),
    start_ms: number("start", 0),
    asset_id: id("asset"),
    page: number("page", 1),
  };
}

function screenUrl(screen: Screen, source: StudySource = {}) {
  if (screen !== "workspace") return paths[screen];
  const params = new URLSearchParams();
  const fields = {
    recording: source.recording_id, segment: source.segment, start: source.start_ms,
    asset: source.asset_id, page: source.page,
  };
  for (const [key, value] of Object.entries(fields)) {
    if (value !== undefined) params.set(key, String(value));
  }
  return paths[screen] + (params.size ? "?" + params.toString() : "");
}

function fileSize(bytes: number) {
  if (bytes < 1024) return bytes + " B";
  if (bytes < 1024 ** 2) return (bytes / 1024).toFixed(1) + " KB";
  return (bytes / 1024 ** 2).toFixed(1) + " MB";
}

function SignedIn({ user, leave }: { user: User; leave: () => void }) {
  const [screen, setScreen] = useState(readScreen);
  const [visited, setVisited] = useState(() => new Set([readScreen()]));
  const [studySource, setStudySource] = useState(readSource);
  const [unread, setUnread] = useState(0);
  const [assets, setAssets] = useState<Asset[] | null>(null);
  const [filesLoading, setFilesLoading] = useState(false);
  const [filesError, setFilesError] = useState("");
  const [transfer, setTransfer] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [logoutError, setLogoutError] = useState("");
  const [leaving, setLeaving] = useState(false);

  function display(next: Screen) {
    setScreen(next);
    setVisited((previous) => previous.has(next) ? previous : new Set([...previous, next]));
  }

  useEffect(() => {
    function pop() {
      const next = readScreen();
      if (next === "workspace") setStudySource(readSource());
      display(next);
    }
    window.addEventListener("popstate", pop);
    return () => window.removeEventListener("popstate", pop);
  }, []);

  function navigate(next: Screen, source?: StudySource) {
    const url = screenUrl(next, source ?? studySource);
    if (location.pathname + location.search !== url) history.pushState(null, "", url);
    if (source) setStudySource(source);
    display(next);
  }

  function openStudy(source: StudySource) {
    navigate("workspace", source);
  }

  function follow(event: MouseEvent<HTMLAnchorElement>, next: Screen) {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    navigate(next);
  }

  async function refreshFiles(signal?: AbortSignal) {
    setFilesLoading(true);
    setFilesError("");
    try {
      const rows: Asset[] = await request("files", { signal });
      if (!signal?.aborted) setAssets(rows);
    } catch (error) {
      if (!signal?.aborted) setFilesError(errorMessage(error));
    } finally {
      if (!signal?.aborted) setFilesLoading(false);
    }
  }

  useEffect(() => {
    if (screen !== "courses" && screen !== "workspace") return;
    const controller = new AbortController();
    void refreshFiles(controller.signal);
    return () => controller.abort();
  }, [screen === "courses" || screen === "workspace"]);

  useEffect(() => {
    const controller = new AbortController();
    async function check() {
      try {
        const result = await request("advice/unread", { signal: controller.signal });
        if (!controller.signal.aborted) setUnread(result.count);
      } catch {
        // Keep the last known count during a connection failure.
      }
    }
    void check();
    const timer = setInterval(check, 60000);
    return () => { controller.abort(); clearInterval(timer); };
  }, [screen]);

  async function upload(file: File) {
    setUploadError("");
    setTransfer("");
    if (file.size > 16 * 1024 * 1024) {
      setUploadError("文件上限为 16 MiB");
      return;
    }
    setUploading(true);
    setTransfer("正在上传 " + file.name);
    try {
      const asset: Asset = await request("files?name=" + encodeURIComponent(file.name), {
        method: "POST", body: file,
      });
      setAssets((items) => [...(items ?? []).filter((item) => item.id !== asset.id), asset]);
      setTransfer("已上传 " + asset.name);
      await refreshFiles();
    } catch (error) {
      setTransfer("");
      setUploadError(errorMessage(error));
    } finally {
      setUploading(false);
    }
  }

  async function logout() {
    setLeaving(true);
    setLogoutError("");
    try {
      await request("logout", { method: "POST" });
      history.replaceState(null, "", paths.chat);
      leave();
    } catch (error) {
      setLogoutError(errorMessage(error));
    } finally {
      setLeaving(false);
    }
  }

  const menu: Array<[Screen, string]> = [
    ["chat", "对话"], ["courses", "课程"], ["workspace", "工作空间"], ["advice", "学习建议"],
  ];
  const showChat = screen === "chat" || screen === "workspace";
  const readsFiles = screen === "courses" || screen === "workspace";
  const emptyAssets: Asset[] = assets ?? [];
  return (
    <div className="app-layout">
      <aside className="sidebar">
        <div className="app-brand"><span className="mark" aria-hidden="true">L</span>学习助手</div>
        <nav aria-label="主导航" className="nav-list">
          {menu.map(([destination, label]) => (
            <a key={destination} href={screenUrl(destination, studySource)}
              aria-current={screen === destination ? "page" : undefined}
              onClick={(event) => follow(event, destination)}>
              {label}
              {destination === "advice" && unread > 0 && (
                <span className="nav-count" aria-label={unread + " 条待处理"}>{unread}</span>
              )}
            </a>
          ))}
        </nav>
        <details className="account-menu">
          <summary>{user.name}</summary>
          <button className="plain" disabled={leaving} onClick={logout}>退出</button>
          {logoutError && <p role="alert">{logoutError}</p>}
        </details>
      </aside>
      <main className={"main-area" + (screen === "workspace" ? " main-area--split" : "")}>
        {screen === "workspace" && <div className="workspace-mobile-nav">
          <a href="/" onClick={(event) => follow(event, "chat")}>返回对话</a>
        </div>}
        {visited.has("workspace") && <div className="workspace-pane" hidden={screen !== "workspace"}>
          <StudyWorkspace request={request} assets={emptyAssets} initial={studySource} active={screen === "workspace"} />
        </div>}
        <div className="chat-pane" hidden={!showChat}>
          <Assistant openStudy={openStudy} active={showChat} compact={screen === "workspace"}
            adviceCount={unread} viewAdvice={() => navigate("advice")} />
        </div>
        {visited.has("courses") && <div className="courses-pane content-pane" hidden={screen !== "courses"}>
          <Classroom request={request} assets={emptyAssets} active={screen === "courses"} />
        </div>}
        {screen === "advice" && <div className="content-pane"><Advice request={request} openStudy={openStudy} /></div>}
        {readsFiles && (
          <details className="asset-library">
            <summary>我的文件</summary>
            <div className="asset-body">
              <div className="bar">
                <label className="upload">
                  上传文件
                  <input aria-label="上传文件" type="file" disabled={uploading || filesLoading}
                    onChange={(event) => {
                      const file = event.target.files?.[0];
                      event.target.value = "";
                      if (file) void upload(file);
                    }} />
                </label>
                <span className="muted">单个文件最多 16 MiB</span>
              </div>
              {transfer && <p role="status">{transfer}</p>}
              {uploadError && <p role="alert">{uploadError}</p>}
              {filesLoading && <p role="status">正在加载文件…</p>}
              {filesError && <p role="alert">
                {assets ? "列表未刷新。" : "文件列表加载失败。"}{filesError}{" "}
                <button className="plain" onClick={() => refreshFiles()}>刷新列表</button>
              </p>}
              {!filesLoading && !filesError && assets?.length === 0 && <p className="muted">还没有文件</p>}
              {emptyAssets.length > 0 && <ul className="asset-list">
                {emptyAssets.map((asset) => (
                  <li key={asset.id}>
                    <a href={"/api/files/" + asset.id} download={asset.name}>{asset.name}</a>
                    <small>{fileSize(asset.size)}</small>
                    {/\.(pdf|pptx?|txt|md)$/i.test(asset.name) && (
                      <button className="plain" onClick={() => openStudy({ asset_id: asset.id, page: 1 })}>阅读</button>
                    )}
                  </li>
                ))}
              </ul>}
            </div>
          </details>
        )}
      </main>
    </div>
  );
}

function Workspace() {
  const [user, setUser] = useState<User | null>(null);
  const [connecting, setConnecting] = useState(true);
  const [connectionError, setConnectionError] = useState("");
  const [loginError, setLoginError] = useState("");
  const [signingIn, setSigningIn] = useState(false);

  async function connect(signal?: AbortSignal) {
    setConnecting(true);
    setConnectionError("");
    try {
      const found: User = await request("me", { signal });
      if (!signal?.aborted) setUser(found);
    } catch (error) {
      if (!signal?.aborted && !(error instanceof ApiError && error.status === 401)) {
        setConnectionError(errorMessage(error));
      }
    } finally {
      if (!signal?.aborted) setConnecting(false);
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    void connect(controller.signal);
    return () => controller.abort();
  }, []);

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (signingIn) return;
    setSigningIn(true);
    setLoginError("");
    const data = new FormData(event.currentTarget);
    try {
      setUser(await request("login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(Object.fromEntries(data)),
      }));
    } catch (error) {
      setLoginError(errorMessage(error));
    } finally {
      setSigningIn(false);
    }
  }

  if (user) return <SignedIn key={user.id} user={user} leave={() => setUser(null)} />;
  return (
    <main className="login-screen">
      <section className="login">
        <div className="app-brand"><span className="mark" aria-hidden="true">L</span>学习助手</div>
        {connecting ? <p role="status">正在连接…</p> : connectionError ? (
          <>
            <h1>暂时无法连接</h1>
            <p role="alert">{connectionError}</p>
            <button onClick={() => connect()}>重新连接</button>
          </>
        ) : (
          <>
            <h1>登录学习空间</h1>
            <form onSubmit={login}>
              <label>账号<input name="name" autoComplete="username" required maxLength={80} /></label>
              <label>密码<input name="password" type="password" autoComplete="current-password" required /></label>
              <button disabled={signingIn}>{signingIn ? "正在登录…" : "登录"}</button>
            </form>
            {loginError && <p role="alert">{loginError}</p>}
          </>
        )}
      </section>
    </main>
  );
}

createRoot(document.getElementById("root")!).render(<Workspace />);
