import {useEffect, useLayoutEffect, useRef, useState, type MutableRefObject} from 'react';
import {agentCall,type Conversation,type AgentMessage,type LearningMethod} from './AgentClient';
import {workspaceApi} from './StudyControls';
import './workspaceMethods.css';

export type WaveState={kind:'wave';z0:number;zl:number;voltage:number;phase:number;origin?:string};
type TeachingState={kind:'feynman'|'socratic';session_id:string;step:number};
export type MethodState=WaveState|TeachingState;
type Saved={id:string;conversation_id:string;method:LearningMethod;state:MethodState;revision:number;
  first_reference?:string;latest_reference?:string;
  status:'active'|'later'|'ignored'|'done';updated:number;first?:string;latest?:string;action:string;reason:string};
type Ref=MutableRefObject<MethodState|undefined>;
type Send=(text:string,state:MethodState)=>void;
async function listMethods(query:string):Promise<Saved[]>{
  const response=await workspaceApi('methods?'+query);
  if(!Array.isArray(response?.items))throw Error('暂时无法读取学习记录');
  return response.items;
}
type Parameter='z0'|'zl'|'voltage';
const bounds={z0:[1,1000],zl:[0,1000],voltage:[-50,50]};
const valid=(k:Parameter,n:number)=>Number.isFinite(n)&&n>=bounds[k][0]&&n<=bounds[k][1];
export function waveTerms(raw:string){
  const text=raw.replace(/[_{}^\\$]/g,'').replaceAll('₀','0').replaceAll('＋','+').replaceAll('⁺','+').replaceAll('−','-');
  const values:Partial<Record<Parameter,number>>={};
  const re=/(Z0|特性阻抗|ZL|负载(?:阻抗)?|V\+|入射(?:波)?(?:电压|幅度)?)\s*(?:调到|调整为|改成|改为|调为|设为|为|是|=|：)?\s*([+-]?\d+(?:\.\d+)?)\s*(Ω|Omega|欧姆|V|伏)?/gi;
  for(const m of text.matchAll(re)){
    if(!m[3]&&/[a-z千毫微]/i.test(text[m.index!+m[0].length]||''))continue;
    const key:Parameter=/Z0|特性/i.test(m[1])?'z0':/ZL|负载/i.test(m[1])?'zl':'voltage';
    if(m[3]&&/V|伏/i.test(m[3])!==(key==='voltage'))continue;
    values[key]=Number(m[2])
  }
  return values
}
export function waveChange(text:string,s:WaveState):WaveState|null|false{
  if(!/改成|改为|调整为|调到|调为|设为/.test(text))return null;
  const fields=waveTerms(text),keys=Object.keys(fields) as Parameter[];
  if(!keys.length||!keys.every(k=>valid(k,fields[k]!)))return false;
  return {...s,...fields}
}
export function WaveEntry({text,title,source,...props}:{text:string;title:string;source?:string}&Parameters<typeof WaveBench>[0]){
  const [captured]=useState(text);
  const [draft,edit]=useState(()=>waveTerms(captured));
  const [confirmed,confirm]=useState(false);
  const keys:Parameter[]=['z0','zl','voltage'];
  const complete=keys.every(k=>valid(k,draft[k]!));
  const missing=keys.filter(k=>!valid(k,waveTerms(captured)[k]!));
  if(!props.initialWave&&(!complete||(!confirmed&&missing.length)))return <section className="wm-card wm-wave">
    <header><strong>{title||'电压反射试算'}</strong>{props.close&&<button type="button" onClick={props.close}>收起</button>}</header>
    <p>补齐本题的参数后再试算。</p><div className="wm-inputs">
    {keys.map(k=><label key={k}>{k==='z0'?'特性阻抗 1–1000 Ω':k==='zl'?'负载 0–1000 Ω':'入射 −50–50 V'}
      <input type="number" step="any" min={bounds[k][0]} max={bounds[k][1]} defaultValue={draft[k]}
        onChange={e=>edit({...draft,[k]:e.currentTarget.valueAsNumber})}/></label>)}</div>
    <button type="button" disabled={!complete} onClick={()=>confirm(true)}>开始试算</button></section>;
  const origin=[title,source].filter(Boolean).join(' · ').slice(0,360);
  return <WaveBench {...props} initialWave={props.initialWave||{kind:'wave',z0:draft.z0!,zl:draft.zl!,voltage:draft.voltage!,phase:.74,origin}}/>
}
const initial:WaveState={kind:'wave',z0:50,zl:100,voltage:3,phase:.74};
const format=(n:number)=>Number(n.toFixed(4)).toString();
const signed=(n:number)=>(n>0?'+':'')+format(n);
function voltageAt(s:WaveState){
  const gamma=(s.zl-s.z0)/(s.zl+s.z0);
  return {gamma,reflected:gamma*s.voltage};
}
function summary(s:WaveState){
  return 'Z₀ '+s.z0+' Ω · ZL '+s.zl+' Ω · V⁺ '+signed(s.voltage)+' V';
}
function date(t:number){
  return new Date(t).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'});
}
function NumberBox({label,value,min,max,onChange}:{label:string;value:number;min:number;max:number;onChange:(n:number)=>void}){
  const [draft,setDraft]=useState(String(value)),[editing,edit]=useState(false);
  const valid=draft!==''&&Number.isFinite(Number(draft))&&Number(draft)>=min&&Number(draft)<=max;
  return <label>{label}<input type="number" min={min} max={max} step="any" value={editing?draft:value}
    aria-invalid={editing&&!valid} onFocus={()=>{setDraft(String(value));edit(true)}}
    onChange={e=>{setDraft(e.currentTarget.value);if(e.currentTarget.validity.valid&&e.currentTarget.value!=='')onChange(e.currentTarget.valueAsNumber)}}
    onBlur={()=>edit(false)}/></label>;
}

