import {useReadingProgress} from './useReadingProgress';
import {usePageAnnotation} from './usePageAnnotation';
import {CoursePdf, selectedPassage} from './CoursePdf';
import {useEffect,useRef,useState} from 'react';
import {type Api,jsonBody} from './CalmApp';
import {type StudySource,StudyWorkspace} from './StudyWorkspace';
import ChatMarkdown from './ChatMarkdown';
import {CalmIcon} from './CalmIcon';
export function CalmReader({request,source,sync,onClose,onAsk,onSaved,onChange,userKey=''}:{request:Api;source:StudySource;sync:number;onClose:()=>void;onAsk:(s:StudySource,text?:string)=>void;onSaved:()=>void;onChange:(s:StudySource)=>void;userKey?:string}){
 const key='calm-draft:'+userKey+':'+(source.note_id==='new'?'new:'+(source.course_id||''):source.note_id||source.asset_id||'new');
 const draft=useRef<any>(null);if(draft.current===null){try{draft.current=JSON.parse(sessionStorage.getItem(key)||'false')}catch{draft.current=false}}
 const [note,setNote]=useState<any>(null),[title,setTitle]=useState(draft.current?.title||''),[content,setContent]=useState(draft.current?.content||''),[editing,setEditing]=useState(!!draft.current||source.note_id==='new');
 const [page,setPage]=useState(source.page||1),[material,setMaterial]=useState<any>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[tools,setTools]=useState(false);
 const [remoteChanged,setRemoteChanged]=useState(false);
 const noteRef=useRef(note);noteRef.current=note;
  const scroll=useRef<HTMLDivElement>(null);
  const [renderedPage,setRenderedPage]=useState(0);
 const editingRef=useRef(editing);editingRef.current=editing;
 const dirty=note?title!==note.title||content!==note.content:!!title||!!content;
 const pendingRead=useRef<AbortController|null>(null);
 async function load(){pendingRead.current?.abort();const controller=new AbortController();pendingRead.current=controller;const {signal}=controller;setError('');try{
  if(source.note_id&&source.note_id!=='new'){const n=await request('workspace/notes/'+source.note_id,{signal});if(signal.aborted)return;if(!noteRef.current){const base=draft.current?(draft.current.revision??-1):n.revision;setNote({...n,revision:base});if(base!==n.revision)setRemoteChanged(true);}else if(editingRef.current){if(n.revision!==noteRef.current.revision)setRemoteChanged(true);}else{setNote(n);setRemoteChanged(false);}if(!editingRef.current){setTitle(n.title);setContent(n.content)}}
  else if(source.asset_id&&!pdf){const m=await request('workspace/materials/'+source.asset_id+'?page='+page,{signal});if(!signal.aborted)setMaterial(m);}
 }catch(e){if(!signal.aborted)setError((e as Error).message)}}
 useEffect(()=>{void load();return()=>pendingRead.current?.abort()},[source.note_id,source.asset_id,page,sync]);
 useEffect(()=>{if(editing&&dirty)sessionStorage.setItem(key,JSON.stringify({title,content,revision:note?.revision}));},[title,content,editing,note?.revision]);
 const selected={...source,...(note?.source||{}),note_id:note?.id||source.note_id,page,name:material?.name||source.name};
 const pdf=/\.(pdf|pptx?)$/i.test(material?.name||source.name||'');
 const readingTitle=note?.title||material?.name||source.name||'笔记';
  const ready=!!(source.note_id?note?.id===source.note_id:pdf?renderedPage===page:material?.page===page);
  const mark=usePageAnnotation({request,asset:source.note_id||source.recording_id||tools?undefined:source.asset_id,
    page,ready,material:pdf?undefined:material,sync,onSaved});
  const progress=useReadingProgress(request,selected,readingTitle,ready,scroll);
  const remember=progress.save;
 useEffect(()=>{const before=(e:BeforeUnloadEvent)=>{if(editing&&dirty){e.preventDefault();e.returnValue=''}};window.addEventListener('beforeunload',before);return()=>{window.removeEventListener('beforeunload',before)}},[editing,dirty]);
 function close(){if(editing&&dirty&&!confirm('这篇笔记有未保存内容，退出编辑并保留草稿？'))return;remember();onClose()}
 async function save(copy=false){setBusy(true);setError('');try{const create=copy||source.note_id==='new';const n=await request(create?'workspace/notes':'workspace/notes/'+source.note_id,jsonBody({...(create?{id:crypto.randomUUID(),source:{course_id:note?.source?.course_id||source.course_id}}:{revision:note.revision}),title:copy?title.slice(0,190)+' · 草稿副本':title,content},create?'POST':'PUT'));setNote(n);setTitle(n.title);setEditing(false);setRemoteChanged(false);sessionStorage.removeItem(key);onChange({...n.source,note_id:n.id});onSaved()}catch(e){if((e as {status?:number}).status===409)setRemoteChanged(true);setError((e as Error).message)}finally{setBusy(false)}}
 return <section className="calm-reader">
  <header className="calm-head"><button className="calm-icon" aria-label="返回" onClick={close}><CalmIcon name="back"/></button><h1>{source.note_id?'笔记':'阅读资料'}</h1>{source.note_id?<button disabled={busy||!note&&source.note_id!=='new'} onClick={()=>editing?void save():setEditing(true)}>{busy?'保存中…':editing?'保存':'编辑'}</button>:<button className="calm-icon" aria-label="更多阅读工具" onClick={()=>setTools(!tools)}><CalmIcon name="more"/></button>}</header>
  {progress.failed&&<p role="status" className="desktop-muted">阅读位置还没同步。<button type="button" onClick={remember}>重试</button></p>}
  {error&&!remoteChanged&&<p role="alert" className="calm-error">{error} {!editing&&<button onClick={load}>重试</button>}</p>}
  {remoteChanged&&<p role="status" className="calm-error">另一端已更新笔记，当前草稿已保留。 <button disabled={busy} onClick={()=>void save(true)}>另存为新笔记</button></p>}
  <div className="calm-reader-scroll" ref={scroll} onScroll={progress.onScroll}>
   {source.recording_id||tools?<StudyWorkspace request={request} assets={[]} initial={selected} active onAskAssistant={t=>onAsk(selected,t)}/>:source.note_id?<div className="calm-note">
    <small className="calm-muted">{note?.source?.course||source.course}</small>
    {editing?<><label className="sr-only" htmlFor="note-title">笔记标题</label><input id="note-title" aria-label="笔记标题" className="calm-edit-title" value={title} onChange={e=>setTitle(e.target.value)} maxLength={200}/><label className="sr-only" htmlFor="note-content">笔记正文</label><textarea id="note-content" aria-label="笔记正文" className="calm-edit-content" value={content} onChange={e=>setContent(e.target.value)} maxLength={64000}/><button className="calm-link" onClick={()=>{if(dirty&&!confirm('放弃本次修改？'))return;setTitle(note?.title||'');setContent(note?.content||'');setEditing(false);sessionStorage.removeItem(key)}}>取消编辑</button></>:note?<><h2>{note.title}</h2><ChatMarkdown text={note.content} note/></>:<p className="calm-muted">正在读取笔记…</p>}
   </div>:source.asset_id&&<div className="calm-material">{!pdf&&<div className="calm-page-controls"><button disabled={page<=1} onClick={()=>{setPage(p=>p-1);onChange({...source,page:page-1})}}>上一页</button><span>第 {page} 页{material?.pages?' / '+material.pages:''}</span><button disabled={!material||page>=material.pages} onClick={()=>{setPage(p=>p+1);onChange({...source,page:page+1})}}>下一页</button></div>}{pdf?<CoursePdf onReady={setRenderedPage} asset={source.asset_id} page={page} onPage={p=>{setPage(p);onChange({...source,page:p})}}/>:material?<ChatMarkdown text={material.text} note/>:!error?<p className="calm-muted">正在读取资料…</p>:<a href={'/api/files/'+source.asset_id} download>下载文件</a>}</div>}
  </div>
  {!editing&&<footer className="calm-ask">{mark.button}<button onClick={()=>{remember();const {text,page:selectionPage}=selectedPassage(scroll.current);onAsk({...selected,page:selectionPage||page},text?`请解释这里：${text.slice(0,2000)}`:undefined)}}>问助手 ↗</button></footer>}
  {mark.editor}
 </section>
}
