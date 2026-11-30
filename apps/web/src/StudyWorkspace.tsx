import { useEffect, useState } from "react";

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
};
export function StudyWorkspace({ request, assets, initial }: Props) {
  const [source, select] = useState<StudySource>(initial);
  const [page, setPage] = useState<Page | null>(null);
  const [annotation, mark] = useState("");
  const [notes, setNotes] = useState<Note[]>([]),
    [activities, setActivities] = useState<Activity[]>([]);
  const [active, setActive] = useState<Activity | null>(null),
    [reply, setReply] = useState("");
  const [id, setId] = useState(() => crypto.randomUUID() as string),
    [rev, setRev] = useState<number | null>(null);
  const [title, setTitle] = useState(""),
    [content, setContent] = useState("");
  const [status, setStatus] = useState(""),
    [busy, setBusy] = useState(false);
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
  async function refresh() {
    const [n, a] = await Promise.all([api("notes"), api("activities")]);
    setNotes(n);
    setActivities(a);
  }
  useEffect(() => {
    void refresh().catch((e) => setStatus(e.message));
  }, []);
  useEffect(() => {
    const c = new AbortController();
    setPage(null);
    if (source.asset_id)
      void request(
        "workspace/materials/" +
          source.asset_id +
          "?page=" +
          (source.page || 1),
        { signal: c.signal },
      )
        .then((v) => {
          if (!c.signal.aborted) {
            setPage(v);
            mark(v.annotation);
          }
        })
        .catch((e) => {
          if (!c.signal.aborted) setStatus(e.message);
        });
    return () => c.abort();
  }, [source.asset_id, source.page, request]);
  async function run(f: () => Promise<void>) {
    if (busy) return;
    setBusy(true);
    setStatus("");
    try {
      await f();
    } catch (e) {
      setStatus(e instanceof Error ? e.message : "请求失败");
    } finally {
      setBusy(false);
    }
  }
  function blank() {
    setRev(null);
    setId(crypto.randomUUID());
    setTitle("");
    setContent("");
  }
  function load(n: Note) {
    setRev(n.revision);
    setId(n.id);
    setTitle(n.title);
    setContent(n.content);
    select(n.source);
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
          <div>
            <p>{source.course} · 课堂出处</p>
            <blockquote>{source.quote}</blockquote>
            <audio
              controls
              preload="none"
              src={
                "/api/classroom/recordings/" +
                source.recording_id +
                "/audio#t=" +
                (source.start_ms || 0) / 1000
              }
            />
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
            </div>
            <p className="study-text">{page.text || "该页没有可提取的文字"}</p>
            <label>
              本页批注
              <textarea
                maxLength={8000}
                value={annotation}
                onChange={(e) => mark(e.target.value)}
              />
            </label>
            <button
              disabled={annotation === page.annotation}
              onClick={() =>
                run(async () => {
                  setPage(
                    await api("annotation", "PUT", {
                      asset_id: source.asset_id,
                      page: page.page,
                      version: page.annotation_version,
                      content: annotation,
                    }),
                  );
                  setStatus("批注已保存");
                })
              }
            >
              保存批注
            </button>
            {/\.(pdf|pptx?)$/i.test(page.name) && (
              <a
                href={
                  "/api/workspace/materials/" +
                  source.asset_id +
                  "/pdf#page=" +
                  page.page
                }
                target="_blank"
                rel="noreferrer"
              >
                查看原页
              </a>
            )}
          </article>
        )}
      </fieldset>
      <fieldset disabled={busy}>
        <legend>学习笔记</legend>
        <div className="study-actions">
          <button onClick={blank}>新建笔记</button>
          <button onClick={() => run(refresh)}>刷新列表</button>
        </div>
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
            </li>
          ))}
        </ul>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void run(async () => {
              const n = await (rev === null
                ? api("notes", "POST", {
                    id,
                    title,
                    content,
                    source: inputSource(source),
                  })
                : api("notes/" + id, "PUT", { title, content, revision: rev }));
              load(n);
              await refresh();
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
              onChange={(e) => setTitle(e.target.value)}
            />
          </label>
          <label>
            笔记正文
            <textarea
              rows={6}
              maxLength={64000}
              value={content}
              onChange={(e) => setContent(e.target.value)}
            />
          </label>
          <div className="study-actions">
            <button>保存笔记</button>
            {rev !== null && (
              <button
                type="button"
                className="plain"
                onClick={() => {
                  if (window.confirm("删除这篇笔记？"))
                    void run(async () => {
                      await api("notes/" + id, "DELETE");
                      blank();
                      await refresh();
                    });
                }}
              >
                删除笔记
              </button>
            )}
          </div>
        </form>
      </fieldset>
      <fieldset disabled={busy}>
        <legend>学习活动</legend>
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
                      id: crypto.randomUUID(),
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
