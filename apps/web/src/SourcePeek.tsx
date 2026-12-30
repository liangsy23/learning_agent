import {useEffect,useRef,useState} from 'react';
import type {Api} from './CalmApp';
import ChatMarkdown from './ChatMarkdown';
import type {Recording} from './desktopData';
import type {AgentMessage} from './AgentClient';
import {CoursePdf} from './CoursePdf';
import type {StudySource} from './StudyWorkspace';
import {CalmIcon} from './CalmIcon';

// A temporary reading surface keeps the live conversation, its draft and
// the material selected for the next question untouched.
export function SourcePeek({source,close,study,request,origin,recording}:{
  origin:string;recording?:Recording;
  request:Api;
  source:StudySource;close:()=>void;study:(s:StudySource)=>void
}){
  const dialog=useRef<HTMLDialogElement>(null);
  const [page,setPage]=useState(source.page||1);
  const [target,setTarget]=useState(()=>({key:crypto.randomUUID(),page,selection:source.selection}));
  const [failed,fail]=useState(false);
  const back=useRef(close);
  back.current=close;
  useEffect(()=>{
    const el=dialog.current!;
    el.showModal();
    function key(e:MessageEvent){
      if(e.origin===location.origin&&e.source===el.querySelector('iframe')?.contentWindow&&
        e.data?.type==='course-escape')back.current();
    }
    window.addEventListener('message',key);
    return ()=>{el.close();window.removeEventListener('message',key)};
  },[]);
  function jump(){
    setPage(source.page||1);
    setTarget({key:crypto.randomUUID(),page:source.page||1,selection:source.selection});
  }
  return <dialog ref={dialog} className="source-peek" aria-label="查看原文"
    onCancel={e=>{e.preventDefault();close()}} onClick={e=>{
      if(e.target===dialog.current&&e.clientX<dialog.current.getBoundingClientRect().left)close()
    }}>
    <div className="peek-header">
      <button type="button" className="peek-back" onClick={close} aria-label={`返回${origin}`}><CalmIcon name="back"/>返回{origin}</button>
      <strong title={source.name}>{source.message_id?"当时的提问":source.recording_id?"课堂原话":source.note_id?"个人笔记":source.name}</strong>
      {source.asset_id&&!source.note_id&&page!==source.page&&<button type="button" onClick={jump}>回到第 {source.page} 页</button>}
      {!source.message_id&&<button type="button" aria-label={source.note_id?"打开笔记":"在学习中打开"} onClick={()=>study(source.note_id||source.recording_id?source:{...source,page,selection:page===source.page?source.selection:undefined})}>{source.note_id?"打开笔记":source.recording_id?"完整课堂":"去学习"}</button>}
    </div>
    {source.message_id?<PeekConversation request={request} source={source}/>:source.recording_id?
      <PeekRecording source={source} recording={recording}/>:source.note_id?<PeekNote request={request} source={source}/>:failed?<div className="peek-error">这次没能打开原页。<button onClick={close}>返回查看摘录</button></div>:
      <CoursePdf asset={source.asset_id!} page={page} target={target} onPage={setPage} onFailure={()=>fail(true)}/>}
  </dialog>;
}

function PeekNote({source,request}:{source:StudySource;request:Api}){
  const [note,setNote]=useState<{title:string;content:string;revision:number}>();
  const [failed,fail]=useState(false);
  useEffect(()=>{
    const controller=new AbortController()
    void request('workspace/notes/'+source.note_id,{signal:controller.signal}).then(setNote)
      .catch(()=>{if(!controller.signal.aborted)fail(true)})
    return ()=>controller.abort()
  },[source.note_id,request])
  return <article className="peek-note">
    {note?<><h2>{note.title}</h2>
      {source.note_revision!=null&&note.revision!==source.note_revision&&<p role="status">这篇笔记之后有过改动，当前显示最新内容。</p>}
      <ChatMarkdown text={note.content} note/></>:failed?'暂时不能读取这篇笔记。':'正在打开原笔记…'}
  </article>
}

type Pair=NonNullable<AgentMessage['data']['comparison']>
export function ComparisonSources({item,run,open}:{item:Pair;run?:string;open:(s:StudySource)=>void}){
  const {asset_id,page,course_id,name,selection,rotation}=item
  const note={note_id:item.note_id,note_revision:item.revision,name:item.title,preview:true}
  const pdf={asset_id,page,course_id,name,selection,rotation,preview:true}
  return <div className="comparison-sources" aria-label="核对原始资料">
    <Original label={item.old_course||'个人笔记'} title={item.title} caption={item.old_label}
      image={item.image_id?`/api/files/${item.image_id}/image`:undefined} open={()=>open(note)}/>
    {asset_id&&<Original label={item.course||'当前课件'} title={name} caption={item.new_label}
      image={run&&/\.pdf$/i.test(name||'')?`/api/agent/runs/${run}/pages/0/preview`:undefined}
      open={()=>open(pdf)}/>}
  </div>
}

