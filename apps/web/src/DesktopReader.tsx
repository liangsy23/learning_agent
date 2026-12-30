import {StudyMenu} from './StudyReading';
import {CompanionNote} from './CompanionNote';
import {freezeReader,readRevision} from './workspaceReferences';
import {SelectionEdit} from './SelectionEdit';
import {useReadingProgress} from './useReadingProgress';
import {usePageAnnotation} from './usePageAnnotation';
import {CoursePdf, selectedPassage,type Crop,type ReaderSelection,type PdfPosition,type ReaderTarget} from './CoursePdf';
import {useEffect,useMemo,useRef,useState} from 'react';
import {type Api,jsonBody} from './CalmApp';
import type {StudySource} from './StudyWorkspace';
import type {CourseAsset} from './CourseFiles';
import {type Note,noteLabels,extractHeadings,fileExt,isAttachmentAsset,naturalCompare,relativeTime} from './desktopData';
import {DesktopDialog} from './DesktopDialog';
import {CalmIcon} from './CalmIcon';
import ChatMarkdown from './ChatMarkdown';

type Props={
  onCrop:(crop:Crop)=>void;
  book?:(source:StudySource)=>void;
  original?:(id:string,pageId?:string)=>void;
  returnLabel:string;
  target?:ReaderTarget;
  onPosition:(p:PdfPosition)=>void;
  onTargetReady:(key:string)=>void;
  onOpenSource:(s:StudySource)=>void;
  onReturnCrop?:()=>void;
  relatedAssets:CourseAsset[];
  relatedNotes:Note[];
  linkedNotes:Note[];
  onManage:(id:string)=>void;
  courseName?:string;
  assistant:boolean;
  initialCompanion?:boolean;
  onCloseAssistant:()=>void;
  onLibrary:()=>void;
  onLearn:(s:StudySource)=>void;
  onReplay:(s:StudySource)=>void;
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
  explain?:(text:string)=>void;
  onAsk:(s:StudySource,text?:string,study?:Record<string,unknown>,selection?:ReaderSelection)=>void;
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
  returnLabel,target,onPosition,onTargetReady,onOpenSource,onCrop,book,original,onReturnCrop,relatedAssets,relatedNotes,linkedNotes,onManage,courseName,assistant,initialCompanion=false,
  onCloseAssistant,onLibrary,onLearn,onReplay,onOpenAsset,onOpenNote,onDoubt,onRecord,onResume,
  request,source,userKey,sync,onChange,onSaved,onAsk,explain,
}:Props){
  const key='calm-draft:'+userKey+':'+(source.note_id==='new'?'new:'+(source.course_id||''):source.note_id||source.asset_id);
  const [draft]=useState(()=>{
    try{
      const value=JSON.parse(sessionStorage.getItem(key)||'null');
      if(source.note_id&&typeof value?.title==='string'&&typeof value?.content==='string')return value;
    }catch{/* Storage may be unavailable. */}
    return null;
  });
  const [draftId]=useState(()=>draft?.id||crypto.randomUUID());
  const copyId=useRef('');
  const [storageFailed,setStorageFailed]=useState(false);
  function removeDraft(){
    try{sessionStorage.removeItem(key);setStorageFailed(false)}catch{setStorageFailed(true)}
  }
  const [note,setNote]=useState<Note|null>(null),[material,setMaterial]=useState<any>(null);
  const [title,setTitle]=useState(draft?.title||''),[content,setContent]=useState(draft?.content||'');
  const [editing,setEditing]=useState(!!draft||source.note_id==='new');
  const [entryIndex,setEntryIndex]=useState(0);
  const entry=note?.additions?.[entryIndex]||note?.additions?.[0];
  async function undoAddition(id:string){
    if(busy||editing||dirty)return;
    setBusy(true);setError('');
    try{
      const n:Note=await request('workspace/note-additions/'+id+'/undo',jsonBody({}));
      if(n.id!==note?.id)throw Error('请刷新笔记核对。');
      setEntryIndex(0);
      setNote(n);setTitle(n.title);setContent(n.content||'');onSaved()
    }catch(e){setError(e instanceof Error?e.message:'暂未撤销，请重试。')}
    finally{setBusy(false)}
  }
  const [comparison,setComparison]=useState<Note>();
  const [wide,setWide]=useState(()=>window.innerWidth>=900)
  const panel=useRef<HTMLElement>(null)
  useEffect(()=>{
    if(!panel.current)return
    const observer=new ResizeObserver(([entry])=>setWide(entry.contentRect.width>=760))
    observer.observe(panel.current)
    return()=>observer.disconnect()
  },[])
  const [preferredView,setEditView]=useState<'write'|'split'|'preview'>('split');
  const editView=preferredView==='split'&&!wide?'write':preferredView;
  const [busy,setBusy]=useState(false),[error,setError]=useState(''),[remoteChanged,setRemoteChanged]=useState(false);
  const [history,setHistory]=useState<any[]|null>(null),[old,setOld]=useState<any>(null);
  const [drawerOpen,setDrawerOpen]=useState(false);
  const [drawerQuery,setDrawerQuery]=useState('');

  // Side-by-side Companion Note state when viewing PDF/PPTX
  const [companionOpen,setCompanionOpen]=useState(initialCompanion&&!source.note_id);
  const editRef=useRef(editing);editRef.current=editing;
  const noteRef=useRef(note);noteRef.current=note;
  const scroll=useRef<HTMLDivElement>(null);
  const [inkMode,setInkMode]=useState('');
  function setPaperTool(tool:string) {
    scroll.current?.querySelector('iframe')?.contentWindow?.postMessage({type:'course-tool',tool},location.origin);
  }
  const [renderedPage,setRenderedPage]=useState(0);
  const editor=useRef<HTMLTextAreaElement>(null);
  const dirty=editing&&(title!==(note?.title||'')||content!==(note?.content||''));
  const dirtyRef=useRef(dirty);dirtyRef.current=dirty;
  const page=source.page||1;
  const image=/\.(png|jpe?g|webp|gif|bmp)$/i.test(source.name||'');
  const [textMode,setTextMode]=useState(false);
  const slides=/\.pptx?$/i.test(source.name||'');
  const pdf=!textMode&&/\.(pdf|pptx?)$/i.test(material?.name||source.name||'');

  // If AI Assistant opens, close Companion Note so screen never gets crushed into 4 skinny panes
  useEffect(()=>{if(assistant&&companionOpen)setCompanionOpen(false);},[assistant]);

  useEffect(()=>{
    const c=new AbortController();setError('');
    if(source.note_id&&source.note_id!=='new')void request('workspace/notes/'+source.note_id,{signal:c.signal}).then((n:Note)=>{
      if(c.signal.aborted)return;
      if(n.id!==source.note_id||!Number.isInteger(n.revision))throw Error('读取的笔记不匹配，请刷新后重试。');
      if(!noteRef.current){
        setNote(n);
        if(!editRef.current){setTitle(n.title);setContent(n.content||'');}
        else if(draft&&title===n.title&&content===(n.content||'')){
          // A refresh can interrupt the save acknowledgement after the write succeeded.
          removeDraft();setEditing(false);
        }else if(draft&&draft.revision!==n.revision)setRemoteChanged(true);
      }
      else if(editRef.current&&dirtyRef.current){if(n.revision!==noteRef.current.revision)setRemoteChanged(true);}
      else{setNote(n);setTitle(n.title);setContent(n.content||'');setRemoteChanged(false);}
    }).catch(e=>{if(!c.signal.aborted)setError(e.message)});
    if(source.asset_id&&!source.note_id&&!image&&!pdf)void request('workspace/materials/'+source.asset_id+'?page='+page,{signal:c.signal}).then(m=>{if(!c.signal.aborted)setMaterial(m)}).catch(e=>{if(!c.signal.aborted)setError(e.message)});
    return()=>c.abort();
  },[source.note_id,source.asset_id,page,sync,image,pdf]);

  useEffect(()=>{
    if(!editing||(!note&&source.note_id!=='new'))return;
    if(!dirty){removeDraft();return}
    // A local edit based on an older revision must stay conflicted across reloads.
    const revision=remoteChanged&&draft?(draft.revision??-1):note?.revision;
    try{
      sessionStorage.setItem(key,JSON.stringify({id:draftId,title,content,revision}));
      setStorageFailed(false);
    }catch{setStorageFailed(true)}
  },[editing,title,content,dirty,key,note?.revision,remoteChanged,source.note_id]);
  useEffect(()=>{const before=(e:BeforeUnloadEvent)=>{if(dirtyRef.current){e.preventDefault();e.returnValue=''}};window.addEventListener('beforeunload',before);return()=>{window.removeEventListener('beforeunload',before)}},[]);

  const ready=!!(source.note_id?note?.id===source.note_id:pdf?renderedPage===page:material?.page===page);
  const mark=usePageAnnotation({request,asset:source.note_id||image?undefined:source.asset_id,
    page,ready,material:pdf?undefined:material,sync,onSaved});
  const progress=useReadingProgress(request,source,note?.title||material?.name||source.name||'学习资料',ready,scroll);
  const remember=progress.save;
  async function run(f:()=>Promise<void>){if(busy)return;setBusy(true);setError('');try{await f()}catch(e){if((e as {status?:number}).status===409)setRemoteChanged(true);setError((e as Error).message)}finally{setBusy(false)}}
  async function save(copy=false){
    const create=copy||source.note_id==='new';
    if(!title.trim()||(!create&&(!note||remoteChanged)))return;
    const id=copy?(copyId.current ||= crypto.randomUUID()):create?draftId:source.note_id;
    const name=copy?title.slice(0,190)+' · 草稿副本':title.trim();
    await run(async()=>{
      const n:Note=await request(create?'workspace/notes':'workspace/notes/'+id,jsonBody({
        ...(create?{id,source:{course_id:note?.source.course_id||source.course_id}}:{revision:note!.revision}),
        title:name,content
      },create?'POST':'PUT'));
      if(n.id!==id||n.title!==name||n.content!==content){
        copyId.current='';setRemoteChanged(true);return;
      }
      removeDraft();setNote(n);setTitle(n.title);setEditing(false);setRemoteChanged(false);
      onChange({...n.source,note_id:n.id});onSaved();
    });
  }
  function pasteImage(event:React.ClipboardEvent<HTMLTextAreaElement>) {
    const img=Array.from(event.clipboardData.files).find(file=>['image/png','image/jpeg','image/webp'].includes(file.type));
    if(!img)return;
    event.preventDefault();
    if(busy)return;
    const {selectionStart,selectionEnd}=event.currentTarget;
    if(content.length-(selectionEnd-selectionStart)+96>64000){setError('正文长度不足以插入图片，请先精简。');return}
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
    const el=editor.current;if(!el||busy)return;
    const s=el.selectionStart,e=el.selectionEnd;
    if(content.length+before.length+after.length>64000){setError('正文已达长度上限，请先精简。');return}
    setContent((v:string)=>v.slice(0,s)+before+v.slice(s,e)+after+v.slice(e));
    requestAnimationFrame(()=>{el.focus();el.setSelectionRange(s+before.length,e+before.length);});
  }
  function savePassage(){
    const selected=selectedPassage(scroll.current);
    if(selected.error||!selected.text||!source.asset_id){setError(selected.error||'请在原页中选择文字。');return}
    const text=selected.text,at=selected.page||page,asset=source.asset_id;
    const locator={asset_id:asset,course_id:source.course_id,page:at};
    void run(async()=>{
      const ref=await freezeReader(locator,{view_id:crypto.randomUUID(),focus_epoch:0,revision:readRevision(asset),
        selection:{kind:'text',text,rects:selected.rects}});
      if(!ref)throw Error('无法确认摘录位置，请重新打开资料。');
      const n=await request('workspace/notes',jsonBody({id:crypto.randomUUID(),title:(source.name||'课件').slice(0,155)+' · 第 '+at+' 页摘录',
        source:locator,snapshot_id:ref,content:text}));
      onSaved();onOpenNote(n);
    });
  }
  function ask(){
    const selected=selectedPassage(scroll.current);
    if(selected.error){setError(selected.error);return;}
    remember();setError('');setCompanionOpen(false);
    const selection:ReaderSelection|undefined=selected.text?{kind:'text',text:selected.text,rects:selected.rects}:undefined;
    onAsk({...source,page:selected.page||page,name:material?.name||source.name},undefined,undefined,selection);
  }
  useEffect(()=>{
    if(!target||target.page!==page||pdf||!ready)return;
    const text=target.selection?.text;
    if(text&&scroll.current){
      const walker=document.createTreeWalker(scroll.current,NodeFilter.SHOW_TEXT);
      while(walker.nextNode()){
        const node=walker.currentNode,at=node.textContent?.indexOf(text)??-1;
        if(at<0)continue;
        const range=document.createRange();range.setStart(node,at);range.setEnd(node,at+text.length);
        const selection=window.getSelection();selection?.removeAllRanges();selection?.addRange(range);
        node.parentElement?.scrollIntoView({block:'center'});break;
      }
    }
    onTargetReady(target.key);
  },[ready,pdf,target?.key,page]);
  async function latest(){await run(async()=>{const n=await request('workspace/notes/'+source.note_id);setNote(n);setTitle(n.title);setContent(n.content);setEditing(false);setRemoteChanged(false);removeDraft();});}

  const renderedNoteBody=useMemo(()=>note?stripDuplicateH1(note.content||'',note.title):'',[note?.content,note?.title]);
  const headings=useMemo(()=>source.note_id?extractHeadings(editing?content:renderedNoteBody,editing?title:note?.title):[],[source.note_id,editing,content,renderedNoteBody,title,note?.title]);
  const coursewareAssets=useMemo(()=>relatedAssets.filter(a=>!isAttachmentAsset(a)).sort((a,b)=>naturalCompare(a.name,b.name)),[relatedAssets]);
  const filteredAssets=useMemo(()=>drawerQuery.trim()?coursewareAssets.filter(a=>a.name.toLowerCase().includes(drawerQuery.trim().toLowerCase())):coursewareAssets,[coursewareAssets,drawerQuery]);
  const filteredNotes=useMemo(()=>drawerQuery.trim()?relatedNotes.filter(n=>n.title.toLowerCase().includes(drawerQuery.trim().toLowerCase())):relatedNotes,[relatedNotes,drawerQuery]);

  function scrollToHeading(idx:number){
    const nodes=scroll.current?.querySelectorAll<HTMLElement>('.desktop-paper .chat-markdown h1,.desktop-paper .chat-markdown h2,.desktop-paper .chat-markdown h3,.desktop-paper .chat-markdown h4');
    nodes?.[idx]?.scrollIntoView({behavior:'smooth',block:'start'});
    if(!wide)setDrawerOpen(false)
  }

  const docTitle=source.note_id?(title||note?.title||'笔记'):(material?.name||source.name||'学习资料');

  const noteOptions=<>
          {!editing&&note&&<button disabled={busy} onClick={()=>onManage(note.id)}>管理笔记</button>}
          {!editing&&<button onClick={()=>void run(async()=>setHistory(await request('workspace/notes/'+source.note_id+'/history')))} disabled={busy||source.note_id==='new'}>历史版本</button>}
  </>

  return <section ref={panel} className={'desktop-reader study-reader'+(pdf&&!source.note_id?' paper-view':'')+(editing?' is-editing':'')}>
    <div className="desktop-reader-toolbar">
      <div className="desktop-reader-title">
        <button className="workspace-back" title={returnLabel} aria-label={returnLabel} onClick={onLibrary}>
          <CalmIcon name="back"/><span>{returnLabel}</span>
        </button>
        {!editing&&<button type="button" className={'reader-drawer-toggle'+(drawerOpen?' is-active':'')}
          onClick={()=>setDrawerOpen(v=>!v)} aria-pressed={drawerOpen} aria-label={source.note_id?'目录与同课':'同课切换'}>
          <CalmIcon name="list"/><span>{source.note_id?'目录与同课':'同课切换'}</span>
        </button>}
        {(!editing||editView==='preview')&&<span className="reader-doc-name" title={docTitle}>{docTitle}</span>}
        {editing&&<div className="reader-seg" role="group" aria-label="编辑视图">
          <button type="button" aria-pressed={editView==='write'} onClick={()=>setEditView('write')}>写作</button>
          {wide&&<button type="button" aria-pressed={editView==='split'} onClick={()=>setEditView('split')}>分栏预览</button>}
          <button type="button" aria-pressed={editView==='preview'} onClick={()=>setEditView('preview')}>预览</button>
        </div>}
      </div>
      <div className="desktop-actions">
        {source.note_id?<>{wide&&noteOptions}
          {editing&&<button disabled={busy} onClick={()=>{if(dirty&&!confirm('放弃当前草稿？'))return;removeDraft();setRemoteChanged(false);setTitle(note?.title||'');setContent(note?.content||'');setEditing(false);if(source.note_id==='new')onLibrary()}}>取消</button>}
          <button className={editing?'desktop-primary':'desktop-outline'} disabled={busy||remoteChanged||(!note&&source.note_id!=='new')||(editing&&!title.trim())} onClick={()=>editing?void save():(setDrawerOpen(false),setEditing(true))}>{busy?'处理中…':editing?'保存':'编辑'}</button>

        </>:<>
          {!pdf&&!image&&<><button disabled={page<=1} onClick={()=>onChange({...source,page:page-1})}>上一页</button><span className="desktop-muted">{page}{material?.pages?' / '+material.pages:''}</span><button disabled={!material||page>=material.pages} onClick={()=>onChange({...source,page:page+1})}>下一页</button></>}

          {onReturnCrop&&<button className="desktop-outline" type="button" onClick={()=>{setCompanionOpen(false);onReturnCrop()}}>回到圈选</button>}
          {pdf&&<>
            <button type="button" className="paper-select" aria-label="框选" title="框选这页的一部分" disabled={!ready} aria-pressed={inkMode==='rect'}
              onClick={()=>setPaperTool('rect')}><CalmIcon name="box"/><span>框选</span></button>
            <button type="button" className="paper-pen" title="手写与圈选" aria-label="手写与圈选" disabled={!ready} aria-pressed={!!inkMode&&inkMode!=='rect'}
              onClick={()=>setPaperTool('pen')}><CalmIcon name="edit"/></button>
          </>}
          {!image&&!pdf&&<button className="reader-learn" disabled={!ready} onClick={()=>{remember();onLearn({...source,page})}}><CalmIcon name="book"/>学这一页</button>}
          {wide&&!pdf&&mark.button}
          {(pdf||textMode)&&<button type="button" className="reader-companion" title="对照笔记" aria-label="对照笔记" aria-pressed={companionOpen} onClick={()=>{const next=!companionOpen;setCompanionOpen(next);if(next){setDrawerOpen(false);if(assistant)onCloseAssistant()}}}><CalmIcon name="note"/><span>对照笔记</span></button>}
        </>}
        {!editing&&<button className="reader-ask" onMouseDown={e=>e.preventDefault()} onClick={()=>{assistant?onCloseAssistant():ask()}} title={assistant?'收起助手':source.note_id?'问这篇笔记':'问这一页'} aria-label={assistant?'收起助手':source.note_id?'问这篇笔记':'问这一页'}><CalmIcon name="sparkles"/><span>{assistant?'收起':'问阿蓝'}</span></button>}
        {(!source.note_id||editing&&explain||!wide&&!editing)&&<StudyMenu label={source.note_id?'更多笔记操作':'更多阅读操作'}>
          {source.note_id?<>{!wide&&noteOptions}
          {editing&&explain&&<button disabled={!content.trim()||storageFailed} onClick={()=>{
            const el=editor.current;
            const body=el&&el.selectionEnd>el.selectionStart?content.slice(el.selectionStart,el.selectionEnd):content;
            if(body.length>16000){setError('请选中不超过 16000 字的一段再讲述。');return}
            explain(body)
          }}>让阿蓝听我讲</button>}

          </>:<>
          {onResume && <button className="lesson-resume" onClick={onResume}>回到补读</button>}
          {onRecord && source.asset_id && !image && <button type="button" className="reader-record"
            title="课堂录音" aria-label="课堂录音" onClick={onRecord}><CalmIcon name="mic"/>课堂录音</button>}
          {onDoubt && source.asset_id && !image && <button className="lesson-tap" disabled={!ready}
            onClick={()=>onDoubt(source.asset_id!,page)}>这步没跟上</button>}
          {source.recording_id&&<button onClick={()=>onReplay(source)}>回听讲解</button>}

          {!pdf&&!image&&<button onMouseDown={e=>e.preventDefault()} onClick={savePassage}>摘录到笔记</button>}
          {pdf&&<button type="button" className="phone-companion" onClick={()=>{setCompanionOpen(true);setDrawerOpen(false);if(assistant)onCloseAssistant()}}>对照笔记</button>}
          {pdf&&<button className="reader-learn" disabled={!ready} onClick={()=>{remember();onLearn({...source,page})}}><CalmIcon name="book"/>学这一页</button>}
          {(!wide||pdf)&&mark.button}

        {!editing&&book&&source.asset_id&&!source.note_id&&<button className="desktop-link" onMouseDown={e=>e.preventDefault()} onClick={()=>{
          const selected=selectedPassage(scroll.current);
          if(selected.error){setError(selected.error);return}
          remember();
          book({asset_id:source.asset_id,course_id:source.course_id,page:selected.page||page,name:material?.name||source.name,
            selection:selected.text?{kind:'text',text:selected.text,rects:selected.rects}:undefined});
        }}>放进作业</button>}

          </>}
        </StudyMenu>}
      </div>
    </div>

    {textMode&&<div className="desktop-notice" role="status">
      暂时无法预览原版幻灯片，当前显示逐页文字，图表和排版请查看原件。
      <a href={'/api/files/'+source.asset_id} download>下载原件</a>
      <button onClick={()=>{setError('');setTextMode(false);setRenderedPage(0)}}>重试原版</button>
    </div>}
  {progress.failed&&<p role="status" className="desktop-muted">阅读位置还没同步。<button type="button" onClick={remember}>重试</button></p>}
    {storageFailed&&<p role="alert">浏览器无法暂存草稿。请先保存再离开。</p>}
    {error&&<p className="desktop-error" role="alert">{error}</p>}
    {remoteChanged&&<div className="desktop-notice">另一端或助手已更新笔记，当前草稿已保留。{source.note_id!=='new'&&<button disabled={busy} onClick={()=>void run(async()=>setComparison(await request('workspace/notes/'+source.note_id)))}>对照两稿</button>}<button disabled={busy} onClick={()=>void save(true)}>另存为新笔记</button>{source.note_id!=='new'&&<button disabled={busy} onClick={()=>{if(confirm('读取最新正文会替换当前编辑区，继续吗？'))void latest()}}>读取最新版本</button>}</div>}

    {comparison&&<DesktopDialog title="对照最新版本" close={()=>setComparison(undefined)}>
      <div style={{display:'grid',gridTemplateColumns:'1fr 1fr',gap:16,overflowWrap:'anywhere',whiteSpace:'pre-wrap'}}>
        <article><b>本机草稿 · {title}</b><p>{content}</p></article>
        <article><b>最新版本 · {comparison.title}</b><p>{comparison.content}</p></article>
      </div>
      <footer><button onClick={()=>setComparison(undefined)}>继续修改草稿</button>
        <button onClick={()=>{setComparison(undefined);void save(true)}}>另存本机草稿</button></footer>
    </DesktopDialog>}
    <div className="reader-stage">
      {/* Collapsible Left Drawer: TOC + Grouped Same-Course Switcher */}
      {drawerOpen&&<aside className="reader-drawer" aria-label="目录与同课资料">
        <button className="close-drawer" onClick={()=>setDrawerOpen(false)}><CalmIcon name="back"/>收起目录</button>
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
                  <SelectionEdit editor={editor} request={request} text={content} disabled={busy||remoteChanged} change={setContent}/>

                </div>
                <input id="desktop-note-title" className="note-title-input" disabled={busy} aria-label="笔记标题" maxLength={200} placeholder="输入笔记标题…" value={title} onChange={e=>setTitle(e.target.value)}/>
                <textarea ref={editor} id="desktop-note-content" className="note-body-textarea" aria-label="笔记正文" value={content} onChange={e=>setContent(e.target.value)} onPaste={pasteImage} placeholder="开始记录，支持 Markdown 与 LaTeX 公式，也可直接粘贴图片…" disabled={busy} maxLength={64000}/>
              </div>}
              {editView!=='write'&&<div className="note-preview-pane">
                <article className="desktop-paper">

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

              {noteLabels(note)&&<p className="note-labels">{noteLabels(note)}</p>}
              {linkedNotes.length>0&&<nav aria-label="关联笔记" className="note-links">关联笔记
                {linkedNotes.map(n=><button key={n.id} onClick={()=>onOpenNote(n)}>{n.title}</button>)}
              </nav>}
              {note.source.asset_id&&<a className="desktop-link" onClick={e=>{if(!e.ctrlKey&&!e.metaKey){e.preventDefault();onOpenSource({...note.source,note_id:undefined});}}} href={'/workspace?asset='+encodeURIComponent(note.source.asset_id)+'&page='+(note.source.page||1)}>
                查看原课件 · 第 {note.source.page||1} 页
              </a>}
              <LinkedStudy key={note.id} source={note.source} open={onOpenSource} ask={(text,hint)=>onAsk(note.source,text,hint)}/>
              {entry&&<div className="addition-source">
                {(note.additions?.length||0)>1&&<select aria-label="阿蓝添加的内容" value={entry.id}
                  onChange={e=>setEntryIndex(note.additions!.findIndex(i=>i.id===e.target.value))}>
                  {note.additions?.map((e,i)=><option value={e.id} key={e.id}>{i===0?'最近添加 · ':''}{e.source.name||e.title} {e.source.number?'第 '+e.source.number+' 页':''}</option>)}
                </select>}
                {entry.source.book_id&&original&&<button onClick={()=>original(entry.source.book_id!,entry.source.page_id)}>
                  原作业 · {entry.source.name} · 第 {entry.source.number} 页 ↗</button>}
                {entry.source.links?.length?<details><summary>查看依据 · {entry.source.links.length}</summary>
                  {entry.source.links.map((link,i)=><button key={i} onClick={()=>onOpenSource({...link.source,preview:true})}>{link.label}</button>)}
                </details>:null}
                {entry.intact?<button className="addition-undo" disabled={busy} onClick={()=>void undoAddition(entry.id)}>撤销这次添加</button>:
                  <small>这段内容已变动，请在原文核对。</small>}
              </div>}
              <ChatMarkdown text={renderedNoteBody} note links={note.additions?.flatMap(e=>e.source.links||[])} open={onOpenSource}/>
            </article>
          ):<p className="desktop-muted">正在读取笔记…</p>
        ):source.asset_id?(
          image?<article className="desktop-image-preview"><img src={'/api/files/'+source.asset_id+'/image'} alt={source.name||'学习资料'}/></article>:
          pdf?<CoursePdf userKey={userKey} onTool={setInkMode} onRegion={(at,selection)=>{
             if(!selection){if(at===page)onChange({...source,page});return}
             remember();setCompanionOpen(false);setError('');
             if(at!==page)onChange({...source,page:at});
             onAsk({...source,page:at,name:material?.name||source.name},undefined,undefined,selection)
           }} target={target} onPosition={onPosition} onTargetReady={onTargetReady} onAskSelection={ask} onSaveSelection={savePassage} onCrop={crop=>{setCompanionOpen(false);onCrop(crop)}} onFailure={slides?()=>setTextMode(true):undefined} onReady={setRenderedPage} asset={source.asset_id} page={page} onPage={p=>onChange({...source,page:p})}/>:
          material?.page===page?<article className="desktop-paper"><h1>{material.name}</h1><ChatMarkdown text={(textMode?material.text?.replace(/\n/g,'  \n'):material.text)||'本页没有可读取的文字。'} note/></article>:
          <div className="desktop-empty">{error?<a href={'/api/files/'+source.asset_id} download>下载原文件</a>:'正在打开资料…'}</div>
        ):null}
      </div>

      {/* Right Side-by-Side Companion Note Pane (Study PDF + Write Course Note Simultaneously!) */}
      {companionOpen&&(pdf||textMode)&&!source.note_id&&<CompanionNote user={userKey} source={source} notes={relatedNotes}
        request={request} onSaved={onSaved} close={()=>setCompanionOpen(false)}/>}
    </div>

    {history&&<DesktopDialog title="笔记历史版本" close={()=>{setHistory(null);setOld(null)}}>{!history.length?<p className="desktop-muted">暂无历史版本。下次保存修改后，可以在这里预览并恢复上一版。</p>:history.map(h=><div className="desktop-row" key={h.revision}><div className="desktop-row-main"><strong>{h.title}</strong><small>{new Date(h.created).toLocaleString('zh-CN')}</small></div><button onClick={()=>void run(async()=>setOld(await request(`workspace/notes/${source.note_id}/history/${h.revision}`)))}>预览</button></div>)}{old&&<><div className="desktop-history-preview"><ChatMarkdown text={old.content}/></div><button className="desktop-primary" disabled={busy} onClick={()=>void run(async()=>{const n=await request('workspace/notes/'+source.note_id+'/restore',jsonBody({revision:old.revision,expected_revision:note?.revision}));setNote(n);setTitle(n.title);setContent(n.content);setEditing(false);removeDraft();setHistory(null);setOld(null);onSaved()})}>恢复此版本</button></>}</DesktopDialog>}
    {mark.editor}
  </section>;
}