// d is the distance travelled in line lengths. For a lossless line and a
// matched source, the reflected pulse is the incident pulse evaluated at
// the mirrored coordinate 2-x, multiplied by the voltage reflection factor.
function Pulse({state}:{state:WaveState}){
  const {reflected}=voltageAt(state),d=state.phase*2;
  const scale=38/Math.max(Math.abs(state.voltage),.1);
  const path=(returning:boolean)=>Array.from({length:181},(_,i)=>{
    const x=i/180,offset=(returning?2-x:x)-d;
    const volts=(returning?reflected:state.voltage)*Math.exp(-.5*(offset/.068)**2);
    return (i?'L':'M')+format(26+x*328)+' '+format(62-volts*scale);
  }).join('');
  return <svg viewBox="0 0 382 121" role="img" aria-label={'沿传输线传播的电压脉冲，反射电压 '+signed(reflected)+' 伏'}>
    <path d="M26 24H354 M26 100H354" stroke="#c6d3dd" strokeDasharray="3 5" fill="none"/>
    <path d="M26 13V102 M26 62H354 M354 13V102" stroke="#8599ac" fill="none"/>
    <text x="12" y="31">+</text><text x="12" y="66">0</text><text x="12" y="102">−</text>
    <text x="26" y="116">源端</text><text x="354" y="116" textAnchor="end">负载</text>
    <path d={path(false)} stroke="#225fb6" fill="none" strokeWidth="2.6"/>
    <path d={path(true)} stroke="#b65118" fill="none" strokeWidth="2.6" strokeDasharray="5 2"/>
    <text x="37" y="15" style={{fill:'#225fb6'}}>入射 →</text>
    <text x="344" y="15" textAnchor="end" style={{fill:'#a64612'}}>← 反射</text>
  </svg>;
}

function localWave(key?:string):WaveState{
  try{
    const s=key&&JSON.parse(sessionStorage.getItem(key)||'null');
    if(s?.kind==='wave'&&s.z0>=1&&s.z0<=1000&&s.zl>=0&&s.zl<=1000&&Math.abs(s.voltage)<=50&&s.phase>=0&&s.phase<=1)return s;
  }catch{/* Private mode may disable storage. */}
  return initial;
}

