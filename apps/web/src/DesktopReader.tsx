import {CoursePdf, selectedPassage} from './CoursePdf';
import {useEffect,useRef,useState} from 'react';
import {type Api,jsonBody} from './CalmApp';
import type {StudySource} from './StudyWorkspace';
import type {Note} from './desktopData';
import {DesktopDialog} from './DesktopDialog';
import ChatMarkdown from './ChatMarkdown';

type Props={related:{id:string;label:string;open:()=>void}[];assistant:boolean;onCloseAssistant:()=>void;onLibrary:()=>void;request:Api;source:StudySource;userKey:string;sync:number;onChange:(s:StudySource)=>void;onSaved:()=>void;onAsk:(s:StudySource,text?:string)=>void};
export function DesktopReader({related,assistant,onCloseAssistant,onLibrary,request,source,userKey,sync,onChange,onSaved,onAsk}:Props){
 const key='calm-draft:'+userKey+':'+(source.note_id==='new'?'new:'+(source.course_id||''):source.note_id||source.asset_id);
 const initial=useRef<any>(undefined);if(initial.current===undefined){try{initial.current=JSON.parse(sessionStorage.getItem(key)||'null')}catch{initial.current=null}}
 const [note,setNote]=useState<Note|null>(null),[material,setMaterial]=useState<any>(null);
 const [title,setTitle]=useState(initial.current?.title||''),[content,setContent]=useState(initial.current?.content||'');
 const [editing,setEditing]=useState(!!initial.current||source.note_id==='new');
 const [busy,setBusy]=useState(false),[error,setError]=useState(''),[remoteChanged,setRemoteChanged]=useState(false),[history,setHistory]=useState<any[]|null>(null),[old,setOld]=useState<any>(null),[annotating,setAnnotating]=useState(false),[annotation,setAnnotation]=useState('');
 const editRef=useRef(editing);editRef.current=editing;
 const noteRef=useRef(note);noteRef.current=note;
 const scroll=useRef<HTMLDivElement>(null),timer=useRef<ReturnType<typeof setTimeout>|null>(null),savedPosition=useRef(false);
 const dirty=editing&&(title!==(note?.title||'')||content!==(note?.content||''));
 const dirtyRef=useRef(dirty);dirtyRef.current=dirty;
 const page=source.page||1;
 const [preview,setPreview]=useState(false);
 const editor=useRef<HTMLTextAreaElement>(null);
 const image=/\.(png|jpe?g|webp)$/i.test(source.name||'');
 useEffect(()=>{
  const c=new AbortController();setError('');
  if(source.note_id&&source.note_id!=='new')void request('workspace/notes/'+source.note_id,{signal:c.signal}).then((n:Note)=>{
   if(c.signal.aborted)return;
   if(!noteRef.current){const base=initial.current?.revision;setNote(base!==undefined?{...n,revision:base}:n);if(!editRef.current){setTitle(n.title);setContent(n.content||'');}else if(base!==undefined&&base!==n.revision)setRemoteChanged(true);}
   else if(editRef.current&&dirtyRef.current){if(n.revision!==noteRef.current.revision)setRemoteChanged(true);}
   else{setNote(n);setTitle(n.title);setContent(n.content||'');setRemoteChanged(false);}
  }).catch(e=>{if(!c.signal.aborted)setError(e.message)});
  if(source.asset_id&&!source.note_id&&!image)void request('workspace/materials/'+source.asset_id+'?page='+page,{signal:c.signal}).then(m=>{if(!c.signal.aborted){setMaterial(m);setAnnotation(m.annotation||'')}}).catch(e=>{if(!c.signal.aborted)setError(e.message)});
  return()=>c.abort();
 },[source.note_id,source.asset_id,page,sync,image]);
 useEffect(()=>{if(dirty)sessionStorage.setItem(key,JSON.stringify({title,content,revision:note?.revision}));},[title,content,dirty,key,note?.revision]);
 useEffect(()=>{const before=(e:BeforeUnloadEvent)=>{if(dirtyRef.current){e.preventDefault();e.returnValue=''}};window.addEventListener('beforeunload',before);return()=>{window.removeEventListener('beforeunload',before);if(timer.current)clearTimeout(timer.current)}},[]);
 useEffect(()=>{if(savedPosition.current)return;void request('workspace/reading-state').then(r=>{if((r?.source?.note_id&&r.source.note_id===source.note_id)||(r?.source?.asset_id&&r.source.asset_id===source.asset_id)){if(scroll.current)scroll.current.scrollTop=r.position||0;}savedPosition.current=true;}).catch(()=>{});},[note?.id,material?.name]);
 function remember(){if(source.note_id==='new')return;void request('workspace/reading-state',jsonBody({source,title:note?.title||material?.name||source.name||'学习资料',position:scroll.current?.scrollTop||0},'PUT')).catch(()=>{});}
 async function run(f:()=>Promise<void>){if(busy)return;setBusy(true);setError('');try{await f()}catch(e){if((e as {status?:number}).status===409)setRemoteChanged(true);setError((e as Error).message)}finally{setBusy(false)}}
 async function save(){await run(async()=>{const create=source.note_id==='new';const n=await request(create?'workspace/notes':'workspace/notes/'+source.note_id,jsonBody({...(!create?{revision:note?.revision}:{id:crypto.randomUUID(),source:{course_id:source.course_id}}),title,content},create?'POST':'PUT'));sessionStorage.removeItem(key);setNote(n);setEditing(false);setRemoteChanged(false);onChange({...n.source,note_id:n.id});onSaved();});}
 async function saveCopy(){await run(async()=>{const n=await request('workspace/notes',jsonBody({id:crypto.randomUUID(),source:{course_id:note?.source?.course_id||source.course_id},title:title.slice(0,190)+' · 草稿副本',content}));sessionStorage.removeItem(key);setNote(n);setTitle(n.title);setEditing(false);setRemoteChanged(false);onChange({...n.source,note_id:n.id});onSaved();});}
 function pasteImage(event:React.ClipboardEvent<HTMLTextAreaElement>) {
  const image=Array.from(event.clipboardData.files).find(file=>['image/png','image/jpeg','image/webp'].includes(file.type));
  if(!image)return;
  event.preventDefault();
  const {selectionStart,selectionEnd}=event.currentTarget;
  const extension={'image/png':'png','image/jpeg':'jpg','image/webp':'webp'}[image.type];
  const params=new URLSearchParams({name:'笔记图片-'+crypto.randomUUID().slice(0,8)+'.'+extension});
  if(source.course_id)params.set('course_id',source.course_id);
  void run(async()=>{
   const uploaded=await request('files?'+params,{method:'POST',body:image});
   const inline='\n\n![笔记图片](/api/files/'+uploaded.id+'/image)\n\n';
   setContent((text:string)=>text.slice(0,selectionStart)+inline+text.slice(selectionEnd));
   requestAnimationFrame(()=>{editor.current?.focus();editor.current?.setSelectionRange(selectionStart+inline.length,selectionStart+inline.length);});
  });
 }
 function ask(){remember();const selected=selectedPassage(scroll.current);onAsk({...source,page:selected.page||page,name:material?.name||source.name},selected.text?'请解释这里：'+selected.text:undefined);}
 async function latest(){await run(async()=>{const n=await request('workspace/notes/'+source.note_id);setNote(n);setTitle(n.title);setContent(n.content);setEditing(false);setRemoteChanged(false);sessionStorage.removeItem(key);});}
 const pdf=/\.(pdf|pptx?)$/i.test(material?.name||source.name||'');
 return <section className="desktop-reader">
  <div className="desktop-reader-toolbar"><div className="desktop-reader-title">
    <button aria-label="返回资料库" onClick={onLibrary}>‹</button>
    {related.length>1?<select aria-label="切换同课资料" value={source.note_id||source.asset_id||''} onChange={event=>related.find(item=>item.id===event.target.value)?.open()}>
      {related.map(item=><option key={item.id} value={item.id}>{item.label}</option>)}
    </select>:<span>{source.note_id?title||'笔记':material?.name||source.name||'学习资料'}</span>}
   </div><div className="desktop-actions">{source.note_id?<><button onClick={()=>void run(async()=>setHistory(await request('workspace/notes/'+source.note_id+'/history')))} disabled={busy||source.note_id==='new'}>历史版本</button><button className="desktop-link" disabled={busy||!note&&source.note_id!=='new'||editing&&!title.trim()} onClick={()=>editing?void save():setEditing(true)}>{busy?'处理中…':editing?'保存':'编辑'}</button></>:<>{!pdf&&<><button disabled={page<=1} onClick={()=>onChange({...source,page:page-1})}>上一页</button><span className="desktop-muted">{page}{material?.pages?' / '+material.pages:''}</span><button disabled={!material||page>=material.pages} onClick={()=>onChange({...source,page:page+1})}>下一页</button></>}<button disabled={!material} onClick={()=>setAnnotating(true)}>{material?.annotation?'查看批注':'批注'}</button></>}
   {!editing&&<button className="desktop-link" onClick={assistant?onCloseAssistant:ask}>{assistant?'收起助手':source.note_id?'问这篇笔记':'问这一页'}{!assistant&&' ↗'}</button>}
  </div></div>
  {error&&!remoteChanged&&<p className="desktop-error" role="alert">{error}</p>}
  {remoteChanged&&<div className="desktop-notice">另一端或助手已更新笔记，当前草稿已保留。<button disabled={busy} onClick={()=>void saveCopy()}>另存为新笔记</button><button disabled={busy} onClick={()=>{if(confirm('读取最新正文会替换当前编辑区，继续吗？'))void latest()}}>读取最新版本</button></div>}
  <div className={'desktop-reader-content'+(pdf&&!source.note_id?' desktop-reader-pdf':'')} ref={scroll} onScroll={()=>{if(timer.current)clearTimeout(timer.current);timer.current=setTimeout(remember,700)}}>
   {source.note_id?<article className="desktop-paper">{editing?<><label htmlFor="desktop-note-title">标题</label><input id="desktop-note-title" aria-label="笔记标题" maxLength={200} value={title} onChange={e=>setTitle(e.target.value)}/><div className="desktop-actions">
     <button type="button" aria-pressed={!preview} onClick={()=>setPreview(false)}>编辑正文</button>
     <button type="button" aria-pressed={preview} onClick={()=>setPreview(true)}>预览</button>
    </div>{preview?<ChatMarkdown text={content||'还没有正文'} note/>:<textarea ref={editor} id="desktop-note-content" aria-label="笔记正文" value={content} onChange={e=>setContent(e.target.value)}
      onPaste={pasteImage} placeholder="写笔记，也可以直接粘贴图片" disabled={busy} maxLength={64000}/>}<div className="desktop-actions"><button onClick={()=>{if(dirty&&!confirm('放弃当前草稿？'))return;sessionStorage.removeItem(key);setTitle(note?.title||'');setContent(note?.content||'');setEditing(false)}}>取消编辑</button><small className="desktop-muted">草稿保留在当前浏览器；点保存后同步。</small></div></>:note?<><h1>{note.title}</h1><ChatMarkdown text={note.content||''} note/></>:<p className="desktop-muted">正在读取笔记…</p>}</article>:source.asset_id?image?<article className="desktop-image-preview"><img src={'/api/files/'+source.asset_id+'/image'} alt={source.name||'学习资料'}/></article>:pdf?<CoursePdf asset={source.asset_id} page={page} onPage={p=>onChange({...source,page:p})}/>:material?<article className="desktop-paper"><h1>{material.name}</h1><ChatMarkdown text={material.text||'本页没有可读取的文字。'} note/></article>:<div className="desktop-empty">{error?<a href={'/api/files/'+source.asset_id} download>下载原文件</a>:'正在打开资料…'}</div>:null}
  </div>
  {history&&<DesktopDialog title="笔记历史版本" close={()=>{setHistory(null);setOld(null)}}>{!history.length?<p className="desktop-muted">本次升级后的修改会在这里留下可恢复版本。</p>:history.map(h=><div className="desktop-row" key={h.revision}><div className="desktop-row-main"><strong>{h.title}</strong><small>{new Date(h.created).toLocaleString('zh-CN')}</small></div><button onClick={()=>void run(async()=>setOld(await request(`workspace/notes/${source.note_id}/history/${h.revision}`)))}>预览</button></div>)}{old&&<><div className="desktop-history-preview"><ChatMarkdown text={old.content}/></div><button className="desktop-primary" disabled={busy} onClick={()=>void run(async()=>{const n=await request('workspace/notes/'+source.note_id+'/restore',jsonBody({revision:old.revision,expected_revision:note?.revision}));setNote(n);setTitle(n.title);setContent(n.content);setEditing(false);sessionStorage.removeItem(key);setHistory(null);setOld(null);onSaved()})}>恢复此版本</button></>}</DesktopDialog>}
  {annotating&&<DesktopDialog title="本页批注" close={()=>setAnnotating(false)}><label>批注内容<textarea rows={6} value={annotation} onChange={e=>setAnnotation(e.target.value)}/></label><button className="desktop-primary" disabled={busy} onClick={()=>void run(async()=>{await request('workspace/annotation',jsonBody({asset_id:source.asset_id,page,version:material.annotation_version,content:annotation},'PUT'));setAnnotating(false);onSaved()})}>保存批注</button></DesktopDialog>}
 </section>;
}
