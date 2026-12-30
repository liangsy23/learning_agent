import { useEffect, useRef, useState } from "react";
import type { StudySource } from "./StudyWorkspace";
import { HistoryPanel } from "./PersonalTeaching";
import { chatClock } from "./chatFormatting";
import { CalmIcon } from "./CalmIcon";

type DoubtItem = {
  course: string;
  recording_id: string;
  segment: number;
  start_ms: number;
  quote: string;
};

type MemoryData = {
  style: string;
  rhythm: string;
  notes: string;
  text: string;
  synced: boolean;
  courses: string[];
  doubts: DoubtItem[];
  weak_topics: string[];
};

const STYLE_PRESETS = [
  "先给生活/物理直觉类比，再一步步展开严谨公式推导",
  "先列核心结论框架，再补充推导细节与易错点",
  "多用苏格拉底式反问启发我自己想通，不要直接给答案",
];

const RHYTHM_PRESETS = [
  "习惯晚上 20:00–22:00 集中复习，课前 30 分钟看简短预习卡",
  "碎片时间喜欢做 1 分钟快测，周末统一整理课堂笔记",
];

export function MemoryModal({
  open,
  onClose,
  request,
  openStudy,
}: {
  open: boolean;
  onClose: () => void;
  request: (path: string, init?: RequestInit) => Promise<any>;
  openStudy: (source: StudySource) => void;
}) {
  const [data, setData] = useState<MemoryData | null>(null);
  const [style, setStyle] = useState("");
  const [rhythm, setRhythm] = useState("");
  const [notes, setNotes] = useState("");
  const [editing, setEditing] = useState<"style" | "rhythm" | "notes" | null>(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");

  async function load() {
    setLoading(true);
    setError("");
    try {
      const res: MemoryData = await request("assistant/memory");
      setData(res);
      setStyle(res.style);
      setRhythm(res.rhythm);
      setNotes(res.notes);
    } catch (e) {
      setError(e instanceof Error ? e.message : "加载学习记忆失败");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (open) {
      setStatus("");
      setEditing(null);
      void load();
    }
  }, [open]);

  const drawer = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    drawer.current?.querySelector('button')?.focus({preventScroll:true});
    return () => { if (previous?.isConnected) previous.focus({preventScroll:true}); };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    function onKey(event: KeyboardEvent) {
      if (event.isComposing || event.defaultPrevented) return;
      if (event.key === 'Escape') {
        event.preventDefault();
        if (editing) cancelEdit();
        else close();
      }
      if (event.key === 'Tab') {
        const items = Array.from(drawer.current?.querySelectorAll<HTMLElement>('button:enabled, textarea:enabled, input:enabled, select:enabled, a[href], summary') || []).filter(el=>el.getClientRects().length);
        const first = items[0], last = items.at(-1);
        if (event.shiftKey && document.activeElement === first) {event.preventDefault();last?.focus();}
        if (!event.shiftKey && document.activeElement === last) {event.preventDefault();first?.focus();}
      }
    }
    document.addEventListener('keydown',onKey);
    return () => document.removeEventListener('keydown',onKey);
  }, [open, editing, data, saving, style, rhythm, notes, onClose]);

  if (!open) return null;

  function cancelEdit() {
    if (!data || !mayClose()) return;
    setStyle(data.style);
    setRhythm(data.rhythm);
    setNotes(data.notes);
    setEditing(null);
    setError('');
  }

  function mayClose() {
    const changed = data && (style !== data.style || rhythm !== data.rhythm || notes !== data.notes);
    return !saving && (!changed || window.confirm("放弃尚未保存的修改？"));
  }

  function close() {
    if (mayClose()) onClose();
  }

  async function save(field: "style" | "rhythm" | "notes") {
    if (saving) return;
    setSaving(true);
    setError("");
    setStatus("");
    try {
      const res = await request("assistant/memory", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ [field]: { style, rhythm, notes }[field] }),
      });
      setData((prev) => (prev ? { ...prev, ...res } : prev));
      setStyle(res.style);
      setRhythm(res.rhythm);
      setNotes(res.notes);
      setEditing(null);
      setStatus("已保存");
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存失败，请重试");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="modal-backdrop chat-profile" role="presentation" onClick={close}>
      <section
        ref={drawer}
        className="memory-drawer"
        role="dialog"
        aria-modal="true"
        aria-labelledby="memory-drawer-title"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="memory-drawer__head">
          <div>
            <div className="memory-drawer__title-row">
              <h2 id="memory-drawer-title">关于你</h2>
            </div>
          </div>
          <button type="button" className="plain" aria-label="收起" disabled={saving} onClick={close}><CalmIcon name="close"/></button>
        </div>

        {loading && <p role="status" className="muted">正在读取你的学习记忆档案…</p>}
        {error && <p role="alert">{error}</p>}
        {status && <p role="status" className="status-ok">{status}</p>}

        <HistoryPanel open={source=>{if(mayClose()){onClose();openStudy(source)}}}
          changed={()=>{void request('assistant/memory').then(latest=>setData(prev=>prev?{...prev,
            weak_topics:latest.weak_topics,doubts:latest.doubts}:prev)).catch(()=>setError('请重新打开刷新档案。'))}}/>
        {data && (
          <div className="memory-cards">
            <article className="memory-card">
              <div className="memory-card__top">
                <span className="pill-badge pill-badge--sage">讲解偏好</span>
                <button
                  type="button"
                  className="icon-ghost-btn"
                  disabled={saving || (editing !== null && editing !== "style")} onClick={() => editing === "style" ? void save("style") : setEditing("style")}
                >
                  {editing === "style" ? (saving ? "保存中…" : "保存") : "编辑"}
                </button>
              </div>
              {editing === "style" ? (
                <div className="memory-card__edit">
                  <textarea autoFocus aria-label="讲解偏好"
                    rows={3}
                    maxLength={500}
                    placeholder="告诉助手你喜欢的讲解方式，例如先举例还是先推公式…"
                    disabled={saving} value={style}
                    onChange={(e) => setStyle(e.target.value)}
                  />
                  <div className="chip-row">
                    {STYLE_PRESETS.map((preset) => (
                      <button
                        key={preset}
                        type="button"
                        className="micro-chip"
                        onClick={() => setStyle(preset)}
                      >
                        {preset}
                      </button>
                    ))}
                  </div>
                  <button type="button" className="chat-cancel" disabled={saving} onClick={cancelEdit}>取消编辑</button>
                </div>
              ) : (
                <p className="memory-card__body">
                  {style || "尚未设定专属讲解风格（点击右上角可快速选择或填写）"}
                </p>
              )}
            </article>

            <article className="memory-card">
              <div className="memory-card__top">
                <span className="pill-badge pill-badge--amber">近期薄弱与关注</span>
                <small className="muted">自动汇总自课堂疑问与错题</small>
              </div>
              {data.doubts.length === 0 && data.weak_topics.length === 0 ? (
                <p className="muted memory-card__body">
                  在课堂转写中点击「标记为我的疑问」或完成随堂练习后，这里会自动沉淀你的重点关注项。
                </p>
              ) : (
                <div className="chip-row memory-Focus-pills">
                  {data.doubts.map((d, idx) => (
                    <button
                      key={`${d.recording_id}-${d.segment}-${idx}`}
                      type="button"
                      className="focus-pill"
                      title={`点击回听：${d.quote}`}
                      onClick={() => {
                        if (!mayClose()) return;
                        onClose();
                        openStudy({
                          recording_id: d.recording_id,
                          segment: d.segment,
                          start_ms: d.start_ms,
                          course: d.course,
                          quote: d.quote,
                        });
                      }}
                    >
                      <span>{d.course} · {chatClock(d.start_ms)} · 回听</span>
                      {d.quote}
                    </button>
                  ))}
                  {data.weak_topics.map((topic, idx) => (
                    <span key={`w-${idx}`} className="focus-pill focus-pill--static">
                      错题巩固：{topic}
                    </span>
                  ))}
                </div>
              )}
            </article>

            <article className="memory-card">
              <div className="memory-card__top">
                <span className="pill-badge pill-badge--sage">学习节奏与在修课程</span>
                <button
                  type="button"
                  className="icon-ghost-btn"
                  disabled={saving || (editing !== null && editing !== "rhythm")} onClick={() => editing === "rhythm" ? void save("rhythm") : setEditing("rhythm")}
                >
                  {editing === "rhythm" ? (saving ? "保存中…" : "保存") : "编辑"}
                </button>
              </div>
              {editing === "rhythm" ? (
                <div className="memory-card__edit">
                  <textarea autoFocus aria-label="学习节奏与在修课程"
                    rows={2}
                    maxLength={400}
                    placeholder="例如：习惯晚上 20:00–22:00 集中复习…"
                    disabled={saving} value={rhythm}
                    onChange={(e) => setRhythm(e.target.value)}
                  />
                  <div className="chip-row">
                    {RHYTHM_PRESETS.map((preset) => (
                      <button
                        key={preset}
                        type="button"
                        className="micro-chip"
                        onClick={() => setRhythm(preset)}
                      >
                        {preset}
                      </button>
                    ))}
                  </div>
                  <button type="button" className="chat-cancel" disabled={saving} onClick={cancelEdit}>取消编辑</button>
                </div>
              ) : (
                <p className="memory-card__body">
                  {rhythm || "默认按课表自动感知课前预习与课后黄金复习窗口"}
                </p>
              )}
              {data.courses.length > 0 && (
                <div className="chip-row" style={{ marginTop: ".45rem" }}>
                  {data.courses.map((c) => (
                    <span key={c} className="course-tag">{c}</span>
                  ))}
                </div>
              )}
            </article>

            {editing === "notes" || notes ? (
              <article className="memory-card">
                <div className="memory-card__top">
                  <span className="pill-badge pill-badge--sage">补充习惯与阶段目标</span>
                  <button
                    type="button"
                    className="icon-ghost-btn"
                    disabled={saving || (editing !== null && editing !== "notes")} onClick={() => editing === "notes" ? void save("notes") : setEditing("notes")}
                  >
                    {editing === "notes" ? (saving ? "保存中…" : "保存") : "编辑"}
                  </button>
                </div>
                {editing === "notes" ? (
                  <><textarea autoFocus aria-label="补充习惯与阶段目标"
                    rows={3}
                    maxLength={500}
                    placeholder="补充任何希望助手长期记住的习惯、备考目标或背景…"
                    disabled={saving} value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                  />
                  <button type="button" className="chat-cancel" disabled={saving} onClick={cancelEdit}>取消编辑</button></>
                ) : (
                  <p className="memory-card__body">{notes}</p>
                )}
              </article>
            ) : (
              <button
                type="button"
                className="memory-add-btn"
                disabled={saving || editing !== null} onClick={() => setEditing("notes")}
              >
                + 补充新习惯或目标
              </button>
            )}

          </div>
        )}
      </section>
    </div>
  );
}