export function WaveBench({initialWave,courseId,topic,conversationId,storageKey,stateRef,send,disabled=false,close}:{
  initialWave?:WaveState;courseId?:string;topic?:string;conversationId?:string;storageKey?:string;stateRef?:Ref;send?:Send;disabled?:boolean;close?:()=>void;
}){
  const [wave,set]=useState<WaveState>(()=>initialWave??localWave(storageKey));
  const baseline=useRef(wave);
  function restore(value:WaveState){
    baseline.current=value;
    play(false);set(value);note('');
  }
  const [localTrials,setTrials]=useState<WaveState[]>(()=>{
    try{return storageKey?JSON.parse(localStorage.getItem(storageKey+':trials')||'[]'):[]}catch{return []}
  });
  useEffect(()=>{
    if(!stateRef)return;
    const receive=(event:Event)=>{
      const d=(event as CustomEvent).detail;
      if(d?.ref!==stateRef)return;
      const next=waveChange(d.text,wave);
      if(next===null)return;
      if(!next){note('参数缺失或超出范围，仍使用上一次数值。');d.reject=true;return}
      adjust(next);stateRef.current=next;d.updated=next;
    };
    window.addEventListener('alan-wave-change',receive);return()=>window.removeEventListener('alan-wave-change',receive)
  },[wave,stateRef]);
  const [playing,play]=useState(false),[saved,setSaved]=useState<Saved[]>([]);
  const [saving,busy]=useState(false),[notice,note]=useState(''),[loadError,fail]=useState(false);
  const request=useRef<{id:string;value:string}|undefined>(undefined);
  const {gamma,reflected}=voltageAt(wave);
  useLayoutEffect(()=>{if(stateRef)stateRef.current=wave},[stateRef,wave]);
  useEffect(()=>{
    if(playing||!storageKey)return;
    try{sessionStorage.setItem(storageKey,JSON.stringify(wave))}catch{/* Save on the server remains available. */}
  },[storageKey,wave,playing]);
  useEffect(()=>{
    if(!conversationId)return;
    let alive=true;
    listMethods('method=visual&conversation_id='+encodeURIComponent(conversationId))
      .then(rows=>{if(alive)setSaved(rows)}).catch(()=>{if(alive)fail(true)});
    return ()=>{alive=false};
  },[conversationId]);
  useEffect(()=>{
    if(!playing)return;
    let last=performance.now();
    const timer=window.setInterval(()=>{
      const now=performance.now(),delta=Math.min(now-last,100)/4400;last=now;
      set(prev=>({...prev,phase:(prev.phase+delta)%1}));
    },40);
    return ()=>window.clearInterval(timer);
  },[playing]);
  function adjust(fields:Partial<WaveState>){
    play(false);set(prev=>({...prev,...fields}));note('');
  }
  async function save(){
    if(!conversationId||saving)return;
    play(false);busy(true);note('');
    const value=JSON.stringify(wave);
    if(request.current?.value!==value)request.current={id:crypto.randomUUID(),value};
    try{
      const entry:Saved=await workspaceApi('methods/waves',{id:request.current.id,conversation_id:conversationId,course_id:courseId||undefined,topic:topic?.slice(0,240),state:wave});
      setSaved(old=>[entry,...old.filter(i=>i.id!==entry.id)]);note('已保存到跟进');fail(false);
    }catch(e){note((e as Error).message||'未能保存。当前参数已保留。')}
    finally{busy(false)}
  }
  return <section className="wm-card wm-wave" aria-label="反射波试算">
    <header><strong>电压反射试算</strong><span>无损线 · 纯电阻负载</span>{close&&<button type="button" onClick={close}>收起</button>}</header>
    {wave.origin&&<small>{wave.origin}</small>}
    <div className="wm-inputs">
      <NumberBox label="Z₀ / Ω" min={1} max={1000} value={wave.z0} onChange={z0=>adjust({z0})}/>
      <NumberBox label="ZL / Ω" min={0} max={1000} value={wave.zl} onChange={zl=>adjust({zl})}/>
      <NumberBox label="V⁺ / V" min={-50} max={50} value={wave.voltage} onChange={voltage=>adjust({voltage})}/>
    </div>
    <small>Z₀ 1–1000 Ω · ZL 0–1000 Ω · V⁺ −50–50 V</small>
    <div className="wm-row wm-load">负载<input type="range" aria-label="负载" min="0" max={Math.min(1000,Math.max(wave.z0*3,wave.zl,100))}
      step=".5" value={wave.zl} onChange={e=>adjust({zl:e.target.valueAsNumber})}/>
      <button type="button" onClick={()=>adjust({zl:wave.z0})}>匹配</button></div>
    <Pulse state={wave}/>
    <div className="wm-row wm-player"><button type="button" onClick={()=>play(!playing)}>{playing?'暂停':'播放'}</button>
      <input aria-label="传播进度" type="range" min="0" max="1" step=".001" value={wave.phase}
        onChange={e=>adjust({phase:e.target.valueAsNumber})}/>
      <button type="button" onClick={()=>adjust(baseline.current)}>复位</button></div>
    <div className="wm-result"><span>Γ <strong>{signed(gamma)}</strong></span>
      <span>反射电压 <strong>{signed(reflected)} V</strong></span></div>
    <details><summary>计算依据</summary><p>Γ = (ZL − Z₀) / (ZL + Z₀)，V⁻ = Γ × V⁺。源端匹配，图中分开画出两个电压分量。进度过半时，脉冲中心到达负载。试算不会改动作业条件。</p></details>
    {!conversationId&&storageKey&&<div className="wm-row">
      <button type="button" onClick={()=>{
        play(false);const next=[wave,...localTrials].slice(0,30);
        try{localStorage.setItem(storageKey+':trials',JSON.stringify(next));setTrials(next);note('已存本机')}catch{note('本机保存失败')}
      }}>另存试算</button>
      <select value="" aria-label="打开本题试算" onChange={e=>{if(e.target.value!=='')restore(localTrials[+e.target.value])}}>
        <option value="">打开本题试算</option>{localTrials.map((s,i)=><option key={i} value={i}>{summary(s)}</option>)}
      </select></div>}
    {conversationId&&<div className="wm-row wm-save">
      <button type="button" onClick={()=>void save()} disabled={saving}>{saving?'保存中…':'保存试算'}</button>
      {saved.length>0&&<select aria-label="打开试算" value="" onChange={e=>{
        const selected=saved.find(c=>c.id===e.target.value);if(selected?.state.kind==='wave')restore(selected.state);
      }}><option value="">打开试算</option>{saved.map(c=><option key={c.id} value={c.id}>{date(c.updated)} · {c.state.kind==='wave'&&[c.state.origin,summary(c.state)].filter(Boolean).join(' · ')}</option>)}</select>}
      {send&&<button type="button" className="wm-primary" disabled={disabled} onClick={()=>{
        play(false);send('请结合图上的当前参数，解释反射脉冲的方向、极性和幅值。',wave)
      }}>问这张图</button>}
    </div>}
    {(notice||loadError)&&<small role="status">{notice||'保存记录暂不可用，可继续试算。'}</small>}
  </section>;
}

