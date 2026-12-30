import {useEffect,useState} from 'react';
import {WaveBench,type WaveState} from './WorkspaceMethods';
import {NativeReport} from './AgentProducts';
import type {StudySource} from './StudyWorkspace';
import type {Api} from './CalmApp';
import {clock,localDate,monday,when,type Course,type Lesson} from './desktopData';

export const covers:Record<string,string>={
 pages:'人文 · 书页',history:'历史',language:'语言',art:'艺术',law:'法律',mind:'哲学',
 science:'理科',bio:'生命科学',code:'计算机',finance:'财经',ball:'体育',wave:'电磁场',
 network:'网络',orbit:'信息论',sample:'数字信号',model:'建模',circuit:'电路',radio:'无线通信',signal:'信号'
};
import {studyDate} from './LessonChange'
export function QuickWeek({timezone,target,week,change,lessons,courses,choose,manage,close}:{
 timezone:string;target?:string;week:Date;change:(v:Date)=>void;lessons:Lesson[];courses:Course[];choose:(c:Course)=>void;manage:()=>void;close:()=>void
}){
 const shift=(days:number)=>{const d=new Date(week);d.setDate(d.getDate()+days);return d};
 const first=+week,last=+shift(7);
 const items=lessons.filter(l=>{const d=+studyDate(l.starts,timezone);return !l.cancelled&&d>=first&&d<last}).sort((a,b)=>a.starts-b.starts);
 const focused=items.find(row=>row.id===target)?.id;
 useEffect(()=>{if(focused)document.querySelector('.study-week-sheet [aria-current="true"]')?.scrollIntoView({block:'center'})},[focused])
 const zoneTime=(value:number,date=false)=>new Intl.DateTimeFormat('zh-CN',{timeZone:timezone,hour:'2-digit',minute:'2-digit',hourCycle:'h23',
   ...(date?{month:'long',day:'numeric',weekday:'short'}:{})}).format(value*1000);
 useEffect(()=>{const key=(e:KeyboardEvent)=>{if(e.key==='Escape')close()};window.addEventListener('keydown',key);return()=>window.removeEventListener('keydown',key)},[close]);
 return <div className="calm-overlay" onClick={close}>
  <section className="calm-sheet calm-record-sheet study-week-sheet" role="dialog" aria-label="周课表" onClick={e=>e.stopPropagation()}>
   <div className="study-sticky"><header className="calm-head"><h1>周课表</h1><button onClick={close}>收起</button></header>
   <div className="week-range">{localDate(week)} — {localDate(shift(6))}</div>
   <div className="desktop-actions"><button onClick={()=>change(shift(-7))}>上一周</button>
    <button onClick={()=>change(monday(studyDate(Date.now()/1000,timezone)))}>本周</button><button onClick={()=>change(shift(7))}>下一周</button>
    <button className="desktop-outline" onClick={manage}>管理课程与课表</button>
   </div></div>
   {!items.length&&<p>本周没有课次</p>}
   {items.map(l=><button className={'desktop-row'+(l.change?' changed-class':'')} aria-current={l.id===target?'true':undefined} key={l.id} style={{width:'100%',textAlign:'left'}} onClick={()=>{
     const c=courses.find(c=>c.id===l.course_id);if(c)choose(c);else manage()
   }}><span className="desktop-row-main"><strong>{l.course}</strong><small>{zoneTime(l.starts,true)}–{zoneTime(l.ends)} · {l.location||'地点待定'}</small>
      {l.change&&<small className="class-reminder">本次调课 · 原定 {l.change.old_when} · {zoneTime(l.change.remind_at)} 提醒</small>}
      </span></button>)}
  </section>
 </div>
}
export function TrashList({request,restore}:{request:Api;restore:(id:string)=>void}){
 const [rows,setRows]=useState<{id:string;title:string;deleted_at:number}[]>([]),[status,setStatus]=useState('正在读取…');
 useEffect(()=>{void request('workspace/note-trash').then(data=>{setRows(data);setStatus(!data.length?'没有已删除的笔记。':'')}).catch(e=>setStatus(e.message))},[request]);
 return <>{status&&<p>{status}</p>}{rows.map(n=><div key={n.id} className="desktop-row"><span className="desktop-row-main"><strong>{n.title}</strong>
  <small>{new Date(n.deleted_at).toLocaleString('zh-CN')}</small></span><button onClick={()=>restore(n.id)}>恢复</button></div>)}</>
}

type Product={id:string;kind:'book'|'wave'|'report';title:string;state?:WaveState;conversation?:string};
export function CourseProducts({course,request,open,book}:{course:string;request:Api;open:(s:StudySource)=>void;book:(id:string)=>void}){
 const [entries,setEntries]=useState<Product[]>([]),[query,setQuery]=useState(''),[expanded,setExpanded]=useState(''),[message,setMessage]=useState('正在读取…');
 useEffect(()=>{
  const controller=new AbortController();
  void request('classroom/courses/'+course+'/products',{signal:controller.signal}).then(rows=>{
   if(!controller.signal.aborted){setEntries(rows);setMessage(rows.length?'':'还没有关联这门课的作业、试算或报告。')}
  }).catch(e=>{if(!controller.signal.aborted)setMessage(e.message)});
  return()=>controller.abort()
 },[course,request]);
 const visible=entries.filter(item=>item.title.toLowerCase().includes(query.trim().toLowerCase()));
 return <section><div className="sub-toolbar"><input type="search" placeholder="按题号或标题查找作业、试算与报告" value={query} onChange={e=>setQuery(e.target.value)}/></div>
  {message&&<p>{message}</p>}
  {!!entries.length&&!visible.length&&<p>没有找到这个题目。</p>}
  {visible.map(item=><article key={item.kind+item.id}>
   <div className="desktop-row"><div className="desktop-row-main">
    <strong>{item.title}</strong><small>{({wave:'波形试算',book:'作业本',report:'研究报告'})[item.kind]}</small>
   </div>
   {item.kind==='book'?<button onClick={()=>book(item.id)}>打开作业</button>:
    item.kind==='wave'?<button onClick={()=>setExpanded(expanded===item.id?'':item.id)}>{expanded===item.id?'收起试算':'打开试算'}</button>:
    <NativeReport message={item.id} conversation={item.conversation!} onSource={open}/>}
   </div>
   {expanded===item.id&&item.state&&<WaveBench courseId={course} topic={item.title} initialWave={item.state} conversationId={item.conversation}/>}
  </article>)}
 </section>
}
