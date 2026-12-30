import {useState,useEffect} from 'react';
import {cover,lessonState,ui} from './studyUI';
import {isAttachmentAsset,type Course,type Lesson,type Note,type Term} from './desktopData';
import type {CourseAsset} from './CourseFiles';
import type {StudySource} from './StudyWorkspace';
import {CalmIcon} from './CalmIcon';
import './LearningHome.css';

type Props={
 user:string; courses:Course[]; lessons:Lesson[]; notes:Note[]; assets:CourseAsset[];
 recent?:{source?:StudySource;title?:string}|null; terms:Term[]; term:string; onTerm:(id:string)=>void;
 open:(s:StudySource)=>void; choose:(c:Course)=>void; calendar:()=>void; manage:()=>void;
 timezone:string; unavailable:boolean
}
export function LearningHome({user,courses,lessons,notes,assets,recent,terms,term,onTerm,open,choose,calendar,manage,timezone,unavailable}:Props){
 const key='alan.layout.'+user, historyKey='alan.lastFiles.'+user
 const [mode,setMode]=useState(()=>{try{const saved=Number(localStorage.getItem(key));return [1,2].includes(saved)?saved:0}catch{return 0}})
 const [now,setNow]=useState(()=>Date.now()/1000)
 useEffect(()=>{const tick=()=>setNow(Date.now()/1000);const timer=setInterval(tick,10000)
   window.addEventListener('focus',tick);return()=>{clearInterval(timer);window.removeEventListener('focus',tick)}
 },[])
 const fmt=(options:Intl.DateTimeFormatOptions)=>{
   const f=new Intl.DateTimeFormat('zh-CN',{timeZone:timezone,...options})
   return (seconds:number)=>f.format(seconds*1000)
 }
 const day=fmt({year:'numeric',month:'numeric',day:'numeric'}),clock=fmt({hour:'2-digit',minute:'2-digit',hourCycle:'h23'}),weekday=fmt({weekday:'short'})
 const {scene,label,detail,lesson:l,next}=lessonState(lessons,now,day)
 const art=ui.scenes[scene],live=scene==='openBook'
 const course=courses.find(c=>c.id===l?.course_id)
 const lessonFiles=l?assets.filter(a=>!isAttachmentAsset(a)&&(!a.course_id||a.course_id===l.course_id)
   &&(l.material_id?a.id===l.material_id:!!l.id&&a.lesson_id===l.id)):[]
 const material=lessonFiles.length===1?lessonFiles[0]:undefined
 const file=(a:CourseAsset)=>open({asset_id:a.id,name:a.name,course_id:a.course_id||undefined,course:a.course||undefined,page:1})
 const note=(n:Note)=>open({...n.source,note_id:n.id})
 const position=recent?.source
 const current=position?.note_id?notes.find(n=>n.id===position.note_id):assets.find(a=>a.id===position?.asset_id)
 const thumb=cover(position?.course||courses.find(c=>c.id===position?.course_id)?.name||recent?.title||'')
 const recentNote=notes.filter(n=>n.id!==position?.note_id).sort((a,b)=>(b.updated_at||0)-(a.updated_at||0))[0]
 const [visits,setVisits]=useState<string[]>(()=>{try{const ids=JSON.parse(localStorage.getItem(historyKey)||'[]');return Array.isArray(ids)?ids:[]}catch{return []}})
 useEffect(()=>{const id=position?.asset_id;if(!id||position?.note_id||visits[0]===id)return
   const next=[id,...visits.filter(x=>x!==id)].slice(0,20);setVisits(next);try{localStorage.setItem(historyKey,JSON.stringify(next))}catch{}
 },[position?.asset_id,position?.note_id,visits,historyKey])
 const prior=visits.filter(id=>id!==position?.asset_id).map(id=>assets.find(a=>a.id===id&&!isAttachmentAsset(a))).find(Boolean)
 const visible=courses.filter(c=>!term||c.term_id===term)
 return <div className="lh">
  <div className="lh-top">
   <button className="lh-state" onClick={calendar} style={{background:art.color}} title="查看课表">
    <svg width="54" height="54" viewBox="0 0 64 64" aria-hidden="true" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
     {art.layers.map((layer,i)=><path key={i} d={layer.d} stroke={layer.stroke||'none'} fill={('fill' in layer&&typeof layer.fill==='string'&&layer.fill)||'none'}/>)}
    </svg>
    <span><strong>{unavailable?'课表暂时不可用':label}</strong><small>{unavailable?'请检查网络后重试':detail}</small></span>
    <span><time>{clock(now)}</time><small>{weekday(now)}</small></span>
   </button>
   {!unavailable&&l&&<section>
    <small className="lh-date">{live?'本节课':'下一节课'}<span>{day(l.starts)===day(now)?'今天':(day(l.starts)===day(now+86400)?'明天':fmt({month:'numeric',day:'numeric'})(l.starts))+' · '+weekday(l.starts)}</span></small>
    <div className="lh-slot"><button onClick={()=>course?choose(course):calendar()}>
     <span><time>{clock(l.starts)}</time>{live&&<small>{clock(l.ends)}</small>}</span>
     <span><strong>{l.course}</strong>{l.location&&<small><CalmIcon name="pin"/>{l.location}</small>}</span>
    </button>{live&&material&&<button className="lh-open" onClick={()=>file(material)}><CalmIcon name="file"/>打开课件</button>}</div>
   </section>}
   {!unavailable&&live&&next&&<section>
    <small className="lh-date">下一节课<span>{day(next.starts)} · {weekday(next.starts)}</span></small>
    <div className="lh-slot"><button onClick={()=>{const c=courses.find(c=>c.id===next.course_id);if(c)choose(c);else calendar()}}>
     <span><time>{clock(next.starts)}</time><small>{clock(next.ends)}</small></span>
     <span><strong>{next.course}</strong>{next.location&&<small><CalmIcon name="pin"/>{next.location}</small>}</span>
    </button></div>
   </section>}
  </div>
  {(current||recentNote||prior)&&<div className="lh-recent">
    {current&&position&&<button className="lh-read" onClick={()=>open(position)}><span className="lh-paper"><svg viewBox="0 0 100 120" aria-hidden="true" fill="none" stroke={thumb.colors[1]}>
        <path d="M4 8H46" strokeWidth="5"/><path d={thumb.path} transform="translate(0 21)" strokeWidth="1.5"/><path d="M4 103H96M4 111H80" opacity=".55" strokeWidth="2"/>
      </svg></span><span><small>继续阅读</small><strong>{recent?.title||('title' in current?current.title:current.name)}</strong><small>{[position.course,position.page?'第 '+position.page+' 页':''].filter(Boolean).join(' · ')}</small></span></button>}
    <div>{recentNote&&<button onClick={()=>note(recentNote)}><CalmIcon name="edit"/><span><small>最近笔记</small>{recentNote.title}</span></button>}
    {prior&&<button onClick={()=>file(prior)}><CalmIcon name="file"/><span><small>最近查看</small>{prior.name}</span></button>}</div>
  </div>}
  <div className="lh-heading"><h2>我的课程 <small>{visible.length}</small></h2>
   {terms.length>1&&<select value={term} aria-label="选择学期" onChange={e=>onTerm(e.target.value)}><option value="">全部学期</option>{terms.map(t=><option key={t.id} value={t.id}>{t.name}</option>)}</select>}
   <div className="lh-modes">{['书架','列表','紧凑'].map((v,i)=><button key={v} aria-pressed={mode===i} onClick={()=>{setMode(i);try{localStorage.setItem(key,String(i))}catch{}}}><CalmIcon name={['grid','list','layers'][i]}/>{v}</button>)}</div>
  </div>
  <div className={'lh-courses mode-'+mode}>{visible.map((c,i)=>{
   const {colors,path}=cover(c.name,c.cover||(/通信与网络|网络综合/.test(c.name)?'network':undefined))
   const split=c.name.match(/^(.{3,})(综合实验|课程设计|实验|实训|实践)([（(].+[）)])?$/)
   const n=notes.find(n=>n.source.course_id===c.id),a=assets.find(a=>a.course_id===c.id&&!isAttachmentAsset(a))
   const showTerm=!term&&terms.length>1
   const caption=showTerm?c.term:c.category||n?.title||a?.name||c.teacher
   const kind=showTerm?'学期':c.category?'类别':n?'笔记':a?'课件':'教师'
   return <div key={c.id}><button title={c.name} className="lh-cover" style={{background:mode===0?colors[0]:'',color:mode===0?colors[1]:''}} onClick={()=>choose(c)}>
    {mode===0&&<svg aria-hidden="true" viewBox="0 0 100 70"><path d={path} fill="none" stroke="currentColor" strokeWidth=".8"/></svg>}<strong>{split?<>{split[1]}<span style={{whiteSpace:'nowrap'}}>{split[2]}{split[3]}</span></>:c.name}</strong>{mode===0&&<i>{String(i+1).padStart(2,'0')}</i>}
   </button>
   {caption&&<button className="lh-caption" title={caption} onClick={()=>showTerm||c.category?choose(c):n?note(n):a?file(a):choose(c)}><span>{kind} · {caption}</span></button>}</div>
  })}</div>
  {!visible.length&&<button className="lh-open" onClick={manage}><CalmIcon name="plus"/>导入课表或添加课程</button>}
 </div>
}
