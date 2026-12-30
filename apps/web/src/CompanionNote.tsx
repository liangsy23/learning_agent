import {useEffect,useRef,useState} from 'react';
import {type Api,jsonBody} from './CalmApp';
import type {Note} from './desktopData';
import type {StudySource} from './StudyWorkspace';
import {SelectionEdit} from './SelectionEdit';
import ChatMarkdown from './ChatMarkdown';

type Props={user:string;source:StudySource;notes:Note[];request:Api;onSaved:()=>void;close:()=>void};
type Draft={title:string;content:string;revision:number;id:string;origin?:StudySource};

function read(key:string){
  try{return sessionStorage.getItem(key)}catch{return null}
}

export function CompanionNote(props:Props){
  const {user,source,notes}=props;
  const key='alan.companion:'+user+':'+source.asset_id;
  const [id,setId]=useState(()=>read(key)||notes.find(n=>n.source.asset_id===source.asset_id)?.id||'new');
  function choose(next:string){
    setId(next);
    try{sessionStorage.setItem(key,next)}catch{ /* Selecting still works without storage. */ }
  }
  // Switching notes unmounts both the editor and its pending read.
  return <Editor key={id} {...props} id={id} choose={choose}
    draftKey={id==='new'?key+':new':'alan.companion.draft:'+user+':'+id}/>;
}

