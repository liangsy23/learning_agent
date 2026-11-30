import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import "./Classroom.css";

type Request = (path: string, init?: RequestInit) => Promise<any>;
type Lesson = {
  id: string;
  term: string;
  course: string;
  starts: number;
  ends: number;
  cancelled: boolean;
  teacher: string;
  location: string;
  teaching_week: number | null;
  week_pattern: "all" | "odd" | "even";
  material_id: string | null;
  chapter: string;
};
type Segment = { start_ms: number; end_ms: number; text: string };
type Evidence = { topic: string; segment: number; material_id: string | null; chapter: string };
type Recording = {
  id: string;
  lesson_id: string;
  status: string;
  size: number;
  received: number;
  error: string | null;
  segments: Segment[] | null;
  evidence: Evidence[] | null;
};
type Question = { recording_id: string; segment: number };
type Asset = { id: string; name: string };
type Listing<T> = { rows: T[] | null; error?: string };
type Feedback = { text: string; error?: boolean };

const patterns = { all: "每周", odd: "单周", even: "双周" };
const labels: Record<string, string> = {
  uploading: "上传中",
  saved: "已保存 · 待提交处理",
  queued: "等待处理",
  transcribed: "已转写 · 待分析",
  ready: "已完成",
  failed: "处理失败",
};
const advancing = new Set(["uploading", "queued", "transcribed"]);
const dayMs = 24 * 60 * 60 * 1000;
const localClock = new Intl.DateTimeFormat([], { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });

