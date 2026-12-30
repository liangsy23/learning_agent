import {useState,useEffect} from 'react';
import {cover} from './studyUI';
import bookArt from '../../../shared/field.svg';
import {isAttachmentAsset,type Course,type Lesson,type Note,type Term} from './desktopData';
import type {CourseAsset} from './CourseFiles';
import type {StudySource} from './StudyWorkspace';
import {CalmIcon} from './CalmIcon';
import './LearningHome.css';

export type RecentVisit = {item:StudySource & {book_id?:string;page_id?:string}; name?:string; heading?:string}
type Props={
 visits:RecentVisit[];resume:(v:RecentVisit['item'])=>void;togglePin:(v:RecentVisit['item'])=>void;
 pinned:Set<string|undefined>;record:(l:Lesson)=>void;library:()=>void

 user:string; courses:Course[]; lessons:Lesson[]; notes:Note[]; assets:CourseAsset[];
 recent?:{source?:StudySource;title?:string}|null; terms:Term[]; term:string; onTerm:(id:string)=>void;
 open:(s:StudySource)=>void; choose:(c:Course)=>void; calendar:()=>void; manage:()=>void;
 timezone:string; unavailable:boolean
}
export function LearningHome({visits,resume,togglePin,pinned,record,library,user,courses,lessons,notes,assets,terms,term,onTerm,open,choose,calendar,manage,timezone,unavailable}:Props){
 const key='alan.layout.'+user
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
 const visible=courses.filter(c=>!term||c.term_id===term)
 const [all,setAll]=useState(false)
 const upcoming=lessons.filter(l=>!l.cancelled&&(!term||visible.some(c=>c.id===l.course_id))&&
   (day(l.starts)===day(now)||l.ends>now)).sort((a,b)=>a.starts-b.starts)
 const today=upcoming.filter(l=>day(l.starts)===day(now))
 const shown=today.length?today:upcoming.filter(l=>day(l.starts)===day(upcoming[0]?.starts||now))
 const nearest=shown.find(l=>l.ends>now)||shown.at(-1)
 const current=visits[0]
 function meta(v:RecentVisit['item']){
   const id=v.course_id||assets.find(a=>a.id===v.asset_id)?.course_id
   return [courses.find(c=>c.id===id)?.name||v.course, v.page&&!v.note_id?'第 '+v.page+' 页':v.note_id?'笔记':v.recording_id?'课堂原声':v.book_id?'作业':'课件'].filter(Boolean).join(' · ')
 }
 const file=(a:CourseAsset)=>open({asset_id:a.id,name:a.name,course_id:a.course_id||undefined,course:a.course||undefined,page:1})
 const note=(n:Note)=>open({...n.source,note_id:n.id})
 return <div className="lh">
  <section className="resume-study">
    <img src={bookArt} alt="" draggable={false}/>
    <div><span><CalmIcon name="learn"/>{current?'继续学习':'学习空间'}</span>
      <h2 title={current?.name}>{current?.heading||current?.name?.replace(/\.(pdf|pptx?|md)$/i,'')||'从一份资料开始'}</h2>
      <p>{current?meta(current.item):'课件、课堂记录和笔记都能在这里找到。'}</p>
      <button onClick={()=>current?resume(current.item):library()}>{!current?'打开资料库':current.item.book_id?'接着写':current.item.recording_id?'继续听':current.item.note_id?'打开笔记':'继续阅读'} <CalmIcon name="forward"/></button>
    </div>
  </section>
  <div className="study-today">
    <section>
      <header><h2>最近打开</h2>{visits.length>5?<button onClick={()=>setAll(v=>!v)}>{all?'收起':'查看全部'} <CalmIcon name="forward"/></button>:null}</header>
      {visits.slice(0,all?10:5).map(({item,name})=>{
        const key=item.book_id||item.note_id||item.asset_id||item.recording_id
        const icon=item.book_id?'edit':item.note_id?'note':item.recording_id?'mic':'file'
        return <div className="study-recent" key={key}>
          <button title={name} onClick={()=>resume(item)}><span className={'study-tile kind-'+icon}><CalmIcon name={icon}/></span>
          <span><strong>{name}</strong><small>{meta(item)}</small></span></button>
          <button type="button" className="pin-material" title={pinned.has(key)?'取消固定':'固定到侧栏'} aria-label={(pinned.has(key)?'取消固定 ':'固定到侧栏 ')+name}
            aria-pressed={pinned.has(key)} onClick={()=>togglePin(item)}><CalmIcon name="thumbtack"/></button>
        </div>
      })}
      {!visits.length&&<div className="study-empty"><p>打开过的资料会保留上次读到的位置。</p><button onClick={library}>浏览我的资料</button></div>}
    </section>
    <section>
      <header><h2>{today.length||!shown.length?'今日课表':weekday(shown[0].starts)+' · '+day(shown[0].starts)}</h2>
        <button onClick={calendar}>本周 <CalmIcon name="forward"/></button></header>
      {shown.map(l=>{
        const subject=courses.find(c=>c.id===l.course_id)
        const live=now>=l.starts-15*60&&now<l.ends
        return <div key={l.id} className={'agenda-slot'+(live?' is-live':'')+(l===nearest?' is-next':'')}>
          <time>{clock(l.starts)}</time>
          <div><button onClick={()=>subject?choose(subject):calendar()}>{l.course}</button>
            <small>{[l.location,live?(now>=l.starts?'上课中':Math.ceil((l.starts-now)/60)+' 分钟后上课'):clock(l.ends)+' 下课'].filter(Boolean).join(' · ')}</small>
            {live&&<button className="agenda-record" onClick={()=>record(l)}><CalmIcon name="mic"/>课堂录音</button>}</div>
        </div>
      })}
      {!shown.length&&<div className="study-empty"><p>{unavailable?'课表暂时无法读取。':'今天没有安排课程。'}</p></div>}
      <button className="study-week" onClick={manage}><CalmIcon name="calendar"/>课表与课程管理<CalmIcon name="forward"/></button>
    </section>
  </div>
  <details className="course-collection"><summary>浏览全部课程 <span>{visible.length}</span><CalmIcon name="forward"/></summary>
  <div className="lh-heading" id="all-courses">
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
  </details>
 </div>
}
