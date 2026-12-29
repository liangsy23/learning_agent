import {useEffect,useState,useRef,useLayoutEffect} from 'react';
import {createPortal} from 'react-dom';
import {DesktopDialog} from './DesktopDialog';
import {agentCall} from './AgentClient';
import {CalmIcon} from './CalmIcon';
import type {Api} from './CalmApp';
import type {Course,Note} from './desktopData';
import type {CourseAsset} from './CourseFiles';
import type {StudySource} from './StudyWorkspace';

export type SearchPosition={query:string;filter:string;top:number};
export type SearchScope={book:(id:string)=>void;position?:SearchPosition;dismiss?:()=>void;request:Api;courses:Course[];notes:Note[];assets:CourseAsset[];close:()=>void;chat:()=>void;course:(c:Course)=>void;open:(s:StudySource)=>void;library:()=>void}
type Hit={title:string;snippet:string;source:StudySource & {book_id?:string}}
export function StudySearch({scope:s,conversation,locate}:{scope:SearchScope;conversation?:string;locate:(id:string)=>void}){
 const [query,change]=useState(s.position?.query||''),[filter,select]=useState(s.position?.filter||'全部')
 const field=useRef<HTMLInputElement>(null),resume=useRef(s.position?.top||0)
 const [done,setDone]=useState(false)
 useLayoutEffect(()=>{
   const area=field.current?.closest<HTMLElement>('.desktop-dialog')
   if(!area||!s.position)return
   const position=s.position;
   const record=()=>{if(!resume.current)position.top=area.scrollTop}
   area.addEventListener('scroll',record)
   if(resume.current&&(!query||done)){area.scrollTop=resume.current;resume.current=0}
   return()=>area.removeEventListener('scroll',record)
 },[s.position,query,done])
 const q=query.trim().toLowerCase()
 const [messages,setMessages]=useState<{id:string;text:string}[]>([]),[hits,setHits]=useState<Hit[]>([])
 const [loading,setLoading]=useState(false),[partial,setPartial]=useState(false)
 useEffect(()=>{
   const controller=new AbortController(),signal=controller.signal
   setHits([]);setMessages([]);setPartial(false);setLoading(!!q)
   if(!q)return
   const timer=setTimeout(async()=>{
     const [a,b]=await Promise.allSettled([
       conversation?agentCall<typeof messages>('conversations/'+conversation+'/search?q='+encodeURIComponent(q),{},signal):Promise.resolve([]),
       q.length>=2?s.request('workspace/library-search?detail=true&expand=true&q='+encodeURIComponent(q),{signal}):Promise.resolve([])
     ])
     if(signal.aborted)return
     if(a.status==='fulfilled')setMessages(a.value)
     if(b.status==='fulfilled')setHits(Array.isArray(b.value)?b.value:b.value.matches||[])
     setPartial(a.status==='rejected'||b.status==='rejected');setLoading(false);setDone(true)
   },220)
   return()=>{clearTimeout(timer);controller.abort()}
 },[q,conversation,s.request])
 const results=[
   ...messages.map(m=>({kind:'对话',title:m.text,icon:'chat',run:()=>{s.chat();locate(m.id)}})),
   ...hits.map(h=>h.source.book_id?{kind:'作业本',title:h.title,icon:'edit',run:()=>s.book(h.source.book_id!)}:
    h.source.recording_id&&!h.source.note_id?{kind:'录音',title:h.title+' · '+h.snippet,icon:'mic',run:()=>s.open(h.source)}:
    ({kind:h.source.note_id?'笔记':'资料',title:h.title+' · '+h.snippet,icon:h.source.note_id?'edit':'file',run:()=>s.open(h.source)})),
   ...s.notes.filter(n=>n.title.toLowerCase().includes(q)&&!hits.some(h=>h.source.note_id===n.id)).map(n=>({kind:'笔记',title:n.title,icon:'edit',run:()=>s.open({...n.source,note_id:n.id})})),
   ...s.assets.filter(a=>a.name.toLowerCase().includes(q)&&!hits.some(h=>!h.source.note_id&&h.source.asset_id===a.id)).map(a=>({kind:'资料',title:a.name,icon:'file',run:()=>s.open({asset_id:a.id,name:a.name,course_id:a.course_id||undefined})})),
   ...s.courses.filter(c=>c.name.toLowerCase().includes(q)).map(c=>({kind:'课程',title:c.name+' · '+c.term,icon:'book',run:()=>s.course(c)}))
 ].filter(r=>filter==='全部'||r.kind===filter)
 return createPortal(<div className="calm-app desktop-app alan-search"><DesktopDialog title="搜索" close={s.close}>
  <input ref={field} data-initial-focus type="search" placeholder="搜索对话、资料、笔记、课程、录音或作业本" maxLength={160} value={query} onChange={e=>{resume.current=0;change(e.target.value);if(s.position)s.position.query=e.target.value}}/>
  <div className="lh-modes" style={{flexWrap:"wrap",height:"auto"}}>{['全部','对话','资料','笔记','课程','录音','作业本'].map(t=><button key={t} aria-pressed={filter===t} onClick={()=>{select(t);if(s.position)s.position.filter=t}}>{t}</button>)}</div>
  {partial&&<small>部分结果暂时不可用，请稍后重试。</small>}
  {loading?<small>搜索中…</small>:!results.length&&<p>{filter==='对话'&&!q?'输入关键词查找对话':'没有找到相关内容'}</p>}
  {results.map((r,i)=><button className="alan-result" key={i} onClick={()=>{(s.dismiss||s.close)();r.run()}}><CalmIcon name={r.icon}/><small>{r.kind}</small><span>{r.title}</span></button>)}
  <button className="alan-result" onClick={()=>{(s.dismiss||s.close)();s.library()}}><CalmIcon name="folder"/>管理资料</button>
 </DesktopDialog></div>,document.body)
}
