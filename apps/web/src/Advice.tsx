import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import type { StudySource } from "./StudyWorkspace";
import { slidePageOf } from "./RichContent";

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

type GoalStep = { label: string; done: boolean };
type FollowupGoal = {
  id: string;
  title: string;
  course: string;
  due_label: string;
  created: number;
  steps: GoalStep[];
};

type RecordingSummary = {
  id: string;
  lesson_id: string;
  status: string;
  size: number;
  received: number;
};

type LessonSummary = {
  id: string;
  course: string;
  starts: number;
};

type Request = (path: string, init?: RequestInit) => Promise<any>;

const kindLabel = (name: string) => (name === "preview" ? "课前预习" : "课后巩固");
const errorText = (error: unknown) =>
  error instanceof Error ? error.message : "请求失败，请重试";

const stateLabels: Record<string, string> = {
  waiting: "稍后评估",
  running: "评估中",
  skipped: "免打扰或无需打扰",
  decided: "已生成",
  scheduled: "等待投递",
  published: "已发布",
  cancelled: "已取消",
  expired: "已到期",
  seen: "已查看",
  ignored: "已忽略",
};

const COMMON_TIMEZONES = [
  "Asia/Shanghai",
  "Asia/Hong_Kong",
  "Asia/Taipei",
  "Asia/Tokyo",
  "Asia/Singapore",
  "Europe/London",
  "America/New_York",
  "America/Los_Angeles",
  "UTC",
];

function recordingProgressPct(r: RecordingSummary) {
  if (r.status === "uploading") {
    return r.size > 0 ? Math.min(45, Math.max(8, Math.round((r.received / r.size) * 45))) : 20;
  }
  if (r.status === "saved") return 48;
  if (r.status === "queued") return 62;
  if (r.status === "transcribed") return 82;
  return 100;
}

function recordingStageLabel(status: string) {
  if (status === "uploading") return "正在上传课堂录音";
  if (status === "saved") return "录音已保存 · 待启动分析";
  if (status === "queued") return "语音转写排队处理中";
  if (status === "transcribed") return "已完成转写 · 正在对齐课件与提取重点";
  return "已完成";
}

