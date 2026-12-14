import { useEffect, useRef, useState, type DragEvent } from "react";
import "./CourseFiles.css";

export type CourseAsset = {
  id: string;
  name: string;
  size: number;
  role?: "courseware" | "attachment";
  course_id?: string | null;
  course?: string | null;
  term?: string | null;
  lesson_id?: string | null;
};
export type FileScope = { courseId?: string; lessonId?: string };
type LessonChoice = { id: string; course_id: string; course: string; term: string; starts: number; cancelled: boolean };
type CourseChoice = { id: string; course: string; term: string; lessons: LessonChoice[] };
type Selection = { courseId: string; lessonId: string };
type Upload = Selection & {
  key: number;
  uploadId: string;
  file: File;
  state: "waiting" | "uploading" | "done" | "failed";
  error?: string;
  asset?: CourseAsset;
};
type Request = (path: string, init?: RequestInit) => Promise<any>;

const sizeLimit = 64 * 1024 * 1024;
const allCourses = "*";

function createUploadId() {
  // The LAN preview can use plain HTTP, where randomUUID is unavailable.
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
}

function fileSize(bytes: number) {
  if (bytes < 1024) return bytes + " B";
  if (bytes < 1024 ** 2) return (bytes / 1024).toFixed(1) + " KB";
  return (bytes / 1024 ** 2).toFixed(1) + " MB";
}

function message(error: unknown) {
  return error instanceof Error ? error.message : "连接中断，请重试";
}

function toCourses(lessons: LessonChoice[]) {
  const courses = new Map<string, CourseChoice>();
  for (const lesson of [...lessons].sort((a, b) => b.starts - a.starts)) {
    if (!lesson.course_id) continue;
    let course = courses.get(lesson.course_id);
    if (!course) {
      course = { id: lesson.course_id, course: lesson.course, term: lesson.term, lessons: [] };
      courses.set(lesson.course_id, course);
    }
    course.lessons.push(lesson);
  }
  return [...courses.values()];
}

