import { Brand } from "./Brand";
import { SharedReport } from "./ReportSharing";
import { DesktopApp } from "./DesktopApp";
import { CourseFiles, type FileScope } from "./CourseFiles";
import { StudyWorkspace, type StudySource } from "./StudyWorkspace";
import { Advice } from "./Advice";
import {
  Assistant,
  type ActiveContext,
  type CoEditReceipt,
  type LessonBrief,
  type ProactiveBrief,
} from "./Assistant";
import { Classroom } from "./Classroom";
import { MemoryModal } from "./MemoryModal";
import { useState, useEffect, useMemo, useRef, type FormEvent, type MouseEvent } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
import './workspaceSurface.css';
import './studyRefresh.css';
import './chatSurface.css';
import './learningDesk.css';

type User = { id: string; name: string; local_model?: string };
export type Asset = { id: string; name: string; size: number };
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
  chat: "/",
  courses: "/courses",
  workspace: "/workspace",
  advice: "/advice",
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
    note_id: id("note"),
  };
}

function screenUrl(screen: Screen, source: StudySource = {}) {
  if (screen !== "workspace") return paths[screen];
  const params = new URLSearchParams();
  const fields = {
    recording: source.recording_id,
    segment: source.segment,
    start: source.start_ms,
    asset: source.asset_id,
    page: source.page,
    note: source.note_id,
  };
  for (const [key, value] of Object.entries(fields)) {
    if (value !== undefined) params.set(key, String(value));
  }
  return paths[screen] + (params.size ? "?" + params.toString() : "");
}

export function fileSize(bytes: number) {
  if (bytes < 1024) return bytes + " B";
  if (bytes < 1024 ** 2) return (bytes / 1024).toFixed(1) + " KB";
  return (bytes / 1024 ** 2).toFixed(1) + " MB";
}

function NavIcon({ kind }: { kind: Screen }) {
  if (kind === "chat") {
    return (
      <svg className="nav-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true">
        <path d="M3.5 5.5A2.5 2.5 0 0 1 6 3h8a2.5 2.5 0 0 1 2.5 2.5v5.5A2.5 2.5 0 0 1 14 13.5H8.2L4.5 16.3v-2.8A2.5 2.5 0 0 1 3.5 11V5.5Z" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" />
      </svg>
    );
  }
  if (kind === "advice") {
    return (
      <svg className="nav-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true">
        <circle cx="10" cy="10" r="6.8" stroke="currentColor" strokeWidth="1.5" />
        <path d="m7.3 10.1 1.9 1.9 3.6-3.8" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    );
  }
  if (kind === "courses") {
    return (
      <svg className="nav-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true">
        <rect x="3.2" y="4.2" width="13.6" height="12.5" rx="2.2" stroke="currentColor" strokeWidth="1.5" />
        <path d="M3.2 8h13.6M7 2.8v2.6M13 2.8v2.6" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
      </svg>
    );
  }
  return (
    <svg className="nav-icon" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <rect x="3" y="3.5" width="14" height="13" rx="2.2" stroke="currentColor" strokeWidth="1.5" />
      <path d="M9.5 3.5v13" stroke="currentColor" strokeWidth="1.5" />
    </svg>
  );
}

