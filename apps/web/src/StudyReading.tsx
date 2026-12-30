import {useLayoutEffect,useRef,useState,type ReactNode} from 'react';
import {CalmIcon} from './CalmIcon';
import {Corrections} from './StudyControls';
import {type Recording} from './desktopData';

export function timeCode(ms:number){
  const seconds=Math.max(0,Math.floor(ms/1000)), hours=Math.floor(seconds/3600);
  const n=(x:number)=>String(x).padStart(2,'0');
  return (hours?hours+':':'')+n(Math.floor(seconds/60)%60)+':'+n(seconds%60)
}

// Summaries are often clipped in the middle of a formula. Keep the text around
// it, and leave the complete equation to the original document.
export function studyExcerpt(raw:string){
  const text=raw.replace(/!\[[^\]]*\]\([^)]*\)/g,'〔图片〕')
    .replace(/\$\$[\s\S]+?(?:\$\$|$)|\$[^$\n]+(?:\$|$)/g,'〔公式〕')
    .replace(/\\(?:boxed|begin|frac|dfrac|tfrac|nabla|partial|mathbf|mathrm|text|mathit|mathbb|sum|int|vec|left|overline|sqrt)\b[^，。；！？、\n|]*|\\[a-zA-Z]+[^，。；！？、\n|]*/g,'〔公式〕')
    .replace(/(?:\s*〔公式〕){2,}/g,' 〔公式〕').replace(/[{}\x60*#\\]|-{3,}/g,'')
    .replace(/(?:\s*\|[\s:|-]*)+/g,' · ').replace(/^\s*·\s*|\s*·\s*$/g,'').replace(/\s+/g,' ').trim();
  return text==='〔公式〕'?'打开原文查看公式':text||'打开原文查看完整内容'
}

export function StudyMenu({label,children}:{label:string;children:ReactNode}){
  const box=useRef<HTMLDetailsElement>(null)
  return <details className="study-menu" ref={box} onToggle={e=>{
    if(e.currentTarget.open)e.currentTarget.parentElement?.querySelectorAll('details.study-menu[open]').forEach(el=>{
      if(el!==box.current)el.removeAttribute('open')
    })
  }} onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget))e.currentTarget.open=false}}
    onKeyDown={e=>{if(e.key==='Escape'&&box.current?.open){e.stopPropagation();box.current.open=false;box.current.querySelector('summary')?.focus()}}}>
    <summary aria-label={label} title={label}><CalmIcon name="more"/></summary>
    <div className="study-menu-list" onClick={e=>{if((e.target as HTMLElement).closest('button,a')&&box.current)box.current.open=false}}>{children}</div>
  </details>
}

export function activeLine(r:Recording,ms:number){
  const all=r.segments||[]
  let lo=0,hi=all.length
  while(lo<hi){
    const i=(lo+hi)>>1
    if(all[i].start_ms<=ms)lo=i+1;else hi=i
  }
  return lo-1
}
export function Transcript({record:r,index,busy,ask,mark,playAt,seek}:{record:Recording;index:number;busy:boolean;
  ask:(i:number,ms:number)=>void;mark:(i:number)=>void;playAt:(ms:number)=>void;seek?:number}){
  const [actions,setActions]=useState(-1),[follow,setFollow]=useState(true)
  const active=useRef<HTMLDivElement>(null)
  const anchor=actions>=0?actions:index
  useLayoutEffect(()=>{setFollow(true);setActions(-1)},[seek])
  useLayoutEffect(()=>{
    if(!follow&&actions<0)return
    const row=active.current,area=row?.parentElement
    if(!row||!area)return
    const reveal=()=>{
      const delta=row.getBoundingClientRect().top-area.getBoundingClientRect().top
      if(delta<0||delta+row.offsetHeight>area.clientHeight||area.scrollTop===0)
        area.scrollTop+=delta-Math.max(0,(area.clientHeight-row.offsetHeight)*.36)
    }
    reveal()
    const observer=new ResizeObserver(reveal)
    observer.observe(area)
    return()=>observer.disconnect()
  },[anchor,follow,actions,seek])
  const lines=r.segments||[]
  return <>{!follow&&<button className="study-resume" onClick={()=>{setFollow(true);setActions(-1)}}>回到播放位置</button>}
    <div className="desktop-transcript" onWheel={()=>setFollow(false)} onTouchMove={()=>setFollow(false)}>
      {lines.map((s,i)=><div ref={i===anchor?active:undefined} className="desktop-transcript-row" aria-current={i===index} key={i}>
        <button className={r.question_segments?.includes(i)?"desktop-marked-segment":undefined} onClick={()=>{setFollow(true);setActions(-1);playAt(s.start_ms)}}>
          <time>{timeCode(s.start_ms)}</time><span>{r.question_segments?.includes(i)&&<small className="desktop-doubt-label">我的疑点</small>}{s.text}</span>
        </button>
        <button className="segment-actions" aria-label={timeCode(s.start_ms)+' 片段操作'} aria-expanded={actions===i}
          onClick={()=>setActions(actions===i?-1:i)}><CalmIcon name="more"/></button>
        {actions!==i&&i===index&&!r.archived&&<button className="segment-question" onClick={()=>ask(i,s.start_ms)}>问这一段</button>}
        {actions===i&&<div className="segment-tools">
          <button className="desktop-question-toggle" aria-pressed={r.question_segments?.includes(i)||false} disabled={busy}
            onClick={()=>mark(i)}>{r.question_segments?.includes(i)?'取消疑点':'标为疑问'}</button>
          {!r.archived&&<button type="button" className="segment-question" onClick={()=>ask(i,s.start_ms)}>问这一段</button>}
          <Corrections key={r.id+i} source="recording" id={r.id} position={i} basis={s.text}/>
        </div>}
      </div>)}
      {!lines.length&&<p className="desktop-muted">{r.status==='ready'?'这条录音没有可显示的转写内容。':'转写内容尚未就绪，可稍后刷新。'}</p>}
    </div>
  </>
}
