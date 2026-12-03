import { useEffect, useMemo, useRef, useState, type DragEvent, type FormEvent, type KeyboardEvent } from "react";
import type { StudySource } from "./StudyWorkspace";
import {
  InlineAudioSnippet,
  RichContent,
  formatClock,
  slidePageOf,
  type CitationSource,
} from "./RichContent";

export type StepTrace = { name: string; label: string; state?: string };
export type CoEditReceipt = {
  kind: "note" | "annotation";
  note_id?: string;
  asset_id?: string;
  title: string;
  page?: number;
  revision?: number;
  version?: string;
  line_count: number;
  preview: string;
};

type Message = {
  role: string;
  text: string;
  sources: CitationSource[];
  steps?: StepTrace[];
  receipts?: CoEditReceipt[];
};

export type ActiveContext = {
  course?: string;
  asset_id?: string;
  asset_name?: string;
  page?: number;
  note_id?: string;
  note_title?: string;
  recording_id?: string;
  start_ms?: number;
};

export type ProactiveBrief = {
  id: string;
  edition: number;
  kind: string;
  course: string;
  body: string;
  reason: string;
  state: string;
  expires?: number;
  citation: {
    segment: number;
    quote: string;
    start_ms: number;
    recording_id: string;
    material_id: string | null;
    chapter: string;
  };
};

export type LessonBrief = {
  id: string;
  course: string;
  starts: number;
  ends: number;
  cancelled: boolean;
  location?: string;
};

type Props = {
  userName?: string;
  openStudy: (source: StudySource) => void;
  active: boolean;
  compact: boolean;
  studioOpen?: boolean;
  toggleStudio?: () => void;
  adviceCount: number;
  proactiveItems?: ProactiveBrief[];
  upcomingLesson?: LessonBrief | null;
  activeLesson?: LessonBrief | null;
  viewAdvice: () => void;
  onAdviceAction?: (item: ProactiveBrief, action: "seen" | "later" | "ignore") => Promise<void>;
  activeContext?: ActiveContext | null;
  onClearContext?: () => void;
  externalPrompt?: { seq: number; text: string; autoSend?: boolean } | null;
  onUploadFile?: (file: File) => Promise<void>;
  uploadingFile?: boolean;
  onOpenMemory?: () => void;
  onWorkspaceMutated?: (receipts: CoEditReceipt[]) => void;
  onCreateFollowupGoal?: (title: string, course?: string) => Promise<void>;
};