export function MethodMessage({state,open}:{state:MethodState;open:(method:LearningMethod,state:MethodState)=>void}){
  const label=state.kind==='wave'?summary(state):(state.kind==='feynman'?'费曼学习':'苏格拉底式引导')+' · 第 '+state.step+' 轮';
  return <button type="button" className="message-source wm-reopen" onClick={()=>open(state.kind==='wave'?'visual':state.kind,state)}>
    {state.kind==='wave'&&<span className="wm-mini"><Pulse state={state}/></span>}{label} · {state.kind==='wave'?'放大交互图':'继续'}</button>;
}

type Props={courseId?:string;draft?:string;sourceText?:string;openSource?:(s:any)=>void;method?:LearningMethod;user:string;conversationId:string;messages:AgentMessage[];disabled:boolean;
   stateRef:Ref;close:()=>void;send:Send;replay?:{state:MethodState};inputs?:React.ReactNode};

function Teaching({method,messages,stateRef,conversationId,replay,close,openSource,inputs}:Props&{method:TeachingState['kind']}){
  const previous=replay?.state?.kind===method?replay.state:undefined;
  const [key,select]=useState<string>(()=>previous?.session_id??crypto.randomUUID());
  const [history,setHistory]=useState<Saved[]>([]);
  const [loadError,fail]=useState(false);
  const turns=messages.filter(m=>{
    const s=m.data.context?.method_state;
    return m.role==='user'&&s?.kind===method&&s.session_id===key;
  });
  const latestId=turns.at(-1)?.id;
  useEffect(()=>{
    if(!conversationId)return;
    let alive=true;
    listMethods('conversation_id='+encodeURIComponent(conversationId)+'&method='+method)
      .then(rows=>{if(alive){setHistory(rows);fail(false)}}).catch(()=>{if(alive)fail(true)});
    return ()=>{alive=false};
  },[conversationId,method,latestId]);
  const selected=history.find(entry=>entry.id===key);
  const latest=turns.at(-1)?.data.context?.method_state;
  const count=Math.max(selected?.state.kind===method?selected.state.step:0,latest?.kind===method?latest.step:0,
    previous?.session_id===key?previous.step:0);
  const atStep=(step:number)=>turns.find(m=>{
    const state=m.data.context?.method_state;
    return state?.kind===method&&state.step===step
  });
  const initialText=selected?.first||atStep(1)?.text;
  const currentText=latest?.kind===method&&latest.step===count?turns.at(-1)?.text:selected?.latest;
  useLayoutEffect(()=>{stateRef.current={kind:method,session_id:key,step:count+1}},[method,key,count,stateRef]);
  const explain=method==='feynman';
  const [sourceError,setSourceError]=useState('');
  const reference=(step:number)=>{
    const turn=atStep(step),ref=turn?.data.context;
    const anchor=turn?(ref?.source||ref?.note_id?turn.id:undefined)
      :step===1?selected?.first_reference:selected?.state.kind===method&&selected.state.step===step?selected.latest_reference:undefined;
    if(!anchor||ref?.workspace_unavailable||!openSource)return <small>缺少可核对的依据</small>;
    return <button type="button" onClick={async()=>{
      setSourceError('');
      try{
        const page=await agentCall<Conversation>('conversations/'+conversationId+'/messages/'+anchor+'/context');
        const ctx=page.messages.find(m=>m.id===anchor&&m.role==='user')?.data.context;
        const state=ctx?.method_state;
        if(!ctx||state?.kind!==method||state.session_id!==key||state.step!==step||
           ctx.workspace_unavailable||(!ctx.source&&!ctx.note_id))throw Error();
        openSource({...ctx.source,note_id:ctx.note_id,selection:ctx.workspace?.selection});
      }catch{setSourceError('本轮依据暂时无法打开，请核对原件。')}
    }}>回看本轮依据</button>
  };
  return <section className="wm-card wm-teach" aria-label={explain?'费曼学习':'苏格拉底式引导'}>
    <header>
      {explain?inputs:<span>{count?'第 '+(count+1)+' 轮 · 接着回答刚才的问题。':'说说卡在哪一步，阿蓝一次只问一个问题。'}</span>}
      <button type="button" onClick={close}>切回直答</button>
    </header>
    {initialText&&<details><summary>{explain?(count>1?'比较我的两次讲解':'查看我的第一遍讲解'):'回看我的推理'}</summary>
      <div className="wm-compare"><article><b>第一轮</b><p>{initialText}</p>{reference(1)}</article>
        {count>1&&<article><b>第 {count} 轮</b><p>{currentText}</p>{reference(count)}</article>}</div>
      {sourceError&&<small role="alert">{sourceError}</small>}</details>}
    <div className="wm-row">
      {history.length>0&&<select aria-label="继续上次讨论" value={selected?key:''} onChange={e=>select(e.target.value||crypto.randomUUID())}>
        <option value="">继续上次讨论</option>{history.map(h=><option key={h.id} value={h.id}>{date(h.updated)} · {h.first?.slice(0,38)}</option>)}
      </select>}
      {count>0&&<button type="button" onClick={()=>select(crypto.randomUUID())}>换个话题</button>}
    </div>
    {loadError&&<small role="status">历史讨论暂时打不开，当前输入已保留。</small>}
  </section>;
}