function Editor({id,choose,source,notes,request,close,onSaved,draftKey}:Props & {
  id:string;choose:(id:string)=>void;draftKey:string
}){
  const create=id==='new', page=source.page||1;
  const [preview,setPreview]=useState(false);
  const editor=useRef<HTMLTextAreaElement>(null);
  const [base,setBase]=useState<Draft|null>(()=>create?{
    title:(source.name||'课件').replace(/\.[^.]+$/,'').slice(0,190)+' · 伴读笔记',
    content:'',revision:0,id:crypto.randomUUID(),
    origin:{course_id:source.course_id,asset_id:source.asset_id,page,
      recording_id:source.recording_id,segment:source.segment,link_id:source.link_id}
  }:null);
  const [draft,setDraft]=useState<Draft|null>(()=>{
    try{
      const d=JSON.parse(read(draftKey)||'null');
      return d&&(create||d.id===id)&&typeof d.title==='string'&&typeof d.content==='string'&&
        typeof d.id==='string'&&Number.isInteger(d.revision)?d:null;
    }catch{return null}
  });
  const [retry,setRetry]=useState(0),[saving,setSaving]=useState(false);
  const [error,setError]=useState(''),[status,setStatus]=useState('');
  const [localError,setLocalError]=useState(false),[mismatch,setMismatch]=useState(false);
  const copyId=useRef('');
  const value=draft||base, conflict=!!(draft&&base&&draft.revision!==base.revision);
  const disabled=!base||saving;
  useEffect(()=>{
    if(create)return;
    const c=new AbortController();
    setError('');
    void request('workspace/notes/'+encodeURIComponent(id),{signal:c.signal}).then((n:Note)=>{
      if(c.signal.aborted)return;
      if(n.id!==id||!Number.isInteger(n.revision))throw Error('笔记不匹配，请重新加载。');
      setBase({id,title:n.title,content:n.content||'',revision:n.revision});
    }).catch(e=>{if(!c.signal.aborted)setError(e.message||'加载失败，请重试。')});
    return ()=>c.abort();
  },[create,id,request,retry]);
  useEffect(()=>{
    if(!draft)return;
    const warn=(event:BeforeUnloadEvent)=>{event.preventDefault();event.returnValue=''};
    window.addEventListener('beforeunload',warn);
    return ()=>window.removeEventListener('beforeunload',warn);
  },[!!draft]);
  function update(next:Draft|null){
    setDraft(next);setStatus('');setError('');
    if(!next){setMismatch(false);copyId.current='';}
    try{
      if(next)sessionStorage.setItem(draftKey,JSON.stringify(next));
      else sessionStorage.removeItem(draftKey);
      setLocalError(false);
    }catch{setLocalError(true)}
  }
  function canLeave(){
    return !saving&&(!draft||!localError||confirm('浏览器无法暂存当前草稿，确定放弃吗？'));
  }
  async function save(copy=false){
    if(disabled||!value?.title.trim()||(!copy&&conflict)||(!create&&base.id!==id))return;
    setSaving(true);setError('');setStatus('');
    const fresh=create||copy;
    const target=copy?(copyId.current ||= crypto.randomUUID()):value.id;
    const title=copy?value.title.slice(0,190)+' · 草稿副本':value.title.trim();
    try{
      const result:Note=await request(fresh?'workspace/notes':'workspace/notes/'+id,jsonBody({
        ...(fresh?{id:target,source:value.origin||{course_id:source.course_id,asset_id:source.asset_id,page}}:{revision:base.revision}),
        title,content:value.content
      },fresh?'POST':'PUT'));
      if(result.id!==target||result.content!==value.content||result.title!==title){
        setMismatch(true);copyId.current='';
        throw Error('服务端内容与当前草稿不一致，已保留草稿，请另存副本。');
      }
      update(null);setBase({id:target,title,content:value.content,revision:result.revision});
      setStatus('已保存');choose(target);onSaved();
    }catch(e){
      if((e as {status?:number}).status===409&&!fresh){setBase(null);setRetry(n=>n+1)}
      setError((e as Error).message||'未确认保存，请重试。');
    }finally{setSaving(false)}
  }
  function cite(){
    const el=editor.current;
    if(!el||!value||disabled)return;
    const label=(source.name||'课件').replace(/[\\[\]\r\n]/g,' ');
    const quote='\n- [引用 '+label+' · 第 '+page+' 页](/workspace?asset='+encodeURIComponent(source.asset_id!)+'&page='+page+') ';
    const pos=el.selectionEnd;
    if(value.content.length+quote.length>64000){setError('正文已达长度上限，请先精简。');return}
    update({...value,content:value.content.slice(0,pos)+quote+value.content.slice(pos)});
    requestAnimationFrame(()=>{el.focus();el.setSelectionRange(pos+quote.length,pos+quote.length)});
  }
  return <aside className="companion-note-pane" aria-label="伴读笔记">
    <div className="companion-note-head"><strong>伴读笔记{create&&value?.origin?.page?' · 出处第 '+value.origin.page+' 页':''}</strong>
      <div className="desktop-actions">
        <button type="button" className="desktop-link" disabled={disabled||preview} onClick={cite}>＋ 引用第 {page} 页</button>
        <button type="button" disabled={saving} onClick={()=>{if(canLeave())close()}} aria-label="关闭伴读笔记">×</button>
      </div>
    </div>
    <div className="companion-note-picker">
      <select aria-label="选择伴读笔记" value={id} disabled={saving} onChange={e=>{if(canLeave())choose(e.target.value)}}>
        <option value="new">＋ 新建本课伴读笔记</option>
        {!create&&!notes.some(n=>n.id===id)&&<option value={id}>{base?.title||'上次的笔记'}</option>}
        {notes.map(n=><option key={n.id} value={n.id}>{n.title}</option>)}
      </select>
      <button type="button" className="desktop-outline" aria-pressed={preview} disabled={disabled}
        onClick={()=>setPreview(!preview)}>{preview?'编辑':'预览'}</button>
    </div>
    {error&&<p role="alert" className="desktop-error">{error} {!base&&<button onClick={()=>setRetry(n=>n+1)}>重新加载</button>}</p>}
    {localError&&<p role="alert">无法在本标签页暂存，请先保存再切换。</p>}
    {conflict&&<p role="alert">已有新版本。请另存草稿或放弃草稿查看最新版。</p>}
    <input className="companion-note-title" aria-label="伴读笔记标题" disabled={disabled||preview} maxLength={200}
      value={value?.title||''} onChange={e=>update({...value!,title:e.target.value})} placeholder="笔记标题"/>
    {preview&&<article className="companion-preview" aria-label="伴读笔记预览"><ChatMarkdown note text={value?.content||'还没有正文'}/></article>}
    <textarea hidden={preview} ref={editor} className="companion-note-body" aria-label="伴读笔记正文" disabled={disabled}
      maxLength={64000} value={value?.content||''} onChange={e=>update({...value!,content:e.target.value})}
      placeholder="记下本页要点，或引用当前页…"/>
    <div hidden={preview}>{value&&<SelectionEdit editor={editor} request={request} text={value.content} disabled={disabled||conflict||preview}
      change={content=>update({...value,content})}/>}</div>
    <div className="companion-note-foot">
      <small role="status">{!base?(error?'读取失败':'正在读取…'):status||(draft?'未保存':create?'新建笔记':'已同步')}</small>
      {draft&&base&&<button disabled={saving} onClick={()=>{if(confirm('放弃当前草稿？'))update(null)}}>放弃草稿</button>}
      <button className="desktop-primary" disabled={disabled||!value?.title.trim()||(!create&&!draft)} onClick={()=>void save(conflict||mismatch)}>
        {saving?'保存中…':conflict||mismatch?'另存副本':'保存笔记'}
      </button>
    </div>
  </aside>;
}
