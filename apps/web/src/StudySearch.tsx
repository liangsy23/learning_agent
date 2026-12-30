import {useEffect,useState,useRef,useLayoutEffect} from 'react';
import {createPortal} from 'react-dom';
import {DesktopDialog} from './DesktopDialog';
import {agentCall} from './AgentClient';
import {CalmIcon} from './CalmIcon';
import {chatClock,searchExcerpt} from './chatFormatting';
import type {Api} from './CalmApp';
import type {Course,Note} from './desktopData';
import type {CourseAsset} from './CourseFiles';
import type {StudySource} from './StudyWorkspace';

export type SearchPosition={query:string;filter:string;top:number};
export type SearchScope={book:(id:string)=>void;position?:SearchPosition;dismiss?:()=>void;request:Api;courses:Course[];notes:Note[];assets:CourseAsset[];close:()=>void;chat:()=>void;course:(c:Course)=>void;open:(s:StudySource)=>void;library:()=>void}
type Hit={title:string;snippet:string;source:StudySource & {book_id?:string}}
type Match={kind:string;title:string;icon:string;run:()=>void;detail?:string;where?:string;asset?:string}

function Highlight({text,query}:{text:string;query:string}){
 const pos=query?text.toLowerCase().indexOf(query):-1;
 if(pos<0)return <>{text}</>;
 return <>{text.slice(0,pos)}<mark>{text.slice(pos,pos+query.length)}</mark>{text.slice(pos+query.length)}</>;
}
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
 const results:Match[]=[
   ...messages.map(m=>({kind:'对话',title:searchExcerpt(m.text,q),icon:'chat',run:()=>{s.chat();locate(m.id)}})),
   ...hits.map(({source,title,snippet}):Match=>{
     const detail=snippet?searchExcerpt(snippet,q):'';
     if(source.book_id)return {kind:'作业本',title,detail,icon:'edit',run:()=>s.book(source.book_id!)};
     const run=()=>s.open(source);
     if(source.note_id)return {kind:'笔记',title,detail,icon:'edit',run};
     if(source.recording_id)return {kind:'录音',title:source.start_ms!=null?title.replace(/ · \d+:\d\d$/,''):title,detail,where:source.start_ms!=null?chatClock(source.start_ms):'',icon:'mic',run};
     return {kind:'资料',title,detail,asset:source.asset_id,where:source.page?'第 '+source.page+' 页':'',icon:'file',run};
   }),
   ...s.notes.filter(n=>n.title.toLowerCase().includes(q)&&!hits.some(h=>h.source.note_id===n.id)).map(n=>({kind:'笔记',title:n.title,icon:'edit',run:()=>s.open({...n.source,note_id:n.id})})),
   ...s.assets.filter(a=>a.name.toLowerCase().includes(q)&&!hits.some(h=>!h.source.note_id&&h.source.asset_id===a.id)).map(a=>({kind:'资料',title:a.name,icon:'file',run:()=>s.open({asset_id:a.id,name:a.name,course_id:a.course_id||undefined})})),
   ...s.courses.filter(c=>c.name.toLowerCase().includes(q)).map(c=>({kind:'课程',title:c.name+' · '+c.term,icon:'book',run:()=>s.course(c)}))
 ].filter(r=>filter==='全部'||r.kind===filter)
 // Keep all matched pages reachable, with a single title per document.
 const grouped=new Map<string,Match[]>();
 results.forEach((row,index)=>{
   const key=row.asset?JSON.stringify([row.asset,row.title]):String(index);
   const group=grouped.get(key);
   if(group)group.push(row);else grouped.set(key,[row]);
 });
 function resetPosition(){
   resume.current=0;
   const area=field.current?.closest<HTMLElement>('.desktop-dialog');
   if(area)area.scrollTop=0;
   if(s.position)s.position.top=0;
 }
 return createPortal(<div className="calm-app desktop-app alan-search chat-search"><DesktopDialog title="搜索" close={s.close}>
  <div className="chat-search-fields">
   <input ref={field} data-initial-focus type="search" aria-label="搜索关键词" placeholder="输入关键词" maxLength={160} value={query} onChange={e=>{resetPosition();change(e.target.value);if(s.position)s.position.query=e.target.value}}/>
   <div className="chat-search-filters" role="group" aria-label="搜索范围">{['全部','对话','资料','笔记','课程','录音','作业本'].map(t=><button key={t} aria-pressed={filter===t} onClick={()=>{resetPosition();select(t);if(s.position)s.position.filter=t}}>{t}</button>)}</div>
  </div>
  {partial&&<small>部分结果暂时不可用，请稍后重试。</small>}
  {loading?<small role="status">搜索中…</small>:!results.length&&<p role="status">{!q&&['对话','录音','作业本'].includes(filter)?'输入关键词查找'+filter:'没有找到相关内容'}</p>}
  {[...grouped].map(([key,rows])=><div className="chat-hit" key={key}>
    {rows.map((r,i)=><button className="alan-result" key={i}
      aria-label={i>0?[r.title,r.where,r.detail].join(' '):undefined}
      onClick={()=>{(s.dismiss||s.close)();r.run()}}>
      {!i&&<span className="chat-hit-title">{filter==='全部'&&<CalmIcon name={r.icon}/>}<span><Highlight text={r.title} query={q}/></span></span>}
      {(r.detail||r.where||i>0)&&<span className="chat-hit-detail">{r.where&&<b>{r.where}</b>}<span><Highlight text={r.detail||(!r.where&&i>0?'查看匹配内容':'')} query={q}/></span></span>}
    </button>)}
  </div>)}
  {(filter==='资料'||(!q&&filter==='全部'))&&<button className="alan-result chat-search-library" onClick={()=>{(s.dismiss||s.close)();s.library()}}><CalmIcon name="folder"/>管理资料</button>}
 </DesktopDialog></div>,document.body)
}