async function call(path: string, signal: AbortSignal, init: RequestInit = {}) {
  const response = await fetch("/api/assistant/" + path, {
    ...init,
    signal,
    headers: { "Content-Type": "application/json", "X-Learning-Client": "1" },
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(
      typeof data.detail === "string" ? data.detail : "暂时无法连接学习助手",
    );
  }
  return response;
}

function messageOf(error: unknown) {
  return error instanceof TypeError
    ? "连接中断，请重试"
    : error instanceof Error ? error.message : "请求失败，请重试";
}

const WEEKDAYS = ["周日", "周一", "周二", "周三", "周四", "周五", "周六"];

function buildContextBanner(activeLesson?: LessonBrief | null, upcomingLesson?: LessonBrief | null) {
  const now = new Date();
  const hhmm = String(now.getHours()).padStart(2, "0") + ":" + String(now.getMinutes()).padStart(2, "0");
  const dayLabel = `${WEEKDAYS[now.getDay()]} ${hhmm}`;
  if (activeLesson) {
    return `${dayLabel} · 正在上课《${activeLesson.course}》`;
  }
  if (upcomingLesson) {
    const diffMin = Math.max(1, Math.round((upcomingLesson.starts * 1000 - now.getTime()) / 60000));
    if (diffMin <= 180) {
      return `${dayLabel} · 距《${upcomingLesson.course}》上课还有 ${diffMin} 分钟`;
    }
    if (diffMin <= 24 * 60) {
      const startClock = new Date(upcomingLesson.starts * 1000);
      const t = String(startClock.getHours()).padStart(2, "0") + ":" + String(startClock.getMinutes()).padStart(2, "0");
      return `${dayLabel} · 下一节《${upcomingLesson.course}》${t} 开始`;
    }
  }
  return `${dayLabel} · 伴学持续在线`;
}

function CitationRow({
  citation,
  index,
  expanded,
  onToggleInline,
  openStudy,
}: {
  citation: CitationSource;
  index: number;
  expanded: boolean;
  onToggleInline: () => void;
  openStudy: Props["openStudy"];
}) {
  const page = slidePageOf(citation.chapter);
  const source: StudySource = {
    recording_id: citation.recording_id,
    segment: citation.segment,
    start_ms: citation.start_ms,
    course: citation.course,
    quote: citation.quote,
    asset_id: citation.material_id || undefined,
    page,
  };
  return (
    <div className="citation-block">
      <div className="citation-row">
        <button
          type="button"
          className="reference"
          onClick={() => openStudy({
            recording_id: citation.recording_id,
            segment: citation.segment,
            start_ms: citation.start_ms,
            course: citation.course,
            quote: citation.quote,
          })}
          title={`${citation.course} · ${citation.quote}`}
        >
          课堂录音 · {formatClock(citation.start_ms)}
        </button>
        <button
          type="button"
          className={"reference reference--ghost" + (expanded ? " is-open" : "")}
          onClick={onToggleInline}
          aria-expanded={expanded}
          title="在对话流中直接试听原声片段"
        >
          {expanded ? `收起原声 [${index + 1}]` : `▶ 试听原话 [${index + 1}]`}
        </button>
        {citation.material_id && (
          <button
            type="button"
            className="reference"
            onClick={() => openStudy(source)}
            title={citation.course}
          >
            {page ? `课件 · 第 ${page} 页` : "查看课件"}
          </button>
        )}
      </div>
      {expanded && (
        <InlineAudioSnippet
          recordingId={citation.recording_id}
          startMs={citation.start_ms}
          course={citation.course}
          quote={citation.quote}
          chapter={citation.chapter}
          materialId={citation.material_id}
          onOpenStudio={openStudy}
        />
      )}
    </div>
  );
}

export function Assistant({
  userName,
  openStudy,
  active,
  compact,
  studioOpen,
  toggleStudio,
  adviceCount,
  proactiveItems = [],
  upcomingLesson,
  activeLesson,
  viewAdvice,
  onAdviceAction,
  activeContext,
  onClearContext,
  externalPrompt,
  onUploadFile,
  uploadingFile,
  onOpenMemory,
  onWorkspaceMutated,
  onCreateFollowupGoal,
}: Props) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [partial, setPartial] = useState("");
  const [liveSteps, setLiveSteps] = useState<StepTrace[]>([]);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [failed, setFailed] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [remoteRunning, setRemoteRunning] = useState(false);

  const [pref, setPref] = useState("");
  const [prefLoaded, setPrefLoaded] = useState(false);
  const [prefStatus, setPrefStatus] = useState("");
  const [prefFailed, setPrefFailed] = useState(false);
  const [prefBusy, setPrefBusy] = useState(false);

  const [expandedCites, setExpandedCites] = useState<Record<string, boolean>>({});
  const [courseFilter, setCourseFilter] = useState<string>("");
  const [searchQuery, setSearchQuery] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [dictating, setDictating] = useState(false);
  const [goalAddedMsg, setGoalAddedMsg] = useState("");

  const controller = useRef<AbortController | null>(null);
  const preferenceController = useRef<AbortController | null>(null);
  const recognitionRef = useRef<any>(null);
  const log = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const stickToEnd = useRef(true);
  const handledExternalSeq = useRef(0);

  async function run(task: (signal: AbortSignal) => Promise<void>) {
    if (controller.current) return;
    const current = new AbortController();
    controller.current = current;
    setBusy(true);
    setFailed(false);
    setStatus("");
    setLiveSteps([]);
    try {
      await task(current.signal);
    } catch (error) {
      if (!current.signal.aborted) {
        setFailed(true);
        setStatus(messageOf(error));
      }
    } finally {
      if (controller.current === current) {
        controller.current = null;
        setBusy(false);
        setPartial("");
        setLiveSteps([]);
      }
    }
  }

  function stopGeneration() {
    if (!controller.current) return;
    controller.current.abort();
    controller.current = null;
    setBusy(false);
    if (partial.trim()) {
      setMessages((items) => [
        ...items,
        { role: "assistant", text: partial + "\n\n*（已手动停止生成）*", sources: [], steps: liveSteps },
      ]);
    }
    setPartial("");
    setLiveSteps([]);
    setStatus("已停止本次生成");
  }

  function reload() {
    return run(async (signal) => {
      const result = await (await call("history", signal)).json();
      if (signal.aborted) return;
      setMessages(result.messages);
      setLoaded(true);
      setRemoteRunning(result.running);
      if (result.running) setStatus("另一处正在回答，可稍后刷新对话");
    });
  }

  useEffect(() => () => {
    controller.current?.abort();
    preferenceController.current?.abort();
    recognitionRef.current?.stop?.();
    controller.current = null;
    preferenceController.current = null;
  }, []);

  useEffect(() => {
    if (!active) return;
    void reload();
    const refresh = () => {
      if (document.visibilityState === "visible") void reload();
    };
    document.addEventListener("visibilitychange", refresh);
    return () => document.removeEventListener("visibilitychange", refresh);
  }, [active]);

  useEffect(() => {
    if (active && stickToEnd.current && log.current) {
      log.current.scrollTop = log.current.scrollHeight;
    }
  }, [active, messages, partial, liveSteps, compact]);

  useEffect(() => {
    if (!externalPrompt || externalPrompt.seq === handledExternalSeq.current) return;
    handledExternalSeq.current = externalPrompt.seq;
    setDraft(externalPrompt.text);
    textareaRef.current?.focus();
    if (externalPrompt.autoSend && loaded && !busy && !remoteRunning) {
      void dispatchQuestion(externalPrompt.text);
    }
  }, [externalPrompt, loaded, busy, remoteRunning]);

  async function preference(save = false) {
    if (preferenceController.current) return;
    const current = new AbortController();
    preferenceController.current = current;
    setPrefBusy(true);
    setPrefFailed(false);
    setPrefStatus("");
    try {
      const result = await call("preference", current.signal, save ? {
        method: "PUT", body: JSON.stringify({ text: pref }),
      } : undefined);
      if (!save) setPref((await result.json()).text);
      if (!current.signal.aborted) {
        setPrefLoaded(true);
        if (save) setPrefStatus("学习偏好已保存");
      }
    } catch (error) {
      if (!current.signal.aborted) {
        setPrefFailed(true);
        setPrefStatus(messageOf(error));
      }
    } finally {
      preferenceController.current = null;
      if (!current.signal.aborted) setPrefBusy(false);
    }
  }

  function dispatchQuestion(rawText: string) {
    const text = rawText.trim();
    if (!text || !loaded || remoteRunning || controller.current) return;
    stickToEnd.current = true;
    const contextPayload = activeContext && (
      activeContext.asset_id || activeContext.note_id || activeContext.recording_id || activeContext.course
    ) ? activeContext : undefined;

    return run(async (signal) => {
      const response = await call("chat", signal, {
        method: "POST",
        body: JSON.stringify(contextPayload ? { text, context: contextPayload } : { text }),
      });
      const reader = response.body?.pipeThrough(new TextDecoderStream()).getReader();
      if (!reader) throw new Error("浏览器无法打开回复流");
      setDraft((current) => (current.trim() === text ? "" : current));
      setMessages((items) => [...items, { role: "user", text, sources: [] }]);
      let pending = "";
      let done = false;
      try {
        while (true) {
          const chunk = await reader.read();
          if (chunk.done) break;
          pending += chunk.value;
          let newline;
          while ((newline = pending.indexOf("\n")) >= 0) {
            const item = JSON.parse(pending.slice(0, newline));
            pending = pending.slice(newline + 1);
            if (item.event === "tool") {
              setLiveSteps((prev) => {
                const filtered = prev.filter((s) => s.name !== item.name);
                return [...filtered, { name: item.name, label: item.label, state: item.state }];
              });
            }
            if (item.event === "delta") setPartial((value) => value + item.text);
            if (item.event === "error") throw new Error(item.text);
            if (item.event === "done") {
              done = true;
              setPartial("");
              setLiveSteps([]);
              const msg: Message = item.message;
              setMessages((items) => [...items, msg]);
              if (msg.receipts?.length) {
                onWorkspaceMutated?.(msg.receipts);
              }
            }
          }
        }
      } finally {
        if (!done) void reader.cancel().catch(() => {});
        reader.releaseLock();
      }
      if (!done) throw new Error("回复中断，可刷新对话查看结果");
    });
  }

  function send(event: FormEvent) {
    event.preventDefault();
    void dispatchQuestion(draft);
  }

  function handleComposerKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (
      event.key === "Enter" &&
      !event.shiftKey &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault();
      if (loaded && !busy && !remoteRunning && draft.trim()) {
        void dispatchQuestion(draft);
      }
    }
  }

  function toggleVoiceDictation() {
    const SpeechRecognition =
      (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SpeechRecognition) {
      setStatus("当前浏览器不支持语音听写，可直接输入文字");
      return;
    }
    if (dictating && recognitionRef.current) {
      recognitionRef.current.stop();
      setDictating(false);
      return;
    }
    const rec = new SpeechRecognition();
    rec.lang = "zh-CN";
    rec.interimResults = false;
    rec.onresult = (e: any) => {
      const transcript = e.results?.[0]?.[0]?.transcript || "";
      if (transcript) {
        setDraft((prev) => (prev ? `${prev} ${transcript}` : transcript));
      }
    };
    rec.onend = () => setDictating(false);
    rec.onerror = () => setDictating(false);
    recognitionRef.current = rec;
    setDictating(true);
    rec.start();
  }

  function handleDrop(event: DragEvent<HTMLElement>) {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files?.[0];
    if (file && onUploadFile) {
      void onUploadFile(file);
    }
  }

  const coursesInStream = useMemo(() => {
    const names = new Set<string>();
    for (const m of messages) {
      for (const s of m.sources || []) {
        if (s.course) names.add(s.course);
      }
    }
    return Array.from(names);
  }, [messages]);

  const filteredMessages = useMemo(() => {
    return messages.filter((m, idx) => {
      if (courseFilter) {
        const matchesSelf = m.sources?.some((s) => s.course === courseFilter) || m.text.includes(courseFilter);
        const nextAssistantMatches =
          m.role === "user" &&
          messages[idx + 1]?.role === "assistant" &&
          (messages[idx + 1].sources?.some((s) => s.course === courseFilter) ||
            messages[idx + 1].text.includes(courseFilter));
        if (!matchesSelf && !nextAssistantMatches) return false;
      }
      if (searchQuery.trim()) {
        const q = searchQuery.trim().toLowerCase();
        const inText = m.text.toLowerCase().includes(q);
        const inQuote = m.sources?.some((s) => s.quote.toLowerCase().includes(q) || s.course.toLowerCase().includes(q));
        if (!inText && !inQuote) return false;
      }
      return true;
    });
  }, [messages, courseFilter, searchQuery]);

  const featuredProactive = useMemo(
    () => proactiveItems.find((item) => item.state === "published") || null,
    [proactiveItems],
  );

  const quickPrompts = useMemo(() => {
    if (activeContext?.asset_name) {
      const p = activeContext.page ? `第 ${activeContext.page} 页` : "当前资料";
      return [
        `用直观例子帮我讲懂${p}的核心推导`,
        `把${p}的重点与易错点整理进我的笔记`,
        `根据${p}考我一道易错概念`,
      ];
    }
    if (upcomingLesson) {
      return [
        `串讲《${upcomingLesson.course}》上节课讲到哪了`,
        `列出我最近标记过的课堂疑问`,
        `帮我梳理今天课前需要回顾的公式`,
      ];
    }
    return [
      "串讲上节课重点与讲授进度",
      "测测我最近标记过的薄弱点",
      "把刚才讨论的要点整理进学习笔记",
    ];
  }, [activeContext, upcomingLesson]);

  const contextLabel = useMemo(() => {
    if (!activeContext) return "";
    if (activeContext.asset_name) {
      return `${activeContext.course ? activeContext.course + " · " : ""}${activeContext.asset_name}${activeContext.page ? ` P.${activeContext.page}` : ""}`;
    }
    if (activeContext.note_title) {
      return `笔记：${activeContext.note_title}`;
    }
    if (activeContext.course) {
      return `课程：${activeContext.course}`;
    }
    return "";
  }, [activeContext]);

  return (
    <section
      className={"assistant" + (dragging ? " assistant--dragging" : "")}
      aria-label="学习助手对话"
      onDragOver={(e) => {
        if (onUploadFile) {
          e.preventDefault();
          setDragging(true);
        }
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={handleDrop}
    >
      <header className="assistant-head">
        <div className="assistant-head__left">
          <h1>{compact ? "继续对话" : "学习助手"}</h1>
          {!compact && <span className="online-dot-badge">连续伴学流</span>}
        </div>
        <div className="assistant-tools">
          {coursesInStream.length > 0 && !compact && (
            <div className="course-filter-pills" role="group" aria-label="按课程聚焦">
              <button
                type="button"
                className={"micro-chip" + (!courseFilter ? " is-selected" : "")}
                onClick={() => setCourseFilter("")}
              >
                全部
              </button>
              {coursesInStream.slice(0, 3).map((c) => (
                <button
                  key={c}
                  type="button"
                  className={"micro-chip" + (courseFilter === c ? " is-selected" : "")}
                  onClick={() => setCourseFilter(courseFilter === c ? "" : c)}
                >
                  {c}
                </button>
              ))}
            </div>
          )}
          <button
            type="button"
            className="plain"
            onClick={() => setSearchOpen((v) => !v)}
            aria-expanded={searchOpen}
            title="检索对话内容"
          >
            检索
          </button>
          <button type="button" className="plain" disabled={busy} onClick={reload}>
            刷新对话
          </button>
          {toggleStudio && !compact && (
            <button type="button" className="plain" onClick={toggleStudio}>
              {studioOpen ? "收起画布" : "打开伴学画布"}
            </button>
          )}
          <details
            className="preference"
            onToggle={(event) => {
              if (event.currentTarget.open && !prefLoaded) void preference();
            }}
          >
            <summary>学习偏好</summary>
            <form
              onSubmit={(event) => {
                event.preventDefault();
                void preference(true);
              }}
            >
              {!prefLoaded && prefBusy && <p role="status">正在加载学习偏好…</p>}
              {prefLoaded && (
                <>
                  <label>
                    你希望助手怎样讲解？
                    <textarea
                      value={pref}
                      rows={4}
                      maxLength={1200}
                      disabled={prefBusy}
                      onChange={(event) => setPref(event.target.value)}
                    />
                  </label>
                  <div className="row">
                    <button disabled={prefBusy}>{prefBusy ? "正在保存…" : "保存偏好"}</button>
                    {onOpenMemory && (
                      <button
                        type="button"
                        className="plain"
                        onClick={(e) => {
                          e.currentTarget.closest("details")?.removeAttribute("open");
                          onOpenMemory();
                        }}
                      >
                        打开完整「关于你」档案
                      </button>
                    )}
                  </div>
                </>
              )}
              {prefStatus && <p role={prefFailed ? "alert" : "status"}>{prefStatus}</p>}
              {!prefLoaded && prefFailed && (
                <button type="button" className="plain" onClick={() => preference()}>
                  重试
                </button>
              )}
            </form>
          </details>
        </div>
      </header>

      {searchOpen && (
        <div className="chat-search-bar">
          <input
            type="search"
            placeholder="搜索历史讲解、公式关键词或课堂原话…"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
          />
          {searchQuery && (
            <button type="button" className="plain" onClick={() => setSearchQuery("")}>
              清除
            </button>
          )}
        </div>
      )}

      <div
        className="chat-log"
        ref={log}
        onScroll={() => {
          const element = log.current;
          if (element) {
            stickToEnd.current = element.scrollHeight - element.scrollTop - element.clientHeight < 80;
          }
        }}
      >
        <div className="chat-reading">
          <div className="stream-time-pill">
            <span>{buildContextBanner(activeLesson, upcomingLesson)}</span>
          </div>

          {featuredProactive && !searchQuery && !courseFilter && (
            <article className="proactive-stream-card" aria-label="主动学习跟进卡片">
              <div className="proactive-stream-card__head">
                <span className="pill-badge pill-badge--amber">
                  {featuredProactive.kind === "preview" ? "课前跟进" : "课后巩固"}
                </span>
                <span className="proactive-stream-card__course">{featuredProactive.course}</span>
                {adviceCount > 1 && (
                  <button type="button" className="icon-ghost-btn" onClick={viewAdvice}>
                    全部 {adviceCount} 条 →
                  </button>
                )}
              </div>
              <p className="proactive-stream-card__body">{featuredProactive.body}</p>
              <p className="proactive-stream-card__reason">依据：{featuredProactive.reason}</p>
              <InlineAudioSnippet
                recordingId={featuredProactive.citation.recording_id}
                startMs={featuredProactive.citation.start_ms}
                course={featuredProactive.course}
                quote={featuredProactive.citation.quote}
                chapter={featuredProactive.citation.chapter}
                materialId={featuredProactive.citation.material_id}
                onOpenStudio={openStudy}
                compact
              />
              <div className="proactive-stream-card__actions">
                <button
                  type="button"
                  onClick={() =>
                    openStudy({
                      recording_id: featuredProactive.citation.recording_id,
                      segment: featuredProactive.citation.segment,
                      quote: featuredProactive.citation.quote,
                      start_ms: featuredProactive.citation.start_ms,
                      course: featuredProactive.course,
                      asset_id: featuredProactive.citation.material_id || undefined,
                      page: slidePageOf(featuredProactive.citation.chapter) || 1,
                    })
                  }
                >
                  {featuredProactive.kind === "preview" ? "开始 3 分钟热身" : "在伴学画布巩固"}
                </button>
                <button
                  type="button"
                  className="plain"
                  onClick={() => {
                    const prompt = `围绕《${featuredProactive.course}》的这条建议带我顺一遍：${featuredProactive.body}`;
                    setDraft(prompt);
                    textareaRef.current?.focus();
                  }}
                >
                  接着聊聊
                </button>
                {onAdviceAction && (
                  <button
                    type="button"
                    className="plain"
                    onClick={() => void onAdviceAction(featuredProactive, "seen")}
                  >
                    先收起
                  </button>
                )}
              </div>
            </article>
          )}

          {!loaded && busy && <p role="status" className="muted">正在载入连续对话流…</p>}

          {loaded && messages.length === 0 && !featuredProactive && (
            <section className="welcome-companion-card">
              <div className="welcome-companion-card__badge">Personal Learning Agent</div>
              <h2>{userName ? `${userName}，今天想从哪一课聊起？` : "今天想从哪一课聊起？"}</h2>
              <p className="muted">
                我记得你上过的课次、标记过的疑问与讲解习惯。你可以直接口语化交代，无需组织复杂提示词：
              </p>
              <div className="welcome-grid">
                <button
                  type="button"
                  className="welcome-tile"
                  onClick={() => {
                    setDraft("帮我回顾上一节课讲到了哪里，有哪些重点需要核对？");
                    textareaRef.current?.focus();
                  }}
                >
                  <strong>回顾上节课进度</strong>
                  <span>结合真实课堂原声与关联课件定位要点</span>
                </button>
                <button
                  type="button"
                  className="welcome-tile"
                  onClick={() => {
                    setDraft("把我在课堂里标记过的疑问找出来，用直观例子帮我讲透");
                    textareaRef.current?.focus();
                  }}
                >
                  <strong>攻克我的课堂疑点</strong>
                  <span>按你的记忆偏好拆解难点并支持原声回听</span>
                </button>
              </div>
            </section>
          )}

          {filteredMessages.map((message, index) => {
            const isMine = message.role === "user";
            return (
              <article
                key={index}
                className={"chat-message" + (isMine ? " chat-message--mine" : " chat-message--agent")}
              >
                <div className="chat-message__meta">
                  <strong>{isMine ? "我" : "学习助手"}</strong>
                  {!isMine && onCreateFollowupGoal && message.text.length > 24 && (
                    <button
                      type="button"
                      className="icon-ghost-btn"
                      title="将这条复习要点加入『帮你跟进』目标"
                      onClick={() => {
                        const firstLine = message.text.replace(/[#*`]/g, "").split("\n").find((l) => l.trim()) || "课堂要点巩固";
                        const course = message.sources?.[0]?.course || activeContext?.course || "";
                        void onCreateFollowupGoal(firstLine.slice(0, 42), course).then(() => {
                          setGoalAddedMsg("已加入「帮你跟进」列表");
                          setTimeout(() => setGoalAddedMsg(""), 2500);
                        });
                      }}
                    >
                      + 加入跟进
                    </button>
                  )}
                </div>

                {!isMine && message.steps && message.steps.length > 0 && (
                  <div className="trace-pill-row">
                    {message.steps.map((st, si) => (
                      <span key={si} className="trace-pill trace-pill--done">
                        ✓ {st.label}
                      </span>
                    ))}
                  </div>
                )}

                {isMine ? (
                  <p className="chat-user-text">{message.text}</p>
                ) : (
                  <RichContent
                    text={message.text}
                    sources={message.sources}
                    onToggleCitation={(citeIdx) => {
                      const key = `${index}:${citeIdx}`;
                      setExpandedCites((prev) => ({ ...prev, [key]: !prev[key] }));
                    }}
                  />
                )}

                {!isMine && message.receipts && message.receipts.length > 0 && (
                  <div className="coedit-receipts">
                    {message.receipts.map((rc, ri) => (
                      <div key={ri} className="coedit-card">
                        <div className="coedit-card__head">
                          <span className="coedit-check" aria-hidden="true">✓</span>
                          <strong>
                            {rc.kind === "note"
                              ? `已将要点协同写入笔记《${rc.title}》`
                              : `已更新《${rc.title}》第 ${rc.page || 1} 页批注`}
                          </strong>
                        </div>
                        <div className="coedit-card__diff">
                          <span className="coedit-count">+{rc.line_count}</span>
                          <div className="coedit-preview">
                            <span className="coedit-plus">+</span>
                            <span>{rc.preview}</span>
                          </div>
                        </div>
                        <div className="coedit-card__actions">
                          <button
                            type="button"
                            onClick={() =>
                              openStudy(
                                rc.kind === "note"
                                  ? { note_id: rc.note_id, name: rc.title }
                                  : { asset_id: rc.asset_id, page: rc.page || 1, name: rc.title },
                              )
                            }
                          >
                            定位查看
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {message.sources.map((citation, i) => {
                  const citeKey = `${index}:${i}`;
                  return (
                    <CitationRow
                      key={i}
                      index={i}
                      citation={citation}
                      expanded={!!expandedCites[citeKey]}
                      onToggleInline={() =>
                        setExpandedCites((prev) => ({ ...prev, [citeKey]: !prev[citeKey] }))
                      }
                      openStudy={openStudy}
                    />
                  );
                })}
              </article>
            );
          })}

          {busy && loaded && (
            <article className="chat-message chat-message--agent chat-message--streaming">
              <div className="chat-message__meta">
                <strong>学习助手</strong>
              </div>
              <div className="trace-pill-row">
                {liveSteps.length > 0 ? (
                  liveSteps.map((st, si) => (
                    <span
                      key={si}
                      className={"trace-pill" + (st.state === "done" ? " trace-pill--done" : " trace-pill--running")}
                    >
                      {st.state === "done" ? "✓ " : "● "}{st.label}
                    </span>
                  ))
                ) : (
                  <span className="trace-pill trace-pill--running">
                    ● 正在结合你的学习上下文思考…
                  </span>
                )}
              </div>
              {partial && <RichContent text={partial} />}
            </article>
          )}
        </div>
      </div>

      <footer className="chat-footer">
        {goalAddedMsg && <p role="status" className="status-ok">{goalAddedMsg}</p>}
        {status && (
          <p role={failed ? "alert" : "status"} className="chat-status-line">
            {status}
            {failed && " "}
            {failed && (
              <button className="plain" type="button" onClick={reload} disabled={busy}>
                重新加载
              </button>
            )}
          </p>
        )}
        {!compact && !featuredProactive && adviceCount > 0 && (
          <div className="advice-link">
            <span>{adviceCount} 条主动学习跟进待查看</span>
            <button type="button" className="plain" onClick={viewAdvice}>
              查看建议
            </button>
          </div>
        )}

        <div className="micro-prompt-row" aria-label="快捷提问建议">
          {quickPrompts.map((prompt) => (
            <button
              key={prompt}
              type="button"
              className="micro-chip"
              disabled={!loaded || busy || remoteRunning}
              onClick={() => {
                setDraft(prompt);
                textareaRef.current?.focus();
              }}
            >
              {prompt}
            </button>
          ))}
        </div>

        <form className="composer-card" onSubmit={send}>
          {contextLabel && (
            <div className="composer-context-bar">
              <span className="context-chip">
                当前关联：{contextLabel}
                {onClearContext && (
                  <button
                    type="button"
                    className="context-chip__close"
                    aria-label="移除当前关联上下文"
                    onClick={onClearContext}
                  >
                    ×
                  </button>
                )}
              </span>
            </div>
          )}
          <div className="composer">
            <textarea
              ref={textareaRef}
              rows={2}
              aria-label="向学习助手提问"
              maxLength={4000}
              placeholder="交代学习任务，或随时问我…（Enter 发送，Shift+Enter 换行）"
              value={draft}
              onKeyDown={handleComposerKeyDown}
              onChange={(event) => setDraft(event.target.value)}
            />
            <div className="composer-actions">
              {onUploadFile && (
                <label
                  className="composer-icon-btn"
                  title="上传课件或学习资料（支持拖拽文件到对话区）"
                >
                  📎
                  <input
                    type="file"
                    disabled={uploadingFile}
                    onChange={(e) => {
                      const file = e.target.files?.[0];
                      e.target.value = "";
                      if (file) void onUploadFile(file);
                    }}
                  />
                </label>
              )}
              <button
                type="button"
                className={"composer-icon-btn" + (dictating ? " is-recording" : "")}
                title={dictating ? "正在听写，点击结束" : "语音输入"}
                onClick={toggleVoiceDictation}
              >
                🎙
              </button>
              {busy && loaded ? (
                <button
                  type="button"
                  className="composer-stop-btn"
                  onClick={stopGeneration}
                >
                  停止
                </button>
              ) : (
                <button
                  type="submit"
                  className="composer-send-btn"
                  disabled={!loaded || busy || remoteRunning || !draft.trim()}
                >
                  发送
                </button>
              )}
            </div>
          </div>
        </form>
      </footer>
    </section>
  );
}