function VisualMethod(props:Props){
  const topic=props.sourceText||props.draft||'';
  const [showWave,setShowWave]=useState(()=>props.replay?.state.kind==='wave'||
    /反射系数|电压反射|传输线|特性阻抗|负载阻抗/.test(topic)||Object.keys(waveTerms(topic)).length>=2);
  if(!showWave)return <div className="chat-visual-choice">
    <span>输入想观察的变化，或选择实验。</span>
    <select aria-label="选择实验" value="" onChange={event=>{if(event.target.value==='wave')setShowWave(true)}}>
      <option value="">选择实验</option><option value="wave">电压反射试算</option>
    </select>
  </div>;
  return <WaveEntry courseId={props.courseId} topic={topic} title="电压反射试算"
    text={topic} initialWave={props.replay?.state.kind==='wave'?props.replay.state:undefined}
    storageKey={'alan.wave.v1:'+props.user+':'+props.conversationId} stateRef={props.stateRef} send={props.send}
    disabled={props.disabled} conversationId={props.conversationId} close={props.close}/>;
}

export function WorkspaceMethods(props:Props){
  const {method,user,conversationId,stateRef,replay}=props;
  const [generation,reset]=useState(0);
  useLayoutEffect(()=>{reset(n=>n+1)},[replay]);
  useLayoutEffect(()=>()=>{stateRef.current=undefined},[method,stateRef,user,conversationId]);
  const key=[user,conversationId,method,generation].join(':');
  if(method==='visual')return <VisualMethod key={key} {...props}/>;
  if(method==='feynman'||method==='socratic')return <Teaching key={key} {...props} method={method}/>;
  return null;
}

