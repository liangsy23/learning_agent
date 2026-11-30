import { useCallback, useEffect, useRef, useState } from "react";
import type { StudySource } from "./StudyWorkspace";

type Settings = {
  preview: boolean;
  review: boolean;
  android: boolean;
  timezone: string;
  quiet_from: number;
  quiet_to: number;
  daily_limit: number;
};
type Citation = {
  segment: number;
  quote: string;
  start_ms: number;
  recording_id: string;
  material_id: string | null;
  chapter: string;
};
type Item = {
  id: string;
  edition: number;
  expires?: number;
  course: string;
  body: string;
  reason: string;
  kind: string;
  state: string;
  citation: Citation;
};
type Decision = {
  id: string;
  kind: string;
  state: string;
  reason: string;
  delivery: string | null;
  acknowledged: number | null;
};
type Request = (path: string, init?: RequestInit) => Promise<any>;
const kind = (name: string) => (name === "preview" ? "课前预习" : "课后巩固");
const errorText = (error: unknown) =>
  error instanceof Error ? error.message : "请求失败，请重试";
const state: Record<string, string> = {
  waiting: "稍后评估",
  running: "评估中",
  skipped: "跳过",
  decided: "已生成",
  scheduled: "等待投递",
  published: "已发布",
  cancelled: "已取消",
  expired: "已到期",
  seen: "已查看",
  ignored: "已忽略",
};

