import { useEffect, useRef, useState, type FormEvent } from "react";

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

async function call(path: string, signal: AbortSignal, init: RequestInit = {}) {
  const r = await fetch("/api/assistant/" + path, {
    ...init,
    signal,
    headers: { "Content-Type": "application/json", "X-Learning-Client": "1" },
  });
  if (!r.ok) {
    const data = await r.json().catch(() => ({}));
    throw new Error(
      typeof data.detail === "string" ? data.detail : "暂时无法连接学习助手",
    );
  }
  return r;
}
export function Assistant() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [partial, setPartial] = useState("");
  const [pref, setPref] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [loaded, setLoaded] = useState(false);
  const controller = useRef<AbortController | null>(null);
  async function run(task: (signal: AbortSignal) => Promise<void>) {
    controller.current?.abort();
    const c = new AbortController();
    controller.current = c;
    setBusy(true);
    setStatus("");
    try {
      await task(c.signal);
    } catch (e) {
      if (!c.signal.aborted)
        setStatus(e instanceof Error ? e.message : "连接中断");
    } finally {
      if (!c.signal.aborted) {
        setBusy(false);
        setPartial("");
      }
    }
  }
  function reload() {
    return run(async (signal) => {
      const [h, p] = await Promise.all(
        ["history", "preference"].map(async (path) =>
          (await call(path, signal)).json(),
        ),
      );
      setMessages(h.messages);
      setPref(p.text);
      setLoaded(true);
      if (h.running) setStatus("学习助手正在回答，稍后可刷新对话");
    });
  }
  useEffect(() => {
    void reload();
    return () => controller.current?.abort();
  }, []);
  function send(e: FormEvent) {
    e.preventDefault();
    const text = draft.trim();
    if (!text || busy) return;
    void run(async (signal) => {
      const r = await call("chat", signal, {
        method: "POST",
        body: JSON.stringify({ text }),
      });
      const reader = r.body?.pipeThrough(new TextDecoderStream()).getReader();
      if (!reader) throw new Error("浏览器无法打开回复流");
      setDraft("");
      setMessages((list) => [...list, { role: "user", text, sources: [] }]);
      let pending = "",
        done = false;
      try {
        while (true) {
          const chunk = await reader.read();
          if (chunk.done) break;
          pending += chunk.value;
          let newline;
          while ((newline = pending.indexOf("\n")) >= 0) {
            const event = JSON.parse(pending.slice(0, newline));
            pending = pending.slice(newline + 1);
            if (event.event === "delta") setPartial((s) => s + event.text);
            if (event.event === "error") throw new Error(event.text);
            if (event.event === "done") {
              done = true;
              setPartial("");
              setMessages((list) => [...list, event.message]);
            }
          }
        }
      } finally {
        reader.releaseLock();
      }
      if (!done) throw new Error("回复中断，可刷新对话查看结果");
    });
  }
  return (
    <section className="assistant">
      <div className="bar">
        <h1>学习助手</h1>
        <button className="plain" disabled={busy} onClick={reload}>
          刷新对话
        </button>
      </div>
      {loaded && (
        <details>
          <summary>学习偏好</summary>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void run(async (signal) => {
                await call("preference", signal, {
                  method: "PUT",
                  body: JSON.stringify({ text: pref }),
                });
                setStatus("学习偏好已保存");
              });
            }}
          >
            <label>
              你希望助手怎样讲解？
              <textarea
                value={pref}
                maxLength={1200}
                onChange={(e) => setPref(e.target.value)}
              />
            </label>
            <button disabled={busy}>保存偏好</button>
          </form>
        </details>
      )}
      {messages.map((m, i) => (
        <article key={i}>
          <strong>{m.role === "user" ? "我" : "学习助手"}</strong>
          <p>{m.text}</p>
          {m.sources.map((s, j) => (
            <details key={j}>
              <summary>
                出处 {j + 1} · {s.course} · {(s.start_ms / 1000).toFixed(1)} 秒
              </summary>
              <blockquote>{s.quote}</blockquote>
              <audio
                controls
                preload="none"
                src={
                  "/api/classroom/recordings/" +
                  s.recording_id +
                  "/audio#t=" +
                  s.start_ms / 1000
                }
              />
              {s.material_id && (
                <a href={"/api/files/" + s.material_id}>
                  {s.chapter || "查看课件"}
                </a>
              )}
            </details>
          ))}
        </article>
      ))}
      {partial && <p>{partial}</p>}
      {status && <p role="status">{status}</p>}
      <form onSubmit={send}>
        <label>
          向学习助手提问
          <textarea
            rows={3}
            maxLength={4000}
            placeholder="上节物理课讲了什么？"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
          />
        </label>
        <button disabled={busy || !draft.trim() || !loaded}>
          {busy ? "处理中…" : "发送"}
        </button>
      </form>
    </section>
  );
}
