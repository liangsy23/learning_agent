import { useEffect, useMemo, useRef, useState } from "react";
import type { ActiveContext, CoEditReceipt } from "./Assistant";
import { RichContent, formatPaddedClock } from "./RichContent";
import "./StudyWorkspace.css";
import ChatMarkdown from "./ChatMarkdown";

export type StudySource = {
  course_id?: string;
  recording_id?: string;
  segment?: number;
  asset_id?: string;
  page?: number;
  course?: string;
  quote?: string;
  start_ms?: number;
  name?: string;
  note_id?: string;
  activity_id?: string;
};

type Asset = { id: string; name: string };
type Note = {
  id: string;
  title: string;
  revision: number;
  source: StudySource;
  content: string;
};
type Page = {
  annotation: string;
  annotation_version: string;
  name: string;
  pages: number;
  unit: string;
  page: number;
  text: string;
};
type PageResult = { key: string; page: Page } | { key: string; error: string };
type NoteDraft = {
  title: string;
  content: string;
  source: StudySource;
  revision: number | null;
};
type AnnotationDraft = { content: string; version: string };
type Edge = { start: string; relation: string; end: string };

function newId() {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

function withoutDraft<T>(drafts: Record<string, T>, key: string) {
  const updated = { ...drafts };
  delete updated[key];
  return updated;
}

function errorText(error: unknown) {
  return error instanceof Error ? error.message : "请求失败，请重试";
}

export function ConceptMap({
  edges,
  onAskConcept,
}: {
  edges: Edge[];
  onAskConcept?: (concept: string) => void;
}) {
  const concepts = useMemo(
    () => Array.from(new Set(edges.flatMap((edge) => [edge.start, edge.end]))),
    [edges],
  );
  const [selected, choose] = useState(concepts[0] || "");

  useEffect(() => {
    if (concepts.length && !concepts.includes(selected)) {
      choose(concepts[0]);
    }
  }, [concepts, selected]);

  const layout = useMemo(() => {
    const count = Math.max(1, concepts.length);
    const cx = 260;
    const cy = 145;
    const rx = count <= 2 ? 115 : 175;
    const ry = count <= 2 ? 60 : 98;
    const map: Record<string, { x: number; y: number }> = {};
    concepts.forEach((c, idx) => {
      if (count === 1) {
        map[c] = { x: cx, y: cy };
        return;
      }
      const angle = -Math.PI / 2 + (idx * 2 * Math.PI) / count;
      map[c] = {
        x: Math.round(cx + rx * Math.cos(angle)),
        y: Math.round(cy + ry * Math.sin(angle)),
      };
    });
    return map;
  }, [concepts]);

  const visible = edges.filter((edge) => !selected || edge.start === selected || edge.end === selected);

  return (
    <div className="concept-map">
      <div className="concept-map__toolbar">
        <label className="concept-map__select">
          <span>聚焦概念</span>
          <select value={selected} onChange={(e) => choose(e.target.value)}>
            {concepts.map((c) => (
              <option key={c} value={c}>{c}</option>
            ))}
          </select>
        </label>
        {selected && onAskConcept && (
          <button
            type="button"
            className="plain"
            onClick={() => onAskConcept(`请结合课堂内容，帮我深入串讲「${selected}」与其他概念的关系`)}
          >
            围绕「{selected.slice(0, 10)}」追问
          </button>
        )}
      </div>

      {concepts.length > 0 && (
        <div className="concept-graph-box">
          <svg viewBox="0 0 520 290" className="concept-graph-svg" role="img" aria-label="概念关系可视化图谱">
            <defs>
              <marker id="kg-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M 0 1 L 9 5 L 0 9 z" fill="#6b8477" />
              </marker>
              <marker id="kg-arrow-active" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M 0 1 L 9 5 L 0 9 z" fill="#145b44" />
              </marker>
            </defs>

            {edges.map((edge, idx) => {
              const from = layout[edge.start];
              const to = layout[edge.end];
              if (!from || !to) return null;
              const isFocus = edge.start === selected || edge.end === selected;
              const dx = to.x - from.x;
              const dy = to.y - from.y;
              const dist = Math.hypot(dx, dy) || 1;
              const padStart = 38;
              const padEnd = 42;
              const sx = from.x + (dx / dist) * Math.min(padStart, dist * 0.32);
              const sy = from.y + (dy / dist) * Math.min(padStart, dist * 0.32);
              const ex = to.x - (dx / dist) * Math.min(padEnd, dist * 0.35);
              const ey = to.y - (dy / dist) * Math.min(padEnd, dist * 0.35);
              const mx = (sx + ex) / 2 - (dy / dist) * 14;
              const my = (sy + ey) / 2 + (dx / dist) * 14;
              return (
                <g key={idx} opacity={isFocus ? 1 : 0.32}>
                  <path
                    d={`M ${sx} ${sy} Q ${mx} ${my} ${ex} ${ey}`}
                    fill="none"
                    stroke={isFocus ? "#145b44" : "#8ba195"}
                    strokeWidth={isFocus ? 2 : 1.4}
                    markerEnd={isFocus ? "url(#kg-arrow-active)" : "url(#kg-arrow)"}
                  />
                  <rect
                    x={mx - Math.min(46, edge.relation.length * 6.5 + 8)}
                    y={my - 10}
                    width={Math.min(92, edge.relation.length * 13 + 16)}
                    height={19}
                    rx={9}
                    fill="#fffefa"
                    stroke={isFocus ? "#bfd5c6" : "#e2e4dc"}
                  />
                  <text
                    x={mx}
                    y={my + 3.5}
                    textAnchor="middle"
                    fontSize="10.5"
                    fill={isFocus ? "#145b44" : "#5a6961"}
                    fontWeight={isFocus ? "600" : "500"}
                  >
                    {edge.relation.slice(0, 8)}
                  </text>
                </g>
              );
            })}

            {concepts.map((c) => {
              const pos = layout[c];
              if (!pos) return null;
              const isSelected = c === selected;
              const isNeighbor = edges.some(
                (e) => (e.start === selected && e.end === c) || (e.end === selected && e.start === c),
              );
              const labelText = c.length > 8 ? c.slice(0, 7) + "…" : c;
              const w = Math.max(76, labelText.length * 13 + 24);
              return (
                <g
                  key={c}
                  className="concept-node"
                  transform={`translate(${pos.x}, ${pos.y})`}
                  onClick={() => choose(c)}
                  style={{ cursor: "pointer" }}
                >
                  <rect
                    x={-w / 2}
                    y={-18}
                    width={w}
                    height={36}
                    rx={18}
                    fill={isSelected ? "#145b44" : isNeighbor ? "#e6f0e9" : "#fffefa"}
                    stroke={isSelected ? "#145b44" : "#9fb5a8"}
                    strokeWidth={isSelected ? 2 : 1.3}
                  />
                  <text
                    x={0}
                    y={4.5}
                    textAnchor="middle"
                    fontSize="12"
                    fontWeight={isSelected ? "650" : "560"}
                    fill={isSelected ? "#ffffff" : "#1e2e26"}
                  >
                    {labelText}
                  </text>
                </g>
              );
            })}
          </svg>
        </div>
      )}

      <div className="concept-edge-list">
        {visible.map((edge, i) => (
          <div key={i} className="concept-edge-pill">
            <button
              type="button"
              className="plain"
              aria-pressed={edge.start === selected}
              onClick={() => choose(edge.start)}
            >
              {edge.start}
            </button>
            <span className="concept-rel">— {edge.relation} →</span>
            <button
              type="button"
              className="plain"
              aria-pressed={edge.end === selected}
              onClick={() => choose(edge.end)}
            >
              {edge.end}
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}

type Activity = {
  id: string;
  kind: string;
  source: StudySource;
  product: {
    question?: string;
    options?: string[];
    correct?: number;
    explanation?: string;
    edges?: Edge[];
    intuition?: string;
    principle?: string;
    transfer?: string;
  };
  answer:
    | null
    | { choice: number; correct: boolean }
    | { text: string; feedback: string; question: string }[];
};

const skills: Record<string, string> = {
  quiz: "练习题",
  socratic: "苏格拉底式学习",
  graph: "知识图谱",
  layers: "三层学习法",
};

const OPTION_LETTERS = ["A", "B", "C", "D"];

function inputSource(s: StudySource) {
  return {
    course_id: s.course_id,
    recording_id: s.recording_id,
    segment: s.segment,
    asset_id: s.asset_id,
    page: s.page,
  };
}

type StudioTab = "all" | "slides" | "notes" | "skills";

type Props = {
  request: (p: string, i?: RequestInit) => Promise<any>;
  assets: Asset[];
  initial: StudySource;
  active?: boolean;
  syncSignal?: number;
  recentReceipts?: CoEditReceipt[];
  onContextChange?: (ctx: ActiveContext | null) => void;
  onAskAssistant?: (prompt: string) => void;
};

export function StudyWorkspace({
  request,
  assets,
  initial,
  active: visible = true,
  syncSignal = 0,
  recentReceipts = [],
  onContextChange,
  onAskAssistant,
}: Props) {
  const [tab, setTab] = useState<StudioTab>("slides");
  const [source, select] = useState<StudySource>(initial);
  const [showRawText, setShowRawText] = useState(false);
  const [pageJump, setPageJump] = useState("");
  const [pageResult, setPageResult] = useState<PageResult | null>(null);
  const [pageRetry, retryPage] = useState(0);
  const [annotationDrafts, setAnnotationDrafts] = useState<Record<string, AnnotationDraft>>({});

  const [notes, setNotes] = useState<Note[]>([]);
  const [noteQuery, setNoteQuery] = useState("");
  const [activities, setActivities] = useState<Activity[]>([]);
  const [listLoading, setListLoading] = useState(true);
  const [listErrors, setListErrors] = useState({ notes: "", activities: "" });
  const [active, setActive] = useState<Activity | null>(null);
  const [reply, setReply] = useState("");

  const [newNoteId, setNewNoteId] = useState(newId);
  const [openNote, setOpenNote] = useState<Note | null>(null);
  const [noteDrafts, setNoteDrafts] = useState<Record<string, NoteDraft>>({});
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);

  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [noteBusy, setNoteBusy] = useState(false);
  const [annotationBusy, setAnnotationBusy] = useState(false);
  const [skillBusy, setSkillBusy] = useState(false);
  const [coEditFlash, setCoEditFlash] = useState<CoEditReceipt | null>(null);

  const audio = useRef<HTMLAudioElement>(null);
  const deleteDialogRef = useRef<HTMLDialogElement>(null);
  const noteUpdates = useRef(0);

  const noteId = openNote?.id ?? newNoteId;
  const noteDraft = noteDrafts[noteId];
  const title = noteDraft?.title ?? openNote?.title ?? "";
  const content = noteDraft?.content ?? openNote?.content ?? "";
  const pageKey = source.asset_id ? `${source.asset_id}:${source.page ?? 1}` : "";
  const currentPage = pageResult?.key === pageKey ? pageResult : null;
  const page = currentPage && "page" in currentPage ? currentPage.page : null;
  const pageError = currentPage && "error" in currentPage ? currentPage.error : "";
  const annotationDraft = annotationDrafts[pageKey];
  const annotation = annotationDraft?.content ?? page?.annotation ?? "";
  const hasDrafts = Object.keys(noteDrafts).length > 0 || Object.keys(annotationDrafts).length > 0;
  const original =
    page && /\.(pdf|pptx?)$/i.test(page.name)
      ? `/api/workspace/materials/${source.asset_id}/pdf#page=${page.page}`
      : "";
  const available = assets.filter((f) => /\.(pptx?|pdf|txt|md)$/i.test(f.name));

  const api = (p: string, method = "GET", body?: unknown) =>
    request("workspace/" + p, {
      method,
      ...(body
        ? {
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          }
        : {}),
    });

  async function refresh(signal?: AbortSignal) {
    setListLoading(true);
    const noteVersion = noteUpdates.current;
    const [n, a] = await Promise.allSettled([
      request("workspace/notes", { signal }),
      request("workspace/activities", { signal }),
    ]);
    if (signal?.aborted) return;
    if (n.status === "fulfilled" && noteVersion === noteUpdates.current) {
      setNotes(n.value);
    }
    if (a.status === "fulfilled") setActivities(a.value);
    setListErrors({
      notes: n.status === "rejected" ? errorText(n.reason) : "",
      activities: a.status === "rejected" ? errorText(a.reason) : "",
    });
    setListLoading(false);
  }

  useEffect(() => {
    const c = new AbortController();
    void refresh(c.signal);
    return () => c.abort();
  }, []);

  useEffect(() => {
    select(initial);
    if (initial.note_id) {
      void api("notes/" + initial.note_id)
        .then((loaded: Note) => {
          setOpenNote(loaded);
          if (loaded.source) select((prev) => ({ ...loaded.source, ...prev }));
        })
        .catch(() => {});
    }
  }, [initial]);

  useEffect(() => {
    if (!syncSignal) return;
    const latest = recentReceipts[recentReceipts.length - 1] || null;
    if (latest) {
      setCoEditFlash(latest);
      if (latest.kind === "note" && latest.note_id) {
        void api("notes/" + latest.note_id)
          .then((n: Note) => setOpenNote(n))
          .catch(() => {});
      }
      if (latest.kind === "annotation") {
        retryPage((n) => n + 1);
      }
    }
    void refresh();
  }, [syncSignal]);

  useEffect(() => {
    if (!onContextChange) return;
    if (!visible) {
      onContextChange(null);
      return;
    }
    onContextChange({
      course: source.course || openNote?.source?.course,
      asset_id: source.asset_id,
      asset_name: page?.name || source.name,
      page: page?.page || source.page,
      note_id: openNote?.id,
      note_title: openNote?.title,
      recording_id: source.recording_id,
      start_ms: source.start_ms,
    });
  }, [visible, source, page?.name, page?.page, openNote?.id, openNote?.title]);

  useEffect(() => {
    if (!visible) audio.current?.pause();
  }, [visible]);

  useEffect(() => {
    const dlg = deleteDialogRef.current;
    if (confirmDeleteOpen) {
      if (dlg && !dlg.open) dlg.showModal();
    } else if (dlg?.open) {
      dlg.close();
    }
  }, [confirmDeleteOpen]);

  useEffect(() => {
    if (!hasDrafts) return;
    function beforeUnload(event: BeforeUnloadEvent) {
      event.preventDefault();
      event.returnValue = "";
    }
    window.addEventListener("beforeunload", beforeUnload);
    return () => window.removeEventListener("beforeunload", beforeUnload);
  }, [hasDrafts]);

  useEffect(() => {
    const c = new AbortController();
    if (source.asset_id) {
      void request(
        "workspace/materials/" + source.asset_id + "?page=" + (source.page || 1),
        { signal: c.signal },
      )
        .then((v) => {
          if (!c.signal.aborted) {
            setPageResult({ key: pageKey, page: v });
            setPageJump(String(v.page));
          }
        })
        .catch((e) => {
          if (!c.signal.aborted) setPageResult({ key: pageKey, error: errorText(e) });
        });
    }
    return () => c.abort();
  }, [source.asset_id, source.page, pageKey, pageRetry, request]);

  async function runWith(setter: (v: boolean) => void, busyFlag: boolean, f: () => Promise<void>) {
    if (busyFlag) return;
    setter(true);
    setStatus("");
    setError("");
    try {
      await f();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setter(false);
    }
  }

  function blank() {
    setOpenNote(null);
    setCoEditFlash(null);
    if (noteDrafts[newNoteId]) select(noteDrafts[newNoteId].source);
  }

  function load(n: Note) {
    setOpenNote(n);
    select(n.source);
  }

  function editNote(nextTitle: string, nextContent: string) {
    setNoteDrafts((drafts) => {
      const previous = drafts[noteId];
      if (nextTitle === (openNote?.title ?? "") && nextContent === (openNote?.content ?? "")) {
        return withoutDraft(drafts, noteId);
      }
      return {
        ...drafts,
        [noteId]: {
          title: nextTitle,
          content: nextContent,
          source: previous?.source ?? openNote?.source ?? source,
          revision: previous?.revision ?? openNote?.revision ?? null,
        },
      };
    });
  }

  function appendToNote(snippetTitle: string, snippetBody: string) {
    const nextTitle = title.trim() || snippetTitle;
    const separator = content.trim() ? "\n\n" : "";
    editNote(nextTitle, content + separator + snippetBody);
    setStatus("已摘入笔记草稿，记得点击「保存笔记」");
  }

  function editAnnotation(value: string, base: Page) {
    setAnnotationDrafts((drafts) =>
      value === base.annotation
        ? withoutDraft(drafts, pageKey)
        : {
            ...drafts,
            [pageKey]: {
              content: value,
              version: drafts[pageKey]?.version ?? base.annotation_version,
            },
          },
    );
  }

  function selectActivity(a: Activity) {
    setActive(a);
    setReply("");
    select(a.source);
    setActivities((prev) => [a, ...prev.filter((x) => x.id !== a.id)]);
  }

  const filteredNotes = useMemo(() => {
    const q = noteQuery.trim().toLowerCase();
    if (!q) return notes;
    return notes.filter(
      (n) =>
        n.title.toLowerCase().includes(q) ||
        (n.source?.course || "").toLowerCase().includes(q),
    );
  }, [notes, noteQuery]);

  return (
    <section className="study-workspace">
      <div className="study-workspace__header">
        <div>
          <h1>学习工作空间</h1>
        </div>
        <div className="studio-tabs" role="tablist" aria-label="工作空间视图切换">
          {([
            ["slides", page ? `课件对照 · P.${page.page}` : "课件对照"],
            ["notes", coEditFlash?.kind === "note" ? "学习笔记 (刚更新)" : "学习笔记"],
            ["skills", "图谱与练习"],
          ] as Array<[StudioTab, string]>).map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={tab === key}
              className={"studio-tab" + (tab === key ? " is-active" : "")}
              onClick={() => setTab(key)}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {status && <p role="status" className="status-ok">{status}</p>}
      {error && <p className="study-error" role="alert">{error}</p>}

      {/* Top Evidence & Slide Stage */}
      <fieldset
        className="studio-card studio-card--materials"
        hidden={tab !== "all" && tab !== "slides"}
        disabled={annotationBusy}
      >
        <legend>课程资料与原声对照</legend>
        <div className="studio-material-picker">
          <label>
            阅读资料
            <select
              value={source.asset_id || ""}
              onChange={(e) =>
                select(e.target.value ? { ...source, asset_id: e.target.value, page: 1 } : {})
              }
            >
              <option value="">选择课程资料</option>
              {available.map((a) => (
                <option key={a.id} value={a.id}>{a.name}</option>
              ))}
            </select>
          </label>
          {page && onAskAssistant && (
            <div className="studio-quick-bar">
              <button
                type="button"
                className="plain"
                onClick={() => onAskAssistant(`帮我结合课堂讲解，详细解释《${page.name}》第 ${page.page} 页的核心内容`)}
              >
                💬 问助手这一页
              </button>
              <button
                type="button"
                className="plain"
                onClick={() =>
                  runWith(setSkillBusy, skillBusy, async () =>
                    selectActivity(
                      await api("activities", "POST", {
                        id: newId(),
                        kind: "quiz",
                        source: inputSource(source),
                      }),
                    ),
                  )
                }
              >
                ✓ 出题巩固
              </button>
            </div>
          )}
        </div>

        {source.recording_id && (
          <div className="study-recording-bar">
            <div className="study-recording-bar__meta">
              <span className="pill-badge pill-badge--sage">
                {source.course ? `${source.course} · ` : ""}课堂录音
                {source.start_ms !== undefined ? ` · ${formatPaddedClock(source.start_ms)}` : ""}
              </span>
              {source.quote && <span className="study-recording-quote">“{source.quote}”</span>}
            </div>
            <audio
              key={`${source.recording_id}:${source.start_ms ?? 0}`}
              ref={audio}
              controls
              preload={source.start_ms === undefined ? "none" : "metadata"}
              src={`/api/classroom/recordings/${source.recording_id}/audio`}
              onLoadedMetadata={(e) => {
                if (source.start_ms === undefined) return;
                const player = e.currentTarget;
                player.currentTime = Math.min(
                  player.duration || Infinity,
                  Math.max(0, source.start_ms / 1000),
                );
              }}
            />
          </div>
        )}

        {pageKey && !currentPage && <p role="status" className="muted">正在加载资料页面…</p>}
        {pageError && (
          <div className="study-actions">
            <p className="study-error" role="alert">{pageError}</p>
            <button
              type="button"
              onClick={() => {
                setPageResult(null);
                retryPage((n) => n + 1);
              }}
            >
              重试加载
            </button>
          </div>
        )}

        {page && (
          <article className="studio-slide-view">
            <div className="bar studio-slide-toolbar">
              <div className="studio-slide-title">
                <span className="pill-badge pill-badge--sage">P.{page.page}</span>
                <h2>{page.name}</h2>
              </div>
              <div className="studio-page-controls">
                <button
                  type="button"
                  className="plain"
                  disabled={page.page === 1}
                  onClick={() => select({ ...source, page: page.page - 1 })}
                >
                  上一页
                </button>
                <form
                  className="page-jump-form"
                  onSubmit={(e) => {
                    e.preventDefault();
                    const n = Number(pageJump);
                    if (Number.isInteger(n) && n >= 1 && n <= page.pages) {
                      select({ ...source, page: n });
                    }
                  }}
                >
                  <input
                    type="number"
                    min={1}
                    max={page.pages}
                    aria-label="跳转页码"
                    value={pageJump}
                    onChange={(e) => setPageJump(e.target.value)}
                  />
                  <span>/ {page.pages}</span>
                </form>
                <button
                  type="button"
                  className="plain"
                  disabled={page.page === page.pages}
                  onClick={() => select({ ...source, page: page.page + 1 })}
                >
                  下一页
                </button>
                {original && (
                  <button
                    type="button"
                    className="plain"
                    onClick={() => setShowRawText((v) => !v)}
                  >
                    {showRawText ? "收起提取文字" : "对照提取文字"}
                  </button>
                )}
                {original && (
                  <a href={original} target="_blank" rel="noreferrer" className="plain-link">
                    查看原页 ↗
                  </a>
                )}
              </div>
            </div>

            {original && visible && (
              <iframe
                key={original}
                className="study-original"
                title={`${page.name} · 第 ${page.page} 页`}
                src={original}
                loading="lazy"
              />
            )}

            <div className={"study-text-wrap" + (original && !showRawText ? " is-compact" : "")}>
              <p className="study-text">{page.text || "该页没有可提取的文字"}</p>
            </div>

            <div className="studio-annotation-box">
              <label>
                <span>
                  本页批注{" "}
                  {coEditFlash?.kind === "annotation" && coEditFlash.page === page.page && (
                    <span className="pill-badge pill-badge--sage">AI 协同新增</span>
                  )}
                </span>
                <textarea
                  rows={2}
                  maxLength={8000}
                  placeholder="随手记下这一页的重点或疑问，手机与助手均可同步读写…"
                  value={annotation}
                  onChange={(e) => editAnnotation(e.target.value, page)}
                />
              </label>
              <div className="study-actions">
                <button
                  type="button"
                  disabled={!annotationDraft || annotationDraft.version !== page.annotation_version}
                  onClick={() =>
                    runWith(setAnnotationBusy, annotationBusy, async () => {
                      if (!annotationDraft) return;
                      const saved: Page = await api("annotation", "PUT", {
                        asset_id: source.asset_id,
                        page: page.page,
                        version: annotationDraft.version,
                        content: annotationDraft.content,
                      });
                      setPageResult((previous) =>
                        previous?.key === pageKey ? { key: pageKey, page: saved } : previous,
                      );
                      setAnnotationDrafts((drafts) => withoutDraft(drafts, pageKey));
                      setStatus("批注已保存");
                    })
                  }
                >
                  {annotationBusy ? "保存中…" : "保存批注"}
                </button>
                {annotationDraft && <span className="study-muted">未保存</span>}
                {annotationDraft && (
                  <button type="button" className="plain" onClick={() => retryPage((n) => n + 1)}>
                    重新读取本页
                  </button>
                )}
              </div>

              {annotationDraft && annotationDraft.version !== page.annotation_version && (
                <div className="study-conflict">
                  <p>另一端或学习助手已更新批注，你的草稿仍在输入框中。</p>
                  <details>
                    <summary>查看已保存的批注</summary>
                    <p>{page.annotation || "本页没有已保存批注"}</p>
                  </details>
                  <div className="study-actions">
                    <button
                      type="button"
                      className="plain"
                      onClick={() =>
                        setAnnotationDrafts((drafts) => ({
                          ...drafts,
                          [pageKey]: { ...annotationDraft, version: page.annotation_version },
                        }))
                      }
                    >
                      继续编辑草稿
                    </button>
                    <button
                      type="button"
                      className="plain"
                      onClick={() => setAnnotationDrafts((drafts) => withoutDraft(drafts, pageKey))}
                    >
                      采用最新批注
                    </button>
                  </div>
                </div>
              )}
            </div>
          </article>
        )}
      </fieldset>

      {/* Bottom Dual Grid: Study Activities / Graph + Structured Markdown Notes */}
      <div className={"studio-bottom-grid" + (tab !== "all" ? " studio-bottom-grid--single" : "")}>
        <fieldset
          className="studio-card studio-card--skills"
          hidden={tab !== "all" && tab !== "skills"}
          disabled={skillBusy}
        >
          <legend>学习活动与互动图谱</legend>
          {listErrors.activities && <p className="study-error" role="alert">{listErrors.activities}</p>}
          {!(source.recording_id || source.asset_id) && (
            <p className="study-muted">先在上方选择一页课程资料，或从对话流点开一条课堂出处，即可启动互动学习。</p>
          )}
          <div className="study-actions">
            {Object.entries(skills).map(([k, label]) => (
              <button
                key={k}
                type="button"
                className={active?.kind === k ? "" : "plain"}
                disabled={!source.recording_id && !page}
                onClick={() =>
                  runWith(setSkillBusy, skillBusy, async () =>
                    selectActivity(
                      await api("activities", "POST", {
                        id: newId(),
                        kind: k,
                        source: inputSource(source),
                      }),
                    ),
                  )
                }
              >
                {skillBusy ? "生成中…" : label}
              </button>
            ))}
          </div>

          {activities.length > 0 && (
            <details className="studio-history-details">
              <summary>历史学习活动（{activities.length}）</summary>
              <ul className="studio-pill-list">
                {activities.slice(0, 20).map((a) => (
                  <li key={a.id}>
                    <button
                      type="button"
                      className={"micro-chip" + (active?.id === a.id ? " is-selected" : "")}
                      onClick={() => selectActivity(a)}
                    >
                      {skills[a.kind]} · {a.source.course || a.source.name || "课堂资料"} ·{" "}
                      {(a.product.question || a.source.quote?.slice(0, 18) || `第 ${a.source.page || 1} 页`).slice(0, 20)}
                    </button>
                  </li>
                ))}
              </ul>
            </details>
          )}

          {active && (
            <article className="activity-stage">
              <div className="bar">
                <h2>{skills[active.kind]}</h2>
                {active.source?.course && <span className="course-tag">{active.source.course}</span>}
              </div>
              {active.product.question && (
                <div className="activity-question">
                  <RichContent text={active.product.question} />
                </div>
              )}

              {active.kind === "quiz" && (
                <div className="quiz-stage">
                  <div className="quiz-options">
                    {active.product.options?.map((option, i) => {
                      const answered = active.answer && !Array.isArray(active.answer) ? active.answer : null;
                      const isChosen = answered?.choice === i;
                      const isCorrectOption = active.product.correct === i;
                      let stateClass = "";
                      if (answered) {
                        if (isCorrectOption) stateClass = " is-correct";
                        else if (isChosen && !answered.correct) stateClass = " is-wrong";
                      }
                      return (
                        <button
                          key={i}
                          type="button"
                          className={"quiz-option-card" + stateClass}
                          disabled={active.answer !== null}
                          onClick={() =>
                            runWith(setSkillBusy, skillBusy, async () =>
                              selectActivity(
                                await api(`activities/${active.id}/answer`, "POST", { choice: i }),
                              ),
                            )
                          }
                        >
                          <span className="quiz-option-letter">{OPTION_LETTERS[i] || i + 1}</span>
                          <span className="quiz-option-text">{option}</span>
                          {answered && isCorrectOption && <span className="quiz-option-tag">✓ 正确答案</span>}
                          {answered && isChosen && !answered.correct && <span className="quiz-option-tag is-err">你的选择</span>}
                        </button>
                      );
                    })}
                  </div>
                  {active.answer && !Array.isArray(active.answer) && (
                    <div className={"quiz-feedback" + (active.answer.correct ? " is-ok" : " is-review")}>
                      <strong>{active.answer.correct ? "✓ 回答正确" : "需要再看一遍"}</strong>
                      <p>{active.product.explanation}</p>
                      <div className="study-actions">
                        <button
                          type="button"
                          className="plain"
                          onClick={() =>
                            appendToNote(
                              `${active.source.course || "随堂"}错题与要点`,
                              `### 随堂练习记录\n- 题目：${active.product.question}\n- 解析：${active.product.explanation}`,
                            )
                          }
                        >
                          记入我的笔记
                        </button>
                        {onAskAssistant && (
                          <button
                            type="button"
                            className="plain"
                            onClick={() =>
                              onAskAssistant(`这道题「${active.product.question}」我还有点模糊，能换个角度再讲讲吗？`)
                            }
                          >
                            继续追问助手
                          </button>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {active.kind === "socratic" && (
                <div className="socratic-stage">
                  {Array.isArray(active.answer) &&
                    active.answer.map((t, i) => (
                      <div key={i} className="socratic-turn">
                        <blockquote className="socratic-mine">我的推理：{t.text}</blockquote>
                        <p className="socratic-feedback">{t.feedback}</p>
                        <strong className="socratic-next">追问：{t.question}</strong>
                      </div>
                    ))}
                  {(!Array.isArray(active.answer) || active.answer.length < 10) && (
                    <form
                      onSubmit={(e) => {
                        e.preventDefault();
                        void runWith(setSkillBusy, skillBusy, async () =>
                          selectActivity(
                            await api(`activities/${active.id}/reply`, "POST", {
                              turn: Array.isArray(active.answer) ? active.answer.length : 0,
                              text: reply,
                            }),
                          ),
                        );
                      }}
                    >
                      <label>
                        我的推理
                        <textarea
                          rows={3}
                          required
                          maxLength={1200}
                          placeholder="写下你的推导思路或直觉猜测，助手会一步步引导你…"
                          value={reply}
                          onChange={(e) => setReply(e.target.value)}
                        />
                      </label>
                      <div className="study-actions">
                        <button>{skillBusy ? "思考中…" : "继续讨论"}</button>
                        {Array.isArray(active.answer) && active.answer.length > 0 && (
                          <button
                            type="button"
                            className="plain"
                            onClick={() => {
                              const summary = (active.answer as { text: string; feedback: string }[])
                                .map((turn, idx) => `${idx + 1}. 推理：${turn.text}\n   点拨：${turn.feedback}`)
                                .join("\n");
                              appendToNote("苏格拉底推演总结", `### 推演问题：${active.product.question}\n${summary}`);
                            }}
                          >
                            沉淀进笔记
                          </button>
                        )}
                      </div>
                    </form>
                  )}
                </div>
              )}

              {active.kind === "layers" && (
                <div className="layers-stage">
                  {([
                    ["01 · 直观理解", active.product.intuition],
                    ["02 · 概念原理", active.product.principle],
                    ["03 · 迁移应用", active.product.transfer],
                  ] as const).map(([k, v]) => (
                    <div key={k} className="layer-card">
                      <dt>{k}</dt>
                      <dd>{v ? <RichContent text={v} /> : null}</dd>
                    </div>
                  ))}
                </div>
              )}

              {active.kind === "graph" && (
                <ConceptMap
                  key={active.id}
                  edges={active.product.edges || []}
                  onAskConcept={onAskAssistant}
                />
              )}
            </article>
          )}
        </fieldset>

        <fieldset
          className="studio-card studio-card--notes"
          hidden={tab !== "all" && tab !== "notes"}
          disabled={noteBusy}
        >
          <legend>
            学习笔记
            {source.course ? ` · ${source.course}` : ""}
          </legend>

          {coEditFlash?.kind === "note" && (
            <div className="coedit-highlight-banner">
              <div className="coedit-highlight-banner__head">
                <strong>AI 协同新增</strong>
                <span className="pill-badge pill-badge--sage">AI 协同新增</span>
              </div>
              <p>• {coEditFlash.preview}</p>
            </div>
          )}

          <div className="study-actions">
            <button type="button" onClick={blank}>新建笔记</button>
            {noteDrafts[newNoteId] && openNote && <span className="study-muted">新笔记有草稿</span>}
            <button type="button" className="plain" onClick={() => runWith(setNoteBusy, noteBusy, refresh)}>
              刷新列表
            </button>
            {notes.length > 3 && (
              <input
                type="search"
                className="note-search-input"
                placeholder="筛选笔记标题或课程…"
                value={noteQuery}
                onChange={(e) => setNoteQuery(e.target.value)}
              />
            )}
          </div>

          {listLoading && <p role="status" className="muted">正在加载笔记…</p>}
          {listErrors.notes && <p className="study-error" role="alert">{listErrors.notes}</p>}

          {filteredNotes.length > 0 && (
            <ul className="note-chip-list">
              {filteredNotes.map((n) => (
                <li key={n.id}>
                  <button
                    type="button"
                    className={"note-chip" + (openNote?.id === n.id ? " is-selected" : "")}
                    onClick={() =>
                      runWith(setNoteBusy, noteBusy, async () => load(await api("notes/" + n.id)))
                    }
                  >
                    <span>{n.title}</span>
                    {n.source?.course && <small className="note-chip__course">{n.source.course}</small>}
                    {noteDrafts[n.id] && <small className="note-chip__draft">草稿</small>}
                  </button>
                </li>
              ))}
            </ul>
          )}

          <form
            onSubmit={(e) => {
              e.preventDefault();
              void runWith(setNoteBusy, noteBusy, async () => {
                const n: Note = await (!openNote
                  ? api("notes", "POST", {
                      id: noteId,
                      title,
                      content,
                      source: inputSource(noteDraft?.source ?? source),
                    })
                  : api("notes/" + noteId, "PUT", {
                      title,
                      content,
                      revision: noteDraft?.revision ?? openNote.revision,
                    }));
                setNoteDrafts((drafts) => withoutDraft(drafts, noteId));
                if (!openNote) setNewNoteId(newId());
                noteUpdates.current += 1;
                setNotes((rows) => [n, ...rows.filter((row) => row.id !== n.id)]);
                setOpenNote(n);
                setStatus("笔记已保存");
              });
            }}
          >
            <label>
              笔记标题
              <input
                required
                maxLength={200}
                placeholder="例如：科里奥利力推导与非惯性系易错点"
                value={title}
                onChange={(e) => editNote(e.target.value, content)}
              />
            </label>
            <label>
              笔记正文
              <textarea
                rows={7}
                maxLength={64000}
                placeholder="支持 Markdown 与公式记录，也可以直接让左侧学习助手帮你整理补充…"
                value={content}
                onChange={(e) => editNote(title, e.target.value)}
              />
            </label>
            {content && <details><summary>阅读笔记</summary><ChatMarkdown text={content} note /></details>}
            <div className="study-actions">
              <button disabled={!!openNote && !!noteDraft && noteDraft.revision !== openNote.revision}>
                {noteBusy ? "保存中…" : "保存笔记"}
              </button>
              {noteDraft && <span className="study-muted">未保存</span>}
              {onAskAssistant && (title || content) && (
                <button
                  type="button"
                  className="plain"
                  onClick={() =>
                    onAskAssistant(
                      openNote
                        ? `请帮我检查并润色笔记《${openNote.title}》，把易错点补充得更清晰`
                        : `帮我围绕「${title || "当前课堂内容"}」整理一份条理清晰的复习笔记`,
                    )
                  }
                >
                  💬 让助手协同整理
                </button>
              )}
              {openNote && (
                <button
                  type="button"
                  className="plain danger-text"
                  onClick={() => setConfirmDeleteOpen(true)}
                >
                  删除笔记
                </button>
              )}
            </div>

            {noteDraft && openNote && noteDraft.revision !== openNote.revision && (
              <div className="study-conflict">
                <p>另一端或学习助手已更新这篇笔记，你的草稿仍在输入框中。</p>
                <details>
                  <summary>查看已保存的笔记</summary>
                  <strong>{openNote.title}</strong>
                  <p>{openNote.content}</p>
                </details>
                <div className="study-actions">
                  <button
                    type="button"
                    className="plain"
                    onClick={() =>
                      setNoteDrafts((drafts) => ({
                        ...drafts,
                        [noteId]: { ...noteDraft, revision: openNote.revision },
                      }))
                    }
                  >
                    继续编辑草稿
                  </button>
                  <button
                    type="button"
                    className="plain"
                    onClick={() => setNoteDrafts((drafts) => withoutDraft(drafts, noteId))}
                  >
                    采用最新笔记
                  </button>
                </div>
              </div>
            )}
          </form>
        </fieldset>
      </div>

      <dialog
        ref={deleteDialogRef}
        className="studio-dialog"
        aria-labelledby="delete-note-dialog-title"
        onClose={() => setConfirmDeleteOpen(false)}
      >
        <h2 id="delete-note-dialog-title">删除这篇笔记？</h2>
        <p className="muted">{openNote?.title} · 删除后无法恢复。</p>
        <div className="study-actions" style={{ justifyContent: "flex-end" }}>
          <button type="button" className="plain" onClick={() => setConfirmDeleteOpen(false)}>
            保留笔记
          </button>
          <button
            type="button"
            className="danger-solid-btn"
            onClick={() => {
              setConfirmDeleteOpen(false);
              void runWith(setNoteBusy, noteBusy, async () => {
                await api("notes/" + noteId, "DELETE");
                setNoteDrafts((drafts) => withoutDraft(drafts, noteId));
                noteUpdates.current += 1;
                setNotes((rows) => rows.filter((row) => row.id !== noteId));
                blank();
                setStatus("笔记已删除");
              });
            }}
          >
            确认删除
          </button>
        </div>
      </dialog>
    </section>
  );
}
