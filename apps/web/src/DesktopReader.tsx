import {useReadingProgress} from './useReadingProgress';
import {usePageAnnotation} from './usePageAnnotation';
import {CoursePdf, selectedPassage} from './CoursePdf';
import {useEffect,useMemo,useRef,useState} from 'react';
import {type Api,jsonBody} from './CalmApp';
import type {StudySource} from './StudyWorkspace';
import type {CourseAsset} from './CourseFiles';
import {type Note,extractHeadings,fileExt,isAttachmentAsset,naturalCompare,relativeTime} from './desktopData';
import {DesktopDialog} from './DesktopDialog';
import {CalmIcon} from './CalmIcon';
import ChatMarkdown from './ChatMarkdown';

type Props={
  relatedAssets:CourseAsset[];
  relatedNotes:Note[];
  courseName?:string;
  assistant:boolean;
  initialCompanion?:boolean;
  onCloseAssistant:()=>void;
  onLibrary:()=>void;
  onOpenAsset:(a:CourseAsset)=>void;
  onOpenNote:(n:Note)=>void;
  onDoubt?:(asset:string, page:number)=>void;
  onRecord?:()=>void;
  onResume?:()=>void;
  request:Api;
  source:StudySource;
  userKey:string;
  sync:number;
  onChange:(s:StudySource)=>void;
  onSaved:()=>void;
  onAsk:(s:StudySource,text?:string,study?:Record<string,unknown>)=>void;
};

import {LinkedStudy} from './StudySheet';

