import SchoolImport from "./SchoolImport";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import type { StudySource } from "./StudyWorkspace";
import { formatPaddedClock, slidePageOf } from "./RichContent";
import "./Classroom.css";

type Request = (path: string, init?: RequestInit) => Promise<any>;
type Lesson = {
  id: string;
  course_id: string;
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
  pending_marks_ms?: number[];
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
const WEEKDAY_NAMES = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"];

function localInput(d: Date) {
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

function lessonTime(l: Lesson) {
  const starts = new Date(l.starts * 1000);
  const ends = new Date(l.ends * 1000);
  return (
    starts.toLocaleDateString() +
    " " +
    localClock.format(starts) +
    "–" +
    (starts.toDateString() !== ends.toDateString() ? "次日 " : "") +
    localClock.format(ends)
  );
}

function startOfMonday(base: Date) {
  const d = new Date(base);
  d.setHours(0, 0, 0, 0);
  const day = d.getDay();
  const offset = day === 0 ? -6 : 1 - day;
  d.setDate(d.getDate() + offset);
  return d;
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
    if (
      !Number.isFinite(start.getTime()) ||
      !Number.isFinite(end.getTime()) ||
      !localInput(start).startsWith(draft.date + "T" + draft.startTime) ||
      !localInput(end).startsWith(endDate + "T" + draft.endTime)
    ) {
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
  if (
    weeks === 1 &&
    draft.weekPattern !== "all" &&
    first % 2 !== (draft.weekPattern === "odd" ? 1 : 0)
  ) {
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
    <p
      className={"classroom-feedback" + (feedback.error ? " is-error" : "")}
      role={feedback.error ? "alert" : "status"}
    >
      {feedback.text}
    </p>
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
      <span>
        {caption}刷新失败。{listing.rows !== null ? "下方仍显示上次加载的内容。" : "请稍后重试。"}
        {listing.error}
      </span>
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

  const previewCount = useMemo(() => {
    if (lesson || !draft.repeat) return 1;
    const first = Number(draft.firstWeek) || 1;
    const count = Number(draft.weeks) || 1;
    let total = 0;
    for (let w = first; w < first + count; w++) {
      if (draft.weekPattern === "all") total++;
      else if (draft.weekPattern === "odd" && w % 2 === 1) total++;
      else if (draft.weekPattern === "even" && w % 2 === 0) total++;
    }
    return total;
  }, [lesson, draft.repeat, draft.firstWeek, draft.weeks, draft.weekPattern]);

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
              <label>学期<input name="term" placeholder="例如：2026 秋季学期" value={draft.term} onChange={(e) => change("term", e.target.value)} required maxLength={120} /></label>
              <label>课程<input name="course" placeholder="例如：大学物理" value={draft.course} onChange={(e) => change("course", e.target.value)} required maxLength={120} /></label>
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
                <input type="checkbox" checked={draft.repeat} onChange={(e) => change("repeat", e.target.checked)} />按教学周批量排课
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
                  {!weekError && <p className="classroom-muted">预计将生成 {previewCount} 节课次</p>}
                  {weekError && <p id="classroom-week-error" className="classroom-feedback is-error" role="alert">{weekError}</p>}
                </>
              )}
            </>
          )}
          <details className="classroom-options" open={Boolean(draft.teacher || draft.location || draft.material)}>
            <summary>教师、地点和关联课件</summary>
            <div className="classroom-fields classroom-two-fields">
              <label>教师<input name="teacher" value={draft.teacher} onChange={(e) => change("teacher", e.target.value)} maxLength={120} /></label>
              <label>上课地点<input name="location" value={draft.location} onChange={(e) => change("location", e.target.value)} maxLength={120} /></label>
              <label>课件<select name="material" value={draft.material} onChange={(e) => change("material", e.target.value)}>
                <option value="">待关联（可在下方我的文件上传）</option>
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

function RecordingCard({
  lesson,
  recording: r,
  questions,
  busy,
  feedback,
  process,
  mark,
  unmark,
  openStudy,
}: {
  lesson: Lesson;
  recording: Recording;
  questions: Question[];
  busy: boolean;
  feedback?: Feedback;
  process: () => void;
  mark: (index: number) => void;
  unmark: (index: number) => void;
  openStudy?: (source: StudySource) => void;
}) {
  const audio = useRef<HTMLAudioElement>(null);
  const [playbackError, setPlaybackError] = useState("");
  const [activeSeg, setActiveSeg] = useState<number | null>(null);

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
        <strong>课堂录音与音字回看</strong>
        <span className={"classroom-recording-state" + (r.status === "failed" ? " is-error" : "")}>
          {labels[r.status] || "状态暂不可用"}
        </span>
      </div>
      {r.error && <p className="classroom-feedback is-error" role="alert">{r.error}</p>}
      {r.pending_marks_ms && r.pending_marks_ms.length > 0 && (
        <p className="classroom-muted">
          ⚡ 课中已实时打点 {r.pending_marks_ms.length} 处疑问（{r.pending_marks_ms.map(formatPaddedClock).join("、")}），转写完成后将自动对齐到对应句子。
        </p>
      )}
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
          onTimeUpdate={(e) => {
            if (!r.segments?.length) return;
            const ms = e.currentTarget.currentTime * 1000;
            const idx = r.segments.findIndex((s) => ms >= s.start_ms && ms <= s.end_ms + 300);
            setActiveSeg(idx >= 0 ? idx : null);
          }}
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
          <summary>带时间戳的音字同步转写（{r.segments.length} 段）</summary>
          {r.segments.map((s, i) => {
            const marked = questions.some((q) => q.recording_id === r.id && q.segment === i);
            return (
              <div
                key={i}
                id={r.id + "-" + i}
                className={"classroom-segment" + (activeSeg === i ? " is-playing" : "") + (marked ? " is-marked" : "")}
              >
                <button type="button" className="plain segment-time-btn" onClick={() => void seek(s)}>
                  {formatPaddedClock(s.start_ms)}
                </button>
                <span className="segment-text">{s.text}</span>
                {marked ? (
                  <button
                    type="button"
                    className="doubt-badge-btn"
                    disabled={busy}
                    title="点击取消疑问标记"
                    onClick={() => unmark(i)}
                  >
                    ⚡ 我有疑问
                  </button>
                ) : (
                  <button type="button" className="plain" disabled={busy} onClick={() => mark(i)}>
                    标记为我的疑问
                  </button>
                )}
              </div>
            );
          })}
        </details>
      )}
      {r.evidence && (
        <div className="classroom-evidence">
          <h3>教师实际讲授进度</h3>
          {r.evidence.length === 0 && <p className="classroom-muted">证据不足，待核对</p>}
          {r.evidence.map((v, i) => {
            const page = slidePageOf(v.chapter);
            return (
              <div className="classroom-actions classroom-evidence-item" key={i}>
                <strong>{v.topic}</strong>
                <button type="button" className="plain" onClick={() => openEvidence(v.segment)}>
                  听课堂出处
                </button>
                {v.material_id ? (
                  <>
                    <a href={"/api/files/" + v.material_id}>{v.chapter || "课件"}</a>
                    {openStudy && (
                      <button
                        type="button"
                        className="plain"
                        onClick={() =>
                          openStudy({
                            recording_id: r.id,
                            segment: v.segment,
                            start_ms: r.segments?.[v.segment]?.start_ms,
                            quote: r.segments?.[v.segment]?.text,
                            course: lesson.course,
                            asset_id: v.material_id || undefined,
                            page: page || 1,
                          })
                        }
                      >
                        在伴学画布打开 →
                      </button>
                    )}
                  </>
                ) : (
                  <small className="classroom-muted">课件关联待核对</small>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

export function Classroom({ request, assets, active = true, openStudy }: {
  request: Request;
  assets: Asset[];
  active?: boolean;
  openStudy?: (source: StudySource) => void;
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

  const [viewMode, setViewMode] = useState<"both" | "week" | "list">("week");
  const [weekOffset, setWeekOffset] = useState(0);
  const [courseFilter, setCourseFilter] = useState("");
  const [hideCancelled, setHideCancelled] = useState(false);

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
    } else if (dialog?.open) {
      dialog.close();
    }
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
    setDrafts((prev) => (prev[key] ? prev : { ...prev, [key]: lesson ? lessonDraft(lesson) : { ...freshDraft } }));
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
      if (editing) {
        setLessons((prev) => ({
          ...prev,
          rows: prev.rows?.map((l) => (l.id === key ? {
            ...l,
            teacher: slot.teacher,
            location: slot.location,
            starts: start.getTime() / 1000,
            ends: end.getTime() / 1000,
            material_id: slot.material_id,
            chapter: slot.chapter,
          } : l)) || prev.rows,
        }));
      }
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
      setLessons((prev) => ({ ...prev, rows: prev.rows?.map((l) => (l.id === lesson.id ? { ...l, cancelled: true } : l)) || prev.rows }));
      setEditor((current) => (current === lesson.id ? null : current));
      setCancelTarget(null);
      return "已取消本次课";
    });
  }

  function process(r: Recording) {
    void run(r.id, async () => {
      await request("classroom/recordings/" + r.id + "/process", { method: "POST" });
      setAudio((prev) => ({
        ...prev,
        rows: prev.rows?.map((item) => (item.id === r.id ? { ...item, status: "queued", error: null } : item)) || prev.rows,
      }));
      return "已提交处理";
    });
  }

  const courseOptions = useMemo(() => {
    const names = new Set((lessons.rows || []).map((l) => l.course));
    return Array.from(names);
  }, [lessons.rows]);

  const filteredLessons = useMemo(() => {
    return (lessons.rows || []).filter((l) => {
      if (courseFilter && l.course !== courseFilter) return false;
      if (hideCancelled && l.cancelled) return false;
      return true;
    });
  }, [lessons.rows, courseFilter, hideCancelled]);

  const weekStart = useMemo(() => {
    const monday = startOfMonday(new Date());
    monday.setDate(monday.getDate() + weekOffset * 7);
    return monday;
  }, [weekOffset]);

  const weekDays = useMemo(() => {
    return Array.from({ length: 7 }, (_, i) => {
      const dayStart = new Date(weekStart);
      dayStart.setDate(weekStart.getDate() + i);
      const startSec = dayStart.getTime() / 1000;
      const endSec = startSec + 86400;
      const dayLessons = filteredLessons.filter((l) => l.starts >= startSec && l.starts < endSec);
      const isToday = dayStart.toDateString() === new Date().toDateString();
      return {
        label: WEEKDAY_NAMES[i],
        dateText: `${dayStart.getMonth() + 1}/${dayStart.getDate()}`,
        isToday,
        lessons: dayLessons,
      };
    });
  }, [weekStart, filteredLessons]);

  const nowSec = Date.now() / 1000;

  return (
    <article className="classroom">
      <div className="classroom-title-row classroom-page-heading">
        <div>
          <h1>课程与课表</h1>
          <p className="classroom-muted">统一管理学期周课表、课堂录音音字回看与课程关联资料</p>
        </div>
        <div className="classroom-actions">
          <div className="studio-tabs" role="group" aria-label="课表视图模式">
            <button type="button" className={"studio-tab" + (viewMode === "both" ? " is-active" : "")} onClick={() => setViewMode("both")}>周视图 + 列表</button>
            <button type="button" className={"studio-tab" + (viewMode === "week" ? " is-active" : "")} onClick={() => setViewMode("week")}>仅周课表</button>
            <button type="button" className={"studio-tab" + (viewMode === "list" ? " is-active" : "")} onClick={() => setViewMode("list")}>仅课次详情</button>
          </div>
          <button type="button" disabled={!!busy} onClick={() => openEditor("new")}>添加课次</button>
        </div>
      </div>

      {editor && drafts[editor] && (
        <ScheduleEditor
          draft={drafts[editor]}
          lesson={edit}
          assets={assets}
          saving={busy === editor}
          blocked={!!busy}
          feedback={feedback[editor]}
          change={(field, value) => setDrafts((prev) => ({ ...prev, [editor]: { ...prev[editor], [field]: value } }))}
          close={() => setEditor(null)}
          save={(draft, start, end) => save(editor, draft, start, end)}
        />
      )}

      <SchoolImport request={request} onImported={() => void reload()} />
      <details className="classroom-panel">
        <summary>管理课程 · 删除课程</summary>
        {[...new Map((lessons.rows || []).map(l => [l.course_id, l])).values()].map(l => <div className="row" key={l.course_id}>
          <span>{l.course} · {l.term}</span>
          <button type="button" className="plain" disabled={!!busy} onClick={() => {
            if (!window.confirm(`删除《${l.course}》及其全部课次、课堂录音和相关提醒？错题预约会取消，练习对话移入归档。课件和笔记会保留。`)) return;
            void run("delete-course", async () => { await request(`classroom/courses/${l.course_id}`, {method:"DELETE"}); await reload(); setCourseFilter(""); return "课程已删除"; });
          }}>删除课程</button>
        </div>)}
        <Status feedback={feedback["delete-course"]} />
      </details>
      <details className="classroom-panel classroom-csv">
        <summary>从 CSV 导入课表</summary>
        <p className="classroom-muted">时间使用北京时间。每行一项排课，单周或双周按教学周筛选。</p>
        <a href="/timetable-template.csv" download>下载 CSV 模板</a>
        <form className="classroom-form" onSubmit={importCsv}>
          <label>课表 CSV 文件<input name="timetable" type="file" accept=".csv,text/csv" required /></label>
          <div className="classroom-actions">
            <button type="submit" disabled={!!busy}>{busy === "csv" ? "导入中…" : "导入课表"}</button>
          </div>
        </form>
        <Status feedback={feedback.csv} />
      </details>

      {!!lessons.rows?.length && (
        <div className="classroom-filter-bar">
          <div className="classroom-actions">
            <select
              value={courseFilter}
              onChange={(e) => setCourseFilter(e.target.value)}
              aria-label="按课程筛选"
              style={{ width: "auto" }}
            >
              <option value="">全部课程（{courseOptions.length}）</option>
              {courseOptions.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
            <label className="classroom-check">
              <input type="checkbox" checked={hideCancelled} onChange={(e) => setHideCancelled(e.target.checked)} />
              隐藏已取消课次
            </label>
          </div>
          <button type="button" className="plain" disabled={!!busy || refreshing} onClick={() => void reload()}>
            {refreshing ? "刷新中…" : "刷新"}
          </button>
        </div>
      )}

      {/* Weekly Timetable Grid */}
      {viewMode !== "list" && !!lessons.rows?.length && (
        <section className="classroom-panel week-grid-panel" aria-label="本周课表网格">
          <div className="classroom-title-row">
            <h2>周课表预览</h2>
            <div className="classroom-actions">
              <button type="button" className="plain" onClick={() => setWeekOffset((w) => w - 1)}>← 上一周</button>
              <button type="button" className="plain" onClick={() => setWeekOffset(0)}>回到本周</button>
              <button type="button" className="plain" onClick={() => setWeekOffset((w) => w + 1)}>下一周 →</button>
            </div>
          </div>
          <div className="week-grid">
            {weekDays.map((day) => (
              <div key={day.label} className={"week-col" + (day.isToday ? " is-today" : "")}>
                <div className="week-col__head">
                  <strong>{day.label}</strong>
                  <small>{day.dateText}</small>
                </div>
                <div className="week-col__body">
                  {day.lessons.length === 0 ? (
                    <span className="week-empty">—</span>
                  ) : (
                    day.lessons.map((l) => {
                      const hasRec = audio.rows?.some((r) => r.lesson_id === l.id);
                      return (
                        <button
                          key={l.id}
                          type="button"
                          className={"week-slot" + (l.cancelled ? " is-cancelled" : "")}
                          onClick={() => {
                            if (viewMode === "week") setViewMode("both");
                            setTimeout(() => {
                              document.getElementById("lesson-card-" + l.id)?.scrollIntoView({ behavior: "smooth", block: "center" });
                            }, 50);
                          }}
                        >
                          <strong>{l.course}</strong>
                          <span>{localClock.format(new Date(l.starts * 1000))}–{localClock.format(new Date(l.ends * 1000))}</span>
                          {l.location && <small>{l.location}</small>}
                          {hasRec && <span className="week-slot__rec">🎙 有录音</span>}
                        </button>
                      );
                    })
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Detailed Lessons & Recordings */}
      <section
        className="classroom-lessons"
        aria-labelledby="classroom-lessons-title"
        hidden={viewMode === "week"}
      >
        <div className="classroom-title-row">
          <h2 id="classroom-lessons-title">课次与录音</h2>
          {!lessons.rows?.length && (
            <button type="button" className="plain" disabled={!!busy || refreshing} onClick={() => void reload()}>
              {refreshing ? "刷新中…" : "刷新"}
            </button>
          )}
        </div>
        {!editor && <Status feedback={feedback.new && !feedback.new.error ? feedback.new : undefined} />}
        <LoadState listing={lessons} caption="课表" retry={() => void reload()} />
        {lessons.rows?.length === 0 && !lessons.error && (
          <p className="classroom-panel classroom-muted">暂无课次，可以点击右上角「添加课次」或从 CSV 导入整学期课表。</p>
        )}
        {!!filteredLessons.length && (
          <>
            <LoadState listing={audio} caption="课堂录音" retry={() => void reload()} />
            {!!audio.rows?.some((r) => r.segments?.length) && (
              <LoadState listing={questions} caption="疑问标记" retry={() => void reload()} />
            )}
            {filteredLessons.map((lesson) => {
              const isOngoing = !lesson.cancelled && lesson.starts <= nowSec && lesson.ends > nowSec;
              const isPast = lesson.ends <= nowSec;
              const linkedAsset = assets.find((a) => a.id === lesson.material_id);
              return (
                <section
                  id={"lesson-card-" + lesson.id}
                  className={"classroom-panel classroom-lesson" + (isOngoing ? " is-ongoing" : "")}
                  key={lesson.id}
                >
                  <div className="classroom-title-row">
                    <div>
                      <div className="classroom-actions">
                        <h3>{lesson.course}</h3>
                        {lesson.cancelled ? (
                          <span className="classroom-recording-state">已取消</span>
                        ) : isOngoing ? (
                          <span className="pill-badge pill-badge--amber">● 正在上课</span>
                        ) : isPast ? (
                          <span className="classroom-recording-state">已结束</span>
                        ) : (
                          <span className="pill-badge pill-badge--sage">即将开始</span>
                        )}
                      </div>
                      <p className="classroom-lesson-time">{lessonTime(lesson)}</p>
                    </div>
                    {linkedAsset && openStudy && (
                      <button
                        type="button"
                        className="plain"
                        onClick={() => openStudy({ asset_id: linkedAsset.id, page: 1, course: lesson.course, name: linkedAsset.name })}
                      >
                        阅读课件《{linkedAsset.name.slice(0, 14)}》
                      </button>
                    )}
                  </div>
                  <p className="classroom-muted">
                    {[
                      lesson.term,
                      lesson.teaching_week && `第 ${lesson.teaching_week} 教学周（${patterns[lesson.week_pattern]}）`,
                      lesson.teacher && `教师 ${lesson.teacher}`,
                      lesson.location && `地点 ${lesson.location}`,
                      lesson.chapter,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                  {!lesson.cancelled && (
                    <div className="classroom-actions">
                      <button type="button" className="plain" disabled={!!busy} onClick={() => openEditor(lesson.id, lesson)}>
                        修改课次
                      </button>
                      <button type="button" className="classroom-danger-link" disabled={!!busy} onClick={() => confirmCancel(lesson)}>
                        取消本次课
                      </button>
                    </div>
                  )}
                  {editor !== lesson.id && (
                    <Status feedback={feedback[lesson.id] && !feedback[lesson.id].error ? feedback[lesson.id] : undefined} />
                  )}
                  {cancelTarget?.id !== lesson.id && <Status feedback={feedback["cancel-" + lesson.id]} />}
                  {audio.rows
                    ?.filter((r) => r.lesson_id === lesson.id)
                    .map((r) => (
                      <RecordingCard
                        key={r.id}
                        lesson={lesson}
                        recording={r}
                        questions={questions.rows || []}
                        busy={!!busy}
                        feedback={feedback[r.id]}
                        process={() => process(r)}
                        openStudy={openStudy}
                        mark={(i) =>
                          void run(r.id, async () => {
                            await request(`classroom/recordings/${r.id}/questions/${i}`, { method: "PUT" });
                            setQuestions((prev) => ({
                              ...prev,
                              rows: [...(prev.rows || []), { recording_id: r.id, segment: i }],
                            }));
                            return "已标记为我的疑问";
                          })
                        }
                        unmark={(i) =>
                          void run(r.id, async () => {
                            await request(`classroom/recordings/${r.id}/questions/${i}`, { method: "DELETE" });
                            setQuestions((prev) => ({
                              ...prev,
                              rows: (prev.rows || []).filter((q) => !(q.recording_id === r.id && q.segment === i)),
                            }));
                            return "已取消疑问标记";
                          })
                        }
                      />
                    ))}
                </section>
              );
            })}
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
            <p className="classroom-muted">取消后，这节课的课堂录音提醒与主动建议将自动同步取消。</p>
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