export function Advice({
  request,
  openStudy,
}: {
  request: Request;
  openStudy: (source: StudySource) => void;
}) {
  const [items, setItems] = useState<Item[] | null>(null);
  const [records, setRecords] = useState<Decision[] | null>(null);
  const [prefs, setPrefs] = useState<Settings | null>(null);
  const [inboxError, setInboxError] = useState("");
  const [logError, setLogError] = useState("");
  const [prefsError, setPrefsError] = useState("");
  const [actionStatus, setActionStatus] = useState("");
  const [prefsStatus, setPrefsStatus] = useState("");
  const [actionPending, setActionPending] = useState(false);
  const [saving, setSaving] = useState(false);
  const inboxRequest = useRef(0);

  const loadInbox = useCallback(async (signal?: AbortSignal) => {
    const sequence = ++inboxRequest.current;
    setInboxError("");
    try {
      const rows = await request("advice/inbox", { signal });
      if (!signal?.aborted && inboxRequest.current === sequence) setItems(rows);
    } catch (e) {
      if (!signal?.aborted && inboxRequest.current === sequence) setInboxError(errorText(e));
    }
  }, [request]);
  const loadDecisions = useCallback(async (signal?: AbortSignal) => {
    setLogError("");
    try {
      const log = await request("advice/decisions", { signal });
      if (!signal?.aborted) setRecords(log);
    } catch (e) {
      if (!signal?.aborted) setLogError(errorText(e));
    }
  }, [request]);
  const loadSettings = useCallback(async (signal?: AbortSignal) => {
    setPrefsError("");
    try {
      const settings = await request("advice/settings", { signal });
      if (!signal?.aborted) setPrefs(settings);
    } catch (e) {
      if (!signal?.aborted) setPrefsError(errorText(e));
    }
  }, [request]);
  useEffect(() => {
    const controller = new AbortController();
    function load() {
      void loadInbox(controller.signal);
      void loadDecisions(controller.signal);
    }
    void loadSettings(controller.signal);
    load();
    const timer = setInterval(load, 60000);
    return () => {
      clearInterval(timer);
      controller.abort();
    };
  }, [loadInbox, loadDecisions, loadSettings]);

  function refreshLists() {
    void loadInbox();
    void loadDecisions();
  }
  async function submitAction(item: Item, action: string) {
    setActionPending(true);
    setActionStatus("");
    try {
      await request("advice/" + item.id + "/action", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action, edition: item.edition }),
      });
      setItems((rows) =>
        rows?.flatMap((row) => {
          if (row.id !== item.id) return [row];
          if (action === "later") return [];
          return [{ ...row, state: action === "seen" ? "seen" : "ignored" }];
        }) ?? null,
      );
      if (action === "later") setActionStatus("已安排一小时后提醒");
      refreshLists();
    } catch (e) {
      setActionStatus(errorText(e));
    } finally {
      setActionPending(false);
    }
  }
  async function saveSettings(values: Settings) {
    setSaving(true);
    setPrefsStatus("");
    try {
      setPrefs(await request("advice/settings", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(values),
      }));
      setPrefsStatus("提醒设置已保存");
      refreshLists();
    } catch (e) {
      setPrefsStatus(errorText(e));
    } finally {
      setSaving(false);
    }
  }
  return (
    <section className="assistant">
      <h1>学习建议</h1>
      {actionStatus && <p role="status">{actionStatus}</p>}
      {inboxError ? (
        <p role="alert">建议加载失败。{inboxError} <button onClick={() => void loadInbox()}>重试</button></p>
      ) : items === null ? (
        <p role="status">正在加载学习建议…</p>
      ) : items.length === 0 ? (
        <p>当前没有需要处理的学习建议。</p>
      ) : null}
      {items?.map((m) => (
        <article key={m.id}>
          <strong>
            {kind(m.kind)} · {m.course}
          </strong>
          <p>{m.body}</p>
          <details>
            <summary>建议依据</summary>
            <button
              onClick={() =>
                openStudy({
                  recording_id: m.citation.recording_id,
                  segment: m.citation.segment,
                  quote: m.citation.quote,
                  start_ms: m.citation.start_ms,
                  course: m.course,
                  asset_id: m.citation.material_id || undefined,
                  page: Number(m.citation.chapter?.match(/(\d+)$/)?.[1] || 1),
                })
              }
            >
              在工作空间学习
            </button>
            <p>{m.reason}</p>
            <blockquote>{m.citation.quote}</blockquote>
            <audio
              controls
              preload="none"
              src={
                "/api/classroom/recordings/" +
                m.citation.recording_id +
                "/audio#t=" +
                m.citation.start_ms / 1000
              }
            />
            {m.citation.material_id && (
              <a href={"/api/files/" + m.citation.material_id}>
                {m.citation.chapter || "关联资料"}
              </a>
            )}
          </details>
          {m.state === "published" ? (
            <div>
              {[
                ["seen", "已查看"],
                ["later", "一小时后提醒"],
                ["ignore", "忽略"],
              ].filter(([action]) =>
                action !== "later" || m.expires === undefined || m.expires > Date.now() / 1000 + 3600,
              ).map(([action, label]) => (
                <button
                  key={action}
                  className="plain"
                  disabled={actionPending}
                  onClick={() => void submitAction(m, action)}
                >
                  {label}
                </button>
              ))}
            </div>
          ) : (
            <small>{state[m.state]}</small>
          )}
        </article>
      ))}
      <details>
        <summary>提醒设置</summary>
        {prefsError ? (
          <p role="alert">设置加载失败。{prefsError} <button onClick={() => void loadSettings()}>重试</button></p>
        ) : !prefs ? (
          <p role="status">正在加载提醒设置…</p>
        ) : (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!saving) void saveSettings(prefs);
            }}
          >
            {(["preview", "review", "android"] as const).map((k, i) => (
              <label key={k}>
                <span>
                  <input
                    style={{ width: "auto" }}
                    type="checkbox"
                    disabled={saving}
                    checked={prefs[k]}
                    onChange={(e) =>
                      setPrefs({ ...prefs, [k]: e.target.checked })
                    }
                  />{" "}
                  {["课前预习", "课后巩固", "Android 通知"][i]}
                </span>
              </label>
            ))}
            <label>
              时区
              <input
                required
                disabled={saving}
                value={prefs.timezone}
                onChange={(e) =>
                  setPrefs({ ...prefs, timezone: e.target.value })
                }
              />
            </label>
            {(["quiet_from", "quiet_to", "daily_limit"] as const).map(
              (k, i) => (
                <label key={k}>
                  {
                    [
                      "免打扰开始（小时）",
                      "免打扰结束（相同表示关闭）",
                      "每日最多提醒次数",
                    ][i]
                  }
                  <input
                    type="number"
                    min={i === 2 ? 1 : 0}
                    max={i === 2 ? 10 : 23}
                    required
                    disabled={saving}
                    value={Number.isNaN(prefs[k]) ? "" : prefs[k]}
                    onChange={(e) =>
                      setPrefs({ ...prefs, [k]: e.target.valueAsNumber })
                    }
                  />
                </label>
              ),
            )}
            <button disabled={saving}>{saving ? "保存中…" : "保存提醒设置"}</button>
            {prefsStatus && <p role="status">{prefsStatus}</p>}
          </form>
        )}
      </details>
      <details>
        <summary>最近的主动决策</summary>
        {logError ? (
          <p role="alert">决策记录加载失败。{logError} <button onClick={() => void loadDecisions()}>重试</button></p>
        ) : records === null ? (
          <p role="status">正在加载决策记录…</p>
        ) : records.length === 0 ? (
          <p>暂无决策记录。</p>
        ) : null}
        {records?.map((d) => (
          <p key={d.id}>
            {kind(d.kind)} · {state[d.delivery || d.state]} · {d.reason}
            {d.acknowledged ? " · 手机已接收" : ""}
          </p>
        ))}
      </details>
    </section>
  );
}