function stripDuplicateH1(content:string,title:string){
  const trimmed=title.trim();
  if(!trimmed)return content;
  const lines=(content||'').split(/\r?\n/);
  const firstIdx=lines.findIndex(l=>l.trim().length>0);
  if(firstIdx>=0){
    const m=lines[firstIdx].trim().match(/^#\s+(.+)$/);
    if(m&&m[1].replace(/\*\*|`/g,'').trim()===trimmed){
      lines.splice(firstIdx,1);
      return lines.join('\n').trimStart();
    }
  }
  return content;
}

export function DesktopReader({
  relatedAssets,relatedNotes,courseName,assistant,initialCompanion=false,
  onCloseAssistant,onLibrary,onOpenAsset,onOpenNote,onDoubt,onRecord,onResume,
  request,source,userKey,sync,onChange,onSaved,onAsk,
}:Props){
  const key='calm-draft:'+userKey+':'+(source.note_id==='new'?'new:'+(source.course_id||''):source.note_id||source.asset_id);
  const initial=useRef<any>(undefined);
  if(initial.current===undefined){try{initial.current=JSON.parse(sessionStorage.getItem(key)||'null')}catch{initial.current=null}}
  const [note,setNote]=useState<Note|null>(null),[material,setMaterial]=useState<any>(null);
  const [title,setTitle]=useState(initial.current?.title||''),[content,setContent]=useState(initial.current?.content||'');
  const [editing,setEditing]=useState(!!initial.current||source.note_id==='new');
  const [editView,setEditView]=useState<'write'|'split'|'preview'>('split');
  const [busy,setBusy]=useState(false),[error,setError]=useState(''),[remoteChanged,setRemoteChanged]=useState(false);
  const [history,setHistory]=useState<any[]|null>(null),[old,setOld]=useState<any>(null);
  const [drawerOpen,setDrawerOpen]=useState(false);
  const [drawerQuery,setDrawerQuery]=useState('');

  // Side-by-side Companion Note state when viewing PDF/PPTX
  const [companionOpen,setCompanionOpen]=useState(initialCompanion&&!source.note_id);
  const [compNoteId,setCompNoteId]=useState<string>('');
  const [compNote,setCompNote]=useState<Note|null>(null);
  const [compTitle,setCompTitle]=useState('');
  const [compContent,setCompContent]=useState('');
  const [compBusy,setCompBusy]=useState(false);
  const [compStatus,setCompStatus]=useState('');
  const compEditor=useRef<HTMLTextAreaElement>(null);

  const editRef=useRef(editing);editRef.current=editing;
  const noteRef=useRef(note);noteRef.current=note;
  const scroll=useRef<HTMLDivElement>(null);
  const [renderedPage,setRenderedPage]=useState(0);
  const editor=useRef<HTMLTextAreaElement>(null);
  const dirty=editing&&(title!==(note?.title||'')||content!==(note?.content||''));
  const dirtyRef=useRef(dirty);dirtyRef.current=dirty;
  const page=source.page||1;
  const image=/\.(png|jpe?g|webp|gif|bmp)$/i.test(source.name||'');
  const pdf=/\.(pdf|pptx?)$/i.test(material?.name||source.name||'');

  // If AI Assistant opens, close Companion Note so screen never gets crushed into 4 skinny panes
  useEffect(()=>{if(assistant&&companionOpen)setCompanionOpen(false);},[assistant]);

  useEffect(()=>{
    const c=new AbortController();setError('');
    if(source.note_id&&source.note_id!=='new')void request('workspace/notes/'+source.note_id,{signal:c.signal}).then((n:Note)=>{
      if(c.signal.aborted)return;
      if(!noteRef.current){const base=initial.current?.revision;setNote(base!==undefined?{...n,revision:base}:n);if(!editRef.current){setTitle(n.title);setContent(n.content||'');}else if(base!==undefined&&base!==n.revision)setRemoteChanged(true);}
      else if(editRef.current&&dirtyRef.current){if(n.revision!==noteRef.current.revision)setRemoteChanged(true);}
      else{setNote(n);setTitle(n.title);setContent(n.content||'');setRemoteChanged(false);}
    }).catch(e=>{if(!c.signal.aborted)setError(e.message)});
    if(source.asset_id&&!source.note_id&&!image&&!pdf)void request('workspace/materials/'+source.asset_id+'?page='+page,{signal:c.signal}).then(m=>{if(!c.signal.aborted)setMaterial(m)}).catch(e=>{if(!c.signal.aborted)setError(e.message)});
    return()=>c.abort();
  },[source.note_id,source.asset_id,page,sync,image]);

  useEffect(()=>{if(dirty)sessionStorage.setItem(key,JSON.stringify({title,content,revision:note?.revision}));},[title,content,dirty,key,note?.revision]);
  useEffect(()=>{const before=(e:BeforeUnloadEvent)=>{if(dirtyRef.current){e.preventDefault();e.returnValue=''}};window.addEventListener('beforeunload',before);return()=>{window.removeEventListener('beforeunload',before)}},[]);

  // Companion Note initialization & loading
  useEffect(()=>{
    if(!companionOpen||source.note_id)return;
    if(!compNoteId){
      const first=relatedNotes[0]?.id||'new';
      setCompNoteId(first);
      if(first==='new'){setCompNote(null);setCompTitle((source.name||'课件').replace(/\.[^.]+$/,'')+' · 伴读笔记');setCompContent('');}
      return;
    }
    if(compNoteId==='new'){
      setCompNote(null);
      if(!compTitle)setCompTitle((source.name||'课件').replace(/\.[^.]+$/,'')+' · 伴读笔记');
      return;
    }
    const c=new AbortController();
    setCompBusy(true);setCompStatus('');
    void request('workspace/notes/'+compNoteId,{signal:c.signal}).then((n:Note)=>{
      if(!c.signal.aborted){setCompNote(n);setCompTitle(n.title);setCompContent(n.content||'');}
    }).catch(e=>{if(!c.signal.aborted)setCompStatus(e.message)}).finally(()=>{if(!c.signal.aborted)setCompBusy(false)});
    return()=>c.abort();
  },[companionOpen,compNoteId,source.note_id]);

  async function saveCompanionNote(){
    if(compBusy||!compTitle.trim())return;
    setCompBusy(true);setCompStatus('');
    try{
      const create=compNoteId==='new'||!compNote;
      const saved:Note=await request(
        create?'workspace/notes':'workspace/notes/'+compNote!.id,
        jsonBody({
          ...(create?{id:crypto.randomUUID(),source:{course_id:source.course_id,asset_id:source.asset_id,page}}:{revision:compNote!.revision}),
          title:compTitle.trim(),
          content:compContent,
        },create?'POST':'PUT'),
      );
      setCompNote(saved);setCompNoteId(saved.id);setCompStatus('已保存');onSaved();
    }catch(e){setCompStatus((e as Error).message);}
    finally{setCompBusy(false);}
  }

  function insertCitation(){
    const label=`\n- [引用 ${material?.name||source.name||'课件'} · 第 ${page} 页] `;
    const el=compEditor.current;
    if(el){
      const start=el.selectionStart??compContent.length,end=el.selectionEnd??compContent.length;
      setCompContent(v=>v.slice(0,start)+label+v.slice(end));
      requestAnimationFrame(()=>{el.focus();el.setSelectionRange(start+label.length,start+label.length);});
    }else setCompContent(v=>v+label);
  }

  const ready=!!(source.note_id?note?.id===source.note_id:pdf?renderedPage===page:material?.page===page);
  const mark=usePageAnnotation({request,asset:source.note_id||image?undefined:source.asset_id,
    page,ready,material:pdf?undefined:material,sync,onSaved});
  const progress=useReadingProgress(request,source,note?.title||material?.name||source.name||'学习资料',ready,scroll);
  const remember=progress.save;
  async function run(f:()=>Promise<void>){if(busy)return;setBusy(true);setError('');try{await f()}catch(e){if((e as {status?:number}).status===409)setRemoteChanged(true);setError((e as Error).message)}finally{setBusy(false)}}
  async function save(){await run(async()=>{const create=source.note_id==='new';const n=await request(create?'workspace/notes':'workspace/notes/'+source.note_id,jsonBody({...(!create?{revision:note?.revision}:{id:crypto.randomUUID(),source:{course_id:source.course_id}}),title,content},create?'POST':'PUT'));sessionStorage.removeItem(key);setNote(n);setEditing(false);setRemoteChanged(false);onChange({...n.source,note_id:n.id});onSaved();});}
  async function saveCopy(){await run(async()=>{const n=await request('workspace/notes',jsonBody({id:crypto.randomUUID(),source:{course_id:note?.source?.course_id||source.course_id},title:title.slice(0,190)+' · 草稿副本',content}));sessionStorage.removeItem(key);setNote(n);setTitle(n.title);setEditing(false);setRemoteChanged(false);onChange({...n.source,note_id:n.id});onSaved();});}
  function pasteImage(event:React.ClipboardEvent<HTMLTextAreaElement>) {
    const img=Array.from(event.clipboardData.files).find(file=>['image/png','image/jpeg','image/webp'].includes(file.type));
    if(!img)return;
    event.preventDefault();
    const {selectionStart,selectionEnd}=event.currentTarget;
    const extension={'image/png':'png','image/jpeg':'jpg','image/webp':'webp'}[img.type];
    const params=new URLSearchParams({name:'笔记图片-'+crypto.randomUUID().slice(0,8)+'.'+extension});
    if(source.course_id)params.set('course_id',source.course_id);
    void run(async()=>{
      const uploaded=await request('files?'+params,{method:'POST',body:img});
      const inline='\n\n![笔记图片](/api/files/'+uploaded.id+'/image)\n\n';
      setContent((text:string)=>text.slice(0,selectionStart)+inline+text.slice(selectionEnd));
      requestAnimationFrame(()=>{editor.current?.focus();editor.current?.setSelectionRange(selectionStart+inline.length,selectionStart+inline.length);});
    });
  }
  function insertSnippet(before:string,after=''){
    const el=editor.current;if(!el)return;
    const s=el.selectionStart,e=el.selectionEnd;
    setContent((v:string)=>v.slice(0,s)+before+v.slice(s,e)+after+v.slice(e));
    requestAnimationFrame(()=>{el.focus();el.setSelectionRange(s+before.length,e+before.length);});
  }
  function ask(){remember();const selected=selectedPassage(scroll.current);onAsk({...source,page:selected.page||page,name:material?.name||source.name},selected.text?'请解释这里：'+selected.text:undefined);}
  async function latest(){await run(async()=>{const n=await request('workspace/notes/'+source.note_id);setNote(n);setTitle(n.title);setContent(n.content);setEditing(false);setRemoteChanged(false);sessionStorage.removeItem(key);});}

  const renderedNoteBody=useMemo(()=>note?stripDuplicateH1(note.content||'',note.title):'',[note?.content,note?.title]);
  const headings=useMemo(()=>source.note_id?extractHeadings(editing?content:renderedNoteBody,editing?title:note?.title):[],[source.note_id,editing,content,renderedNoteBody,title,note?.title]);
  const coursewareAssets=useMemo(()=>relatedAssets.filter(a=>!isAttachmentAsset(a)).sort((a,b)=>naturalCompare(a.name,b.name)),[relatedAssets]);
  const filteredAssets=useMemo(()=>drawerQuery.trim()?coursewareAssets.filter(a=>a.name.toLowerCase().includes(drawerQuery.trim().toLowerCase())):coursewareAssets,[coursewareAssets,drawerQuery]);
  const filteredNotes=useMemo(()=>drawerQuery.trim()?relatedNotes.filter(n=>n.title.toLowerCase().includes(drawerQuery.trim().toLowerCase())):relatedNotes,[relatedNotes,drawerQuery]);

  function scrollToHeading(idx:number){
    const nodes=scroll.current?.querySelectorAll<HTMLElement>('.desktop-paper .chat-markdown h1,.desktop-paper .chat-markdown h2,.desktop-paper .chat-markdown h3,.desktop-paper .chat-markdown h4');
    nodes?.[idx]?.scrollIntoView({behavior:'smooth',block:'start'});
  }

  const docTitle=source.note_id?(title||note?.title||'笔记'):(material?.name||source.name||'学习资料');

  return <section className="desktop-reader">
    {/* Unified Clean Single-Row 48px Reader Bar (Eliminates 79-option <select>!) */}
    <div className="desktop-reader-toolbar">
      <div className="desktop-reader-title">
        <button className="reader-icon-btn" aria-label="返回" onClick={onLibrary}>‹</button>
        <button
          type="button"
          className={'reader-drawer-toggle'+(drawerOpen?' is-active':'')}
          onClick={()=>setDrawerOpen(v=>!v)}
          aria-pressed={drawerOpen}
        >
          {source.note_id?'目录与同课':'同课切换'}
        </button>
        {courseName&&<span className="reader-course-crumb">{courseName}</span>}
        <span className="reader-doc-name" title={docTitle}>{docTitle}</span>
      </div>
      <div className="desktop-actions">
        {source.note_id?<>
          {editing&&<div className="reader-seg" role="group" aria-label="编辑视图">
            <button type="button" aria-pressed={editView==='write'} onClick={()=>setEditView('write')}>写作</button>
            <button type="button" aria-pressed={editView==='split'} onClick={()=>setEditView('split')}>分栏预览</button>
            <button type="button" aria-pressed={editView==='preview'} onClick={()=>setEditView('preview')}>预览</button>
          </div>}
          {!editing&&<button onClick={()=>void run(async()=>setHistory(await request('workspace/notes/'+source.note_id+'/history')))} disabled={busy||source.note_id==='new'}>历史版本</button>}
          {editing&&<button onClick={()=>{if(dirty&&!confirm('放弃当前草稿？'))return;sessionStorage.removeItem(key);setTitle(note?.title||'');setContent(note?.content||'');setEditing(false)}}>取消</button>}
          <button className={editing?'desktop-primary':'desktop-outline'} disabled={busy||(!note&&source.note_id!=='new')||(editing&&!title.trim())} onClick={()=>editing?void save():setEditing(true)}>{busy?'处理中…':editing?'保存':'编辑'}</button>
        </>:<>
          {!pdf&&!image&&<><button disabled={page<=1} onClick={()=>onChange({...source,page:page-1})}>上一页</button><span className="desktop-muted">{page}{material?.pages?' / '+material.pages:''}</span><button disabled={!material||page>=material.pages} onClick={()=>onChange({...source,page:page+1})}>下一页</button></>}
          {onResume && <button className="lesson-resume" onClick={onResume}>回到补读</button>}
          {onRecord && source.asset_id && !image && <button type="button" className="alan-icon"
            title="课堂录音" aria-label="课堂录音" onClick={onRecord}><CalmIcon name="mic"/></button>}
          {onDoubt && source.asset_id && !image && <button className="lesson-tap" disabled={!ready}
            onClick={()=>onDoubt(source.asset_id!,page)}>这步没跟上</button>}
          {mark.button}
          {pdf&&<button type="button" className={companionOpen?'desktop-primary':'desktop-outline'} onClick={()=>{const next=!companionOpen;setCompanionOpen(next);if(next&&assistant)onCloseAssistant();}}>对照笔记</button>}
        </>}
        {!editing&&<button className="desktop-link" onClick={()=>{if(!assistant&&companionOpen)setCompanionOpen(false);assistant?onCloseAssistant():ask();}}>{assistant?'收起助手':source.note_id?'问这篇笔记':'问这一页'}{!assistant&&' ↗'}</button>}
      </div>
    </div>

  {progress.failed&&<p role="status" className="desktop-muted">阅读位置还没同步。<button type="button" onClick={remember}>重试</button></p>}
    {error&&!remoteChanged&&<p className="desktop-error" role="alert">{error}</p>}
    {remoteChanged&&<div className="desktop-notice">另一端或助手已更新笔记，当前草稿已保留。<button disabled={busy} onClick={()=>void saveCopy()}>另存为新笔记</button><button disabled={busy} onClick={()=>{if(confirm('读取最新正文会替换当前编辑区，继续吗？'))void latest()}}>读取最新版本</button></div>}

    <div className="reader-stage">
      {/* Collapsible Left Drawer: TOC + Grouped Same-Course Switcher */}
      {drawerOpen&&<aside className="reader-drawer" aria-label="目录与同课资料">
        {source.note_id&&headings.length>0&&<div className="reader-drawer-section">
          <div className="reader-drawer-label">本文目录 ({headings.length})</div>
          <div className="reader-toc-list">
            {headings.map(h=><button type="button" key={h.index} className={'reader-toc-item level-'+h.level} onClick={()=>scrollToHeading(h.index)}>{h.text}</button>)}
          </div>
        </div>}
        <div className="reader-drawer-section reader-drawer-grow">
          <div className="reader-drawer-label">同课切换</div>
          <input type="search" className="reader-drawer-search" placeholder="筛选同课文件或笔记…" value={drawerQuery} onChange={e=>setDrawerQuery(e.target.value)}/>
          {filteredAssets.length>0&&<>
            <div className="reader-drawer-sublabel">课件 ({filteredAssets.length})</div>
            <div className="reader-switcher-list">
              {filteredAssets.map(a=><button type="button" key={a.id} className={source.asset_id===a.id?'is-active':undefined} onClick={()=>onOpenAsset(a)}>
                <span className={'ext-pill ext-'+fileExt(a.name).toLowerCase()}>{fileExt(a.name)}</span>
                <span>{a.name}</span>
              </button>)}
            </div>
          </>}
          {filteredNotes.length>0&&<>
            <div className="reader-drawer-sublabel">笔记 ({filteredNotes.length})</div>
            <div className="reader-switcher-list">
              {filteredNotes.map(n=><button type="button" key={n.id} className={source.note_id===n.id?'is-active':undefined} onClick={()=>onOpenNote(n)}>
                <span className="note-dot"/>
                <span>{n.title}</span>
              </button>)}
            </div>
          </>}
          {!filteredAssets.length&&!filteredNotes.length&&<p className="desktop-muted desktop-small">暂无同课其他资料</p>}
        </div>
      </aside>}

      {/* Center Content Area */}
      <div className={'desktop-reader-content'+(pdf&&!source.note_id?' desktop-reader-pdf':'')+(editing&&editView==='split'?' desktop-reader-split':'')} ref={scroll} onScroll={progress.onScroll}>
        {source.note_id?(
          editing?(
            <div className={'note-editor-shell'+(editView==='split'?' is-split':'')}>
              {editView!=='preview'&&<div className="note-editor-pane">
                <div className="note-format-bar">
                  <button type="button" onClick={()=>insertSnippet('## ')}>H2</button>
                  <button type="button" onClick={()=>insertSnippet('**','**')}>加粗</button>
                  <button type="button" onClick={()=>insertSnippet('\n$$\n','\n$$\n')}>公式块</button>
                  <button type="button" onClick={()=>insertSnippet('\n---\n')}>分隔线</button>
                  <small className="desktop-muted">支持直接粘贴图片（自动收纳至附件）</small>
                </div>
                <input id="desktop-note-title" className="note-title-input" aria-label="笔记标题" maxLength={200} placeholder="输入笔记标题…" value={title} onChange={e=>setTitle(e.target.value)}/>
                <textarea ref={editor} id="desktop-note-content" className="note-body-textarea" aria-label="笔记正文" value={content} onChange={e=>setContent(e.target.value)} onPaste={pasteImage} placeholder="开始记录，支持 Markdown 与 LaTeX 公式，也可直接粘贴图片…" disabled={busy} maxLength={64000}/>
              </div>}
              {editView!=='write'&&<div className="note-preview-pane">
                <article className="desktop-paper">
                  <h1>{title||'未命名笔记'}</h1>
                  <ChatMarkdown text={stripDuplicateH1(content||'还没有正文',title)} note/>
                </article>
              </div>}
            </div>
          ):note?(
            <article className="desktop-paper">
              <div className="note-paper-meta">
                {courseName&&<span>{courseName}</span>}
                {note.updated_at&&<span>更新于 {relativeTime(note.updated_at)}</span>}
              </div>
              <h1>{note.title}</h1>
              <LinkedStudy key={note.id} source={note.source} open={s=>onChange(s)} ask={(text,hint)=>onAsk(note.source,text,hint)}/>
              <ChatMarkdown text={renderedNoteBody} note/>
            </article>
          ):<p className="desktop-muted">正在读取笔记…</p>
        ):source.asset_id?(
          image?<article className="desktop-image-preview"><img src={'/api/files/'+source.asset_id+'/image'} alt={source.name||'学习资料'}/></article>:
          pdf?<CoursePdf onReady={setRenderedPage} asset={source.asset_id} page={page} onPage={p=>onChange({...source,page:p})}/>:
          material?<article className="desktop-paper"><h1>{material.name}</h1><ChatMarkdown text={material.text||'本页没有可读取的文字。'} note/></article>:
          <div className="desktop-empty">{error?<a href={'/api/files/'+source.asset_id} download>下载原文件</a>:'正在打开资料…'}</div>
        ):null}
      </div>

      {/* Right Side-by-Side Companion Note Pane (Study PDF + Write Course Note Simultaneously!) */}
      {companionOpen&&pdf&&!source.note_id&&<aside className="companion-note-pane" aria-label="伴读笔记">
        <div className="companion-note-head">
          <strong>伴读笔记</strong>
          <div className="desktop-actions">
            <button type="button" className="desktop-link" onClick={insertCitation}>＋ 引用第 {page} 页</button>
            <button type="button" onClick={()=>setCompanionOpen(false)} aria-label="关闭伴读笔记">×</button>
          </div>
        </div>
        <div className="companion-note-picker">
          <select aria-label="选择伴读笔记" value={compNoteId} onChange={e=>setCompNoteId(e.target.value)}>
            <option value="new">＋ 新建本课伴读笔记</option>
            {relatedNotes.map(n=><option key={n.id} value={n.id}>{n.title}</option>)}
          </select>
        </div>
        <input className="companion-note-title" aria-label="伴读笔记标题" value={compTitle} onChange={e=>setCompTitle(e.target.value)} placeholder="笔记标题"/>
        <textarea ref={compEditor} className="companion-note-body" aria-label="伴读笔记正文" value={compContent} onChange={e=>setCompContent(e.target.value)} placeholder="一边看课件，一边在这里记笔记…"/>
        <div className="companion-note-foot">
          <small className="desktop-muted">{compStatus||'自动关联当前课程'}</small>
          <button type="button" className="desktop-primary" disabled={compBusy||!compTitle.trim()} onClick={()=>void saveCompanionNote()}>{compBusy?'保存中…':'保存笔记'}</button>
        </div>
      </aside>}
    </div>

    {history&&<DesktopDialog title="笔记历史版本" close={()=>{setHistory(null);setOld(null)}}>{!history.length?<p className="desktop-muted">本次升级后的修改会在这里留下可恢复版本。</p>:history.map(h=><div className="desktop-row" key={h.revision}><div className="desktop-row-main"><strong>{h.title}</strong><small>{new Date(h.created).toLocaleString('zh-CN')}</small></div><button onClick={()=>void run(async()=>setOld(await request(`workspace/notes/${source.note_id}/history/${h.revision}`)))}>预览</button></div>)}{old&&<><div className="desktop-history-preview"><ChatMarkdown text={old.content}/></div><button className="desktop-primary" disabled={busy} onClick={()=>void run(async()=>{const n=await request('workspace/notes/'+source.note_id+'/restore',jsonBody({revision:old.revision,expected_revision:note?.revision}));setNote(n);setTitle(n.title);setContent(n.content);setEditing(false);sessionStorage.removeItem(key);setHistory(null);setOld(null);onSaved()})}>恢复此版本</button></>}</DesktopDialog>}
    {mark.editor}
  </section>;
}
