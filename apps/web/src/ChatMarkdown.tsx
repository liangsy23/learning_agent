import Markdown from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import "katex/dist/katex.min.css";

type MarkdownNode = { type: string; children?: MarkdownNode[]; value?: string; url?: string };

function modelMarkdown(text: string) {
  const code = /(`+[^]*?`+|^~~~[^]*?^~~~[^\n]*)/m;
  return text.split(code).map((part, index) => index % 2 ? part : part
    .replace(/\\\[([^]*?)\\\]/g, (_, math: string) => "\n\n$$\n" + math.trim() + "\n$$\n\n")
    .replace(/\\\(([^\n]*?)\\\)/g, (_, math: string) => "$" + math + "$")).join("");
}

function markSources(count: number) {
  return function convert(node: MarkdownNode) {
    if (!node.children || node.type === "link" || node.type === "linkReference") return;
    node.children = node.children.flatMap((child) => {
      if (child.type !== "text" || !child.value) {
        convert(child);
        return [child];
      }
      return child.value.split(/(【出处 [1-9]\d*】)/).filter(Boolean).map((value) => {
        const match = /^【出处 ([1-9]\d*)】$/.exec(value);
        const content = { type: "text", value };
        return match && Number(match[1]) <= count
          ? { type: "link", url: "/_classroom_source/" + match[1], children: [content] }
          : content;
      });
    });
  };
}

export default function ChatMarkdown({ text, sources, expanded, toggle }: {
  text: string; sources: number; expanded: number | null; toggle: (index: number) => void;
}) {
  return (
    <Markdown skipHtml disallowedElements={["img"]}
      remarkPlugins={[remarkGfm, remarkMath, [markSources, sources]]}
      rehypePlugins={[[rehypeKatex, { trust: false }]]}
      components={{
        a: ({ href, children }) => {
          const match = /^\/_classroom_source\/([1-9]\d*)$/.exec(href ?? "");
          const index = match ? Number(match[1]) - 1 : -1;
          return index >= 0 && index < sources
            ? <button className="chat-inline-source" type="button" onClick={() => toggle(index)}
                aria-expanded={expanded === index}>{children}</button>
            : <a href={href} target="_blank" rel="noreferrer noopener">{children}</a>;
        },
        table: ({ children }) => <div className="chat-table"><table>{children}</table></div>,
      }}>{modelMarkdown(text)}</Markdown>
  );
}