export function AssetLibraryDrawer({
  assets,
  loading,
  error,
  uploading,
  transfer,
  uploadError,
  onUpload,
  onRefresh,
  onDelete,
  onOpenStudy,
  defaultOpen = false,
}: {
  assets: Asset[] | null;
  loading: boolean;
  error: string;
  uploading: boolean;
  transfer: string;
  uploadError: string;
  onUpload: (file: File) => Promise<void>;
  onRefresh: () => void;
  onDelete?: (asset: Asset) => Promise<void>;
  onOpenStudy: (source: StudySource) => void;
  defaultOpen?: boolean;
}) {
  const list = assets ?? [];
  return (
    <details className="asset-library" open={defaultOpen || undefined}>
      <summary>
        <span>我的文件</span>
        <small className="muted">{list.length > 0 ? `${list.length} 份资料` : "支持 PDF / PPT / Markdown"}</small>
      </summary>
      <div className="asset-body">
        <div className="bar">
          <label className="upload">
            上传文件
            <input
              aria-label="上传文件"
              type="file"
              disabled={uploading || loading}
              onChange={(event) => {
                const file = event.target.files?.[0];
                event.target.value = "";
                if (file) void onUpload(file);
              }}
            />
          </label>
          <span className="muted">单个文件最多 64 MiB · 可直接关联课程或在画布阅读</span>
        </div>
        {transfer && <p role="status" className="status-ok">{transfer}</p>}
        {uploadError && <p role="alert">{uploadError}</p>}
        {loading && <p role="status">正在加载文件…</p>}
        {error && (
          <p role="alert">
            {assets ? "列表未刷新。" : "文件列表加载失败。"}
            {error}{" "}
            <button type="button" className="plain" onClick={onRefresh}>刷新列表</button>
          </p>
        )}
        {!loading && !error && assets?.length === 0 && <p className="muted">还没有上传课程资料</p>}
        {list.length > 0 && (
          <ul className="asset-list">
            {list.map((asset) => (
              <li key={asset.id}>
                <a href={"/api/files/" + asset.id} download={asset.name}>{asset.name}</a>
                <small>{fileSize(asset.size)}</small>
                <div className="asset-item-actions">
                  {/\.(pdf|pptx?|txt|md)$/i.test(asset.name) && (
                    <button
                      type="button"
                      className="plain"
                      onClick={() => onOpenStudy({ asset_id: asset.id, page: 1, name: asset.name })}
                    >
                      阅读
                    </button>
                  )}
                  {onDelete && (
                    <button
                      type="button"
                      className="icon-ghost-btn danger-text"
                      title="删除文件"
                      onClick={() => void onDelete(asset)}
                    >
                      删除
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </details>
  );
}

function SignedIn({ user, leave }: { user: User; leave: () => void }) {
  return <DesktopApp user={user} request={request} leave={leave}/>;
}

function LegacySignedIn({ user, leave }: { user: User; leave: () => void }) {
  const [screen, setScreen] = useState(readScreen);
  const [visited, setVisited] = useState(() => new Set([readScreen()]));
  const [studySource, setStudySource] = useState(readSource);
  const [railCollapsed, setRailCollapsed] = useState(false);

  const [unread, setUnread] = useState(0);
  const [proactiveItems, setProactiveItems] = useState<ProactiveBrief[]>([]);
  const [lessonsBrief, setLessonsBrief] = useState<LessonBrief[]>([]);

  const [assets, setAssets] = useState<Asset[] | null>(null);
  const [filesLoading, setFilesLoading] = useState(false);
  const [filesError, setFilesError] = useState("");
  const [transfer, setTransfer] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState("");

  const [fileScope, setFileScope] = useState<FileScope | null>(null);
  const [memoryOpen, setMemoryOpen] = useState(false);
  const [activeContext, setActiveContext] = useState<ActiveContext | null>(null);
  const [externalPrompt, setExternalPrompt] = useState<{ seq: number; text: string; autoSend?: boolean } | null>(null);
  const [workspaceSyncSeq, setWorkspaceSyncSeq] = useState(0);
  const [lastReceipts, setLastReceipts] = useState<CoEditReceipt[]>([]);
  const [chatWidthPct, setChatWidthPct] = useState(39);

  const [logoutError, setLogoutError] = useState("");
  const [leaving, setLeaving] = useState(false);
  const promptSeq = useRef(0);
  const splitRef = useRef<HTMLElement>(null);

  function display(next: Screen) {
    setScreen(next);
    setVisited((previous) => (previous.has(next) ? previous : new Set([...previous, next])));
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

  function askInChat(text: string, autoSend = false) {
    promptSeq.current += 1;
    setExternalPrompt({ seq: promptSeq.current, text, autoSend });
    if (screen !== "chat" && screen !== "workspace") {
      navigate("chat");
    }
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
    const controller = new AbortController();
    void refreshFiles(controller.signal);
    return () => controller.abort();
  }, [screen === "courses" || screen === "workspace"]);

  useEffect(() => {
    const controller = new AbortController();
    async function pollAmbient() {
      try {
        const [u, inbox, cls] = await Promise.allSettled([
          request("advice/unread", { signal: controller.signal }),
          request("advice/inbox", { signal: controller.signal }),
          request("classroom/lessons", { signal: controller.signal }),
        ]);
        if (controller.signal.aborted) return;
        if (u.status === "fulfilled") setUnread(u.value.count);
        if (inbox.status === "fulfilled") setProactiveItems(inbox.value);
        if (cls.status === "fulfilled") setLessonsBrief(cls.value);
      } catch {
        // Keep last ambient state on transient error.
      }
    }
    void pollAmbient();
    const timer = setInterval(pollAmbient, 60000);
    return () => {
      controller.abort();
      clearInterval(timer);
    };
  }, [screen]);

  const { activeLesson, upcomingLesson } = useMemo(() => {
    const nowSec = Date.now() / 1000;
    const valid = lessonsBrief.filter((l) => !l.cancelled);
    const current = valid.find((l) => l.starts <= nowSec && l.ends > nowSec) || null;
    const next = valid.filter((l) => l.starts > nowSec).sort((a, b) => a.starts - b.starts)[0] || null;
    return { activeLesson: current, upcomingLesson: next };
  }, [lessonsBrief]);

  async function upload(file: File) {
    setUploadError("");
    setTransfer("");
    if (file.size > 64 * 1024 * 1024) {
      setUploadError("文件上限为 64 MiB");
      return;
    }
    setUploading(true);
    setTransfer("正在上传 " + file.name);
    try {
      const asset: Asset = await request("files?name=" + encodeURIComponent(file.name), {
        method: "POST",
        body: file,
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

  async function deleteAsset(asset: Asset) {
    if (!window.confirm(`确定删除资料《${asset.name}》吗？`)) return;
    try {
      await request("files/" + asset.id, { method: "DELETE" });
      setAssets((prev) => (prev ? prev.filter((a) => a.id !== asset.id) : prev));
    } catch (e) {
      setFilesError(errorMessage(e));
    }
  }

  async function handleProactiveAction(item: ProactiveBrief, action: "seen" | "later" | "ignore") {
    await request(`advice/${item.id}/action`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, edition: item.edition }),
    });
    setProactiveItems((prev) =>
      prev.map((row) => (row.id === item.id ? { ...row, state: action === "seen" ? "seen" : "ignored" } : row)),
    );
    setUnread((n) => Math.max(0, n - 1));
  }

  async function createFollowupGoal(title: string, course = "") {
    await request("advice/goals", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title, course }),
    });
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

  function startSplitDrag(e: MouseEvent<HTMLDivElement>) {
    e.preventDefault();
    const container = splitRef.current;
    if (!container) return;
    const rect = container.getBoundingClientRect();
    function onMove(ev: globalThis.MouseEvent) {
      const pct = ((ev.clientX - rect.left) / rect.width) * 100;
      setChatWidthPct(Math.min(52, Math.max(30, Math.round(pct))));
    }
    function onUp() {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    }
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  }

  const showChat = screen === "chat" || screen === "workspace";
  const emptyAssets: Asset[] = assets ?? [];
  const autoCollapseRail = railCollapsed || screen === "workspace";

  return (
    <div className={"app-layout" + (autoCollapseRail ? " app-layout--slim" : "")}>
      <aside className="sidebar">
        <div className="sidebar__top">
          <div className="app-brand">
            <span className="mark" aria-hidden="true">L</span>
            {!autoCollapseRail && <span>阿蓝</span>}
          </div>
          {screen !== "workspace" && (
            <button
              type="button"
              className="rail-toggle-btn"
              onClick={() => setRailCollapsed((v) => !v)}
              title={autoCollapseRail ? "展开导航栏" : "收起导航栏"}
              aria-label={autoCollapseRail ? "展开导航栏" : "收起导航栏"}
            >
              {autoCollapseRail ? "»" : "«"}
            </button>
          )}
        </div>

        <nav aria-label="主导航" className="nav-list">
          <a
            href={screenUrl("chat", studySource)}
            aria-current={screen === "chat" ? "page" : undefined}
            onClick={(event) => follow(event, "chat")}
            title="对话"
          >
            <span className="nav-item-main">
              <NavIcon kind="chat" />
              {!autoCollapseRail && <span>对话</span>}
            </span>
          </a>

          <a
            href={screenUrl("advice", studySource)}
            aria-current={screen === "advice" ? "page" : undefined}
            aria-label={`帮你跟进 · 学习建议${unread > 0 ? ` ${unread}` : ""}`}
            onClick={(event) => follow(event, "advice")}
            title="帮你跟进 · 学习建议"
          >
            <span className="nav-item-main">
              <NavIcon kind="advice" />
              {!autoCollapseRail && <span>帮你跟进</span>}
              <span className="sr-only">学习建议</span>
            </span>
            {unread > 0 && (
              <span className="nav-count" aria-label={unread + " 条待处理"}>
                {unread}
              </span>
            )}
          </a>

          <a
            href={screenUrl("courses", studySource)}
            aria-current={screen === "courses" ? "page" : undefined}
            onClick={(event) => follow(event, "courses")}
            title="课表与资料"
          >
            <span className="nav-item-main">
              <NavIcon kind="courses" />
              {!autoCollapseRail && <span>课表与资料</span>}
            </span>
          </a>

          <a
            href={screenUrl("workspace", studySource)}
            aria-current={screen === "workspace" ? "page" : undefined}
            aria-label="工作空间"
            onClick={(event) => follow(event, "workspace")}
            title="伴学工作空间"
          >
            <span className="nav-item-main">
              <NavIcon kind="workspace" />
              {!autoCollapseRail ? <span>工作空间</span> : <span className="sr-only">工作空间</span>}
            </span>
          </a>
        </nav>

        <div className="sidebar__bottom">
          <button
            type="button"
            className="memory-pill-btn"
            onClick={() => setMemoryOpen(true)}
            title="关于你 · 个人学习记忆档案"
          >
            <span className="memory-dot" aria-hidden="true" />
            {!autoCollapseRail && <span>关于你 · 记忆已开启</span>}
          </button>

          <details className="account-menu">
            <summary title={user.name}>{autoCollapseRail ? user.name.slice(0, 2) : user.name}</summary>
            <button type="button" className="plain" disabled={leaving} onClick={logout}>
              退出
            </button>
            {logoutError && <p role="alert">{logoutError}</p>}
          </details>
        </div>
      </aside>

      <main
        ref={splitRef}
        className={"main-area" + (screen === "workspace" ? " main-area--split" : "")}
        style={
          screen === "workspace"
            ? ({ "--split-chat": `${chatWidthPct}%` } as Record<string, string>)
            : undefined
        }
      >
        <div className="chat-pane" hidden={!showChat}>
          <Assistant
            userName={user.name}
            openStudy={openStudy}
            active={showChat}
            compact={screen === "workspace"}
            studioOpen={screen === "workspace"}
            toggleStudio={() => navigate(screen === "workspace" ? "chat" : "workspace")}
            adviceCount={unread}
            proactiveItems={proactiveItems}
            upcomingLesson={upcomingLesson}
            activeLesson={activeLesson}
            viewAdvice={() => navigate("advice")}
            onAdviceAction={handleProactiveAction}
            activeContext={screen === "workspace" ? activeContext : null}
            onClearContext={() => setActiveContext(null)}
            externalPrompt={externalPrompt}


            onOpenMemory={() => setMemoryOpen(true)}
            onWorkspaceMutated={(receipts) => {
              setLastReceipts(receipts);
              setWorkspaceSyncSeq((n) => n + 1);
            }}
            onCreateFollowupGoal={createFollowupGoal}
          />
        </div>

        {screen === "workspace" && (
          <div
            className="split-resizer"
            role="separator"
            aria-orientation="vertical"
            title="拖动调整对话与伴学画布宽度"
            onMouseDown={startSplitDrag}
          />
        )}

        {visited.has("workspace") && (
          <div className="workspace-pane" hidden={screen !== "workspace"}>
            <div className="studio-topbar">
              <div className="studio-topbar__title">
                <span className="pill-badge pill-badge--sage">伴学工作台画布</span>

              </div>
              <button type="button" className="plain" onClick={() => navigate("chat")}>
                收起画布
              </button>
            </div>
            <button type="button" className="plain" onClick={() => setFileScope({})}>管理课程资料</button>
            <StudyWorkspace
              request={request}
              assets={emptyAssets}
              initial={studySource}
              active={screen === "workspace"}
              syncSignal={workspaceSyncSeq}
              recentReceipts={lastReceipts}
              onContextChange={setActiveContext}
              onAskAssistant={(prompt) => askInChat(prompt, false)}
            />

          </div>
        )}

        {visited.has("courses") && (
          <div className="courses-pane content-pane" hidden={screen !== "courses"}>
            <button type="button" className="plain" onClick={() => setFileScope({})}>管理课程资料</button>
            <Classroom
              request={request}
              assets={emptyAssets}
              active={screen === "courses"}
              openStudy={openStudy}
            />
            <AssetLibraryDrawer
              assets={assets}
              loading={filesLoading}
              error={filesError}
              uploading={uploading}
              transfer={transfer}
              uploadError={uploadError}
              onUpload={upload}
              onRefresh={() => void refreshFiles()}
              onDelete={deleteAsset}
              onOpenStudy={openStudy}
              defaultOpen
            />
          </div>
        )}

        {screen === "advice" && (
          <div className="content-pane">
            <Advice
              request={request}
              openStudy={openStudy}
              askAssistant={(prompt) => askInChat(prompt, false)}
              onOpenMemory={() => setMemoryOpen(true)}
            />
          </div>
        )}
      </main>

      <CourseFiles request={request} scope={fileScope} close={() => setFileScope(null)}
        assets={emptyAssets} loading={filesLoading} error={filesError} refresh={() => void refreshFiles()}
        upsert={(asset) => setAssets((rows) => [asset, ...(rows || []).filter((row) => row.id !== asset.id)])}
        openAsset={(asset) => openStudy({asset_id: asset.id, page: 1, name: asset.name, course: asset.course || undefined})} />
      <MemoryModal
        open={memoryOpen}
        onClose={() => setMemoryOpen(false)}
        request={request}
        openStudy={openStudy}
      />
    </div>
  );
}

function Workspace() {
  const [user, setUser] = useState<User | null>(null);
  const [connecting, setConnecting] = useState(true);
  const [connectionError, setConnectionError] = useState("");
  const [loginError, setLoginError] = useState("");
  const [signingIn, setSigningIn] = useState(false);

  const account=useRef<BroadcastChannel|null>(null);
  function clearWorkspace(){
    history.replaceState(null,'','/');
    setUser(null);
    setLoginError('');
  }
  useEffect(()=>{
    if(typeof BroadcastChannel==='undefined')return;
    const channel=new BroadcastChannel('alan.account');
    account.current=channel;
    channel.onmessage=event=>{
      if(user&&event.data!==user.id)clearWorkspace();
    };
    return()=>{channel.close();account.current=null};
  },[user?.id]);

  // A background tab can be suspended during another tab's login/logout.
  // Revalidate its cookie independently of the live account event.
  useEffect(()=>{
    if(!user)return;
    const controller=new AbortController(),signal=controller.signal;
    async function verifySession(){
      if(document.hidden)return;
      try{
        const current=await request('me',{signal,cache:'no-store'});
        if(!signal.aborted&&current.id!==user!.id)clearWorkspace();
      }catch(e){
        if(!signal.aborted&&e instanceof ApiError&&e.status===401)clearWorkspace();
      }
    }
    const resume=(event:PageTransitionEvent)=>{if(event.persisted)void verifySession()};
    window.addEventListener('pageshow',resume);
    document.addEventListener('visibilitychange',verifySession);
    return()=>{
      controller.abort();
      window.removeEventListener('pageshow',resume);
      document.removeEventListener('visibilitychange',verifySession);
    };
  },[user?.id]);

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
      const signedIn:User=await request("login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(Object.fromEntries(data)),
      });
      account.current?.postMessage(signedIn.id);
      setUser(signedIn);
    } catch (error) {
      setLoginError(errorMessage(error));
    } finally {
      setSigningIn(false);
    }
  }

  if (user) {
    const grant=new URLSearchParams(location.search).get('sharedReport');
    if(grant)return <SharedReport key={user.id+grant} grant={grant}/>;
    return <SignedIn key={user.id} user={user} leave={() => {account.current?.postMessage(null);clearWorkspace()}} />;
  }
  return (
    <main className="login-screen">
      <section className="login">
        <div className="app-brand">
          <Brand/>
        </div>
        <p className="login-subtitle muted">你的个人学习伙伴</p>
        {connecting ? (
          <p role="status">正在连接…</p>
        ) : connectionError ? (
          <>
            <h1>暂时无法连接</h1>
            <p role="alert">{connectionError}</p>
            <button onClick={() => connect()}>重新连接</button>
          </>
        ) : (
          <>
            <h1>登录阿蓝</h1>
            <form onSubmit={login}>
              <label>
                账号
                <input name="name" autoComplete="username" required maxLength={80} placeholder="输入你的学习账号" />
              </label>
              <label>
                密码
                <input name="password" type="password" autoComplete="current-password" required placeholder="输入登录密码" />
              </label>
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
