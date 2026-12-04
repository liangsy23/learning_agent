import katex from "katex";
import "katex/dist/katex.min.css";
import { useEffect, useRef, useState, type ReactNode } from "react";
import type { StudySource } from "./StudyWorkspace";

export type CitationSource = {
  recording_id: string;
  segment: number;
  start_ms: number;
  course: string;
  quote: string;
  material_id: string | null;
  chapter: string;
};

export function formatClock(milliseconds: number) {
  const seconds = Math.max(0, Math.floor(milliseconds / 1000));
  return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
}

export function formatPaddedClock(milliseconds: number) {
  const seconds = Math.max(0, Math.floor(milliseconds / 1000));
  return String(Math.floor(seconds / 60)).padStart(2, "0") + ":" + String(seconds % 60).padStart(2, "0");
}

export function slidePageOf(chapter: string): number | undefined {
  const marker = /^课件\s*·\s*([1-9]\d*)$/.exec(chapter || "");
  if (marker) return Number(marker[1]);
  const fallback = /(\d+)$/.exec(chapter || "");
  return fallback ? Number(fallback[1]) : undefined;
}

export function MathFormula({ tex, display = false }: { tex: string; display?: boolean }) {
  const html = katex.renderToString(tex, { displayMode: display, throwOnError: false, trust: false });
  return <span className={display ? "math-display" : "math-inline"} dangerouslySetInnerHTML={{ __html: html }} />;
}

const WAVE_BARS = [
  0.28, 0.52, 0.36, 0.78, 0.92, 0.64, 0.42, 0.86, 0.96, 0.58,
  0.45, 0.72, 0.88, 0.50, 0.34, 0.68, 0.82, 0.60, 0.38, 0.74,
  0.62, 0.40, 0.55, 0.30, 0.46, 0.32, 0.24, 0.38,
];

export function InlineAudioSnippet({
  recordingId,
  startMs,
  course,
  quote,
  chapter,
  materialId,
  onOpenStudio,
  compact = false,
}: {
  recordingId: string;
  startMs: number;
  course?: string;
  quote?: string;
  chapter?: string;
  materialId?: string | null;
  onOpenStudio?: (source: StudySource) => void;
  compact?: boolean;
}) {
  const audioRef = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState(false);
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState("");
  const startSec = Math.max(0, startMs / 1000);
  const clipDuration = 16;

  useEffect(() => () => {
    audioRef.current?.pause();
  }, []);

  async function togglePlay() {
    const player = audioRef.current;
    if (!player) return;
    setError("");
    if (playing) {
      player.pause();
      setPlaying(false);
      return;
    }
    try {
      if (Math.abs(player.currentTime - startSec) > clipDuration || player.currentTime < startSec) {
        player.currentTime = startSec;
      }
      await player.play();
      setPlaying(true);
    } catch {
      setError("原声暂不可播，可在右侧画布查看完整录音");
    }
  }

  const page = slidePageOf(chapter || "");

  return (
    <div className={"audio-snippet" + (compact ? " audio-snippet--compact" : "")}>
      <audio
        ref={audioRef}
        preload="none"
        src={`/api/classroom/recordings/${recordingId}/audio`}
        onLoadedMetadata={(e) => {
          e.currentTarget.currentTime = Math.min(e.currentTarget.duration || Infinity, startSec);
        }}
        onTimeUpdate={(e) => {
          const elapsed = Math.max(0, e.currentTarget.currentTime - startSec);
          setProgress(Math.min(1, elapsed / clipDuration));
          if (elapsed >= clipDuration) {
            e.currentTarget.pause();
            setPlaying(false);
            setProgress(0);
          }
        }}
        onEnded={() => {
          setPlaying(false);
          setProgress(0);
        }}
        onPause={() => setPlaying(false)}
      />
      <div className="audio-snippet__bar">
        <button
          type="button"
          className="audio-snippet__play"
          onClick={() => void togglePlay()}
          aria-label={playing ? "暂停原声片段" : "试听课堂原声片段"}
        >
          {playing ? "❚❚" : "▶"}
        </button>
        <span className="audio-snippet__label">
          {course ? `${course} · ` : ""}课堂原声 {formatPaddedClock(startMs)}
        </span>
        <div className="audio-snippet__wave" aria-hidden="true">
          {WAVE_BARS.map((h, idx) => {
            const active = idx / WAVE_BARS.length <= progress && playing;
            return (
              <span
                key={idx}
                className={"wave-stick" + (active ? " is-active" : "")}
                style={{ height: `${Math.round(h * 18 + 4)}px` }}
              />
            );
          })}
        </div>
        {onOpenStudio && (
          <button
            type="button"
            className="audio-snippet__open"
            onClick={() =>
              onOpenStudio({
                recording_id: recordingId,
                start_ms: startMs,
                course,
                quote,
                asset_id: materialId || undefined,
                page,
              })
            }
          >
            {page ? `对照 P.${page}` : "画布展开"}
          </button>
        )}
      </div>
      {quote && !compact && <p className="audio-snippet__quote">“{quote}”</p>}
      {error && <p className="audio-snippet__error" role="alert">{error}</p>}
    </div>
  );
}