function localInput(d: Date) {
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

function lessonTime(l: Lesson) {
  const starts = new Date(l.starts * 1000);
  const ends = new Date(l.ends * 1000);
  return starts.toLocaleDateString() + " " + localClock.format(starts) + "–" +
    (starts.toDateString() !== ends.toDateString() ? "次日 " : "") + localClock.format(ends);
}

const freshDraft = {
  term: "",
  course: "",
  date: "",
  startTime: "",
  endTime: "",
  nextDay: false,
  teacher: "",
  location: "",
  material: "",
  chapter: "",
  repeat: false,
  firstWeek: "1",
  weekPattern: "all",
  weeks: "1",
};
type Draft = typeof freshDraft;
type Drafts = Record<string, Draft>;

function lessonDraft(lesson: Lesson): Draft {
  const [date, startTime] = localInput(new Date(lesson.starts * 1000)).split("T");
  const [endDate, endTime] = localInput(new Date(lesson.ends * 1000)).split("T");
  return {
    ...freshDraft,
    date,
    startTime,
    endTime,
    nextDay: endDate !== date,
    term: lesson.term,
    course: lesson.course,
    teacher: lesson.teacher,
    location: lesson.location,
    material: lesson.material_id || "",
    chapter: lesson.chapter,
  };
}

function scheduleTimes(draft: Draft) {
  const start = new Date(draft.date + "T" + draft.startTime);
  const nextDate = new Date(draft.date + "T12:00");
  if (draft.nextDay) nextDate.setDate(nextDate.getDate() + 1);
  const endDate = Number.isFinite(nextDate.getTime()) ? localInput(nextDate).slice(0, 10) : "";
  const end = new Date(endDate + "T" + draft.endTime);
  let error = "";
  if (draft.date && draft.startTime && draft.endTime) {
    if (!Number.isFinite(start.getTime()) || !Number.isFinite(end.getTime()) ||
        !localInput(start).startsWith(draft.date + "T" + draft.startTime) ||
        !localInput(end).startsWith(endDate + "T" + draft.endTime)) {
      error = "该日期与时间组合在本机时区内不可用";
    } else if (end <= start) {
      error = "下课时间必须晚于上课时间";
    } else if (end.getTime() - start.getTime() > dayMs) {
      error = "课次时长最多为 24 小时";
    }
  }
  return { start, end, error };
}

function weekValidation(draft: Draft) {
  if (!draft.repeat || !draft.firstWeek || !draft.weeks) return "";
  const first = Number(draft.firstWeek);
  const weeks = Number(draft.weeks);
  if (first + weeks - 1 > 52) return "覆盖的课次不能超出第 52 教学周";
  if (weeks === 1 && draft.weekPattern !== "all" &&
      first % 2 !== (draft.weekPattern === "odd" ? 1 : 0)) {
    return "所选范围没有符合单双周规则的课次";
  }
  return "";
}

function message(error: unknown) {
  return error instanceof Error ? error.message : "连接失败";
}

function Status({ feedback }: { feedback?: Feedback }) {
  if (!feedback) return null;
  return (
    <p className={"classroom-feedback" + (feedback.error ? " is-error" : "")}
       role={feedback.error ? "alert" : "status"}>{feedback.text}</p>
  );
}

function LoadState<T>({ listing, caption, retry }: {
  listing: Listing<T>;
  caption: string;
  retry: () => void;
}) {
  if (!listing.error) return listing.rows === null ? <p role="status">正在加载{caption}…</p> : null;
  return (
    <div className="classroom-load-error" role="alert">
      <span>{caption}刷新失败。{listing.rows !== null ? "下方仍显示上次加载的内容。" : "请稍后重试。"}{listing.error}</span>
      <button type="button" className="plain" onClick={retry}>重新加载</button>
    </div>
  );
}

function ScheduleEditor({ draft, lesson, assets, saving, blocked, feedback, change, close, save }: {
  draft: Draft;
  lesson: Lesson | null;
  assets: Asset[];
  saving: boolean;
  blocked: boolean;
  feedback?: Feedback;
  change: <K extends keyof Draft>(field: K, value: Draft[K]) => void;
  close: () => void;
  save: (draft: Draft, start: Date, end: Date) => void;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
    heading.current?.scrollIntoView({ block: "nearest" });
  }, [lesson?.id]);
  const { start, end, error } = scheduleTimes(draft);
  const weekError = lesson ? "" : weekValidation(draft);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!error && !weekError && draft.date && draft.startTime && draft.endTime) {
      save(draft, start, end);
    }
  }

  return (
    <section className="classroom-panel classroom-editor" aria-labelledby="classroom-editor-title">
      <div className="classroom-title-row">
        <h2 ref={heading} id="classroom-editor-title" tabIndex={-1}>{lesson ? "修改课次" : "添加课次"}</h2>
        <button type="button" className="plain" disabled={saving} onClick={close}>收起</button>
      </div>
      {lesson && <p className="classroom-muted">{lesson.course} · {lesson.term}</p>}
      <form className="classroom-form" onSubmit={submit}>
        <fieldset disabled={saving}>
          {!lesson && (
            <div className="classroom-fields classroom-two-fields">
              <label>学期<input name="term" value={draft.term} onChange={(e) => change("term", e.target.value)} required maxLength={120} /></label>
              <label>课程<input name="course" value={draft.course} onChange={(e) => change("course", e.target.value)} required maxLength={120} /></label>
            </div>
          )}
          <div className="classroom-fields classroom-time-fields">
            <label>上课日期<input type="date" name="date" value={draft.date} onChange={(e) => change("date", e.target.value)} required /></label>
            <label>上课时间<input type="time" name="startTime" value={draft.startTime} onChange={(e) => change("startTime", e.target.value)} required /></label>
            <label>下课时间<input type="time" name="endTime" value={draft.endTime} onChange={(e) => change("endTime", e.target.value)} required aria-invalid={!!error} aria-describedby={error ? "classroom-time-error" : undefined} /></label>
          </div>
          <label className="classroom-check">
            <input type="checkbox" checked={draft.nextDay} onChange={(e) => change("nextDay", e.target.checked)} />次日下课
          </label>
          {error && <p id="classroom-time-error" className="classroom-feedback is-error" role="alert">{error}</p>}
          {!lesson && (
            <>
              <label className="classroom-check">
                <input type="checkbox" checked={draft.repeat} onChange={(e) => change("repeat", e.target.checked)} />按教学周安排
              </label>
              {draft.repeat && (
                <>
                  <div className="classroom-fields classroom-week-fields">
                    <label>起始教学周<input type="number" name="first_week" min={1} max={52} value={draft.firstWeek} onChange={(e) => change("firstWeek", e.target.value)} required /></label>
                    <label>覆盖周数<input type="number" name="weeks" min={1} max={52} value={draft.weeks} onChange={(e) => change("weeks", e.target.value)} required aria-invalid={!!weekError} aria-describedby={weekError ? "classroom-week-error" : undefined} /></label>
                    <label>周次规则<select name="week_pattern" value={draft.weekPattern} onChange={(e) => change("weekPattern", e.target.value)}>
                      {Object.entries(patterns).map(([value, caption]) => <option key={value} value={value}>{caption}</option>)}
                    </select></label>
                  </div>
                  {weekError && <p id="classroom-week-error" className="classroom-feedback is-error" role="alert">{weekError}</p>}
                </>
              )}
            </>
          )}
          <details className="classroom-options">
            <summary>教师、地点和课件</summary>
            <div className="classroom-fields classroom-two-fields">
              <label>教师<input name="teacher" value={draft.teacher} onChange={(e) => change("teacher", e.target.value)} maxLength={120} /></label>
              <label>上课地点<input name="location" value={draft.location} onChange={(e) => change("location", e.target.value)} maxLength={120} /></label>
              <label>课件<select name="material" value={draft.material} onChange={(e) => change("material", e.target.value)}>
                <option value="">待关联</option>
                {assets.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
              </select></label>
              <label>课件章节或页码<input name="chapter" value={draft.chapter} onChange={(e) => change("chapter", e.target.value)} maxLength={240} /></label>
            </div>
          </details>
        </fieldset>
        <Status feedback={feedback} />
        <div className="classroom-actions">
          <button type="submit" disabled={blocked || !!error || !!weekError}>
            {saving ? "保存中…" : lesson ? "保存课次" : "添加到课表"}
          </button>
        </div>
      </form>
    </section>
  );
}

