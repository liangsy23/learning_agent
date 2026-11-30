import { useEffect, useState, type FormEvent } from "react";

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
type Evidence = {
  topic: string;
  segment: number;
  material_id: string | null;
  chapter: string;
};
type Recording = {
  id: string;
  lesson_id: string;
  status: string;
  error: string | null;
  segments: Segment[] | null;
  evidence: Evidence[] | null;
};
const patterns = { all: "每周", odd: "单周", even: "双周" };
const labels: Record<string, string> = {
  uploading: "上传中",
  saved: "已保存",
  queued: "等待处理",
  transcribed: "已转写，等待分析",
  ready: "已完成",
  failed: "处理失败",
};
function localInput(seconds: number) {
  const d = new Date(seconds * 1000);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 16);
}
export function Classroom({
  request,
  assets,
}: {
  request: Request;
  assets: { id: string; name: string }[];
}) {
  const [lessons, setLessons] = useState<Lesson[]>([]);
  const [questions, setQuestions] = useState<
    { recording_id: string; segment: number }[]
  >([]);
  const [audio, setAudio] = useState<Recording[]>([]);
  const [edit, setEdit] = useState<Lesson | null>(null);
  const [error, setError] = useState("");
  const [result, setResult] = useState("");
  const [busy, setBusy] = useState(false);
  async function reload() {
    const [list, records, marks] = await Promise.all([
      request("classroom/lessons"),
      request("classroom/recordings"),
      request("classroom/questions"),
    ]);
    setLessons(list);
    setAudio(records);
    setQuestions(marks);
  }
  useEffect(() => {
    void reload().catch((e) => setError(e.message));
  }, []);
  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    setResult("");
    try {
      await fn();
      await reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : "连接失败");
    } finally {
      setBusy(false);
    }
  }
  function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const d = new FormData(form);
    void run(async () => {
      const body = {
        term: d.get("term"),
        course: d.get("course"),
        teacher: d.get("teacher"),
        location: d.get("location"),
        first_week: Number(d.get("first_week") || 1),
        week_pattern: d.get("week_pattern") || "all",
        weeks: Number(d.get("weeks") || 1),
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        starts: new Date(String(d.get("starts"))).toISOString(),
        ends: new Date(String(d.get("ends"))).toISOString(),
        material_id: d.get("material") || null,
        chapter: d.get("chapter"),
      };
      const saved = await request(
        "classroom/" + (edit ? "lessons/" + edit.id : "schedule"),
        {
          method: edit ? "PUT" : "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
      );
      form.reset();
      setEdit(null);
      setResult(edit ? "课次已更新" : `已添加 ${saved.created} 个课次`);
    });
  }
  function importCsv(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const file = new FormData(form).get("timetable");
    if (!(file instanceof File) || !file.size) {
      setResult("");
      setError("请选择有内容的 CSV 文件");
      return;
    }
    void run(async () => {
      const saved = await request("classroom/schedule/import", {
        method: "POST",
        headers: { "Content-Type": "text/csv; charset=utf-8" },
        body: file,
      });
      form.reset();
      setResult(`已导入 ${saved.created} 个课次`);
    });
  }
  return (
    <article className="classroom">
      <h1>课堂采集</h1>
      <details>
        <summary>从 CSV 导入课表</summary>
        <p>
          使用北京时间填写起始教学周的上课、下课日期和时间。每行一项排课，单周或双周按教学周筛选。
        </p>
        <a href="/timetable-template.csv" download>
          下载 CSV 模板
        </a>
        <form onSubmit={importCsv}>
          <label>
            课表 CSV 文件
            <input
              name="timetable"
              type="file"
              accept=".csv,text/csv"
              required
            />
          </label>
          <button disabled={busy}>导入课表</button>
        </form>
      </details>
      <h2>{edit ? "修改课次" : "手动排课"}</h2>
      <form key={edit?.id || "new"} onSubmit={save}>
        {!edit && (
          <>
            <label>
              学期
              <input name="term" required maxLength={120} />
            </label>
            <label>
              课程
              <input name="course" required maxLength={120} />
            </label>
            <label>
              起始教学周
              <input
                name="first_week"
                type="number"
                min="1"
                max="52"
                defaultValue="1"
                required
              />
            </label>
            <label>
              周次规则
              <select aria-label="周次规则" name="week_pattern" defaultValue="all">
                {Object.entries(patterns).map(([value, caption]) => (
                  <option key={value} value={value}>
                    {caption}
                  </option>
                ))}
              </select>
            </label>
            <label>
              覆盖周数（含跳过的周）
              <input
                name="weeks"
                type="number"
                min="1"
                max="52"
                defaultValue="1"
                required
              />
            </label>
          </>
        )}
        <label>
          {edit ? "上课时间" : "起始教学周的上课时间"}
          <input
            type="datetime-local"
            name="starts"
            required
            defaultValue={edit ? localInput(edit.starts) : ""}
          />
        </label>
        <label>
          {edit ? "下课时间" : "起始教学周的下课时间"}
          <input
            type="datetime-local"
            name="ends"
            required
            defaultValue={edit ? localInput(edit.ends) : ""}
          />
        </label>
        <label>
          教师
          <input
            name="teacher"
            maxLength={120}
            defaultValue={edit?.teacher || ""}
          />
        </label>
        <label>
          上课地点
          <input
            name="location"
            maxLength={120}
            defaultValue={edit?.location || ""}
          />
        </label>
        <label>
          课件
          <select
            aria-label="课件"
            name="material"
            defaultValue={edit?.material_id || ""}
          >
            <option value="">待关联</option>
            {assets.map((a) => (
              <option key={a.id} value={a.id}>
                {a.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          课件章节或页码
          <input
            name="chapter"
            maxLength={240}
            defaultValue={edit?.chapter || ""}
          />
        </label>
        <button disabled={busy}>{edit ? "保存课次" : "添加到课表"}</button>
        {edit && (
          <button type="button" onClick={() => setEdit(null)}>
            放弃修改
          </button>
        )}
      </form>
      <div className="bar">
        <h2>课次与录音</h2>
        <button disabled={busy} onClick={() => void run(async () => {})}>
          刷新
        </button>
      </div>
      {result && <p role="status">{result}</p>}
      {error && <p role="alert">{error}</p>}
      {lessons.map((l) => (
        <section key={l.id}>
          <strong>
            {l.course} · {new Date(l.starts * 1000).toLocaleString()}
          </strong>
          <p>
            {[
              l.term,
              l.teaching_week &&
                `第 ${l.teaching_week} 教学周（${patterns[l.week_pattern]}）`,
              l.teacher && `教师 ${l.teacher}`,
              l.location && `地点 ${l.location}`,
              l.cancelled ? "已取消" : l.chapter,
            ]
              .filter(Boolean)
              .join(" · ")}
          </p>
          {!l.cancelled && (
            <>
              <button disabled={busy} onClick={() => setEdit(l)}>
                修改课次
              </button>{" "}
              <button
                disabled={busy}
                onClick={() =>
                  void run(async () => {
                    await request("classroom/lessons/" + l.id, {
                      method: "DELETE",
                    });
                    setEdit(null);
                  })
                }
              >
                取消本次课
              </button>
            </>
          )}
          {audio
            .filter((r) => r.lesson_id === l.id)
            .map((r) => (
              <div key={r.id}>
                <p>
                  课堂录音 · {labels[r.status]} {r.error}
                </p>
                {r.status !== "uploading" && (
                  <audio
                    id={"audio-" + r.id}
                    controls
                    preload="none"
                    src={"/api/classroom/recordings/" + r.id + "/audio"}
                  />
                )}
                {["saved", "failed"].includes(r.status) && (
                  <button
                    disabled={busy}
                    onClick={() =>
                      void run(async () => {
                        await request(
                          "classroom/recordings/" + r.id + "/process",
                          { method: "POST" },
                        );
                      })
                    }
                  >
                    提交语音转写和课堂分析
                  </button>
                )}
                {r.segments && (
                  <details>
                    <summary>带时间戳的转写</summary>
                    {r.segments.map((s, i) => (
                      <p key={i} id={r.id + "-" + i}>
                        <button
                          onClick={() => {
                            const player = document.getElementById(
                              "audio-" + r.id,
                            ) as HTMLAudioElement;
                            player.currentTime = s.start_ms / 1000;
                            void player
                              .play()
                              .catch((e) => setError(e.message));
                          }}
                        >
                          {(s.start_ms / 1000).toFixed(1)} 秒
                        </button>{" "}
                        {s.text}{" "}
                        {questions.some(
                          (q) => q.recording_id === r.id && q.segment === i,
                        ) ? (
                          "我有疑问"
                        ) : (
                          <button
                            disabled={busy}
                            onClick={() =>
                              void run(async () => {
                                await request(
                                  "classroom/recordings/" +
                                    r.id +
                                    "/questions/" +
                                    i,
                                  { method: "PUT" },
                                );
                              })
                            }
                          >
                            标记为我的疑问
                          </button>
                        )}
                      </p>
                    ))}
                  </details>
                )}
                {r.evidence && (
                  <>
                    <h3>教师实际讲授进度</h3>
                    {r.evidence.length === 0 && <p>证据不足，待核对</p>}
                    {r.evidence.map((v, i) => (
                      <p key={i}>
                        {v.topic} ·{" "}
                        <button
                          onClick={() => {
                            const el = document.getElementById(
                              r.id + "-" + v.segment,
                            );
                            el?.closest("details")?.setAttribute("open", "");
                            el?.scrollIntoView();
                            (
                              el?.querySelector("button") as HTMLButtonElement
                            )?.click();
                          }}
                        >
                          听课堂出处
                        </button>{" "}
                        {v.material_id ? (
                          <a href={"/api/files/" + v.material_id}>
                            {v.chapter}
                          </a>
                        ) : (
                          "课件关联待核对"
                        )}
                      </p>
                    ))}
                  </>
                )}
              </div>
            ))}
        </section>
      ))}
    </article>
  );
}