function Original({label,title,image,caption,open}:{label:string;title?:string;image?:string;caption?:string;open:()=>void}){
  const [failed,fail]=useState(false)
  return <button type="button" title={title} onClick={open} aria-label={`打开${label} · ${title}`}>
    <span>{label}<CalmIcon name="forward"/></span>
    {image&&!failed?<img src={image} loading="lazy" alt={title} onError={()=>fail(true)}/>:<b>{title}</b>}
    {!!caption&&<small>{caption}</small>}
  </button>
}

function PeekConversation({source,request}:{source:StudySource;request:Api}){
  const [messages,setMessages]=useState<AgentMessage[]>()
  useEffect(()=>{
    const stop=new AbortController()
    void request(`agent/conversations/${source.conversation_id}/messages/${source.message_id}/context`,{signal:stop.signal}).then((res:{messages:AgentMessage[]})=>{
      const index=res.messages.findIndex(m=>m.id===source.message_id)
      setMessages(index<0?[]:res.messages.slice(Math.max(index-1,0),index+4))
    }).catch(()=>{if(!stop.signal.aborted)setMessages([])})
    return ()=>stop.abort()
  },[source.message_id,source.conversation_id,request])
  const anchor=useRef<HTMLElement>(null)
  useEffect(()=>{anchor.current?.scrollIntoView({block:'start'})},[messages])
  return <article className="peek-note peek-context">{!messages?<p role="status">查找当时的对话…</p>:
    !messages.length?<p role="alert">这段对话已移除，或当前无法读取。</p>:messages.map(m=>
    <section key={m.id} data-focus={m.id===source.message_id} ref={m.id===source.message_id?anchor:undefined}>
      <small>{m.role==='user'?'我':'阿蓝'}</small>
      <ChatMarkdown text={m.text||'这条记录没有文字。'}/>
    </section>)}</article>
}

function PeekRecording({source,recording}:{source:StudySource;recording?:Recording}){
  const list=recording?.segments||[]
  const index=source.segment??Math.max(0,list.findLastIndex(s=>s.start_ms<=(source.start_ms||0)))
  const start=source.play_ms??source.start_ms??list[index]?.start_ms??0
  const end=useRef(source.end_ms)
  const player=useRef<HTMLAudioElement>(null)
  const [missing,mark]=useState(false)
  const canPlay=recording&&!recording.audio_released&&recording.audio_available!==false&&!missing
  const play=(ms:number)=>{
    if(!player.current)return
    end.current=ms===start?source.end_ms:undefined
    player.current.currentTime=ms/1000
    void player.current.play().catch(()=>{}) // The native controls remain available when autoplay is blocked.
  }
  return <article className="peek-note peek-context">
    <div className="peek-player">{canPlay?<audio ref={player} aria-label="回听原声" controls preload="metadata"
        src={`/api/classroom/recordings/${recording.id}/audio`} onLoadedMetadata={()=>play(start)}
         onTimeUpdate={e=>{
           const audio=e.currentTarget
           if(end.current&&audio.currentTime*1000>=end.current){
             end.current=undefined;audio.pause()
           }
         }} onError={()=>mark(true)}/>:<p role="status">{recording?.audio_released?'原声已清理，保留课堂转写。':'暂时无法播放这段原声。'}</p>}
      {canPlay&&source.end_ms&&<button className="evidence-link" onClick={()=>play(start)}>重听这段</button>}
      <small>课堂转写可能有误{canPlay?'，点时间回听核对。':'。'}</small></div>
    {source.quote&&<section data-focus="true"><p>{source.quote}</p></section>}
    {!list.length&&<p>暂时无法读取这段转写。</p>}
    {list.slice(Math.max(index-2,0),index+6).map(s=>{
      const sec=Math.floor(s.start_ms/1000)
      return <section key={s.start_ms} data-focus={s===list[index]}>
        <button type="button" className="evidence-link" disabled={!canPlay} onClick={()=>play(s.start_ms)}>
          {sec>=3600?Math.floor(sec/3600)+':':''}{String(Math.floor(sec/60)%60).padStart(2,'0')}:{String(sec%60).padStart(2,'0')}</button>
        <p>{s.text}</p>
      </section>})}</article>
}