export function MethodFollowups({onAsk}:{onAsk:(text:string,conversation:string,state:MethodState)=>void}){
  const [cards,set]=useState<Saved[]>([]),[notice,note]=useState('');
  const [undo,retain]=useState<Saved>(),[changing,busy]=useState(false);
  useEffect(()=>{
    let live=true;
    listMethods('limit=5&follow=true').then(rows=>{if(live)set(rows)}).catch(()=>{});
    return ()=>{live=false};
  },[]);
  async function change(entry:Saved,status:Saved['status']){
    busy(true);note('');
    try{
      const updated:Saved=await workspaceApi('methods/'+entry.id,{revision:entry.revision,status},'PATCH');
      if(status==='active'){retain(undefined);set(old=>[{...entry,...updated},...old])}
      else{retain({...entry,...updated});set(old=>old.filter(c=>c.id!==entry.id))}
    }catch(e){note((e as Error).message||'更新未完成，请稍后重试。')}
    finally{busy(false)}
  }
  if(!cards.length&&!undo)return null;
  return <section className="wm-follow" aria-label="接着学"><h2 className="calm-page-title">接着学</h2>
    {cards.map(card=><article key={card.id}>
      <button className="wm-continue" type="button" onClick={()=>onAsk('',card.conversation_id,card.state)}>
        <b>{card.action} ↗</b><span>{card.state.kind==='wave'?summary(card.state):card.first?.slice(0,65)}</span>
        <small>{card.reason} · {date(card.updated)}</small>
      </button>
      <details className="method-later"><summary aria-label="调整学习建议">•••</summary><div className="wm-row">
        <button type="button" disabled={changing} onClick={()=>void change(card,'later')}>明天再看</button>
        <button type="button" disabled={changing} onClick={()=>void change(card,'done')}>完成</button>
        <button type="button" disabled={changing} onClick={()=>void change(card,'ignored')}>收起</button>
      </div></details>
    </article>)}
    {undo&&<div className="wm-row" role="status">{undo.status==='later'?'明天再显示':undo.status==='done'?'已完成':'已忽略'}
      <button type="button" disabled={changing} onClick={()=>void change(undo,'active')}>撤销</button></div>}
    {notice&&<p role="alert">{notice}</p>}
  </section>;
}
