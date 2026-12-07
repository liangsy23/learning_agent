import { Brand } from "./Brand";
import {useEffect,useRef,useState} from 'react';
import {Assistant,type ActiveContext} from './Assistant';
import {Classroom} from './Classroom';
import {CourseFiles,type CourseAsset} from './CourseFiles';
import {MemoryModal} from './MemoryModal';
import {StudyWorkspace,type StudySource} from './StudyWorkspace';
import {CalmIcon} from './CalmIcon';
import {CalmReader} from './CalmReader';
import {CalmFollowups} from './CalmFollowups';
import {BrowserRecording} from './BrowserRecording';
import './calm.css';
export type Api=(path:string,init?:RequestInit)=>Promise<any>;
export const jsonBody=(data:any,method='POST'):RequestInit=>({method,headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
export type CalmNote={id:string;title:string;source:StudySource;revision:number;content?:string};
export type CalmLesson={id:string;course_id:string;course:string;term:string;starts:number;ends:number;cancelled:boolean;location:string};
export function CalmApp({user,request,leave}:{user:{id:string;name:string};request:Api;leave:()=>void}) {
 const [tab,setTab]=useState(location.pathname==='/advice'?'follow':location.pathname==='/courses'?'learn':'chat');
 const [assets,setAssets]=useState<CourseAsset[]>([]),[notes,setNotes]=useState<CalmNote[]>([]),[lessons,setLessons]=useState<CalmLesson[]>([]);
 const [source,setSource]=useState<StudySource|null>(()=>{const p=new URLSearchParams(location.search);return p.get('note')?{note_id:p.get('note')!}:p.get('asset')?{asset_id:p.get('asset')!,page:Number(p.get('page'))||1}:null});
 const [context,setContext]=useState<ActiveContext|null>(null),[split,setSplit]=useState(false),[course,setCourse]=useState<string|null>(null);
 const [panel,setPanel]=useState(''),[memory,setMemory]=useState(false),[fileScope,setFileScope]=useState<any>(null);
 const [error,setError]=useState(''),[query,setQuery]=useState(''),[search,setSearch]=useState(false),[uploading,setUploading]=useState(false);
 const [recent,setRecent]=useState<any>(null),[prompt,setPrompt]=useState<any>(null),[sync,setSync]=useState(0);
 const [menu,setMenu]=useState(false);const navSeq=useRef(0);
 async function refresh(){
  const r=await Promise.allSettled([request('files'),request('workspace/notes'),request('classroom/lessons'),request('workspace/reading-state')]);
  if(r[0].status==='fulfilled')setAssets(r[0].value);if(r[1].status==='fulfilled')setNotes(r[1].value);
  if(r[2].status==='fulfilled')setLessons(r[2].value);if(r[3].status==='fulfilled')setRecent(r[3].value);
  const failed=r.slice(0,3).filter(x=>x.status==='rejected');setError(failed.length?'部分内容暂时没有加载，请重试。':'');
 }
 useEffect(()=>{void refresh();const tick=setInterval(refresh,60000);return()=>clearInterval(tick)},[]);
 useEffect(()=>{const view=window.visualViewport;const changed=()=>document.documentElement.classList.toggle('calm-keyboard',!!view && window.innerHeight-view.height>140);view?.addEventListener('resize',changed);return()=>{view?.removeEventListener('resize',changed);document.documentElement.classList.remove('calm-keyboard')}},[]);
 useEffect(()=>{const pop=()=>{setTab(location.pathname==='/advice'?'follow':location.pathname==='/courses'?'learn':'chat');setSource(null);setPanel('')};window.addEventListener('popstate',pop);return()=>window.removeEventListener('popstate',pop)},[]);
 function navigate(next:string){setTab(next);setMenu(false);setPanel('');setSource(null);setSplit(false);history.pushState(null,'',next==='learn'?'/courses':next==='follow'?'/advice':'/')}
 function open(s:StudySource){setSource(s);setSplit(false);setPanel('');setMenu(false)}
 function ask(s:StudySource,text='') {const wide=matchMedia('(min-width: 1000px)').matches;setContext({course:s.course,note_id:s.note_id,note_title:notes.find(n=>n.id===s.note_id)?.title,asset_id:s.asset_id,asset_name:s.name,page:s.page,recording_id:s.recording_id});setTab('chat');setSplit(wide);if(!wide)setSource(null);setPrompt({seq:++navSeq.current,text:text||'请帮我讲解一下这里的内容。'});}
 async function upload(file:File){setUploading(true);setError('');try{const a=await request('files?name='+encodeURIComponent(file.name),{method:'POST',body:file});await refresh();open({asset_id:a.id,name:a.name,page:1})}catch(e){setError((e as Error).message)}finally{setUploading(false)}}
 const courseRows=new Map<string,{ids:string[];name:string;term:string}>();
 for(const l of lessons){const key=l.term+'\u0000'+l.course.trim();if(!courseRows.has(key))courseRows.set(key,{ids:[],name:l.course,term:l.term});const c=courseRows.get(key)!;if(!c.ids.includes(l.course_id))c.ids.push(l.course_id)}
 const selected=[...courseRows.values()].find(c=>c.ids.includes(course||''));
 const filteredNotes=notes.filter(n=>(!selected||selected.ids.includes(n.source.course_id||'')||n.source.course===selected.name)&&(!query||[n.title,n.source.course].join(' ').includes(query)));
 const filteredAssets=assets.filter(a=>(!selected||selected.ids.includes(a.course_id||''))&&(!query||[a.name,a.course].join(' ').includes(query)));
 const now=Date.now()/1000;const next=lessons.filter(l=>!l.cancelled&&l.ends>now).sort((a,b)=>a.starts-b.starts)[0];
 const label=panel==='timetable'?'本周课表':panel==='tools'?'更多学习工具':selected?.name||'学习';
 const icon=(name:string,label:string,fn:()=>void)=><button type="button" className="calm-icon" aria-label={label} onClick={fn}><CalmIcon name={name}/></button>;
 const row=(title:string,sub:string,fn:()=>void,key:string)=><button className="calm-row" key={key} onClick={fn}><span className="calm-symbol"><CalmIcon name="book"/></span><span><strong>{title}</strong><small>{sub}</small></span><b aria-hidden="true">›</b></button>;
 return <div className={'calm-app'+(split&&source?' calm-split':'')}>
  <aside className="calm-rail"><div className="calm-brand"><Brand/></div><nav aria-label="主导航">{[['chat','chat','对话'],['learn','book','学习'],['follow','check','跟进']].map(([id,ic,title])=><button key={id} aria-current={tab===id?'page':undefined} onClick={()=>navigate(id)}><CalmIcon name={ic}/><span>{title}</span></button>)}</nav><button className="calm-account" onClick={()=>setMenu(!menu)}>{user.name} ···</button></aside>
  <main className="calm-main">
   <div className="calm-chat-pane" hidden={tab!=='chat'||!!source&&!split}>
    <Assistant active={tab==='chat'} compact={split} adviceCount={0} openStudy={open} viewAdvice={()=>navigate('follow')} activeContext={context} onClearContext={()=>setContext(null)} externalPrompt={prompt} onUploadFile={upload} uploadingFile={uploading} onOpenMemory={()=>setMemory(true)} onRecord={()=>setPanel('record')} onMenu={()=>setMenu(!menu)} onWorkspaceMutated={()=>{setSync(x=>x+1);void refresh()}} />
   </div>
   {tab==='learn'&&!source&&<section className="calm-section">
    <header className="calm-head">{(selected||panel)&&icon('back','返回学习',()=>{setCourse(null);setPanel('');setQuery('')})}<h1>{label}</h1><div className="calm-head-actions">{!panel&&<button onClick={()=>setPanel('record')}>录音</button>}{icon('search','搜索课程与资料',()=>setSearch(!search))}{icon('more','管理学习资料',()=>setMenu(!menu))}</div></header>
    {search&&<input className="calm-search" type="search" placeholder="搜索课程、笔记或资料…" value={query} onChange={e=>setQuery(e.target.value)}/>}
    <div className="calm-scroll">
    {panel==='timetable'?<Classroom request={request} assets={assets} active openStudy={open}/>:panel==='tools'?<StudyWorkspace request={request} assets={assets} initial={{course_id:course||undefined}} active />:<div className="calm-content">
     {error&&<p role="alert">{error} <button onClick={refresh}>重试</button></p>}
     {!selected&&!query&&<>
      {recent?.source&&<><p className="calm-section-label">继续阅读</p><button className="calm-reading-card" onClick={()=>open(recent.source)}><small>{recent.source.course||'上次阅读'}</small><strong>{recent.title||recent.source.name||notes.find(n=>n.id===recent.source.note_id)?.title||'继续阅读'}</strong><span>接着上次的位置读 ›</span></button></>}
      <div className="calm-section-label">{next && next.starts<=now?'正在上课':'下一节课'}<button onClick={()=>setPanel('timetable')}>本周课表</button></div>
      {next?<button className="calm-next" onClick={()=>{setCourse(next.course_id);setPanel('')}}><time>{new Date(next.starts*1000).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'})}</time><span><strong>{next.course}</strong><small>{new Date(next.starts*1000).toLocaleDateString('zh-CN',{month:'numeric',day:'numeric'})} · {next.location||'地点待定'}</small></span><b>›</b></button>:<p className="calm-muted">目前没有接下来的课次。</p>}
      <p className="calm-section-label">我的课程</p>
      {[...courseRows.values()].map(c=>row(c.name,c.term,()=>{setCourse(c.ids[0]);setQuery('')},c.ids[0]))}
      {!courseRows.size&&<p className="calm-muted">还没有课程，可以从右上角导入课表。</p>}
      <button className="calm-link" onClick={()=>setSearch(true)}>查找全部笔记与资料</button>
     </>}
     {(selected||query)&&<><p className="calm-section-label">笔记<button onClick={()=>open({course_id:selected?.ids[0],course:selected?.name,note_id:'new'})}>新建</button></p>
      {filteredNotes.map(n=>row(n.title,n.source.course||'笔记',()=>open({...n.source,note_id:n.id}),n.id))}
      {!filteredNotes.length&&<p className="calm-muted">暂无匹配笔记</p>}
      <p className="calm-section-label">课件与资料<button onClick={()=>setFileScope({courseId:course||undefined})}>管理</button></p>
      {filteredAssets.map(a=>row(a.name,`${Math.round(a.size/1024)} KB`,()=>open({asset_id:a.id,name:a.name,course:a.course||undefined,course_id:a.course_id||undefined,page:1}),a.id))}
      <button className="calm-link" onClick={()=>setPanel('timetable')}>查看课堂与录音</button>
     </>}
    </div>}
    </div>
   </section>}
   {tab==='follow'&&!source&&<CalmFollowups request={request} onMenu={()=>setMenu(!menu)} onAsk={(text,conversationId)=>{navigate('chat');setPrompt({seq:++navSeq.current,text,conversationId})}}/>}
   {source&&<div className="calm-reader-pane"><CalmReader key={source.note_id||source.asset_id||source.recording_id} request={request} source={source} userKey={user.id} sync={sync} onChange={s=>setSource(s)} onClose={()=>{setSource(null);setSplit(false);void refresh()}} onAsk={ask} onSaved={refresh}/></div>}
  </main>
  <nav className="calm-mobile-nav" aria-label="主导航" hidden={!!source&&!split}>{[['chat','chat','对话'],['learn','book','学习'],['follow','check','跟进']].map(([id,ic,title])=><button key={id} aria-current={tab===id?'page':undefined} onClick={()=>navigate(id)}><CalmIcon name={ic}/><span>{title}</span></button>)}</nav>
  {menu&&<div className="calm-overlay" onClick={()=>setMenu(false)}><section className="calm-sheet" role="dialog" aria-modal="true" aria-label="更多操作" onClick={e=>e.stopPropagation()}><h2>更多</h2>{tab==='learn'?<><button onClick={()=>{setPanel('timetable');setMenu(false)}}>导入与管理课表</button><button onClick={()=>{setFileScope({courseId:course||undefined});setMenu(false)}}>管理课程资料</button></>:null}<button onClick={()=>{setPanel('record');setMenu(false)}}>课堂录音</button><button onClick={()=>{setMemory(true);setMenu(false)}}>关于你</button><button onClick={()=>{setPanel('settings');setMenu(false)}}>提醒设置</button><button onClick={async()=>{try{await request('logout',{method:'POST'});leave()}catch(e){setError((e as Error).message)}}}>退出 {user.name}</button><button onClick={()=>setMenu(false)}>关闭</button></section></div>}
  <BrowserRecording request={request} lessons={lessons} owner={user.id} visible={panel==='record'} close={()=>setPanel(panel==='record'?'':'record')}/>
  {panel==='settings'&&<CalmFollowups request={request} settingsOnly onMenu={()=>setPanel('')} onAsk={()=>{}}/>}
  <CourseFiles request={request} scope={fileScope} close={()=>{setFileScope(null);void refresh()}} assets={assets} loading={false} error={error} refresh={refresh} upsert={a=>setAssets(xs=>[a,...xs.filter(x=>x.id!==a.id)])} openAsset={a=>{setFileScope(null);open({asset_id:a.id,name:a.name,page:1,course:a.course||undefined})}}/>
  <MemoryModal open={memory} onClose={()=>setMemory(false)} request={request} openStudy={open}/>
 </div>
}
