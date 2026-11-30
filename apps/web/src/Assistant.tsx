import { useEffect, useRef, useState, type FormEvent } from "react";
import type { StudySource } from "./StudyWorkspace";

type Source = {
  recording_id: string;
  segment: number;
  start_ms: number;
  course: string;
  quote: string;
  material_id: string | null;
  chapter: string;
};

type Message = { role: string; text: string; sources: Source[] };
type Props = {
  openStudy: (source: StudySource) => void;
  active: boolean;
  compact: boolean;
  adviceCount: number;
  viewAdvice: () => void;
};

async function call(path: string, signal: AbortSignal, init: RequestInit = {}) {
  const response = await fetch("/api/assistant/" + path, {
    ...init, signal,
    headers: { "Content-Type": "application/json", "X-Learning-Client": "1" },
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(
      typeof data.detail === "string" ? data.detail : "暂时无法连接学习助手",
    );
  }
  return response;
}

function messageOf(error: unknown) {
  return error instanceof TypeError
    ? "连接中断，请重试"
    : error instanceof Error ? error.message : "请求失败，请重试";
}

function timecode(milliseconds: number) {
  const seconds = Math.max(0, Math.floor(milliseconds / 1000));
  return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
}

function Citation({ citation, openStudy }: { citation: Source; openStudy: Props["openStudy"] }) {
  const source: StudySource = {
    recording_id: citation.recording_id, segment: citation.segment,
    start_ms: citation.start_ms, course: citation.course, quote: citation.quote,
  };
  // Only the worker's generated page marker verifies a page number.
  const marker = /^课件\s*·\s*([1-9]\d*)$/.exec(citation.chapter);
  const page = marker ? Number(marker[1]) : undefined;
  return (
    <div className="citation-row">
      <button type="button" className="reference"
        onClick={() => openStudy(source)}
        title={citation.course + " · " + citation.quote}>
        课堂录音 · {timecode(citation.start_ms)}
      </button>
      {citation.material_id && (
        <button type="button" className="reference"
          onClick={() => openStudy({ ...source, asset_id: citation.material_id!, page })}
          title={citation.course}>
          {page ? "课件 · 第 " + page + " 页" : "查看课件"}
        </button>
      )}
    </div>
  );
}

export function Assistant({ openStudy, active, compact, adviceCount, viewAdvice }: Props) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [partial, setPartial] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [failed, setFailed] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [remoteRunning, setRemoteRunning] = useState(false);
  const [pref, setPref] = useState("");
  const [prefLoaded, setPrefLoaded] = useState(false);
  const [prefStatus, setPrefStatus] = useState("");
  const [prefFailed, setPrefFailed] = useState(false);
  const [prefBusy, setPrefBusy] = useState(false);
  const controller = useRef<AbortController | null>(null);
  const preferenceController = useRef<AbortController | null>(null);
  const log = useRef<HTMLDivElement>(null);
  const stickToEnd = useRef(true);

  async function run(task: (signal: AbortSignal) => Promise<void>) {
    if (controller.current) return;
    const current = new AbortController();
    controller.current = current;
    setBusy(true);
    setFailed(false);
    setStatus("");
    try {
      await task(current.signal);
    } catch (error) {
      if (!current.signal.aborted) {
        setFailed(true);
        setStatus(messageOf(error));
      }
    } finally {
      if (controller.current === current) {
        controller.current = null;
        if (!current.signal.aborted) {
          setBusy(false);
          setPartial("");
        }
      }
    }
  }

  function reload() {
    return run(async (signal) => {
      const result = await (await call("history", signal)).json();
      if (signal.aborted) return;
      setMessages(result.messages);
      setLoaded(true);
      setRemoteRunning(result.running);
      if (result.running) setStatus("另一处正在回答，可稍后刷新对话");
    });
  }

  useEffect(() => () => {
    controller.current?.abort();
    preferenceController.current?.abort();
    controller.current = null;
    preferenceController.current = null;
  }, []);

  useEffect(() => {
    if (!active) return;
    void reload();
    const refresh = () => {
      if (document.visibilityState === "visible") void reload();
    };
    document.addEventListener("visibilitychange", refresh);
    return () => document.removeEventListener("visibilitychange", refresh);
  }, [active]);

  useEffect(() => {
    if (active && stickToEnd.current && log.current) log.current.scrollTop = log.current.scrollHeight;
  }, [active, messages, partial, compact]);

  async function preference(save = false) {
    if (preferenceController.current) return;
    const current = new AbortController();
    preferenceController.current = current;
    setPrefBusy(true);
    setPrefFailed(false);
    setPrefStatus("");
    try {
      const result = await call("preference", current.signal, save ? {
        method: "PUT", body: JSON.stringify({ text: pref }),
      } : undefined);
      if (!save) setPref((await result.json()).text);
      if (!current.signal.aborted) {
        setPrefLoaded(true);
        if (save) setPrefStatus("学习偏好已保存");
      }
    } catch (error) {
      if (!current.signal.aborted) {
        setPrefFailed(true);
        setPrefStatus(messageOf(error));
      }
    } finally {
      preferenceController.current = null;
      if (!current.signal.aborted) setPrefBusy(false);
    }
  }

  function send(event: FormEvent) {
    event.preventDefault();
    const text = draft.trim();
    if (!text || !loaded || remoteRunning || controller.current) return;
    stickToEnd.current = true;
    void run(async (signal) => {
      const response = await call("chat", signal, {
        method: "POST", body: JSON.stringify({ text }),
      });
      const reader = response.body?.pipeThrough(new TextDecoderStream()).getReader();
      if (!reader) throw new Error("浏览器无法打开回复流");
      setDraft((current) => current.trim() === text ? "" : current);
      setMessages((items) => [...items, { role: "user", text, sources: [] }]);
      let pending = "";
      let done = false;
      try {
        while (true) {
          const chunk = await reader.read();
          if (chunk.done) break;
          pending += chunk.value;
          let newline;
          while ((newline = pending.indexOf("\n")) >= 0) {
            const item = JSON.parse(pending.slice(0, newline));
            pending = pending.slice(newline + 1);
            if (item.event === "delta") setPartial((value) => value + item.text);
            if (item.event === "error") throw new Error(item.text);
            if (item.event === "done") {
              done = true;
              setPartial("");
              setMessages((items) => [...items, item.message]);
            }
          }
        }
      } finally {
        if (!done) void reader.cancel().catch(() => {});
        reader.releaseLock();
      }
      if (!done) throw new Error("回复中断，可刷新对话查看结果");
    });
  }

  return (
    <section className="assistant" aria-label="学习助手对话">
      <div className="assistant-head">
        <h1>{compact ? "继续对话" : "学习助手"}</h1>
        <div className="assistant-tools">
          <button type="button" className="plain" disabled={busy} onClick={reload}>刷新对话</button>
          <details className="preference" onToggle={(event) => {
            if (event.currentTarget.open && !prefLoaded) void preference();
          }}>
            <summary>学习偏好</summary>
            <form onSubmit={(event) => { event.preventDefault(); void preference(true); }}>
              {!prefLoaded && prefBusy && <p role="status">正在加载学习偏好…</p>}
              {prefLoaded && <>
                <label>你希望助手怎样讲解？
                  <textarea value={pref} rows={4} maxLength={1200} disabled={prefBusy}
                    onChange={(event) => setPref(event.target.value)} />
                </label>
                <button disabled={prefBusy}>{prefBusy ? "正在保存…" : "保存偏好"}</button>
              </>}
              {prefStatus && <p role={prefFailed ? "alert" : "status"}>{prefStatus}</p>}
              {!prefLoaded && prefFailed && <button type="button" className="plain"
                onClick={() => preference()}>重试</button>}
            </form>
          </details>
        </div>
      </div>

      <div className="chat-log" ref={log} onScroll={() => {
        const element = log.current;
        if (element) stickToEnd.current = element.scrollHeight - element.scrollTop - element.clientHeight < 80;
      }}>
        <div className="chat-reading">
          {!loaded && busy && <p role="status" className="muted">正在载入对话…</p>}
          {loaded && messages.length === 0 && <p className="chat-empty">
            可以从上一节课的内容问起。
          </p>}
          {messages.map((message, index) => (
            <article key={index} className={"chat-message" + (message.role === "user" ? " chat-message--mine" : "")}>
              <strong>{message.role === "user" ? "我" : "学习助手"}</strong>
              <p>{message.text}</p>
              {message.sources.map((citation, i) => (
                <Citation key={i} citation={citation} openStudy={openStudy} />
              ))}
            </article>
          ))}
          {partial && <article className="chat-message"><strong>学习助手</strong><p>{partial}</p></article>}
        </div>
      </div>

      <div className="chat-footer">
        {status && <p role={failed ? "alert" : "status"}>{status}{failed && " "}
          {failed && <button className="plain" type="button" onClick={reload} disabled={busy}>重新加载</button>}
        </p>}
        {!compact && adviceCount > 0 && <div className="advice-link">
          <span>{adviceCount} 条学习建议待查看</span>
          <button type="button" className="plain" onClick={viewAdvice}>查看建议</button>
        </div>}
        <form className="composer" onSubmit={send}>
          <textarea rows={2} aria-label="向学习助手提问" maxLength={4000}
            placeholder="问问学习助手" value={draft} onChange={(event) => setDraft(event.target.value)} />
          <button disabled={!loaded || busy || remoteRunning || !draft.trim()}>
            {busy && loaded ? "处理中…" : "发送"}
          </button>
        </form>
      </div>
    </section>
  );
}
