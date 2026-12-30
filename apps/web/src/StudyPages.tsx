import {useState} from "react";
import type {StudyPage} from "./AgentClient";
import type {StudySource} from "./StudyWorkspace";
import "./StudyPages.css";

type OpenPage = (source:StudySource) => void;
type Props = {
  pages:StudyPage[];
  run?:string;
  disabled:boolean;
  open:OpenPage;
  ask:(text:string, hint:Record<string, unknown>)=>void;
};

const learn = [
  ["layers","讲讲这页","按这页的内容，由浅入深讲给我听"],
  ["quiz","考我一道","只按这一页出道题，先让我试试"],
  ["worked","举个例子","用一道分步例题讲清这一页"],
  ["graph","画知识图谱","把这页的知识点和它们之间的关系画成知识图谱"]
] as const;

function canOpen(page:StudyPage) {
  return !!page.asset_id && !!page.page && !page.unavailable && !/\.docx$/i.test(page.name||"");
}
function pageName(page:StudyPage) {
  return /\.(?:md|txt|docx)$/i.test(page.name||"") ? "原文" : `第 ${page.page} 页`;
}

export function ReadingNow({pages,open}:{pages:StudyPage[];open:OpenPage}) {
  const links=pages.filter(canOpen);
  if(!links.length)return null;
  return <nav className="reading-now" aria-label="生成期间可以先读原文">
    {links.map(page=><button key={[page.role,page.asset_id,page.page].join('-')} type="button" onClick={()=>open(page)}
      title={page.name} aria-label={`打开 ${page.name} ${pageName(page)}`}>
      <span>{page.role==="scope"?"范围":"讲义"}</span>
      <strong>{page.name}</strong><span>{pageName(page)} ↗</span>
    </button>)}
  </nav>;
}

export function StudyPages({pages,run,disabled,open,ask}:Props) {
  const available=pages.filter(p=>!p.unavailable && !!p.asset_id);
  const [id,select]=useState<number>();
  const page=available.find(p=>p.index===id) || available[0];
  if(!page)return <p className="calm-muted">这段原文目前无法查看，请稍后重新查找。</p>;
  const scope=page.role==="scope";
  const actions=scope ? [["review","按这个范围复习","请按这份范围和对应的讲义带我复习"]] : learn;
  const picture=(page.preview||page.ocr)&&run&&/\.pdf$/i.test(page.name||"");
  return <section className={"study-pages"+(picture?" has-original":"")} aria-label="找到的原文">
    <div className="study-pages__header">
      <span>{page.course}{scope?" · 范围原文":""}</span>
      {available.length>1 && <nav aria-label="切换资料">{available.map((p,i)=>
        <button key={p.index} type="button" aria-label={`第 ${i+1} 处，${p.name} ${pageName(p)}`}
          aria-pressed={page===p} onClick={()=>select(p.index)}>{i+1}</button>)}</nav>}
    </div>
    <div className="study-pages__paper">
      <div className="study-pages__file">
        <strong>{page.name}</strong>
        {canOpen(page) && <button type="button" onClick={()=>open(page)}>打开{pageName(page)} ↗</button>}
      </div>
      {picture&&run ?
        <Scan key={page.index} page={page} run={run} open={open}/> :
        <Quote key={page.index} quote={page.quote||""} marks={page.marks||[]}/>}
    </div>
    <details className="study-page-options"><summary>围绕这一页学习</summary><div className="study-pages__actions">
      {actions.map(([op,label,prompt])=><button type="button" key={op} disabled={disabled||!run}
        onClick={()=>ask(prompt,{page_run:run,page_index:page.index,page_action:op})}>{label}</button>)}
    </div></details>
  </section>;
}

function Scan({page,run,open}:{page:StudyPage;run:string;open:OpenPage}) {
  const [failed,setFailed]=useState(false);
  const rect=page.selection?.rects?.[0];
  function frame([x,y,w,h]:number[]){
    const [l,t,width,height]=page.rotation===90?[1-y-h,x,h,w]:
      page.rotation===180?[1-x-w,1-y-h,w,h]:page.rotation===270?[y,1-x-w,h,w]:[x,y,w,h];
    return <i aria-hidden="true" style={{left:l*100+'%',top:t*100+'%',width:width*100+'%',height:height*100+'%'}}/>;
  }
  return <>
    {!failed&&<button className="scan-preview" type="button" onClick={()=>open(page)}
      aria-label={`放大查看第 ${page.page} 页原图`}>
      <span className="preview-photo"><img loading="lazy" alt={`${page.name} 第 ${page.page} 页原图`}
        src={`/api/agent/runs/${run}/pages/${page.index}/preview`} onError={()=>setFailed(true)}/>{rect&&frame(rect)}</span>
    </button>}
    {page.ocr?<details className="scan-transcript" open={failed||undefined}>
      <summary>{failed?"原图暂时打不开 · ":""}扫描识别文字 · 公式和数字请核对原页</summary>
      <Quote quote={page.quote||""} marks={page.marks||[]}/>
    </details>:<Quote quote={page.quote||""} marks={page.marks||[]}/>}
  </>;
}

function Quote({quote,marks}:{quote:string;marks:string[]}){
  const [full,expand]=useState(false);
  const long=Array.from(quote).length>170;
  const text=long&&!full?Array.from(quote).slice(0,160).join("")+"…":quote;
  const terms=marks.filter(t=>/^[a-zA-Z0-9\u3400-\u9fff]{2,40}$/.test(t)).sort((a,b)=>b.length-a.length);
  const parts=terms.length?text.split(new RegExp("("+terms.join("|")+")","ig")):[text];
  return <blockquote>
    {parts.map((part,i)=>i%2?<mark key={i}>{part}</mark>:part)}
    {long&&<button type="button" aria-expanded={full} onClick={()=>expand(!full)}>{full?"收起":"展开摘录"}</button>}
  </blockquote>;
}