const sessionTime = new Intl.DateTimeFormat("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });

function ScopeFields({ courses, selection, change }: {
  courses: CourseChoice[];
  selection: Selection;
  change: (next: Selection) => void;
}) {
  const current = courses.find((course) => course.id === selection.courseId);
  return (
    <div className="course-file-fields">
      <label>归属课程
        <select value={selection.courseId} onChange={(e) => change({ courseId: e.currentTarget.value, lessonId: "" })}>
          <option value="">未归类</option>
          {selection.courseId && !current && <option value={selection.courseId}>当前课程</option>}
          {courses.map((course) => <option key={course.id} value={course.id}>{course.course} · {course.term}</option>)}
        </select>
      </label>
      {selection.courseId && <label>具体课次（可选）
        <select value={selection.lessonId} onChange={(e) => change({ ...selection, lessonId: e.currentTarget.value })}>
          <option value="">整门课程</option>
          {selection.lessonId && !current?.lessons.some((s) => s.id === selection.lessonId) &&
            <option value={selection.lessonId}>当前课次</option>}
          {current?.lessons.map((lesson) => <option key={lesson.id} value={lesson.id}>
            {sessionTime.format(lesson.starts * 1000)}{lesson.cancelled ? " · 已取消" : ""}
          </option>)}
        </select>
      </label>}
    </div>
  );
}

export function FileOpen({ asset, open, label = "打开" }: { asset: CourseAsset; open: (asset: CourseAsset) => void; label?: string }) {
  if (/\.(pdf|pptx?|txt|md)$/i.test(asset.name)) {
    return <button type="button" className="plain" onClick={() => open(asset)}>{label}</button>;
  }
  return <a href={"/api/files/" + encodeURIComponent(asset.id)} download={asset.name}>{label === "打开" ? "下载" : label}</a>;
}

export function CourseFiles({ request, scope, close, assets, loading, error, refresh, upsert, openAsset }: {
  request: Request;
  scope: FileScope | null;
  close: () => void;
  assets: CourseAsset[];
  loading: boolean;
  error: string;
  refresh: () => void;
  upsert: (asset: CourseAsset) => void;
  openAsset: (asset: CourseAsset) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const serial = useRef(0);
  const [courses, setCourses] = useState<CourseChoice[]>([]);
  const [courseError, setCourseError] = useState("");
  const [selection, setSelection] = useState<Selection>({ courseId: "", lessonId: "" });
  const [filter, setFilter] = useState(allCourses);
  const [queue, setQueue] = useState<Upload[]>([]);
  const [edit, setEdit] = useState<(Selection & { id: string }) | null>(null);
  const [editError, setEditError] = useState("");
  const [saving, setSaving] = useState(false);
  const [dragging, setDragging] = useState(false);

  async function fetchCourses(signal?: AbortSignal) {
    setCourseError("");
    try {
      const lessons: LessonChoice[] = await request("classroom/lessons", { signal });
      if (!signal?.aborted) setCourses(toCourses(lessons));
    } catch (e) {
      if (!signal?.aborted) setCourseError(message(e));
    }
  }

  useEffect(() => {
    const panel = dialog.current;
    if (!scope) {
      if (panel?.open) panel.close();
      return;
    }
    setSelection({ courseId: scope.courseId || "", lessonId: scope.lessonId || "" });
    setFilter(scope.courseId || allCourses);
    if (panel && !panel.open) panel.showModal();
    const controller = new AbortController();
    void fetchCourses(controller.signal);
    return () => controller.abort();
  }, [scope]);

  function setUpload(key: number, change: Partial<Upload>) {
    setQueue((items) => items.map((item) => item.key === key ? { ...item, ...change } : item));
  }

  async function transfer(item: Upload) {
    if (item.file.size > sizeLimit) {
      setUpload(item.key, { state: "failed", error: "单个文件最多 64 MiB" });
      return;
    }
    setUpload(item.key, { state: "uploading", error: undefined });
    try {
      const params = new URLSearchParams({ name: item.file.name, upload_id: item.uploadId });
      if (item.courseId) params.set("course_id", item.courseId);
      if (item.lessonId) params.set("lesson_id", item.lessonId);
      const asset: CourseAsset = await request("files?" + params, {
        method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: item.file,
      });
      upsert(asset);
      setUpload(item.key, { state: "done", asset });
    } catch (e) {
      setUpload(item.key, { state: "failed", error: message(e) });
    }
  }

  async function addFiles(files: FileList | File[]) {
    const items = Array.from(files, (file): Upload => ({
      ...selection,
      key: ++serial.current,
      uploadId: createUploadId(),
      file,
      state: "waiting",
    }));
    if (!items.length) return;
    setQueue((old) => [...old.filter((item) => item.state !== "done"), ...items]);
    for (const item of items) await transfer(item);
  }

  function dropFiles(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    void addFiles(event.dataTransfer.files);
  }

  async function saveAssignment() {
    if (!edit || saving) return;
    setSaving(true);
    setEditError("");
    try {
      const asset: CourseAsset = await request("files/" + edit.id + "/assignment", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ course_id: edit.courseId || null, lesson_id: edit.lessonId || null }),
      });
      upsert(asset);
      setEdit(null);
    } catch (e) {
      setEditError(message(e));
    } finally {
      setSaving(false);
    }
  }

  function beginAssignment(asset: CourseAsset) {
    setEditError("");
    setEdit({ id: asset.id, courseId: asset.course_id || "", lessonId: asset.lesson_id || "" });
  }

  function open(asset: CourseAsset) {
    close();
    openAsset(asset);
  }

  const groups = new Map<string, CourseAsset[]>();
  for (const asset of assets) {
    const key = asset.course_id || "";
    if (filter !== allCourses && filter !== key) continue;
    const group = groups.get(key);
    if (group) group.push(asset);
    else groups.set(key, [asset]);
  }
  const filters = new Map(courses.map((course) => [course.id, course.course + " · " + course.term]));
  for (const asset of assets) {
    if (asset.course_id && asset.course && !filters.has(asset.course_id)) filters.set(asset.course_id, asset.course);
  }

  return (
    <dialog ref={dialog} className="course-files" aria-labelledby="course-files-title" onClose={close}>
      <header className="course-files-header">
        <h2 id="course-files-title">课程资料</h2>
        <button type="button" className="plain" onClick={close}>关闭</button>
      </header>
      <div className="course-files-body">
        <section aria-labelledby="course-files-add">
          <h3 id="course-files-add">添加资料</h3>
          <ScopeFields courses={courses} selection={selection} change={setSelection} />
          {courseError && <p className="course-files-error" role="alert">
            课程暂时无法加载。 <button type="button" className="plain" onClick={() => void fetchCourses()}>重试</button>
          </p>}
          <div className={"course-files-drop" + (dragging ? " is-dragging" : "")}
            onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
            onDragLeave={() => setDragging(false)} onDrop={dropFiles}>
            <label className="course-files-picker">
              <input aria-label="选择文件" type="file" multiple onChange={(event) => {
                const files = Array.from(event.currentTarget.files || []);
                event.currentTarget.value = "";
                void addFiles(files);
              }} />
              选择文件
            </label>
            <span>也可以拖到这里 · 每份最多 64 MiB</span>
          </div>
          {!!queue.length && <ul className="course-files-list" aria-label="上传记录">
            {queue.map((item) => <li className="course-file-item" key={item.key}>
              <div className="course-file-name">
                <strong>{item.file.name}</strong>
                <span role={item.state === "failed" ? "alert" : "status"} className={item.state === "failed" ? "course-files-error" : ""}>
                  {item.state === "waiting" ? "等待上传" : item.state === "uploading" ? "正在上传…" :
                    item.state === "done" ? "已上传" : item.error}
                </span>
              </div>
              <div className="course-file-actions">
                {item.asset && <FileOpen asset={item.asset} open={open} />}
                {item.state === "failed" && item.file.size <= sizeLimit &&
                  <button type="button" className="plain" onClick={() => void transfer(item)}>重试</button>}
                {["done", "failed"].includes(item.state) &&
                  <button type="button" className="plain" onClick={() => setQueue((items) => items.filter((v) => v.key !== item.key))}>关闭提示</button>}
              </div>
            </li>)}
          </ul>}
        </section>
        <section aria-labelledby="course-files-browse">
          <div className="course-file-list-heading">
            <h3 id="course-files-browse">我的文件</h3>
            <select aria-label="按课程筛选资料" value={filter} onChange={(event) => setFilter(event.currentTarget.value)}>
              <option value={allCourses}>全部课程</option>
              <option value="">未归类</option>
              {filter && filter !== allCourses && !filters.has(filter) && <option value={filter}>当前课程</option>}
              {[...filters].map(([id, title]) => <option key={id} value={id}>{title}</option>)}
            </select>
            <button type="button" className="plain" onClick={refresh} disabled={loading}>刷新</button>
          </div>
          {loading && <p role="status">正在刷新资料…</p>}
          {error && <p className="course-files-error" role="alert">刷新资料失败。{error}</p>}
          {!loading && !error && !groups.size && <p className="course-files-muted">这里还没有资料。</p>}
          {[...groups].map(([id, rows]) => <div className="course-file-group" key={id}>
            <h4>{id ? filters.get(id) || rows[0].course || "课程" : "未归类"}</h4>
            <ul className="course-files-list">
              {rows.map((asset) => <li key={asset.id} className="course-file-item">
                <span className="course-file-type">{asset.name.split(".").length > 1 ? asset.name.slice(asset.name.lastIndexOf(".") + 1, asset.name.lastIndexOf(".") + 7).toUpperCase() : "文件"}</span>
                <div className="course-file-name">
                  <strong>{asset.name}</strong>
                  <span>{fileSize(asset.size)}{asset.lesson_id && (() => {
                    const lesson = courses.find((course) => course.id === asset.course_id)?.lessons.find((row) => row.id === asset.lesson_id);
                    return lesson ? " · " + sessionTime.format(lesson.starts * 1000) : " · 已关联课次";
                  })()}</span>
                </div>
                <div className="course-file-actions">
                  <FileOpen asset={asset} open={open} />
                  <button type="button" className="plain" disabled={saving} onClick={() => beginAssignment(asset)}>调整归属</button>
                </div>
                {edit?.id === asset.id && <div className="course-file-assignment">
                  <ScopeFields selection={edit} courses={courses} change={(next) => setEdit({ id: asset.id, ...next })} />
                  <div className="course-file-actions">
                    <button type="button" disabled={saving} onClick={() => void saveAssignment()}>{saving ? "保存中…" : "保存归属"}</button>
                    <button type="button" className="plain" disabled={saving} onClick={() => setEdit(null)}>取消</button>
                  </div>
                  {editError && <p className="course-files-error" role="alert">{editError}</p>}
                </div>}
              </li>)}
            </ul>
          </div>)}
        </section>
      </div>
    </dialog>
  );
}