function renderInline(
  text: string,
  sources: CitationSource[],
  onToggleCitation?: (index: number) => void,
  keyPrefix = "in",
): ReactNode[] {
  const tokenRegex =
    /(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\\\([\s\S]+?\\\)|\$[^$\n]+?\$|`[^`\n]+`|【出处\s*(\d+)】|\[出处\s*(\d+)\]|\*\*[^*\n]+\*\*|\*[^*\n]+\*)/g;
  const parts: ReactNode[] = [];
  let last = 0;
  let match: RegExpExecArray | null;
  while ((match = tokenRegex.exec(text)) !== null) {
    if (match.index > last) {
      parts.push(text.slice(last, match.index));
    }
    const token = match[0];
    const citeIdxRaw = match[2] || match[3];
    if (citeIdxRaw) {
      const idx = Number(citeIdxRaw) - 1;
      const ref = sources[idx];
      if (ref && onToggleCitation) {
        parts.push(
          <button
            key={`${keyPrefix}-c-${match.index}`}
            type="button"
            className="inline-cite-pill"
            onClick={() => onToggleCitation(idx)}
            title={`${ref.course} · ${ref.quote}`}
          >
            [{idx + 1}] 课堂原声 {formatPaddedClock(ref.start_ms)}
          </button>,
        );
      } else {
        parts.push(
          <span key={`${keyPrefix}-cu-${match.index}`} className="inline-cite-muted">
            {token}
          </span>,
        );
      }
    } else if (token.startsWith("$$") && token.endsWith("$$")) {
      parts.push(<MathFormula key={`${keyPrefix}-md-${match.index}`} tex={token.slice(2, -2)} display />);
    } else if (token.startsWith("\\[") && token.endsWith("\\]")) {
      parts.push(<MathFormula key={`${keyPrefix}-mb-${match.index}`} tex={token.slice(2, -2)} display />);
    } else if (token.startsWith("\\(") && token.endsWith("\\)")) {
      parts.push(<MathFormula key={`${keyPrefix}-mp-${match.index}`} tex={token.slice(2, -2)} />);
    } else if (token.startsWith("$") && token.endsWith("$")) {
      parts.push(<MathFormula key={`${keyPrefix}-mi-${match.index}`} tex={token.slice(1, -1)} />);
    } else if (token.startsWith("`") && token.endsWith("`")) {
      parts.push(<code key={`${keyPrefix}-cd-${match.index}`} className="rich-inline-code">{token.slice(1, -1)}</code>);
    } else if (token.startsWith("**") && token.endsWith("**")) {
      parts.push(<strong key={`${keyPrefix}-st-${match.index}`}>{token.slice(2, -2)}</strong>);
    } else if (token.startsWith("*") && token.endsWith("*")) {
      parts.push(<em key={`${keyPrefix}-em-${match.index}`}>{token.slice(1, -1)}</em>);
    } else {
      parts.push(token);
    }
    last = match.index + token.length;
  }
  if (last < text.length) {
    parts.push(text.slice(last));
  }
  return parts;
}

function CodeBlock({ lang, code }: { lang: string; code: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="rich-code-block">
      <div className="rich-code-head">
        <span>{lang || "code"}</span>
        <button
          type="button"
          className="plain rich-copy-btn"
          onClick={() => {
            void navigator.clipboard?.writeText(code);
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          }}
        >
          {copied ? "已复制" : "复制"}
        </button>
      </div>
      <pre><code>{code}</code></pre>
    </div>
  );
}

export function RichContent({
  text,
  sources = [],
  onToggleCitation,
}: {
  text: string;
  sources?: CitationSource[];
  onToggleCitation?: (index: number) => void;
}) {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      i++;
      continue;
    }

    if (trimmed.startsWith("```")) {
      const lang = trimmed.slice(3).trim();
      const buf: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trim().startsWith("```")) {
        buf.push(lines[i]);
        i++;
      }
      if (i < lines.length) i++;
      blocks.push(<CodeBlock key={`cb-${i}`} lang={lang} code={buf.join("\n")} />);
      continue;
    }

    if ((trimmed.startsWith("$$") && !trimmed.slice(2).includes("$$")) || trimmed === "\\[") {
      const endToken = trimmed.startsWith("$$") ? "$$" : "\\]";
      const buf: string[] = [trimmed.slice(2)];
      i++;
      while (i < lines.length && !lines[i].trim().endsWith(endToken)) {
        buf.push(lines[i]);
        i++;
      }
      if (i < lines.length) {
        buf.push(lines[i].trim().slice(0, -2));
        i++;
      }
      blocks.push(<MathFormula key={`mf-${i}`} tex={buf.join("\n")} display />);
      continue;
    }

    if (trimmed.startsWith("$$") && trimmed.endsWith("$$") && trimmed.length > 4) {
      blocks.push(<MathFormula key={`mfs-${i}`} tex={trimmed.slice(2, -2)} display />);
      i++;
      continue;
    }

    const heading = /^(#{1,4})\s+(.+)$/.exec(trimmed);
    if (heading) {
      const level = heading[1].length;
      const children = renderInline(heading[2], sources, onToggleCitation, `h-${i}`);
      blocks.push(
        level === 1 ? <h3 key={`h-${i}`} className="rich-h1">{children}</h3>
          : level === 2 ? <h4 key={`h-${i}`} className="rich-h2">{children}</h4>
          : <h5 key={`h-${i}`} className="rich-h3">{children}</h5>,
      );
      i++;
      continue;
    }

    if (trimmed.startsWith(">")) {
      const quoteLines: string[] = [];
      while (i < lines.length && lines[i].trim().startsWith(">")) {
        quoteLines.push(lines[i].trim().replace(/^>\s?/, ""));
        i++;
      }
      blocks.push(
        <blockquote key={`bq-${i}`} className="rich-quote">
          {renderInline(quoteLines.join("\n"), sources, onToggleCitation, `bq-${i}`)}
        </blockquote>,
      );
      continue;
    }

    if (trimmed.includes("|") && i + 1 < lines.length && /^\s*\|?[\s:-]+\|[\s|:-]*$/.test(lines[i + 1])) {
      const parseRow = (r: string) =>
        r.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());
      const headers = parseRow(lines[i]);
      i += 2;
      const bodyRows: string[][] = [];
      while (i < lines.length && lines[i].includes("|") && lines[i].trim()) {
        bodyRows.push(parseRow(lines[i]));
        i++;
      }
      blocks.push(
        <div key={`tb-${i}`} className="rich-table-wrap">
          <table className="rich-table">
            <thead>
              <tr>{headers.map((h, hi) => <th key={hi}>{renderInline(h, sources, onToggleCitation, `th-${i}-${hi}`)}</th>)}</tr>
            </thead>
            <tbody>
              {bodyRows.map((r, ri) => (
                <tr key={ri}>
                  {r.map((c, ci) => <td key={ci}>{renderInline(c, sources, onToggleCitation, `td-${i}-${ri}-${ci}`)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>,
      );
      continue;
    }

    if (/^([-*•]|\d+\.)\s+/.test(trimmed)) {
      const ordered = /^\d+\.\s+/.test(trimmed);
      const items: ReactNode[] = [];
      while (i < lines.length && /^([-*•]|\d+\.)\s+/.test(lines[i].trim())) {
        const content = lines[i].trim().replace(/^([-*•]|\d+\.)\s+/, "");
        items.push(<li key={i}>{renderInline(content, sources, onToggleCitation, `li-${i}`)}</li>);
        i++;
      }
      blocks.push(
        ordered
          ? <ol key={`ol-${i}`} className="rich-list">{items}</ol>
          : <ul key={`ul-${i}`} className="rich-list">{items}</ul>,
      );
      continue;
    }

    const paraLines: string[] = [];
    while (
      i < lines.length &&
      lines[i].trim() &&
      !lines[i].trim().startsWith("```") &&
      !lines[i].trim().startsWith("#") &&
      !lines[i].trim().startsWith(">") &&
      !/^([-*•]|\d+\.)\s+/.test(lines[i].trim())
    ) {
      paraLines.push(lines[i]);
      i++;
    }
    blocks.push(
      <p key={`p-${i}`} className="rich-p">
        {renderInline(paraLines.join("\n"), sources, onToggleCitation, `p-${i}`)}
      </p>,
    );
  }

  return <div className="rich-content">{blocks}</div>;
}
