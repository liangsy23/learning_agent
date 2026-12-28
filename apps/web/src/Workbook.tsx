import type {CourseAsset} from './CourseFiles';
import type {StudySource} from './StudyWorkspace';
import {type Recording,type Lesson,when,clock} from './desktopData';
import ChatMarkdown from './ChatMarkdown';
import {type Api,jsonBody} from './CalmApp';
import {DesktopDialog} from './DesktopDialog';
import {CalmIcon} from './CalmIcon';
import {useEffect,useRef,useState} from 'react';

// One mounted editor preserves the current page, undo stack and unsent
// question when the student opens a source or the main conversation.
type Props={
  request:Api;user:string;visible:boolean;onWriting:(writing:boolean)=>void;
  binding:boolean;close:()=>void;assets:CourseAsset[];lessons:Lesson[];recordings:Recording[];
  open:(s:StudySource,history?:boolean)=>void;
};
type Check={id:string;created:string;text:string;sources:StudySource[]};
const time=(ms=0)=>Math.floor(ms/60000)+':'+String(Math.floor(ms/1000)%60).padStart(2,'0');
export function Workbook({user,request,visible,onWriting,binding,close,assets,lessons,recordings,open}:Props){
  const [current,setCurrent]=useState<{id:string;sources:StudySource[]}>();
  const [archive,setArchive]=useState(false),[selectedCheck,setSelectedCheck]=useState('');
  const [version,refresh]=useState(0);
  const [checks,setChecks]=useState<Check[]>(),[failure,setFailure]=useState('');
  const [review,setReview]=useState<{key:string;answer?:string;error?:string}>();
  const reviewKey=JSON.stringify([current?.id,current?.sources]);
  const result=reviewKey===review?.key?review:undefined;
  const checking=!!result&&!result.answer&&!result.error;
  async function compare(){
    if(!current||checking)return;
    const key=reviewKey;
    setReview({key});
    try{
      const body=jsonBody({
        book_id:current.id,sources:current.sources,mode:'ask',images:[],
        prompt:'结合每一条作业依据，核对这一次作业与原题的差异、实际要求、条件和仍缺的信息。按来源编号标明出处。'
      });
      const headers=new Headers(body.headers);
      headers.set('X-Alan-Account-Scope',scope);
      const reply=await request('workbook/ask',{...body,headers});
      if(!reply?.text)throw Error('暂未收到核对结果，请稍后重试。');
      setReview(old=>old?.key===key?{key,answer:reply.text}:old);
      refresh(n=>n+1);
    }catch(e){setReview(old=>old?.key===key?{key,error:(e as Error).message||'暂时无法核对，请稍后重试。'}:old)}
  }
  const [selected,setSelected]=useState(''),[page,setPage]=useState('1'),[segment,setSegment]=useState(0);
  const recording=recordings.find(r=>r.id===selected);
  const asset=assets.find(a=>a.id===selected);
  const lesson=(r?:Recording)=>lessons.find(l=>l.id===r?.lesson_id);
  function label(s:StudySource){
    if(s.recording_id){
      const r=recordings.find(r=>r.id===s.recording_id);
      return r?(lesson(r)?.course||'课堂原声')+' · '+time(s.start_ms):'原声已不可用';
    }
    const a=assets.find(a=>a.id===s.asset_id);
    return (a?.name||s.name||'资料')+' · 第 '+(s.page||1)+' 页'+(a?'':' · 已不可用');
  }
  function sourceButton(s:StudySource,i:number,history=false){
    const missing=!assets.some(a=>a.id===s.asset_id)&&!recordings.some(r=>r.id===s.recording_id);
    return <button disabled={missing} onClick={()=>open(s,history)}>
      <CalmIcon name={s.recording_id?'mic':'file'}/>{i+1} · {label(s)}
    </button>;
  }
  function update(sources:StudySource[]){
    frame.current?.contentWindow?.postMessage({type:'book-set-sources',id:current?.id,sources},location.origin);
  }
  function bind(){
    const value:StudySource|undefined=recording?
      {recording_id:recording.id,course_id:lesson(recording)?.course_id,segment:recording.segments?.length?segment:undefined,start_ms:recording.segments?.[segment]?.start_ms||0}:
      asset?{asset_id:asset.id,name:asset.name,page:Number(page),course_id:asset.course_id||undefined}:undefined;
    if(!current||!value)return;
    update([...current.sources.filter(s=>s.asset_id!==value.asset_id||s.recording_id!==value.recording_id||
      s.page!==value.page||s.start_ms!==value.start_ms),value]);
    setSelected('');
  }
  const [scope,setScope]=useState('');
  const frame=useRef<HTMLIFrameElement>(null);
  const writingCallback=useRef(onWriting);writingCallback.current=onWriting;
  useEffect(()=>{
    let active=true;
    void crypto.subtle.digest('SHA-256',new TextEncoder().encode(user)).then(hash=>{
      if(active)setScope(Array.from(new Uint8Array(hash),x=>x.toString(16).padStart(2,'0')).join(''));
    });
    const receive=(event:MessageEvent)=>{
      if(event.source!==frame.current?.contentWindow||event.origin!==location.origin)return;
      if(event.data?.type==='book-sources'){setCurrent(event.data);return;}
      if(event.data?.type!=='workbook-view')return;
      setCurrent(undefined);setReview(undefined);setSelected('');
      setArchive(false);setSelectedCheck('');setChecks(undefined);
      writingCallback.current(event.data.view==='write');
    };
    window.addEventListener('message',receive);
    return()=>{active=false;window.removeEventListener('message',receive)};
  },[user]);
  useEffect(()=>{
    if(binding)frame.current?.contentWindow?.postMessage({type:'book-get-sources'},location.origin);
  },[binding]);
  useEffect(()=>{
    if(!archive||!binding||!current?.id||!scope)return;
    const controller=new AbortController(),signal=controller.signal;
    setFailure('');
    void request('workbook/requirements/'+encodeURIComponent(current.id),{
      signal,headers:{'X-Alan-Account-Scope':scope}
    }).then(items=>{
      if(!signal.aborted)setChecks(Array.isArray(items)?items:[]);
    }).catch(()=>{
      if(!signal.aborted)setFailure('暂时读不到历次核对。');
    });
    return()=>controller.abort();
  },[scope,archive,binding,current?.id,version,request]);
  if(!scope)return null;
  return <><iframe title="阿蓝作业本" ref={frame} hidden={!visible} className="workspace-workbook"
    data-alan-scope={scope} src={'/report/workbook/index.html?embedded=1&scope='+scope}/>
    {binding&&visible&&<DesktopDialog title="作业依据" close={close}>
      <div className="book-sources">
        {current?.sources.map((s,i)=><div className="book-source" key={i}>
          {sourceButton(s,i)}
          <button aria-label={'移除关联 '+label(s)} onClick={()=>update(current.sources.filter((_,j)=>i!==j))}>×</button>
        </div>)}
        {!current?.sources.length&&<p className="desktop-muted">把老师改题的原话、课件原页或本组记录关联到这本作业。打开原件后，可以回到刚写的那一笔。</p>}
        {!!current?.sources.length&&<section className="book-evidence">
          <button className="desktop-outline" onClick={()=>void compare()} disabled={checking}>{checking?'正在核对…':'核对本次作业要求'}</button>
          {result?.error&&<p role="alert">{result.error}</p>}
          {result?.answer&&<ChatMarkdown text={result.answer}/>}
        </section>}
        {current&&<details className="book-evidence book-history" open={archive} onToggle={e=>setArchive(e.currentTarget.open)}>
          <summary>历次核对</summary>
          {failure?<p role="alert">{failure} <button className="desktop-link" onClick={()=>refresh(n=>n+1)}>重试</button></p>:
            !checks?<p role="status">正在读取…</p>:!checks.length?<p className="desktop-muted">这本作业还没有核对记录。</p>:
            checks.map(row=><section key={row.id}>
              <button aria-expanded={selectedCheck===row.id} onClick={()=>setSelectedCheck(id=>id===row.id?'':row.id)}>
                {new Date(row.created).toLocaleString('zh-CN')} · {row.sources.length} 条依据
              </button>
              {selectedCheck===row.id&&<>
                {row.sources.map((s,i)=><div className="book-source" key={i}>{sourceButton(s,i,true)}</div>)}
                <ChatMarkdown text={row.text}/>
              </>}
            </section>)}
        </details>}
        <label>关联原件<select value={selected} onChange={e=>{setSelected(e.target.value);setSegment(0);setPage('1')}}>
          <option value="">选择课堂原声或资料</option>
          <optgroup label="课堂原声">{recordings.filter(r=>r.status!=='uploading').map(r=>{
            const l=lesson(r);
            return <option key={r.id} value={r.id}>{l?l.course+' · '+when(l.starts)+' '+clock(l.starts):'课堂录音 '+r.id.slice(0,6)}</option>;
          })}</optgroup>
          <optgroup label="资料">{assets.map(a=><option value={a.id} key={a.id}>{a.course&&a.course+' · '}{a.name}</option>)}</optgroup>
        </select></label>
        {recording&&!!recording.segments?.length&&<label>老师的原话<select value={segment} onChange={e=>setSegment(Number(e.target.value))}>
          {recording.segments.map((s,i)=><option key={i} value={i}>{time(s.start_ms)} · {s.text.slice(0,80)}</option>)}
        </select></label>}
        {asset&&<label>课件页码<input type="number" min={1} value={page} onChange={e=>setPage(e.target.value)}/></label>}
        <button className="desktop-primary" disabled={!current||!selected||!Number.isInteger(Number(page))||Number(page)<1} onClick={bind}>关联到本作业</button>
      </div>
    </DesktopDialog>}
  </>;
}
