import {useEffect,useRef,useState} from 'react'
import {type Api,jsonBody} from './CalmApp'
import type {StudySource} from './StudyWorkspace'
import {CalmIcon} from './CalmIcon'
import ChatMarkdown from './ChatMarkdown'
import {ProgressDetails} from './AgentProducts'
import {agentCall,type AgentRun} from './AgentClient'

import {ChangeReceipt,type LessonActions,type Change} from './LessonChange'
import {FollowDate,type ClassReminders,type Notice} from './FollowDate'
import './followDesk.css'
type Problem={prompt:string;choices:string[]}
type Response={pick:number;reason:string}
type Graded=Response & {correct:boolean;answer:string;explanation:string}
type Card=Notice & {
 mark?:StudySource;related?:StudySource;
 change?:Change;key:string;kind:'lesson_change'|'notice'|'semester'|'question'|'change'|'check'|'research'|'exam'|'practice';title:string;reason:string;status:string;
 book?:string;pageId?:string;course_id?:string;message_id?:string;note_id?:string;committing?:boolean;source?:StudySource;conversation?:string;report?:string;exam?:string;
 state?:string;run?:string;updated?:number;ends?:number;questions?:Problem[];result?:{answers:Graded[]}
}
const route='workspace/continuations'
const labels={lesson_change:'调课',notice:'课堂安排',semester:'复习提纲',question:'课堂标记',change:'课堂更正',check:'作业要求',research:'深度研究',exam:'模拟考试',practice:'自愿复练'}
const handled:Record<string,string>={passed:'已过期',unconfirmed:'未确认',filed:'已归档',quiet:'暂时收起',later:'已稍后',ignored:'已忽略',done:'已完成'}

function ResearchProgress({id,updated}:{id:string;updated?:number}){
 const [expanded,toggle]=useState(false),[attempt,retry]=useState(0)
 const [run,setRun]=useState<AgentRun>(),[error,warn]=useState('')
 useEffect(()=>{
  if(!expanded)return
  const controller=new AbortController()
  warn('')
  void agentCall<AgentRun>('runs/'+encodeURIComponent(id),{},controller.signal)
    .then(value=>{if(!controller.signal.aborted)setRun(value)})
    .catch(e=>{if(!controller.signal.aborted)warn(e.message||'进度暂时不可用')})
  return ()=>controller.abort()
 },[expanded,id,updated,attempt])
 return <details className="research-progress" onToggle={event=>toggle(event.currentTarget.open)}>
  <summary>材料与进度</summary>
  {error?<p role="alert">{error} <button onClick={()=>retry(v=>v+1)}>重新读取</button></p>:
    run?<>{run.error&&<p>{run.error}</p>}
      {run.research_progress?<ProgressDetails value={run.research_progress}/>:<p>暂无详细进度记录。</p>}</>:
    <p role="status">读取中…</p>}
 </details>
}