export function Advice({
  request,
  openStudy,
  askAssistant,
  onOpenMemory,
}: {
  request: Request;
  openStudy: (source: StudySource) => void;
  askAssistant?: (prompt: string) => void;
  onOpenMemory?: () => void;
}) {
  const [items, setItems] = useState<Item[] | null>(null);
  const [records, setRecords] = useState<Decision[] | null>(null);
  const [prefs, setPrefs] = useState<Settings | null>(null);
  const [goals, setGoals] = useState<FollowupGoal[]>([]);
  const [activeRecordings, setActiveRecordings] = useState<Array<RecordingSummary & { course?: string }>>([]);

  const [goalFormOpen, setGoalFormOpen] = useState(false);
  const [goalTitle, setGoalTitle] = useState("");
  const [goalCourse, setGoalCourse] = useState("");
  const [goalDue, setGoalDue] = useState("");
  const [goalBusy, setGoalBusy] = useState(false);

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

  const loadBackgroundTasks = useCallback(async (signal?: AbortSignal) => {
    const [gRes, rRes, lRes] = await Promise.allSettled([
      request("advice/goals", { signal }),
      request("classroom/recordings", { signal }),
      request("classroom/lessons", { signal }),
    ]);
    if (signal?.aborted) return;
    if (gRes.status === "fulfilled") setGoals(gRes.value);
    if (rRes.status === "fulfilled") {
      const lessonMap: Record<string, string> = {};
      if (lRes.status === "fulfilled") {
        for (const l of lRes.value as LessonSummary[]) {
          lessonMap[l.id] = l.course;
        }
      }
      const inFlight = (rRes.value as RecordingSummary[])
        .filter((r) => ["uploading", "saved", "queued", "transcribed"].includes(r.status))
        .map((r) => ({ ...r, course: lessonMap[r.lesson_id] }));
      setActiveRecordings(inFlight);
    }
  }, [request]);

  useEffect(() => {
    const controller = new AbortController();
    function loadAll() {
      void loadInbox(controller.signal);
      void loadDecisions(controller.signal);
      void loadBackgroundTasks(controller.signal);
    }
    void loadSettings(controller.signal);
    loadAll();
    const timer = setInterval(loadAll, 30000);
    return () => {
      clearInterval(timer);
      controller.abort();
    };
  }, [loadInbox, loadDecisions, loadSettings, loadBackgroundTasks]);

  function refreshLists() {
    void loadInbox();
    void loadDecisions();
    void loadBackgroundTasks();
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
      if (action === "later") setActionStatus("已安排一小时后再次提醒");
      refreshLists();
    } catch (e) {
      setActionStatus(errorText(e));
    } finally {
      setActionPending(false);
    }
  }

  async function createGoal(e: FormEvent) {
    e.preventDefault();
    if (!goalTitle.trim() || goalBusy) return;
    setGoalBusy(true);
    try {
      const created: FollowupGoal = await request("advice/goals", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: goalTitle.trim(),
          course: goalCourse.trim(),
          due_label: goalDue.trim(),
        }),
      });
      setGoals((prev) => [created, ...prev]);
      setGoalTitle("");
      setGoalCourse("");
      setGoalDue("");
      setGoalFormOpen(false);
    } catch (err) {
      setActionStatus(errorText(err));
    } finally {
      setGoalBusy(false);
    }
  }

  async function toggleGoalStep(goalId: string, stepIndex: number) {
    try {
      const updated: FollowupGoal = await request(`advice/goals/${goalId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ step_index: stepIndex }),
      });
      setGoals((prev) => prev.map((g) => (g.id === goalId ? updated : g)));
    } catch (err) {
      setActionStatus(errorText(err));
    }
  }

  async function removeGoal(goalId: string) {
    try {
      await request(`advice/goals/${goalId}`, { method: "DELETE" });
      setGoals((prev) => prev.filter((g) => g.id !== goalId));
    } catch (err) {
      setActionStatus(errorText(err));
    }
  }

  async function saveSettings(values: Settings) {
    setSaving(true);
    setPrefsStatus("");
    try {
      setPrefs(
        await request("advice/settings", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(values),
        }),
      );
      setPrefsStatus("提醒设置已保存");
      refreshLists();
    } catch (e) {
      setPrefsStatus(errorText(e));
    } finally {
      setSaving(false);
    }
  }

  const quietSummary = useMemo(() => {
    if (!prefs || prefs.quiet_from === prefs.quiet_to) {
      return "免打扰时段当前未开启 · 可在下方随时设定静默守护时间";
    }
    const fmt = (h: number) => String(h).padStart(2, "0") + ":00";
    return `🌙 免打扰守护已开启（${fmt(prefs.quiet_from)}–${fmt(prefs.quiet_to)} 自动静默低优提醒 · 每日上限 ${prefs.daily_limit} 次）`;
  }, [prefs]);

  return (
    <section className="followup-hub">
      <header className="followup-hub__head">
        <div>
          <div className="followup-hub__title">
            <h1>学习建议</h1>
            <span className="pill-badge pill-badge--sage">帮你跟进 · 后台守护与主动建议</span>
          </div>
          <p className="muted">结合真实课堂原声、标记疑问与练习记录，在合适时机主动为你托底跟进。</p>
        </div>
        <div className="row">
          {onOpenMemory && (
            <button type="button" className="plain" onClick={onOpenMemory}>
              关于你 · 记忆档案
            </button>
          )}
          <button type="button" className="plain" onClick={refreshLists}>
            刷新动态
          </button>
        </div>
      </header>

      {actionStatus && <p role="status" className="status-ok">{actionStatus}</p>}

      {/* Section 1: Ongoing Background Follow-ups */}
      <section className="followup-section">
        <div className="bar">
          <h2>后台持续跟进中</h2>
          <button type="button" className="plain" onClick={() => setGoalFormOpen((v) => !v)}>
            {goalFormOpen ? "收起" : "+ 新增学习跟进"}
          </button>
        </div>

        {goalFormOpen && (
          <form className="followup-goal-form" onSubmit={createGoal}>
            <div className="followup-goal-form__grid">
              <label>
                跟进目标
                <input
                  required
                  maxLength={160}
                  placeholder="例如：周五前吃透『红黑树旋转』或『非惯性系推导』"
                  value={goalTitle}
                  onChange={(e) => setGoalTitle(e.target.value)}
                />
              </label>
              <label>
                关联课程（选填）
                <input
                  maxLength={120}
                  placeholder="例如：数据结构"
                  value={goalCourse}
                  onChange={(e) => setGoalCourse(e.target.value)}
                />
              </label>
              <label>
                时间预期（选填）
                <input
                  maxLength={60}
                  placeholder="例如：本周五前"
                  value={goalDue}
                  onChange={(e) => setGoalDue(e.target.value)}
                />
              </label>
            </div>
            <div className="row">
              <small className="muted">创建后将自动拆解为「回听核对 → 笔记沉淀 → 自测巩固」三步守护进度</small>
              <button type="submit" disabled={goalBusy}>
                {goalBusy ? "正在添加…" : "交由助手跟进"}
              </button>
            </div>
          </form>
        )}

        {activeRecordings.map((rec) => {
          const pct = recordingProgressPct(rec);
          return (
            <article key={rec.id} className="followup-card followup-card--progress">
              <div className="bar">
                <strong>
                  {rec.course ? `《${rec.course}》` : ""}课堂录音转写与课件对齐 · {pct}%
                </strong>
                <small className="muted">{recordingStageLabel(rec.status)}</small>
              </div>
              <div className="smooth-progress" aria-label="课堂处理进度">
                <div className="smooth-progress__fill" style={{ width: `${pct}%` }} />
              </div>
            </article>
          );
        })}

        {goals.length === 0 && activeRecordings.length === 0 && !goalFormOpen && (
          <p className="followup-empty muted">
            当前暂无进行中的录音转写或阶段目标。你可以在对话流点击「+ 加入跟进」，或点右上角添加一个本周攻克小目标。
          </p>
        )}

        {goals.map((g) => {
          const doneCount = g.steps.filter((s) => s.done).length;
          return (
            <article key={g.id} className="followup-card">
              <div className="followup-goal__top">
                <div>
                  <strong>
                    {g.due_label ? `${g.due_label} · ` : ""}
                    {g.title}
                  </strong>
                  <p className="muted followup-goal__sub">
                    {g.course ? `${g.course} · ` : ""}已完成 {doneCount}/{g.steps.length} 步
                    {doneCount < g.steps.length
                      ? `（下一步：${g.steps.find((s) => !s.done)?.label}）`
                      : "（已全部达成！）"}
                  </p>
                </div>
                <div className="step-dots" role="group" aria-label="步骤打卡进度">
                  {g.steps.map((st, idx) => (
                    <button
                      key={idx}
                      type="button"
                      className={"step-dot" + (st.done ? " is-done" : "")}
                      title={`${st.done ? "已完成" : "点击标记完成"}：${st.label}`}
                      onClick={() => void toggleGoalStep(g.id, idx)}
                    >
                      {idx + 1}
                    </button>
                  ))}
                  <button
                    type="button"
                    className="icon-ghost-btn"
                    title="移除该跟进项"
                    onClick={() => void removeGoal(g.id)}
                  >
                    ×
                  </button>
                </div>
              </div>
            </article>
          );
        })}
      </section>

      {/* Section 2: Proactive Evidence-Based Advice Cards */}
      <section className="followup-section">
        <h2>今日主动建议</h2>
        {inboxError ? (
          <p role="alert">
            建议加载失败。{inboxError}{" "}
            <button type="button" onClick={() => void loadInbox()}>重试</button>
          </p>
        ) : items === null ? (
          <p role="status" className="muted">正在加载学习建议…</p>
        ) : items.length === 0 ? (
          <p className="followup-empty muted">当前没有需要处理的学习建议，你可以安心按自己的节奏学习。</p>
        ) : null}

        <div className="advice-card-list">
          {items?.map((m) => (
            <article
              key={m.id}
              className={"followup-card advice-action-card" + (m.state !== "published" ? " is-handled" : "")}
            >
              <div className="advice-action-card__head">
                <span className="pill-badge pill-badge--amber">
                  依据：{m.reason}
                </span>
                <span className="pill-badge pill-badge--sage">
                  {kindLabel(m.kind)} · {m.course}
                </span>
              </div>

              <p className="advice-action-card__body">{m.body}</p>

              <div className="advice-action-card__cta">
                <button
                  type="button"
                  onClick={() =>
                    openStudy({
                      recording_id: m.citation.recording_id,
                      segment: m.citation.segment,
                      quote: m.citation.quote,
                      start_ms: m.citation.start_ms,
                      course: m.course,
                      asset_id: m.citation.material_id || undefined,
                      page: slidePageOf(m.citation.chapter) || 1,
                    })
                  }
                >
                  去工作台巩固
                </button>
                {askAssistant && (
                  <button
                    type="button"
                    className="plain"
                    onClick={() =>
                      askAssistant(`继续聊聊《${m.course}》的这条${kindLabel(m.kind)}建议：${m.body}`)
                    }
                  >
                    跟助手聊聊
                  </button>
                )}

                {m.state === "published" ? (
                  <>
                    {([
                      ["seen", "已查看"],
                      ["later", "一小时后提醒"],
                      ["ignore", "忽略"],
                    ] as const)
                      .filter(
                        ([action]) =>
                          action !== "later" ||
                          m.expires === undefined ||
                          m.expires > Date.now() / 1000 + 3600,
                      )
                      .map(([action, label]) => (
                        <button
                          key={action}
                          type="button"
                          className="plain"
                          disabled={actionPending}
                          onClick={() => void submitAction(m, action)}
                        >
                          {label}
                        </button>
                      ))}
                  </>
                ) : (
                  <small className="advice-state-tag">{stateLabels[m.state] || m.state}</small>
                )}
              </div>

              <details className="advice-evidence-details">
                <summary>建议依据</summary>
                <div className="advice-evidence-body">
                  <button
                    type="button"
                    className="plain"
                    onClick={() =>
                      openStudy({
                        recording_id: m.citation.recording_id,
                        segment: m.citation.segment,
                        quote: m.citation.quote,
                        start_ms: m.citation.start_ms,
                        course: m.course,
                        asset_id: m.citation.material_id || undefined,
                        page: slidePageOf(m.citation.chapter) || 1,
                      })
                    }
                  >
                    在工作空间学习
                  </button>
                  <p className="muted">{m.reason}</p>
                  <blockquote>“{m.citation.quote}”</blockquote>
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
                </div>
              </details>
            </article>
          ))}
        </div>
      </section>

      {/* Calm Do-Not-Disturb Banner + Expandable Settings & Decision Log */}
      <div className="dnd-guardian-banner">
        <span>{quietSummary}</span>
      </div>

      <div className="followup-bottom-panels">
        <details className="followup-card">
          <summary>提醒设置</summary>
          {prefsError ? (
            <p role="alert">
              设置加载失败。{prefsError}{" "}
              <button type="button" onClick={() => void loadSettings()}>重试</button>
            </p>
          ) : !prefs ? (
            <p role="status">正在加载提醒设置…</p>
          ) : (
            <form
              className="followup-settings-form"
              onSubmit={(e) => {
                e.preventDefault();
                if (!saving) void saveSettings(prefs);
              }}
            >
              <div className="followup-toggles">
                {(["preview", "review", "android"] as const).map((k, i) => (
                  <label key={k} className="check-pill">
                    <input
                      type="checkbox"
                      disabled={saving}
                      checked={prefs[k]}
                      onChange={(e) => setPrefs({ ...prefs, [k]: e.target.checked })}
                    />
                    <span>{["课前预习提醒", "课后巩固建议", "Android 手机通知"][i]}</span>
                  </label>
                ))}
              </div>

              <div className="followup-settings-grid">
                <label>
                  时区
                  <input
                    list="common-timezones"
                    required
                    disabled={saving}
                    placeholder="Asia/Shanghai"
                    value={prefs.timezone}
                    onChange={(e) => setPrefs({ ...prefs, timezone: e.target.value })}
                  />
                  <datalist id="common-timezones">
                    {COMMON_TIMEZONES.map((tz) => (
                      <option key={tz} value={tz} />
                    ))}
                  </datalist>
                </label>

                <label>
                  免打扰开始（小时）
                  <select
                    disabled={saving}
                    value={prefs.quiet_from}
                    onChange={(e) => setPrefs({ ...prefs, quiet_from: Number(e.target.value) })}
                  >
                    {Array.from({ length: 24 }, (_, h) => (
                      <option key={h} value={h}>{String(h).padStart(2, "0")}:00</option>
                    ))}
                  </select>
                </label>

                <label>
                  免打扰结束（相同表示关闭）
                  <select
                    disabled={saving}
                    value={prefs.quiet_to}
                    onChange={(e) => setPrefs({ ...prefs, quiet_to: Number(e.target.value) })}
                  >
                    {Array.from({ length: 24 }, (_, h) => (
                      <option key={h} value={h}>{String(h).padStart(2, "0")}:00</option>
                    ))}
                  </select>
                </label>

                <label>
                  每日最多提醒次数
                  <input
                    type="number"
                    min={1}
                    max={10}
                    required
                    disabled={saving}
                    value={Number.isNaN(prefs.daily_limit) ? "" : prefs.daily_limit}
                    onChange={(e) => setPrefs({ ...prefs, daily_limit: e.target.valueAsNumber })}
                  />
                </label>
              </div>

              <div className="row">
                <button disabled={saving}>{saving ? "保存中…" : "保存提醒设置"}</button>
                {prefsStatus && <p role="status" className="status-ok">{prefsStatus}</p>}
              </div>
            </form>
          )}
        </details>

        <details className="followup-card">
          <summary>最近的主动决策轨迹（克制守护记录）</summary>
          {logError ? (
            <p role="alert">
              决策记录加载失败。{logError}{" "}
              <button type="button" onClick={() => void loadDecisions()}>重试</button>
            </p>
          ) : records === null ? (
            <p role="status">正在加载决策记录…</p>
          ) : records.length === 0 ? (
            <p className="muted">暂无决策记录。</p>
          ) : (
            <ul className="decision-timeline">
              {records.map((d) => (
                <li key={d.id}>
                  <span className="pill-badge pill-badge--sage">{kindLabel(d.kind)}</span>
                  <strong>{stateLabels[d.delivery || d.state] || d.state}</strong>
                  <span className="muted">{d.reason}</span>
                  {d.acknowledged ? <small className="status-ok">手机已接收</small> : null}
                </li>
              ))}
            </ul>
          )}
        </details>
      </div>
    </section>
  );
}
