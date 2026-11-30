import { useEffect, useRef, useState } from "react";
import "./StudyWorkspace.css";

export type StudySource = {
  recording_id?: string;
  segment?: number;
  asset_id?: string;
  page?: number;
  course?: string;
  quote?: string;
  start_ms?: number;
  name?: string;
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

function newId() {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  // randomUUID is available only in a secure context. Keep UUID v4 for LAN HTTP.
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
type Edge = { start: string; relation: string; end: string };
function ConceptMap({ edges }: { edges: Edge[] }) {
  const concepts = Array.from(
    new Set(edges.flatMap((edge) => [edge.start, edge.end])),
  );
  const [selected, choose] = useState(concepts[0]);
  const visible = edges.filter(
    (edge) => edge.start === selected || edge.end === selected,
  );
  return (
    <div className="concept-map">
      <label>
        查看概念
        <select value={selected} onChange={(e) => choose(e.target.value)}>
          {concepts.map((c) => (
            <option key={c}>{c}</option>
          ))}
        </select>
      </label>
      {visible.map((edge, i) => (
        <div key={i}>
          <button
            className="plain"
            aria-pressed={edge.start === selected}
            onClick={() => choose(edge.start)}
          >
            {edge.start}
          </button>
          <span>— {edge.relation} →</span>
          <button
            className="plain"
            aria-pressed={edge.end === selected}
            onClick={() => choose(edge.end)}
          >
            {edge.end}
          </button>
        </div>
      ))}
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
function inputSource(s: StudySource) {
  return {
    recording_id: s.recording_id,
    segment: s.segment,
    asset_id: s.asset_id,
    page: s.page,
  };
}
type Props = {
  request: (p: string, i?: RequestInit) => Promise<any>;
  assets: Asset[];
  initial: StudySource;
  active?: boolean;
};
export function StudyWorkspace({ request, assets, initial, active: visible = true }: Props) {
  const [source, select] = useState<StudySource>(initial);
  const [pageResult, setPageResult] = useState<PageResult | null>(null);
  const [pageRetry, retryPage] = useState(0);
  const [annotationDrafts, setAnnotationDrafts] = useState<Record<string, AnnotationDraft>>({});
  const [notes, setNotes] = useState<Note[]>([]),
    [activities, setActivities] = useState<Activity[]>([]);
  const [listLoading, setListLoading] = useState(true);
  const [listErrors, setListErrors] = useState({ notes: "", activities: "" });
  const [active, setActive] = useState<Activity | null>(null),
    [reply, setReply] = useState("");
  const [newNoteId, setNewNoteId] = useState(newId);
  const [openNote, setOpenNote] = useState<Note | null>(null);
  const [noteDrafts, setNoteDrafts] = useState<Record<string, NoteDraft>>({});
  const [status, setStatus] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  const audio = useRef<HTMLAudioElement>(null);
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
  const original = page && /\.(pdf|pptx?)$/i.test(page.name)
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
  useEffect(() => select(initial), [initial]);
  useEffect(() => {
    if (!visible) audio.current?.pause();
  }, [visible]);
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
    if (source.asset_id)
      void request(
        "workspace/materials/" +
          source.asset_id +
          "?page=" +
          (source.page || 1),
        { signal: c.signal },
      )
        .then((v) => {
          if (!c.signal.aborted) setPageResult({ key: pageKey, page: v });
        })
        .catch((e) => {
          if (!c.signal.aborted) setPageResult({ key: pageKey, error: errorText(e) });
        });
    return () => c.abort();
  }, [source.asset_id, source.page, pageKey, pageRetry, request]);
  async function run(f: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setStatus("");
    setError("");
    try {
      await f();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  function blank() {
    setOpenNote(null);
    if (noteDrafts[newNoteId]) select(noteDrafts[newNoteId].source);
  }
  function load(n: Note) {
    setOpenNote(n);
    select(n.source);
  }
  function editNote(nextTitle: string, nextContent: string) {
    setNoteDrafts((drafts) => {
      const previous = drafts[noteId];
      if (nextTitle === (openNote?.title ?? "") && nextContent === (openNote?.content ?? ""))
        return withoutDraft(drafts, noteId);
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
  function editAnnotation(value: string, base: Page) {
    setAnnotationDrafts((drafts) => value === base.annotation
      ? withoutDraft(drafts, pageKey)
      : {
          ...drafts,
          [pageKey]: {
            content: value,
            version: drafts[pageKey]?.version ?? base.annotation_version,
          },
        });
  }
  function activity(a: Activity) {
    setActive(a);
    setReply("");
    select(a.source);
    setActivities((prev) => [a, ...prev.filter((x) => x.id !== a.id)]);
  }
  return (
    <section className="study-workspace">
      <h1>学习工作空间</h1>
      {status && <p role="status">{status}</p>}
      {error && <p className="study-error" role="alert">{error}</p>}
      <fieldset disabled={busy}>
        <legend>课程资料</legend>
        <label>
          阅读资料
          <select
            value={source.asset_id || ""}
            onChange={(e) =>
              select(
                e.target.value ? { asset_id: e.target.value, page: 1 } : {},
              )
            }
          >
            <option value="">选择课程资料</option>
            {available.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>
        </label>
        {source.recording_id && (
          <div className="study-recording">
            <strong>{source.course ? `${source.course} · ` : ""}课堂录音</strong>
            {source.quote && <blockquote>{source.quote}</blockquote>}
            <audio
              key={`${source.recording_id}:${source.start_ms ?? 0}`}
              ref={audio}
              controls
              preload={source.start_ms === undefined ? "none" : "metadata"}
              src={`/api/classroom/recordings/${source.recording_id}/audio`}
              onLoadedMetadata={(e) => {
                if (source.start_ms === undefined) return;
                const player = e.currentTarget;
                player.currentTime = Math.min(player.duration || Infinity, Math.max(0, source.start_ms / 1000));
              }}
            />
          </div>
        )}
        {pageKey && !currentPage && <p role="status">正在加载资料…</p>}
        {pageError && (
          <div className="study-actions">
            <p className="study-error" role="alert">{pageError}</p>
            <button type="button" onClick={() => {
              setPageResult(null);
              retryPage((n) => n + 1);
            }}>重试加载</button>
          </div>
        )}
        {page && (
          <article>
            <h2>{page.name}</h2>
            <div className="bar">
              <button
                disabled={page.page === 1}
                onClick={() => select({ ...source, page: page.page - 1 })}
              >
                上一页
              </button>
              <span>
                {page.unit === "slide" ? "幻灯片" : "页"} {page.page} /{" "}
                {page.pages}
              </span>
              <button
                disabled={page.page === page.pages}
                onClick={() => select({ ...source, page: page.page + 1 })}
              >
                下一页
              </button>
              {original && <a href={original} target="_blank" rel="noreferrer">查看原页</a>}
            </div>
            {original && visible && (
              <iframe className="study-original" title={`${page.name} · 第 ${page.page} 页`} src={original} loading="lazy" />
            )}
            <p className="study-text">{page.text || "该页没有可提取的文字"}</p>
            <label>
              本页批注
              <textarea
                maxLength={8000}
                value={annotation}
                onChange={(e) => editAnnotation(e.target.value, page)}
              />
            </label>
            <div className="study-actions">
              <button
                disabled={!annotationDraft || annotationDraft.version !== page.annotation_version}
                onClick={() =>
                  run(async () => {
                    if (!annotationDraft) return;
                    const saved: Page = await api("annotation", "PUT", {
                      asset_id: source.asset_id,
                      page: page.page,
                      version: annotationDraft.version,
                      content: annotationDraft.content,
                    });
                    setPageResult((previous) => previous?.key === pageKey ? { key: pageKey, page: saved } : previous);
                    setAnnotationDrafts((drafts) => withoutDraft(drafts, pageKey));
                    setStatus("批注已保存");
                  })
                }
              >
                保存批注
              </button>
              {annotationDraft && <span className="study-muted">未保存</span>}
              {annotationDraft && <button type="button" className="plain" onClick={() => retryPage((n) => n + 1)}>重新读取本页</button>}
            </div>
            {annotationDraft && annotationDraft.version !== page.annotation_version && (
              <div className="study-conflict">
                <p>另一端已更新批注，草稿仍在输入框。</p>
                <details><summary>查看已保存的批注</summary><p>{page.annotation || "本页没有已保存批注"}</p></details>
                <div className="study-actions">
                  <button type="button" className="plain" onClick={() => setAnnotationDrafts((drafts) => ({
                    ...drafts, [pageKey]: { ...annotationDraft, version: page.annotation_version },
                  }))}>继续编辑草稿</button>
                  <button type="button" className="plain" onClick={() => setAnnotationDrafts((drafts) => withoutDraft(drafts, pageKey))}>采用已保存批注</button>
                </div>
              </div>
            )}
          </article>
        )}
      </fieldset>
      <fieldset disabled={busy}>
        <legend>学习笔记</legend>
        <div className="study-actions">
          <button onClick={blank}>新建笔记</button>
          {noteDrafts[newNoteId] && openNote && <span className="study-muted">新笔记有草稿</span>}
          <button className="plain" onClick={() => run(refresh)}>刷新列表</button>
        </div>
        {listLoading && <p role="status">正在加载笔记…</p>}
        {listErrors.notes && <p className="study-error" role="alert">{listErrors.notes}</p>}
        <ul>
          {notes.map((n) => (
            <li key={n.id}>
              <button
                className="plain"
                onClick={() =>
                  run(async () => load(await api("notes/" + n.id)))
                }
              >
                {n.title}
              </button>
              {noteDrafts[n.id] && <small className="study-muted"> 草稿</small>}
            </li>
          ))}
        </ul>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void run(async () => {
              const n: Note = await (!openNote
                ? api("notes", "POST", {
                    id: noteId,
                    title,
                    content,
                    source: inputSource(noteDraft?.source ?? source),
                  })
                : api("notes/" + noteId, "PUT", { title, content, revision: noteDraft?.revision ?? openNote.revision }));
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
              value={title}
              onChange={(e) => editNote(e.target.value, content)}
            />
          </label>
          <label>
            笔记正文
            <textarea
              rows={6}
              maxLength={64000}
              value={content}
              onChange={(e) => editNote(title, e.target.value)}
            />
          </label>
          <div className="study-actions">
            <button disabled={!!openNote && !!noteDraft && noteDraft.revision !== openNote.revision}>保存笔记</button>
            {noteDraft && <span className="study-muted">未保存</span>}
            {openNote && (
              <button
                type="button"
                className="plain"
                onClick={() => {
                  if (window.confirm("删除这篇笔记？"))
                    void run(async () => {
                      await api("notes/" + noteId, "DELETE");
                      setNoteDrafts((drafts) => withoutDraft(drafts, noteId));
                      noteUpdates.current += 1;
                      setNotes((rows) => rows.filter((row) => row.id !== noteId));
                      blank();
                      setStatus("笔记已删除");
                    });
                }}
              >
                删除笔记
              </button>
            )}
          </div>
          {noteDraft && openNote && noteDraft.revision !== openNote.revision && (
            <div className="study-conflict">
              <p>另一端已更新笔记，草稿仍在输入框。</p>
              <details><summary>查看已保存的笔记</summary><strong>{openNote.title}</strong><p>{openNote.content}</p></details>
              <div className="study-actions">
                <button type="button" className="plain" onClick={() => setNoteDrafts((drafts) => ({
                  ...drafts, [noteId]: { ...noteDraft, revision: openNote.revision },
                }))}>继续编辑草稿</button>
                <button type="button" className="plain" onClick={() => setNoteDrafts((drafts) => withoutDraft(drafts, noteId))}>采用已保存笔记</button>
              </div>
            </div>
          )}
        </form>
      </fieldset>
      <fieldset disabled={busy}>
        <legend>学习活动</legend>
        {listErrors.activities && <p className="study-error" role="alert">{listErrors.activities}</p>}
        {!(source.recording_id || source.asset_id) && (
          <p>选择一页资料，或从课堂建议打开一个片段，即可开始学习。</p>
        )}
        <div className="study-actions">
          {Object.entries(skills).map(([k, label]) => (
            <button
              key={k}
              disabled={!source.recording_id && !page}
              onClick={() =>
                run(async () =>
                  activity(
                    await api("activities", "POST", {
                      id: newId(),
                      kind: k,
                      source: inputSource(source),
                    }),
                  ),
                )
              }
            >
              {label}
            </button>
          ))}
        </div>
        {activities.length > 0 && (
          <details>
            <summary>历史学习活动</summary>
            <ul>
              {activities.map((a) => (
                <li key={a.id}>
                  <button className="plain" onClick={() => activity(a)}>
                    {skills[a.kind]} · {a.source.course || a.source.name} ·{" "}
                    {a.product.question ||
                      a.source.quote?.slice(0, 20) ||
                      "第 " + a.source.page + " 页"}
                  </button>
                </li>
              ))}
            </ul>
          </details>
        )}
        {active && (
          <article>
            <h2>{skills[active.kind]}</h2>
            <p>{active.product.question}</p>
            {active.kind === "quiz" && (
              <>
                {active.product.options?.map((option, i) => (
                  <button
                    key={i}
                    disabled={active.answer !== null}
                    onClick={() =>
                      run(async () =>
                        activity(
                          await api(
                            "activities/" + active.id + "/answer",
                            "POST",
                            { choice: i },
                          ),
                        ),
                      )
                    }
                  >
                    {option}
                  </button>
                ))}
                {active.answer && !Array.isArray(active.answer) && (
                  <p>
                    {active.answer.correct ? "回答正确" : "需要再看一遍"} ·{" "}
                    {active.product.explanation}
                  </p>
                )}
              </>
            )}
            {active.kind === "socratic" && (
              <>
                {Array.isArray(active.answer) &&
                  active.answer.map((t, i) => (
                    <div key={i}>
                      <blockquote>{t.text}</blockquote>
                      <p>{t.feedback}</p>
                      <strong>{t.question}</strong>
                    </div>
                  ))}
                {(!Array.isArray(active.answer) ||
                  active.answer.length < 10) && (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      void run(async () =>
                        activity(
                          await api(
                            "activities/" + active.id + "/reply",
                            "POST",
                            {
                              turn: Array.isArray(active.answer)
                                ? active.answer.length
                                : 0,
                              text: reply,
                            },
                          ),
                        ),
                      );
                    }}
                  >
                    <label>
                      我的推理
                      <input
                        required
                        maxLength={1200}
                        value={reply}
                        onChange={(e) => setReply(e.target.value)}
                      />
                    </label>
                    <button>继续讨论</button>
                  </form>
                )}
              </>
            )}
            {active.kind === "layers" && (
              <dl>
                {[
                  ["直观理解", active.product.intuition],
                  ["概念原理", active.product.principle],
                  ["迁移应用", active.product.transfer],
                ].map(([k, v]) => (
                  <div key={k}>
                    <dt>{k}</dt>
                    <dd>{v}</dd>
                  </div>
                ))}
              </dl>
            )}
            {active.kind === "graph" && (
              <ConceptMap key={active.id} edges={active.product.edges || []} />
            )}
          </article>
        )}
      </fieldset>
    </section>
  );
}
