import Markdown from "react-markdown";
import type {StudySource} from './StudyWorkspace';
export type EvidenceLink={id?:string;label:string;source:StudySource};
import {memo,useState, type ReactNode} from "react";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import "katex/dist/katex.min.css";

// CommonMark can leave **重点：**正文 literal when Chinese text touches punctuation.
// Repair only ordinary text nodes, leaving code and formula nodes untouched.
function chineseEmphasis() {
  return function visit(node: any) {
    if (!node.children || ["code", "inlineCode", "math", "inlineMath"].includes(node.type)) return;
    node.children = node.children.flatMap((child: any) => {
      if (child.type !== "text") { visit(child); return [child]; }
      return child.value.split(/(\*\*[^*\n]+\*\*)/g).filter(Boolean).map((s: string) =>
        s.startsWith("**") && s.endsWith("**")
          ? {type:"strong", children:[{type:"text", value:s.slice(2,-2)}]}
          : {type:"text", value:s});
    });
  };
}

export function cleanReply(text: string) {
  return text.replace(/\[来源:[0-9a-f-]{36}:\d+\]|【出处\s*\d+】|\[出处\s*\d+\]/gi, "")
    .replace(/\[\[?\s*连通性检查[^\n]*\]/g, "").trim();
}
function normalizeMath(text: string) {
  return text.split(/(```[\s\S]*?```|`[^`\n]+`)/g).map((part, i) => i % 2 ? part : part
    .replace(/\$\$([^\n]*?)\$\$/g, (_, math: string) => "\n\n$$\n" + math.trim() + "\n$$\n\n")
    .replace(/\\\[([\s\S]*?)\\\]/g, (_, math: string) => "\n\n$$\n" + math.trim() + "\n$$\n\n")
    .replace(/\\\(([^\n]*?)\\\)/g, (_, math: string) => "$" + math + "$")).join("");
}
function modelMarkdown(text: string) {
  return normalizeMath(cleanReply(text));
}
// Keep an incomplete math span out of the layout until the matching
// delimiter arrives. Code fences, inline code and escaped dollars are literals.
export function stableMath(text:string) {
  let delimiter='', start=-1;
  for(const match of text.matchAll(/```|`|\\[()[\]$]|\$\$|\$/g)){
    const token=match[0];
    if(delimiter){
      if(token===delimiter){delimiter='';start=-1}
      continue;
    }
    if(token==='\\$'||token==='\\)'||token==='\\]')continue;
    delimiter=token==='\\('?'\\)':token==='\\['?'\\]':token;
    start=match.index!;
  }
  return start<0||delimiter.startsWith('`')?text:text.slice(0,start)+' …';
}

function CodeBlock({children,source}:{children:ReactNode;source:string}){
  const [feedback,setFeedback]=useState('');
  return <section className="chat-code">
    <button type="button" aria-label="复制代码" onClick={async()=>{
      try{await navigator.clipboard.writeText(source.replace(/\n$/,''));setFeedback('已复制')}
      catch{setFeedback('请选中代码复制')}
    }}>{feedback||'复制代码'}</button>
    <pre>{children}</pre>
  </section>
}

function ChatMarkdown({ text, note = false,streaming=false,links,open }: { links?:EvidenceLink[];open?:(s:StudySource)=>void;text: string; note?: boolean;streaming?:boolean }) {
  return <div className="chat-markdown"><Markdown skipHtml disallowedElements={note ? [] : ["img"]}
    remarkPlugins={[remarkGfm, remarkMath, chineseEmphasis]} rehypePlugins={[[rehypeKatex, { trust: false }]]}
    components={{
      pre: ({children,node})=>{
        const code=node?.children[0];
        const source=code?.type==='element'?code.children.map(c=>c.type==='text'?c.value:'').join(''):'';
        return <CodeBlock source={source}>{children}</CodeBlock>;
      },
      img: ({src,alt}) => /^\/api\/files\/[0-9a-f-]{36}\/image$/.test(src || "") ? <img src={src} alt={alt || "笔记图片"} loading="lazy" style={{maxWidth:"100%",height:"auto"}}/> : <span>{alt}</span>,
      a: ({ href, children }) => {
        if(href?.startsWith('#alan-')){
          const match=links?.find(x=>x.id===href.slice(6));
          return match&&open?<button type="button" className="evidence-link" title={match.label} onClick={()=>open({...match.source,preview:true})}>{children}</button>:<span>{children}</span>;
        }
        return <a href={href} target="_blank" rel="noreferrer noopener">{children}</a>;
      },
      table: ({ children }) => <div className="chat-table"><table>{children}</table></div>,
    }}>{note ? normalizeMath(text) : modelMarkdown(streaming?stableMath(text):text)}</Markdown></div>;
}

// Typing or streaming a new message shouldn't re-parse a semester of formulae.
export default memo(ChatMarkdown);
