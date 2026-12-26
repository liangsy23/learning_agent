import {useEffect,useRef,useState} from 'react';
import {type Api,jsonBody} from './CalmApp';
import type {Crop} from './CoursePdf';
import type {StudySource} from './StudyWorkspace';
import ChatMarkdown from './ChatMarkdown';
import {Corrections,HelpSelect,advice,type Level,workspaceApi} from './StudyControls';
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
export function VisualStudy({snapshot,user,request,close,update,note,learn}:{
  snapshot:Snapshot;user:string;request:Api;close:()=>void;update:(s:Snapshot)=>void;
  note:(text:string,source:StudySource)=>void;learn:()=>void;
}){
  const pref='alan-help:'+user;
  const [level,setLevel]=useState(()=>{if(snapshot.level)return snapshot.level;try{const v=localStorage.getItem(pref);if(v&&levels.includes(v))return v}catch{}return levels[2]});
  const [provider,setProvider]=useState<{model:string;local:boolean}>();
  const [tab,setTab]=useState('伴读'),[thought,think]=useState(snapshot.thought||''),[status,notify]=useState('');
  const [draft,setDraft]=useState(snapshot.draft||''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const log=useRef<HTMLDivElement>(null);
  const {page,asset,image,turns,events=[]}=snapshot;
  const stamp=(kind:string,text:string):Entry=>({at:Date.now(),kind,text});
  const [conflict,setConflict]=useState(false);
  function persist(changes:Partial<Snapshot>){
    const next={...snapshot,draft,thought,level,...changes};
    update(next);
    try{localStorage.setItem(snapshotKey(user),JSON.stringify(next))}
    catch{setError('本机存储不足，请使用同步现场。')}
  }
  function record(){
    if(!thought.trim())return;
    const kind=events.some(e=>e.kind==='最初思路'||e.kind==='收到帮助')?'订正与理由':'最初思路';
    persist({events:[...events,stamp(kind,thought.trim())],thought:''});think('');notify('已记下'+kind);
  }
  async function sync(copy=false){
    setBusy(true);setError('');
    try{
      const id=copy?crypto.randomUUID():snapshot.id;
      const strokes=JSON.parse(localStorage.getItem('alan-ink:'+user+':'+asset+':'+page)||'[]')
        .map(({tool,points}:{tool:string;points:number[][]})=>({tool,points}));
      const receipt=await workspaceApi('checkpoints/'+id,{
        revision:copy?0:snapshot.revision||0,asset,page,image,selection:snapshot.selection,strokes,
        events,turns,level,draft,thought
      },'PUT');
      persist({...receipt,id});setConflict(false);notify('已同步 · 版本 '+receipt.revision+' · '+strokes.length+' 笔');
    }catch(e){setConflict(true);setError((e as Error).message)}
    finally{setBusy(false)}
  }
  const last=turns.at(-1);
  const trying=last?.level==='无提示变式';
  useEffect(()=>{
    const c=new AbortController();
    request('workspace/vision',{signal:c.signal}).then(setProvider).catch(e=>{if(!c.signal.aborted)setError(e.message)});
    return ()=>c.abort();
  },[]);
  useEffect(()=>{if(log.current&&tab==='伴读')log.current.scrollTop=last&&!trying?log.current.scrollHeight:0},[last,tab]);
  useEffect(()=>{
    const t=setTimeout(()=>{if(draft!==snapshot.draft||thought!==snapshot.thought)persist({})},450);
    return ()=>clearTimeout(t);
  },[draft,thought,level,snapshot]);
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
      const previous=variant?original?.slice(0,2400)||'':trying?last.answer.slice(-2400):last?('上次提问：'+last.question+'\n答复：'+last.answer).slice(-2400):'';
      const reply:Receipt=await request('workspace/materials/'+asset+'/visual-question',jsonBody({
        image,page,level:mode,previous,purpose:variant?'variant':trying?'attempt':'ask',question:trying?'理由：'+thought.slice(0,450)+'\n我的最终答案：'+question.slice(0,950):question
      },'POST'));
      const turn={...reply,question:trying?question+'\n理由：'+thought:question,level:variant?'无提示变式':mode,attempt:trying};
      const label=trying?'复测 · '+(reply.verdict||'待核对'):variant?'无提示变式':'收到帮助';
      before.push(stamp(label,(variant||trying?'':mode+' · ')+reply.answer));
      persist({turns:[...turns,turn],events:before,thought:'',draft:''});
      setDraft('');think('');
    }catch(e){setError((e as Error).message)}
    finally{setBusy(false)}
  }
  return <section className="ink-chat" aria-label="圈选伴读">
    <header><strong>阿蓝伴读</strong><span>第 {page} 页 · 选区</span><button onClick={close}>返回整页</button></header>
    <nav className="ink-tabs">
      {(trying?['伴读']:['伴读','过程','核对']).map(x=><button key={x} aria-pressed={tab===x} onClick={()=>setTab(x)}>{x}</button>)}
      <button disabled={busy} onClick={()=>void sync()}>同步现场</button>
    </nav>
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
          onSave={fix=>{persist({events:[...events,stamp('个人校订 · '+fix.kind,fix.original+' → '+fix.revision)]});notify('已保存，下次提问将沿用本页校订')}}/>
      </>:<>
      <figure><img alt="即将发送的课件与手写选区" src={image}/><figcaption>原页与笔迹快照 · 修改后请重新圈选</figcaption></figure>
      {!last&&<p>圈选范围对吗？可以直接问「我这样写对吗？」</p>}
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
        {last&&!trying&&<button disabled={busy} onClick={()=>void send(true)}>无提示再试</button>}
        {!trying&&<button onClick={learn}>整页学习工具</button>}
      </div>
      {trying?<strong>独立作答 · 提交后核对</strong>:<>
        <HelpSelect value={level} disabled={busy} change={v=>{setLevel(v);persist({level:v});try{localStorage.setItem(pref,v)}catch{}}}/>
        <small>{advice[level as Level]}</small>
      </>}
      <details className="study-control" key={trying?'trial':'base'} open={trying||!!thought}>
        <summary>{trying?'我的解题理由':events.length?'补充推导或订正':'记录最初思路'}</summary>
        <textarea aria-label="思考记录" value={thought} onChange={e=>think(e.target.value)} placeholder="写下依据或卡住的一步…" maxLength={trying?450:2000} disabled={busy}/>
        {!trying&&<button type="button" disabled={!thought.trim()||busy} onClick={record}>记下这一步</button>}
      </details>
      <form onSubmit={e=>{e.preventDefault();void send()}}>
        <textarea aria-label="选区问题" placeholder={trying?'输入最终答案（未知数 = 数值）':'我这样写对吗？'} value={draft} maxLength={trying?950:1450}
          onChange={e=>setDraft(e.target.value)} disabled={busy} onKeyDown={e=>{
            if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();void send()}
          }}/>
        <button disabled={!draft.trim()||busy||!provider||(trying&&!thought.trim())} aria-label="发送选区问题">↑</button>
      </form>
      {provider&&<small>{provider.local?'本机识图':'发送选区、问题与上轮问答至外部服务'} · {provider.model}</small>}
      </>}
    </footer>
  </section>;
}
