import { useEffect, useState } from "react";

type Settings = {
  preview: boolean;
  review: boolean;
  android: boolean;
  timezone: string;
  quiet_from: number;
  quiet_to: number;
  daily_limit: number;
};
import type { StudySource } from "./StudyWorkspace";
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
  const [items, setItems] = useState<Item[]>([]);
  const [records, setRecords] = useState<Decision[]>([]);
  const [prefs, setPrefs] = useState<Settings | null>(null);
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  async function refresh() {
    const [rows, log] = await Promise.all([
      request("advice/inbox"),
      request("advice/decisions"),
    ]);
    setItems(rows);
    setRecords(log);
  }
  useEffect(() => {
    const controller = new AbortController();
    const options = { signal: controller.signal };
    async function load() {
      try {
        const [rows, log] = await Promise.all(
          ["inbox", "decisions"].map((p) => request("advice/" + p, options)),
        );
        if (!controller.signal.aborted) {
          setItems(rows);
          setRecords(log);
        }
      } catch (e) {
        if (!controller.signal.aborted) setStatus(String(e));
      }
    }
    void request("advice/settings", options)
      .then(setPrefs)
      .catch((e) => {
        if (!controller.signal.aborted) setStatus(String(e));
      });
    void load();
    const timer = setInterval(load, 60000);
    return () => {
      clearInterval(timer);
      controller.abort();
    };
  }, [request]);
  async function submit(path: string, method: string, data: unknown) {
    setBusy(true);
    setStatus("");
    try {
      await request("advice/" + path, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      });
      await refresh();
      if (path === "settings") setStatus("提醒设置已保存");
    } catch (e) {
      setStatus(e instanceof Error ? e.message : "请求失败");
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="assistant">
      <h1>学习建议</h1>
      {status && <p role="status">{status}</p>}
      {items.length === 0 && <p>当前没有需要处理的学习建议。</p>}
      {items.map((m) => (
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
              ].map(([action, label]) => (
                <button
                  key={action}
                  className="plain"
                  disabled={busy}
                  onClick={() =>
                    submit(m.id + "/action", "POST", {
                      action,
                      edition: m.edition,
                    })
                  }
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
      {prefs && (
        <details>
          <summary>提醒设置</summary>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void submit("settings", "PUT", prefs);
            }}
          >
            {(["preview", "review", "android"] as const).map((k, i) => (
              <label key={k}>
                <span>
                  <input
                    style={{ width: "auto" }}
                    type="checkbox"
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
                    value={prefs[k]}
                    onChange={(e) =>
                      setPrefs({ ...prefs, [k]: Number(e.target.value) })
                    }
                  />
                </label>
              ),
            )}
            <button disabled={busy}>保存提醒设置</button>
          </form>
        </details>
      )}
      <details>
        <summary>最近的主动决策</summary>
        {records.map((d) => (
          <p key={d.id}>
            {kind(d.kind)} · {state[d.delivery || d.state]} · {d.reason}
            {d.acknowledged ? " · 手机已接收" : ""}
          </p>
        ))}
      </details>
    </section>
  );
}
