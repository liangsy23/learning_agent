import {useEffect,useLayoutEffect,useRef,useState} from 'react';
import {type Api,jsonBody} from './CalmApp';
import type {Crop} from './CoursePdf';
import type {StudySource} from './StudyWorkspace';
import ChatMarkdown from './ChatMarkdown';
import {Corrections,HelpSelect,advice,type Level,workspaceApi,WorkspaceError} from './StudyControls';
import './VisualStudy.css';

type Receipt={checked?:boolean;verdict?:string;used_corrections?:boolean;answer:string;model:string;seconds:number;input?:number;output?:number;reasoning?:number};
type Turn=Receipt&{question:string;level:string;attempt:boolean};
type Entry={at:number;kind:string;text:string};
export type Snapshot=Crop&{asset:string;turns:Turn[];id:string;draft?:string;thought?:string;level?:string;events?:Entry[];revision?:number;updated?:number};
export const snapshotKey=(user:string)=>'alan-last-crop:'+user;
export function latest(user:string):Snapshot|null{
  try {
    const value=JSON.parse(localStorage.getItem(snapshotKey(user))||'null');
    return value?.image?.startsWith('data:image/png;base64,')&&Array.isArray(value.turns)?value:null;
  }catch{return null}
}
const levels=['检查思路','指出疑点','只给提示','补一步','完整讲解'];
export function VisualStudy({snapshot,user,request,close,review,update,note,learn,reference}:{
  reference?:()=>void;snapshot:Snapshot;user:string;request:Api;close:()=>void;review:()=>void;update:(s:Snapshot)=>void;
  note:(text:string,source:StudySource)=>void;learn:()=>void;
}){
  const pref='alan-help:'+user;
  const [level,setLevel]=useState(()=>{if(snapshot.level)return snapshot.level;try{const v=localStorage.getItem(pref);if(v&&levels.includes(v))return v}catch{}return levels[2]});
  const [provider,setProvider]=useState<{model:string;local:boolean}>();
  const [tab,setTab]=useState('伴读'),[thought,think]=useState(snapshot.thought||''),[status,notify]=useState('');
  const [draft,setDraft]=useState(snapshot.draft||''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const log=useRef<HTMLDivElement>(null);
  const {page,asset,image,turns,events=[]}=snapshot;
  const wholePage=snapshot.selection?.tool==='rect'&&
    JSON.stringify(snapshot.selection.points)==='[[0,0],[1,1]]';
  const area=wholePage?'整页':'选区';
  const stamp=(kind:string,text:string):Entry=>({at:Date.now(),kind,text});
  const [conflict,setConflict]=useState(false);
  const [visionWarning,setVisionWarning]=useState('');
  const [storageWarning,warn]=useState('');
  const active=useRef(false);
  const pending=useRef<Snapshot|null>(null);
  const saving=useRef<number|undefined>(undefined);
  function store(next:Snapshot){
    window.clearTimeout(saving.current);
    pending.current=null;
    update(next);
    try{
      localStorage.setItem(snapshotKey(user),JSON.stringify(next));
      warn('');
    }catch{warn('本机空间不足，请以最后一次成功同步的版本为准。')}
  }
  function persist(changes:Partial<Snapshot>){
    if(!active.current)return;
    if(!changes.revision)notify('');
    store({...snapshot,draft,thought,level,...changes});
  }
  // Flush only this editor's pending input before the next selection mounts.
  // A delayed reply from a closed editor must never replace the current draft.
  useLayoutEffect(()=>{
    active.current=true;
    persist({});
    const flush=()=>{if(pending.current)store(pending.current)};
    window.addEventListener('pagehide',flush);
    return ()=>{
      active.current=false;
      window.removeEventListener('pagehide',flush);
      flush();
      window.clearTimeout(saving.current);
    };
  },[user,snapshot.id]);
  function input(changes:Partial<Pick<Snapshot,'thought'|'draft'>>){
    notify('');
    if(changes.draft!==undefined)setDraft(changes.draft);
    if(changes.thought!==undefined)think(changes.thought);
    pending.current={...snapshot,draft,thought,level,...changes};
    window.clearTimeout(saving.current);
    saving.current=window.setTimeout(()=>{
      if(active.current&&pending.current)store(pending.current);
    },350);
  }
  function record(){
    if(!thought.trim())return;
    const kind=events.some(e=>e.kind==='最初思路'||e.kind==='收到帮助')?'订正与理由':'最初思路';
    persist({events:[...events,stamp(kind,thought.trim())],thought:''});think('');notify('已记下'+kind);
  }
  async function sync(copy=false){
    setBusy(true);setError('');notify('');
    try{
      const id=copy?crypto.randomUUID():snapshot.id;
      const {strokes}=snapshot;
      if(!Array.isArray(strokes)){
        setError('这是早期版本的选区，缺少对应笔迹。请重新圈选后同步。');
        return;
      }
      const receipt=await workspaceApi('checkpoints/'+id,{
        revision:copy?0:snapshot.revision||0,asset,page,image,selection:snapshot.selection,strokes,
        events,turns,level,draft,thought
      },'PUT');
      if(!active.current)return;
      persist({...receipt,id});setConflict(false);notify('已同步 · 版本 '+receipt.revision+' · '+strokes.length+' 笔');
    }catch(e){
      setConflict(e instanceof WorkspaceError&&e.status===409);
      setError((e as Error).message);
    }
    finally{setBusy(false)}
  }
  const last=turns.at(-1);
  const trying=last?.level==='无提示变式';
  useEffect(()=>{
    const c=new AbortController();
    request('workspace/vision',{signal:c.signal}).then(setProvider).catch(e=>{
      if(!c.signal.aborted)setVisionWarning(e.message||'识图服务连接失败。');
    });
    return ()=>c.abort();
  },[]);
  useEffect(()=>{if(log.current&&tab==='伴读')log.current.scrollTop=last&&!trying?log.current.scrollHeight:0},[last,tab]);
  async function send(variant=false){
    const question=variant?'请根据图中知识点换一个条件，出一道我能独立完成的变式题。只给完整题目，不提供解题步骤、答案或提示。':draft.trim();
    if(busy||!provider||!question||(trying&&!thought.trim()))return;
    const mode=variant?'只给提示':trying?'检查思路':level;
    setBusy(true);setError('');notify('');
    const before=[...events];
    if(thought.trim()&&!trying)before.push(stamp(!events.length?'最初思路':'订正与理由',thought.trim()));
    before.push(stamp(trying?'独立作答':variant?'请求新题':'寻求帮助',trying?question+'\n理由：'+thought:mode+' · '+question));
    try{
      const original=variant?turns.slice().reverse().find(t=>t.checked&&!t.attempt)?.answer:'';
      const previous=variant?original?.slice(0,2400)||'':trying?last.answer.slice(-2400):last&&!last.used_corrections?('上次提问：'+last.question+'\n答复：'+last.answer).slice(-2400):'';
      const reply:Receipt=await request('workspace/materials/'+asset+'/visual-question',jsonBody({
        image,page,level:mode,previous,purpose:variant?'variant':trying?'attempt':'ask',question:trying?'理由：'+thought.slice(0,450)+'\n我的最终答案：'+question.slice(0,950):question
      },'POST'));
      if(!active.current)return;
      const turn={...reply,question:trying?question+'\n理由：'+thought:question,level:variant?'无提示变式':mode,attempt:trying};
      const label=trying?'复测 · '+(reply.verdict||'待核对'):variant?'无提示变式':'收到帮助';
      before.push(stamp(label,(variant||trying?'':mode+' · ')+reply.answer));
      persist({turns:[...turns,turn],events:before,thought:'',draft:''});
      setDraft('');think('');
    }catch(e){setError((e as Error).message)}
    finally{setBusy(false)}
  }
  return <section className="ink-chat" aria-label="圈选伴读">
    <header><strong>阿蓝伴读</strong><span>第 {page} 页 · {area}</span><button onClick={close}>返回整页</button></header>
    <nav className="ink-tabs">
      {(trying?['伴读']:['伴读','过程','核对']).map(x=><button key={x} aria-pressed={tab===x} onClick={()=>setTab(x)}>{x}</button>)}
      <button disabled={busy} title="保存整页笔迹、选区、问答与草稿到学习账号" onClick={()=>void sync()}>同步现场</button>
    </nav>
    {storageWarning&&<div role="alert" className="ink-storage">{storageWarning}</div>}
    {status&&<div className="sync-status" role="status" style={{padding:'0 15px'}}>{status}</div>}
    <div ref={log} className="ink-log" aria-live="polite">
    {trying?<div className="challenge"><strong>独立验证 · 暂时收起伴读提示</strong>
      <ChatMarkdown text={last.answer}/><small>请写下自己的理由，再提交最终答案。退出后可恢复。</small></div>:
      tab==='过程'?<div className="study-trace">
        <strong>学习过程 · 已求助 {events.filter(e=>e.kind==='收到帮助').length} 次</strong>
        <p>保留原答、订正和每次求助的先后顺序。</p>
        <img alt="原始手写依据" src={image}/>
        {events.map((e,i)=><article key={i} className={e.kind==='复测 · 数值通过'?'step-result':''}>
          <strong>{new Date(e.at).toLocaleTimeString()}　{e.kind}</strong><ChatMarkdown text={e.text}/>
        </article>)}
        {!!events.length&&<button onClick={()=>note(events.map(e=>'**'+e.kind+'**　'+new Date(e.at).toLocaleString()+'\n\n'+e.text).join('\n\n'),{asset_id:asset,page})}>整理为过程笔记</button>}
      </div>:tab==='核对'?<>
        <img alt="原始手写依据" src={image}/>
        <Corrections source="page" id={asset} position={page} basis={last?.answer}
          onSave={fix=>{persist({events:[...events,stamp('个人校订 · '+fix.kind,fix.original+' → '+fix.revision)]});notify('已保存。公式校订将在服务端复核。')}}/>
      </>:<>
      <figure><img alt="即将发送的课件与手写选区" src={image}/><figcaption>{area}快照 · 改写后请重新截取</figcaption></figure>
      {reference&&<button className="ink-review-link" type="button" disabled={busy} onClick={reference}>引用原页区域到对话（不含手写）</button>}
      <button type="button" className="ink-review-link" onClick={review} disabled={busy}>手写批改</button>
      {!last&&provider&&<p>确认{area}内容后，写下问题或先记录思路。</p>}
      {visionWarning&&<div className="ink-offline" role="status">
        <strong>当前可手写、记思路和同步</strong>
        <p>{visionWarning}</p>
        <button onClick={()=>{setTab('过程')}}>查看推导过程</button>
      </div>}
      <small>同步现场会保存该页圈选时的全部笔迹、选区、问答和草稿到你的学习账号。</small>
      {turns.map((turn,i)=><article key={i}>
        <p className="ink-prompt">{turn.question}</p>
        <div className="ink-reply">
          <small>{turn.attempt?'独立作答反馈':turn.level}</small>
          {turn.used_corrections&&<p>已参考本页个人校订</p>}
          {turn.attempt&&<strong>　{turn.verdict||'待核对'}</strong>}
          <ChatMarkdown text={turn.answer}/>
          <details><summary>{turn.seconds.toFixed(1)} 秒 · 用量</summary>{turn.model}<br/>输入 {turn.input??'未报告'} · 输出 {turn.output??'未报告'}<br/>思考 token {turn.reasoning??'未报告'}</details>
          <button onClick={()=>note('**'+turn.question+'**\n\n'+turn.answer,{asset_id:asset,page})}>存为笔记</button>
        </div>
      </article>)}
      </>}
      {busy&&<p role="status">正在处理…</p>}
    </div>
    <footer>
      {error&&<p role="alert">{error}</p>}
      {conflict&&<button onClick={()=>void sync(true)} disabled={busy}>另存为新现场</button>}
      {tab!=='伴读'?<button onClick={()=>setTab('伴读')}>返回伴读</button>:<>
      <div className="ink-choices">
        {last&&!trying&&provider&&<button disabled={busy} onClick={()=>void send(true)}>无提示再试</button>}
        {!trying&&<button onClick={learn}>整页学习工具</button>}
      </div>
      {trying?<strong>独立作答 · 提交后核对</strong>:provider&&<>
        <HelpSelect value={level} disabled={busy} change={v=>{setLevel(v);persist({level:v});try{localStorage.setItem(pref,v)}catch{}}}/>
        <small>{advice[level as Level]}</small>
      </>}
      <details className="study-control" key={trying?'trial':'base'} open={trying||!!thought}>
        <summary>{trying?'我的解题理由':events.length?'补充推导或订正':'记录最初思路'}</summary>
        <textarea aria-label="思考记录" value={thought} onChange={e=>input({thought:e.target.value})} placeholder="写下依据或卡住的一步…" maxLength={trying?450:2000} disabled={busy}/>
        {!trying&&<button type="button" disabled={!thought.trim()||busy} onClick={record}>记下这一步</button>}
      </details>
      <form onSubmit={e=>{e.preventDefault();void send()}}>
        <textarea aria-label="选区问题" placeholder={trying?'输入最终答案（未知数 = 数值）':provider?'我这样写对吗？':'先保存问题，接入识图服务后再提问'} value={draft} maxLength={trying?950:1450}
          onChange={e=>input({draft:e.target.value})} disabled={busy} onKeyDown={e=>{
            if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();void send()}
          }}/>
        <button title={provider?"发送问题":"识图服务未连接"} disabled={!draft.trim()||busy||!provider||(trying&&!thought.trim())} aria-label="发送选区问题">↑</button>
      </form>
      {provider&&<small>{provider.local?'本机识图':'外部识图会收到'+area+'图片、问题和相关的上轮问答。个人校订只在学习后端复核。'} · {provider.model}</small>}
      </>}
    </footer>
  </section>;
}