export type OriginFor=(s:StudySource)=>{name?:string;date?:string;courseId?:string|null}
function elapsed(ms:number){
 const t=Math.floor(Math.max(0,ms)/1000)
 const pad=(val:number)=>String(val).padStart(2,'0')
 return (t>=3600?Math.floor(t/3600)+':':'')+pad(Math.floor(t/60)%60)+':'+pad(t%60)
}
export function FollowQueue({lessonActions,history,ask,reminders,onQuestionRecordings,originFor,request,open,goBook,goExam,showReport}: {lessonActions?:LessonActions;history?:boolean;ask?:(s:StudySource)=>void;reminders:ClassReminders;onQuestionRecordings?:(ids:string[])=>void;originFor?:OriginFor;request:Api;open:(s:StudySource)=>void;
 showReport?:(id:string,conversation:string)=>void;
 goBook:(id:string,pageId?:string)=>void;goExam:(id:string)=>void}){
 const [items,set]=useState<Card[]>([]),[error,warn]=useState(''),[busy,mark]=useState('')
 const [menu,setMenu]=useState(''),[graded,retain]=useState('')
 // Every classroom question also feeds the separate short suggestion list.
 // A question can link to a later explanation, so segment numbers may differ.
 useEffect(()=>{
  onQuestionRecordings?.(items.flatMap(c=>c.kind==='question'&&c.mark?.recording_id?[c.mark.recording_id]:[]))
 },[items,onQuestionRecordings])
 useEffect(()=>{
  if(!menu)return
  function outside(e:Event){
   if(!(e.target instanceof Element&&e.target.closest('.fq-menu')))setMenu('')
  }
  const escape=(e:KeyboardEvent)=>{if(e.key==='Escape')setMenu('')}
  document.addEventListener('pointerdown',outside);document.addEventListener('keydown',escape)
  return()=>{document.removeEventListener('pointerdown',outside);document.removeEventListener('keydown',escape)}
 },[menu])
 const [expanded,select]=useState(''),[saved,savedNote]=useState(''),[last,undo]=useState('')
 const seq=useRef(0), inFlight=useRef(false)
 const answers=useRef<Record<string,Response[]>>({})
 const [,draw]=useState(0)
 async function load(){
  const n=++seq.current
  try{const data=await request(route);if(seq.current===n){set(Array.isArray(data)?data:[]);warn('')}}
  catch{if(seq.current===n)warn('跟进记录未刷新，请检查网络。')}
 }
 const preparing=items.some(c=>c.kind==='semester'&&['running','recovering','cancelling','queued'].includes(c.state||''))
 useEffect(()=>{if(!preparing)void load();const h=setInterval(()=>{if(!document.hidden&&!inFlight.current)void load()},preparing?3000:20000)
  return()=>{clearInterval(h);++seq.current}
 },[request,preparing])
 async function action(c:Card,op:string){
  if(inFlight.current)return
  ++seq.current; inFlight.current=true
  mark(c.key);warn('')
  try{
   const origin=c.mark||c.source
   if(op==='note'&&origin){
    const {recording_id,segment}=origin,course_id=origin.course_id||originFor?.(origin)?.courseId||undefined
    await request('workspace/notes',jsonBody({id:crypto.randomUUID(),title:c.kind==='question'?c.reason.split('\n')[0].trim().slice(0,48)||c.title:c.title,content:c.reason,source:{recording_id,segment,course_id}}))
    savedNote(c.key);return
   }
   const next=await request(route+'/'+c.key,jsonBody({op,answers:op==='submit'?answers.current[c.key]:undefined}))
   if(op==='cancel'||op==='retry'){await load();return}
   if(next?.key)set(prev=>prev.map(o=>o.key===c.key?next:o))
   if(op==='start'||op==='submit'){select(c.key);if(op==='submit')retain(c.key)}
   else if(['done','later','ignored'].includes(op)){undo(c.key);select('')}
   else undo('')
  }catch(e){warn((e as Error).message||'操作未保存，请重试。')}
  finally{inFlight.current=false;mark('')}
 }
 function view(c:Card){
  const activeJob=c.kind==='semester'&&['queued','running','cancelling','recovering'].includes(c.state||'')
  const old=c.status!=='active',isOpen=expanded===c.key,lock=!!busy
  const values=answers.current[c.key]??(answers.current[c.key]=[{pick:-1,reason:''},{pick:-1,reason:''}])
  const command=(op:string,name:string,disabled=false)=><button type="button" disabled={lock||disabled} onClick={()=>void action(c,op)}>{name}</button>
  const source=c.mark||c.source,origin=source&&originFor?.(source)
  const moreActions=(extra?:React.ReactNode)=><div className="fq-menu">
    <button aria-expanded={menu===c.key} aria-label="更多操作" onClick={()=>setMenu(menu===c.key?'':c.key)}><CalmIcon name="more"/></button>
    {menu===c.key&&<div className="fq-options" onClick={()=>setMenu('')}>
      {extra}
      {!old&&<>{command('later','明天再看')}{command('ignored','收起')}</>}
    </div>}
  </div>
  const metadata=[labels[c.kind],origin?.name||source?.course,origin?.date,
    source?.recording_id&&source.start_ms!=null?'录音 '+elapsed(source.start_ms):''].filter(Boolean).join(' · ')
  if(old&&c.kind==='notice')return <article key={c.key} className="follow-line">
    <span className="follow-glyph"><CalmIcon name="calendar"/></span>
    <div className="follow-info"><b>{c.course} · {c.title}</b><small>{c.reason} · {handled[c.status]}</small></div>
    <div className="fq-menu"><button aria-expanded={menu===c.key} onClick={()=>setMenu(menu===c.key?'':c.key)}>原话</button>
     {menu===c.key&&<div className="fq-options">{c.anchors?.map(a=><button key={a.start_ms} onClick={()=>{setMenu('');open(a)}}>回听 {elapsed(a.start_ms||0)}</button>)}</div>}</div>
    {c.status==='unconfirmed'?command('done','已交作业'):c.status!=='passed'&&command('active','撤销')}
  </article>
  if(c.kind==='lesson_change'&&c.change&&lessonActions)return <ChangeReceipt key={c.key} item={c.change}
    actions={lessonActions} updated={()=>void load()} short/>
  if(c.kind==='question'&&source)return <article key={c.key} className="follow-line">
    <span className="follow-glyph"><CalmIcon name="sound"/></span>
    <button type="button" className="follow-info" onClick={()=>open({...source,preview:true})}>
      <b>{c.title}</b>
      <small>{[source.course||origin?.name,origin?.date,'课堂标记 '+elapsed(source.start_ms||0),old&&handled[c.status]].filter(Boolean).join(' · ')}</small>
      {saved===c.key&&<small role="status">已存入笔记</small>}
    </button>
    <button className="quiet-action" onClick={()=>open({...source,preview:true})}><CalmIcon name="play"/>回听</button>
    {moreActions(<>
      {ask&&<button onClick={()=>ask(source)}>继续提问</button>}
      {c.related&&<button onClick={()=>open(c.related!)}>听后面的讲解</button>}
      {command('note',saved===c.key?'已存入笔记':'存为笔记',saved===c.key)}
      {old&&c.status!=='quiet'?command('active','重新跟进'):command('done','已听懂')}
      {c.status==='quiet'&&command('active','重新跟进')}
    </>)}
  </article>
  if(c.kind==='semester'&&c.note_id&&c.state==='completed'){
    const note=()=> open({note_id:c.note_id,course_id:c.course_id})
    return <article className="follow-line" key={c.key}>
      <span className="follow-glyph green"><CalmIcon name="note"/></span>
      <button className="follow-info" onClick={note}><b>{c.title}</b><small>已存入课程笔记{old?' · '+handled[c.status]:''}</small></button>
      <button className="quiet-action" onClick={note}>查看笔记</button>
      {old?command('active','重新显示'):moreActions()}
    </article>
  }
  return <article key={c.key} className="fq-item">
   <small>{metadata}{old?' · '+handled[c.status]:''}</small>
   <h3>{c.title}</h3>
   {c.kind==='check'?<details><summary>核对记录</summary><ChatMarkdown text={c.reason}/></details>:<p>{c.reason}</p>}
   {c.ends&&<p>结束时间 {new Date(c.ends*1000).toLocaleString('zh-CN')}</p>}
   {(c.kind==='research'||c.kind==='semester')&&c.run&&<ResearchProgress key={c.run} id={c.run} updated={c.updated}/>}
   <div className="fq-actions">
    {c.book&&<button onClick={()=>goBook(c.book!,c.pageId)}>回到原稿</button>}
    {c.source?.recording_id&&<button onClick={()=>{
     const {recording_id,course_id,segment,start_ms}=c.source!
     open({recording_id,course_id,segment,start_ms})
    }}><CalmIcon name="mic"/>回听原声</button>}
    {c.source?.asset_id&&<button onClick={()=>{
     const {asset_id,course_id,name,page}=c.source!
     open({asset_id,course_id,name,page})
    }}>打开课件</button>}

    {c.kind==='semester'&&(c.note_id?<button onClick={()=>open({note_id:c.note_id,course_id:c.course_id})}>打开课程笔记</button>:
      c.message_id?<button onClick={()=>open({conversation_id:c.conversation,message_id:c.message_id})}>查看整理结果</button>:
      ['failed','interrupted','cancelled'].includes(c.state||'')?command('retry','重新整理'):
      !c.committing&&['queued','running','recovering'].includes(c.state||'')?command('cancel','停止整理'):null)}
    {c.exam&&<button onClick={()=>goExam(c.exam!)}>{c.state==='expired'||c.state==='submitted'?'查看试卷':'继续作答'}</button>}
    {c.kind==='research'&&(['failed','interrupted','cancelled'].includes(c.state||'')?command('retry','重试研究'):
      ['running','recovering','waiting_input','queued'].includes(c.state||'')?command('cancel','取消研究'):null)}
    {c.kind==='practice'&&(!c.questions?command('start',busy===c.key?'正在出题…':'试两道新题'):
      <button onClick={()=>select(isOpen?'':c.key)}>{isOpen?'收起':c.result?'查看作答':'继续作答'}</button>)}
    {!activeJob&&c.kind!=='exam'&&!c.result&&(old?command('active','撤销'):command('done','完成'))}
    {!activeJob&&c.kind!=='exam'&&!c.result&&!old&&moreActions()}
   </div>
   {saved===c.key&&<small role="status">已存入笔记</small>}
   {c.state==='completed'&&c.report&&c.conversation&&showReport&&
    <button type="button" onClick={()=>showReport(c.report!,c.conversation!)}>打开完整报告</button>}
   {isOpen&&c.questions&&<div>
     {c.questions.map((q,n)=>{
      const graded=c.result?.answers[n],a=graded||values[n]
      return <fieldset key={n}><legend>{n+1}. {q.prompt}</legend>
       {q.choices.map((v,j)=><label key={j}><input type="radio" disabled={!!graded||lock} checked={a.pick===j}
         name={c.key+n} onChange={()=>{a.pick=j;draw(x=>x+1)}}/>{v}</label>)}
       {graded?<><p>你的理由 · {graded.reason}</p><p>{graded.correct?'判断正确':'再看看'} · {graded.explanation}</p></>:
       <textarea aria-label={'第 '+(n+1)+' 题理由'} value={a.reason} disabled={lock} placeholder="为什么这样判断？" maxLength={1500}
          onChange={e=>{a.reason=e.target.value;draw(x=>x+1)}}/>}
      </fieldset>
     })}
     {!c.result&&command('submit','核对两题',values.some(v=>v.pick<0||!v.reason.trim()))}
    </div>}
  </article>
 }
 const previous=items.filter(c=>c.status!=='active'),lastItem=previous.find(c=>c.key===last)
 const active=items.filter(c=>c.status==='active'||c.key===graded)
 const dates=new Map<string,Card[]>()
 for(const c of active.filter(c=>c.kind==='notice')){
   const key=c.course_id+':'+c.day
   dates.set(key,[...(dates.get(key)||[]),c])
 }
 const visible=active.filter(c=>c.kind!=='notice')
 const recent=visible.filter(c=>c.state==='completed')
 const waiting=visible.filter(c=>c.kind==='question'||c.kind==='practice'||(c.kind==='exam'&&(c.state==='submitted'||c.state==='expired')))
 const jobs=visible.filter(c=>!recent.includes(c)&&!waiting.includes(c))
 const section=(name:string,list:Card[])=>list.length?<><h2>{name}</h2>{list.map(view)}</>:null
 if(!active.length&&!error&&!lastItem&&!history)return null
 return <section aria-label="跟进事项" className="follow-queue">
  {error&&<p role="alert">{error} <button onClick={()=>void load()}>重试</button></p>}
  {history?<><h2>历史记录</h2>{previous.length?previous.map(view):<p>还没有收起或处理过的事项。</p>}</>:<>
    {[...dates.entries()].map(([key,group])=><FollowDate key={key} entries={group} open={open} reminders={reminders} act={action} busy={!!busy}/>)}
    {lastItem&&<p role="status">{lastItem.status==='done'&&lastItem.action==='homework'?'作业已标为已交':handled[lastItem.status]} <button onClick={()=>void action(lastItem,'active')}>撤销</button></p>}
    {section('进行中',jobs)}
    {section('值得回看',waiting)}
    {section('刚刚完成',recent)}
  </>}
 </section>
}
