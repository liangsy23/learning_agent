import {useEffect,useRef,useState} from 'react'
import {type Api,jsonBody} from './CalmApp'
import type {StudySource} from './StudyWorkspace'
import ChatMarkdown from './ChatMarkdown'
import {NativeReport} from './AgentProducts'

type Problem={prompt:string;choices:string[]}
type Response={pick:number;reason:string}
type Graded=Response & {correct:boolean;answer:string;explanation:string}
type Card={
 key:string;kind:'question'|'change'|'check'|'research'|'exam'|'practice';title:string;reason:string;status:string;
 book?:string;pageId?:string;source?:StudySource;conversation?:string;report?:string;exam?:string;
 state?:string;ends?:number;questions?:Problem[];result?:{answers:Graded[]}
}
const route='workspace/continuations'
const labels={question:'课堂标记',change:'课堂更正',check:'作业要求',research:'深度研究',exam:'模拟考试',practice:'自愿复练'}
const handled:Record<string,string>={later:'已稍后',ignored:'已忽略',done:'已完成'}

export function FollowQueue({request,open,goBook,goExam}:{request:Api;open:(s:StudySource)=>void;
 goBook:(id:string,pageId?:string)=>void;goExam:(id:string)=>void}){
 const [items,set]=useState<Card[]>([]),[error,warn]=useState(''),[busy,mark]=useState(''),[more,show]=useState(false)
 const [expanded,select]=useState(''),[saved,savedNote]=useState(''),[last,undo]=useState('')
 const seq=useRef(0), inFlight=useRef(false)
 const answers=useRef<Record<string,Response[]>>({})
 const [,draw]=useState(0)
 async function load(){
  const n=++seq.current
  try{const data=await request(route);if(seq.current===n){set(Array.isArray(data)?data:[]);warn('')}}
  catch{if(seq.current===n)warn('跟进记录未刷新，请检查网络。')}
 }
 useEffect(()=>{void load();const h=setInterval(()=>{if(!document.hidden&&!inFlight.current)void load()},20000)
  return()=>{clearInterval(h);++seq.current}
 },[request])
 async function action(c:Card,op:string){
  if(inFlight.current)return
  ++seq.current; inFlight.current=true
  mark(c.key);warn('')
  try{
   if(op==='note'&&c.source){
    const {recording_id,segment,course_id}=c.source
    await request('workspace/notes',jsonBody({id:crypto.randomUUID(),title:c.title,content:c.reason,source:{recording_id,segment,course_id}}))
    savedNote(c.key);return
   }
   const next=await request(route+'/'+c.key,jsonBody({op,answers:op==='submit'?answers.current[c.key]:undefined}))
   if(op==='cancel'||op==='retry'){await load();return}
   if(next?.key)set(prev=>prev.map(o=>o.key===c.key?next:o))
   if(op==='start'||op==='submit'){select(c.key);if(op==='submit')show(true)}
   else if(['done','later','ignored'].includes(op)){undo(c.key);select('')}
   else undo('')
  }catch(e){warn((e as Error).message||'操作未保存，请重试。')}
  finally{inFlight.current=false;mark('')}
 }
 function view(c:Card){
  const old=c.status!=='active',isOpen=expanded===c.key,lock=!!busy
  const values=answers.current[c.key]??(answers.current[c.key]=[{pick:-1,reason:''},{pick:-1,reason:''}])
  const command=(op:string,name:string,disabled=false)=><button type="button" disabled={lock||disabled} onClick={()=>void action(c,op)}>{name}</button>
  return <article key={c.key} className="fq-item">
   <small>{labels[c.kind]}{old?' · '+handled[c.status]:''}</small>
   <h3>{c.title}</h3>
   {c.kind==='check'?<details><summary>核对记录</summary><ChatMarkdown text={c.reason}/></details>:<p>{c.reason}</p>}
   {c.ends&&<p>结束时间 {new Date(c.ends*1000).toLocaleString('zh-CN')}</p>}
   <div className="fq-actions">
    {c.book&&<button onClick={()=>goBook(c.book!,c.pageId)}>回到原稿</button>}
    {c.source&&(c.source.recording_id||c.source.asset_id)&&<button onClick={()=>open(c.source!)}>{c.source.recording_id?'回听原声':'打开课件'}</button>}
    {c.kind==='question'&&command('note',saved===c.key?'已存入笔记':'存为笔记',saved===c.key)}
    {c.exam&&<button onClick={()=>goExam(c.exam!)}>回到考试</button>}
    {c.kind==='research'&&(['failed','interrupted','cancelled'].includes(c.state||'')?command('retry','重试研究'):
      ['running','recovering','waiting_input','queued'].includes(c.state||'')?command('cancel','取消研究'):null)}
    {c.kind==='practice'&&(!c.questions?command('start',busy===c.key?'正在出题…':'试两道新题'):
      <button onClick={()=>select(isOpen?'':c.key)}>{isOpen?'收起':c.result?'查看作答':'继续作答'}</button>)}
   </div>
   {c.report&&c.conversation&&<NativeReport conversation={c.conversation} message={c.report} onSource={open}/>}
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
   {c.kind!=='exam'&&!c.result&&<div className="fq-actions secondary">
    {old?command('active','撤销'):<> {command('later','明天再看')} {command('done','完成')} {command('ignored','忽略')} </>}
   </div>}
  </article>
 }
 const previous=items.filter(c=>c.status!=='active'),lastItem=previous.find(c=>c.key===last)
 if(!items.length&&!error)return null
 return <section aria-label="跟进事项" className="follow-queue">
  <h2 className="calm-page-title">待跟进</h2>
  {error&&<p role="alert">{error} <button onClick={()=>void load()}>重试</button></p>}
  {items.filter(c=>c.status==='active').map(view)}
  {lastItem&&<p role="status">{handled[lastItem.status]} <button onClick={()=>void action(lastItem,'active')}>撤销</button></p>}
  {!!previous.length&&<details open={more} onToggle={e=>show(e.currentTarget.open)}><summary>已处理与稍后 · {previous.length}</summary>{previous.map(view)}</details>}
 </section>
}
