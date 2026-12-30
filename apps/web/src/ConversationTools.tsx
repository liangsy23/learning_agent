import {useEffect, useRef, useState} from 'react'
import type {LearningMethod} from './AgentClient'
import {CalmIcon} from './CalmIcon'

const lessons = [
  ['', '普通对话', '随时提问，自己决定下一步'],
  ['socratic','苏格拉底','围绕你的回答，一次只问一步'],
  ['feynman','费曼学习','你先讲，阿蓝帮你找遗漏'],
  ['visual','交互可视化','调整参数，观察变化'],
  ['exam','模拟考试','说出考试要求，准备好再计时'],
  ['research','深度研究','先核对提纲，再展开查证'],
] as const
const support = [
  ['', '自动', '根据问题调整'],
  ['只给提示','轻度', '留给我推导'],
  ['补一步','中度','带我走到关键一步'],
  ['完整讲解','深度', '讲完整过程和依据'],
] as const

export function ConversationTools({method,choose,help,setHelp,reasoning,setReasoning,focus}:{
  method?:LearningMethod;choose:(v?:LearningMethod)=>void;help:string;setHelp:(v:string)=>void
  reasoning:'auto'|'high';setReasoning:(v:'auto'|'high')=>void;focus:()=>void
}){
  const [menu,setMenu]=useState<'methods'|'help'|null>(null)
  const anchor=useRef<HTMLDivElement>(null)
  const label=lessons.find(row=>row[0]===method)?.[1]
  const selected=support.find(row=>row[0]===help)?.[1]
  useEffect(()=>{
    if(!menu)return
    const outside=(e:Event)=>{if(!anchor.current?.contains(e.target as Node))setMenu(null)}
    const esc=(e:KeyboardEvent)=>{
      if(e.key==='Escape'){e.stopPropagation();setMenu(null);anchor.current?.querySelector<HTMLButtonElement>('button[aria-expanded=true]')?.focus()}
    }
    document.addEventListener('pointerdown',outside,true)
    document.addEventListener('focusin',outside,true)
    document.addEventListener('keydown',esc,true)
    return ()=>{document.removeEventListener('pointerdown',outside,true);document.removeEventListener('focusin',outside,true);document.removeEventListener('keydown',esc,true)}
  },[menu])
  return <div className="talk-settings" ref={anchor}>
    <button type="button" aria-label={'学习方式'+(label?' · '+label:'')} aria-expanded={menu==='methods'} data-selected={!!label}
      onClick={()=>setMenu(menu==='methods'?null:'methods')}><CalmIcon name="learn"/><span>{label||'学习方式'}</span></button>
    <button type="button" aria-label={'帮助与思考 · '+selected+'帮助 · '+(reasoning==='high'?'深度':'自动')+'思考'}
      aria-expanded={menu==='help'} data-selected={!!help||reasoning==='high'}
      onClick={()=>setMenu(menu==='help'?null:'help')}><CalmIcon name="settings"/>
      <span>{help?selected:reasoning==='high'?'深思':'帮助'}{!help&&reasoning!=='high'&&<span className="talk-long">与思考</span>}</span></button>
    {menu==='methods'&&<div className="talk-popover" role="group" aria-label="选择学习方式">
      {lessons.map(([id,title,tip])=><button type="button" key={id} aria-pressed={id===(method||'')} onClick={()=>{
        choose(id||undefined);setMenu(null);focus()
      }}><span>{title}<small>{tip}</small></span>{id===(method||'')&&<CalmIcon name="tick"/>}</button>)}
    </div>}
    {menu==='help'&&<div className="talk-popover" role="group" aria-label="帮助与思考">
      <h3>希望阿蓝帮到哪一步</h3>
      {support.map(([id,title,tip])=><button type="button" key={id} aria-pressed={id===help} onClick={()=>setHelp(id)}>
        <span>{title} · {tip}</span>{id===help&&<CalmIcon name="tick"/>}</button>)}
      <h3>思考程度</h3>
      {(['auto','high'] as const).map(id=><button type="button" key={id} aria-pressed={id===reasoning} onClick={()=>setReasoning(id)}>
        {id==='auto'?'自动思考':'深度思考'}{id===reasoning&&<CalmIcon name="tick"/>}</button>)}
    </div>}
  </div>
}

export type ExamCard={state:string;id?:string;title?:string;requirements:string;minutes?:number;material_name?:string;
  ends_at?:number;server_now?:number;question_count?:number;covered_pages?:number[];choices?:string[]}

export function ExamMessage({exam,edit,open,disabled}:{
  exam:ExamCard;edit:(value:string)=>void;open?:(id:string,start:boolean)=>Promise<void>;disabled:boolean
}){
  const [pending,setPending]=useState(false)
  const [error,setError]=useState('')
  const ready=exam.state==='ready'
  const [seconds,remaining]=useState((exam.ends_at||0)-(exam.server_now||0))
  useEffect(()=>{
    if(exam.state!=='active'||!exam.ends_at||!exam.server_now)return
    const until=performance.now()+(exam.ends_at-exam.server_now)*1000
    const tick=()=>remaining(Math.max(0,Math.ceil((until-performance.now())/1000)))
    tick()
    const handle=setInterval(()=>{tick();if(performance.now()>=until)clearInterval(handle)},1000)
    return()=>clearInterval(handle)
  },[exam.state,exam.ends_at,exam.server_now])
  if(exam.state==='clarify')return <div className="talk-choices">
    {exam.choices?.map(choice=><button type="button" key={choice} disabled={disabled} onClick={()=>edit(choice)}>{choice}</button>)}
  </div>
  if(exam.state==='replaced')return null
  if(!exam.id||exam.state==='unavailable')return <small>这份试卷已不在作业本中。</small>
  return <section className="talk-exam-card">
    <strong>{exam.title||exam.requirements}</strong>
    <small>{exam.material_name||'模拟考试'} · {exam.question_count} 题 · {exam.minutes} 分钟</small>
    {exam.state==='active'&&exam.ends_at&&<span>{seconds>0?'剩余 '+Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0'):'作答时间已到'}</span>}
    {exam.title&&ready&&<details><summary>查看出题要求</summary><p>{exam.requirements}</p></details>}
    <div><button type="button" disabled={pending||!open||(ready&&disabled)} onClick={async()=>{
      setPending(true);setError('')
      try{await open?.(exam.id!,ready)}catch(e){setError((e as Error).message)}finally{setPending(false)}
    }}>{pending?'正在打开…':ready?'开始考试':exam.state==='graded'?'查看批改':exam.state==='active'?'继续作答':'查看试卷'}</button>
    {ready&&<button type="button" disabled={disabled||pending} onClick={()=>edit(exam.requirements)}>修改要求</button>}</div>
    {error&&<small role="alert">{error}</small>}
  </section>
}