function RecordingCard({ recording: r, questions, busy, feedback, process, mark }: {
  recording: Recording;
  questions: Question[];
  busy: boolean;
  feedback?: Feedback;
  process: () => void;
  mark: (index: number) => void;
}) {
  const audio = useRef<HTMLAudioElement>(null);
  const [playbackError, setPlaybackError] = useState("");

  async function seek(segment: Segment) {
    if (!audio.current) return;
    setPlaybackError("");
    try {
      audio.current.currentTime = segment.start_ms / 1000;
      await audio.current.play();
    } catch {
      setPlaybackError("暂时无法播放录音，请重试");
    }
  }

  function openEvidence(segment: number) {
    const el = document.getElementById(r.id + "-" + segment);
    if (!el || !r.segments?.[segment]) return;
    el.closest("details")?.setAttribute("open", "");
    el.scrollIntoView({ block: "nearest" });
    void seek(r.segments[segment]);
  }

  return (
    <div className="classroom-recording">
      <div className="classroom-title-row">
        <strong>课堂录音</strong>
        <span className={"classroom-recording-state" + (r.status === "failed" ? " is-error" : "")}>
          {labels[r.status] || "状态暂不可用"}
        </span>
      </div>
      {r.error && <p className="classroom-feedback is-error" role="alert">{r.error}</p>}
      {r.status === "uploading" && r.size > 0 && (
        <progress aria-label="录音上传进度" max={r.size} value={Math.min(r.received, r.size)} />
      )}
      {r.status !== "uploading" && (
        <audio
          ref={audio}
          id={"audio-" + r.id}
          controls
          preload="none"
          aria-label="课堂录音"
          src={"/api/classroom/recordings/" + r.id + "/audio"}
        />
      )}
      {playbackError && <p className="classroom-feedback is-error" role="alert">{playbackError}</p>}
      {["saved", "failed"].includes(r.status) && (
        <button type="button" className="plain" disabled={busy} onClick={process}>
          {r.status === "failed" ? "重试转写和分析" : "提交语音转写和课堂分析"}
        </button>
      )}
      <Status feedback={feedback} />
      {r.segments && (
        <details className="classroom-transcript">
          <summary>带时间戳的转写</summary>
          {r.segments.map((s, i) => (
            <div key={i} id={r.id + "-" + i} className="classroom-segment">
              <button type="button" className="plain" onClick={() => void seek(s)}>{(s.start_ms / 1000).toFixed(1)} 秒</button>
              <span>{s.text}</span>
              {questions.some((q) => q.recording_id === r.id && q.segment === i) ? (
                <small>我有疑问</small>
              ) : (
                <button type="button" className="plain" disabled={busy} onClick={() => mark(i)}>标记为我的疑问</button>
              )}
            </div>
          ))}
        </details>
      )}
      {r.evidence && (
        <div className="classroom-evidence">
          <h3>教师实际讲授进度</h3>
          {r.evidence.length === 0 && <p>证据不足，待核对</p>}
          {r.evidence.map((v, i) => (
            <div className="classroom-actions" key={i}>
              <span>{v.topic}</span>
              <button type="button" className="plain" onClick={() => openEvidence(v.segment)}>听课堂出处</button>
              {v.material_id ? <a href={"/api/files/" + v.material_id}>{v.chapter || "课件"}</a> : <small>课件关联待核对</small>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export function Classroom({ request, assets, active = true }: {
  request: Request;
  assets: Asset[];
  active?: boolean;
}) {
  const [lessons, setLessons] = useState<Listing<Lesson>>({ rows: null });
  const [audio, setAudio] = useState<Listing<Recording>>({ rows: null });
  const [questions, setQuestions] = useState<Listing<Question>>({ rows: null });
  const [drafts, setDrafts] = useState<Drafts>({});
  const [editor, setEditor] = useState<string | null>(null);
  const [cancelTarget, setCancelTarget] = useState<Lesson | null>(null);
  const [feedback, setFeedback] = useState<Record<string, Feedback>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const requestVersion = useRef(0);
  const cancelDialog = useRef<HTMLDialogElement>(null);
  const edit = lessons.rows?.find((l) => l.id === editor) || null;

  const reload = useCallback(async (recordingsOnly = false) => {
    const version = ++requestVersion.current;
    if (!recordingsOnly) setRefreshing(true);
    const [recordings, list, marks] = await Promise.allSettled([
      request("classroom/recordings"),
      recordingsOnly ? null : request("classroom/lessons"),
      recordingsOnly ? null : request("classroom/questions"),
    ]);
    if (version !== requestVersion.current) return;
    function update<T>(result: PromiseSettledResult<T[]>, current: Listing<T>): Listing<T> {
      return result.status === "fulfilled" ? { rows: result.value } : { ...current, error: message(result.reason) };
    }
    setAudio((prev) => update(recordings, prev));
    if (!recordingsOnly) {
      setLessons((prev) => update(list, prev));
      setQuestions((prev) => update(marks, prev));
      setRefreshing(false);
    }
  }, [request]);

  useEffect(() => {
    void reload();
    return () => { requestVersion.current++; };
  }, [reload]);

  const waiting = audio.rows?.some((r) => advancing.has(r.status));
  useEffect(() => {
    if (!active || busy || refreshing || audio.error || !waiting) return;
    const refreshWhenVisible = () => {
      if (document.visibilityState === "visible") void reload(true);
    };
    const alarm = window.setTimeout(refreshWhenVisible, 8000);
    document.addEventListener("visibilitychange", refreshWhenVisible);
    return () => {
      window.clearTimeout(alarm);
      document.removeEventListener("visibilitychange", refreshWhenVisible);
    };
  }, [active, audio.rows, audio.error, busy, refreshing, waiting, reload]);

  useEffect(() => {
    const dialog = cancelDialog.current;
    if (active && cancelTarget) {
      if (dialog && !dialog.open) dialog.showModal();
    }
    else if (dialog?.open) dialog.close();
  }, [active, cancelTarget]);

  function setStatus(key: string, value?: Feedback) {
    setFeedback((prev) => {
      const next = { ...prev };
      if (value) next[key] = value;
      else delete next[key];
      return next;
    });
  }

  async function run(key: string, action: () => Promise<string>) {
    if (busy) return;
    setBusy(key);
    setStatus(key);
    try {
      setStatus(key, { text: await action() });
      await reload();
    } catch (e) {
      setStatus(key, { text: message(e), error: true });
    } finally {
      setBusy(null);
    }
  }

  function openEditor(key: string, lesson?: Lesson) {
    if (!feedback[key]?.error) setStatus(key);
    setDrafts((prev) => prev[key] ? prev : { ...prev, [key]: lesson ? lessonDraft(lesson) : { ...freshDraft } });
    setEditor(key);
  }

  function save(key: string, draft: Draft, start: Date, end: Date) {
    const editing = key !== "new";
    const slot = {
      teacher: draft.teacher,
      location: draft.location,
      starts: start.toISOString(),
      ends: end.toISOString(),
      material_id: draft.material || null,
      chapter: draft.chapter,
    };
    const body = editing ? slot : {
      ...slot,
      term: draft.term,
      course: draft.course,
      first_week: draft.repeat ? Number(draft.firstWeek) : 1,
      week_pattern: draft.repeat ? draft.weekPattern : "all",
      weeks: draft.repeat ? Number(draft.weeks) : 1,
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    };
    void run(key, async () => {
      const result = await request("classroom/" + (editing ? "lessons/" + key : "schedule"), {
        method: editing ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (editing) setLessons((prev) => ({
        ...prev,
        rows: prev.rows?.map((l) => l.id === key ? {
          ...l,
          teacher: slot.teacher,
          location: slot.location,
          starts: start.getTime() / 1000,
          ends: end.getTime() / 1000,
          material_id: slot.material_id,
          chapter: slot.chapter,
        } : l) || prev.rows,
      }));
      setDrafts((prev) => {
        const next = { ...prev };
        delete next[key];
        return next;
      });
      setEditor(null);
      return editing ? "课次已更新" : "已添加 " + result.created + " 个课次";
    });
  }

  function importCsv(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const file = new FormData(form).get("timetable");
    if (!(file instanceof File) || !file.size) {
      setStatus("csv", { text: "请选择有内容的 CSV 文件", error: true });
      return;
    }
    void run("csv", async () => {
      const result = await request("classroom/schedule/import", {
        method: "POST",
        headers: { "Content-Type": "text/csv; charset=utf-8" },
        body: file,
      });
      form.reset();
      return "已导入 " + result.created + " 个课次";
    });
  }

  function confirmCancel(lesson: Lesson) {
    setStatus("cancel-" + lesson.id);
    setCancelTarget(lesson);
  }

  function cancelLesson(lesson: Lesson) {
    void run("cancel-" + lesson.id, async () => {
      await request("classroom/lessons/" + lesson.id, { method: "DELETE" });
      setLessons((prev) => ({ ...prev, rows: prev.rows?.map((l) => l.id === lesson.id ? { ...l, cancelled: true } : l) || prev.rows }));
      setEditor((current) => current === lesson.id ? null : current);
      setCancelTarget(null);
      return "已取消本次课";
    });
  }

  function process(r: Recording) {
    void run(r.id, async () => {
      await request("classroom/recordings/" + r.id + "/process", { method: "POST" });
      setAudio((prev) => ({ ...prev, rows: prev.rows?.map((item) => item.id === r.id ? { ...item, status: "queued", error: null } : item) || prev.rows }));
      return "已提交处理";
    });
  }

  return (
    <article className="classroom">
      <div className="classroom-title-row classroom-page-heading">
        <h1>课程与课表</h1>
        <button type="button" disabled={!!busy} onClick={() => openEditor("new")}>添加课次</button>
      </div>
      {editor && drafts[editor] && (
        <ScheduleEditor
          draft={drafts[editor]} lesson={edit} assets={assets} saving={busy === editor} blocked={!!busy}
          feedback={feedback[editor]}
          change={(field, value) => setDrafts((prev) => ({ ...prev, [editor]: { ...prev[editor], [field]: value } }))}
          close={() => setEditor(null)}
          save={(draft, start, end) => save(editor, draft, start, end)}
        />
      )}
      <details className="classroom-panel classroom-csv">
        <summary>从 CSV 导入课表</summary>
        <p className="classroom-muted">时间使用北京时间。每行一项排课，单周或双周按教学周筛选。</p>
        <a href="/timetable-template.csv" download>下载 CSV 模板</a>
        <form className="classroom-form" onSubmit={importCsv}>
          <label>课表 CSV 文件<input name="timetable" type="file" accept=".csv,text/csv" required /></label>
          <div className="classroom-actions"><button type="submit" disabled={!!busy}>{busy === "csv" ? "导入中…" : "导入课表"}</button></div>
        </form>
        <Status feedback={feedback.csv} />
      </details>
      <section className="classroom-lessons" aria-labelledby="classroom-lessons-title">
        <div className="classroom-title-row">
          <h2 id="classroom-lessons-title">课次与录音</h2>
          <button type="button" className="plain" disabled={!!busy || refreshing} onClick={() => void reload()}>
            {refreshing ? "刷新中…" : "刷新"}
          </button>
        </div>
        {!editor && <Status feedback={feedback.new && !feedback.new.error ? feedback.new : undefined} />}
        <LoadState listing={lessons} caption="课表" retry={() => void reload()} />
        {lessons.rows?.length === 0 && !lessons.error && <p className="classroom-panel classroom-muted">暂无课次，可以添加课次或导入课表。</p>}
        {!!lessons.rows?.length && (
          <>
            <LoadState listing={audio} caption="课堂录音" retry={() => void reload()} />
            {!!audio.rows?.some((r) => r.segments?.length) && (
              <LoadState listing={questions} caption="疑问标记" retry={() => void reload()} />
            )}
            {lessons.rows.map((lesson) => (
              <section className="classroom-panel classroom-lesson" key={lesson.id}>
                <div className="classroom-title-row">
                  <div>
                    <h3>{lesson.course}</h3>
                    <p className="classroom-lesson-time">{lessonTime(lesson)}</p>
                  </div>
                  {lesson.cancelled && <span className="classroom-recording-state">已取消</span>}
                </div>
                <p className="classroom-muted">
                  {[
                    lesson.term,
                    lesson.teaching_week && "第 " + lesson.teaching_week + " 教学周（" + patterns[lesson.week_pattern] + "）",
                    lesson.teacher && "教师 " + lesson.teacher,
                    lesson.location && "地点 " + lesson.location,
                    lesson.chapter,
                  ].filter(Boolean).join(" · ")}
                </p>
                {!lesson.cancelled && (
                  <div className="classroom-actions">
                    <button type="button" className="plain" disabled={!!busy} onClick={() => openEditor(lesson.id, lesson)}>修改课次</button>
                    <button type="button" className="classroom-danger-link" disabled={!!busy} onClick={() => confirmCancel(lesson)}>取消本次课</button>
                  </div>
                )}
                {editor !== lesson.id && <Status feedback={feedback[lesson.id] && !feedback[lesson.id].error ? feedback[lesson.id] : undefined} />}
                {cancelTarget?.id !== lesson.id && <Status feedback={feedback["cancel-" + lesson.id]} />}
                {audio.rows?.filter((r) => r.lesson_id === lesson.id).map((r) => (
                  <RecordingCard
                    key={r.id} recording={r} questions={questions.rows || []} busy={!!busy}
                    feedback={feedback[r.id]}
                    process={() => process(r)}
                    mark={(i) => void run(r.id, async () => {
                      await request("classroom/recordings/" + r.id + "/questions/" + i, { method: "PUT" });
                      setQuestions((prev) => ({ ...prev, rows: [...(prev.rows || []), { recording_id: r.id, segment: i }] }));
                      return "已标记为我的疑问";
                    })}
                  />
                ))}
              </section>
            ))}
          </>
        )}
      </section>
      <dialog
        ref={cancelDialog}
        className="classroom-dialog"
        aria-labelledby="classroom-cancel-title"
        onCancel={(e) => { if (busy) e.preventDefault(); }}
        onClose={() => setCancelTarget(null)}
      >
        {cancelTarget && (
          <>
            <h2 id="classroom-cancel-title">取消本次课？</h2>
            <p>{cancelTarget.course} · {lessonTime(cancelTarget)}</p>
            <p className="classroom-muted">取消后，这节课的提醒将失效。</p>
            <Status feedback={feedback["cancel-" + cancelTarget.id]} />
            <div className="classroom-actions">
              <button type="button" className="plain" disabled={!!busy} onClick={() => setCancelTarget(null)}>保留课次</button>
              <button type="button" className="classroom-danger" disabled={!!busy} onClick={() => cancelLesson(cancelTarget)}>确认取消</button>
            </div>
          </>
        )}
      </dialog>
    </article>
  );
}
