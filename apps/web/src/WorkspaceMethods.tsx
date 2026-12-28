import {useEffect, useLayoutEffect, useRef, useState, type MutableRefObject} from 'react';
import type {AgentMessage, LearningMethod} from './AgentClient';
import {workspaceApi} from './StudyControls';
import './workspaceMethods.css';

export type WaveState={kind:'wave';z0:number;zl:number;voltage:number;phase:number};
type TeachingState={kind:'feynman'|'socratic';session_id:string;step:number};
export type MethodState=WaveState|TeachingState;
type Saved={id:string;conversation_id:string;method:LearningMethod;state:MethodState;revision:number;
  status:'active'|'later'|'ignored'|'done';updated:number;first?:string;latest?:string;action:string;reason:string};
type Ref=MutableRefObject<MethodState|undefined>;
type Send=(text:string,state:MethodState)=>void;
async function listMethods(query:string):Promise<Saved[]>{
  const response=await workspaceApi('methods?'+query);
  if(!Array.isArray(response?.items))throw Error('暂时无法读取学习记录');
  return response.items;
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

export function WaveBench({initialWave,conversationId,storageKey,stateRef,send,disabled=false,close}:{
  initialWave?:WaveState;conversationId?:string;storageKey?:string;stateRef?:Ref;send?:Send;disabled?:boolean;close?:()=>void;
}){
  const [wave,set]=useState<WaveState>(()=>initialWave??localWave(storageKey));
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
      const entry:Saved=await workspaceApi('methods/waves',{id:request.current.id,conversation_id:conversationId,state:wave});
      setSaved(old=>[entry,...old.filter(i=>i.id!==entry.id)]);note('已保存到跟进');fail(false);
    }catch(e){note((e as Error).message||'未能保存。当前参数已保留。')}
    finally{busy(false)}
  }
  return <section className="wm-card wm-wave" aria-label="反射波试算">
    <header><strong>电压反射试算</strong><span>无损线 · 纯电阻负载</span>{close&&<button type="button" onClick={close}>收起</button>}</header>
    <div className="wm-inputs">
      <NumberBox label="Z₀ / Ω" min={1} max={1000} value={wave.z0} onChange={z0=>adjust({z0})}/>
      <NumberBox label="ZL / Ω" min={0} max={1000} value={wave.zl} onChange={zl=>adjust({zl})}/>
      <NumberBox label="V⁺ / V" min={-50} max={50} value={wave.voltage} onChange={voltage=>adjust({voltage})}/>
    </div>
    <div className="wm-row wm-load">负载<input type="range" aria-label="负载" min="0" max={Math.min(1000,Math.max(wave.z0*3,wave.zl,100))}
      step=".5" value={wave.zl} onChange={e=>adjust({zl:e.target.valueAsNumber})}/>
      <button type="button" onClick={()=>adjust({zl:wave.z0})}>匹配</button></div>
    <Pulse state={wave}/>
    <div className="wm-row wm-player"><button type="button" onClick={()=>play(!playing)}>{playing?'暂停':'播放'}</button>
      <input aria-label="传播进度" type="range" min="0" max="1" step=".001" value={wave.phase}
        onChange={e=>adjust({phase:e.target.valueAsNumber})}/>
      <button type="button" onClick={()=>adjust({phase:0})}>回到起点</button></div>
    <div className="wm-result"><span>Γ <strong>{signed(gamma)}</strong></span>
      <span>反射电压 <strong>{signed(reflected)} V</strong></span></div>
    <details><summary>计算依据</summary><p>Γ = (ZL − Z₀) / (ZL + Z₀)，V⁻ = Γ × V⁺。源端匹配，图中分开画出两个电压分量。进度过半时，脉冲中心到达负载。试算不会改动作业条件。</p></details>
    {conversationId&&<div className="wm-row wm-save">
      <button type="button" onClick={()=>void save()} disabled={saving}>{saving?'保存中…':'保存试算'}</button>
      {saved.length>0&&<select aria-label="打开试算" value="" onChange={e=>{
        const selected=saved.find(c=>c.id===e.target.value);if(selected?.state.kind==='wave')adjust(selected.state);
      }}><option value="">打开试算</option>{saved.map(c=><option key={c.id} value={c.id}>{date(c.updated)} · {c.state.kind==='wave'&&summary(c.state)}</option>)}</select>}
      {send&&<button type="button" className="wm-primary" disabled={disabled} onClick={()=>{
        play(false);send('请结合图上的当前参数，解释反射脉冲的方向、极性和幅值。',wave)
      }}>问这张图</button>}
    </div>}
    {(notice||loadError)&&<small role="status">{notice||'保存记录暂不可用，可继续试算。'}</small>}
  </section>;
}

export function MethodMessage({state,open}:{state:MethodState;open:(method:LearningMethod,state:MethodState)=>void}){
  const label=state.kind==='wave'?summary(state):(state.kind==='feynman'?'费曼讲解':'苏格拉底引导')+' · 第 '+state.step+' 轮';
  return <button type="button" className="message-source wm-reopen" onClick={()=>open(state.kind==='wave'?'visual':state.kind,state)}>
    {label} · {state.kind==='wave'?'重看图':'继续'}</button>;
}

type Props={method?:LearningMethod;user:string;conversationId:string;messages:AgentMessage[];disabled:boolean;
   stateRef:Ref;close:()=>void;send:Send;replay?:{state:MethodState}};

function Teaching({method,messages,stateRef,conversationId,replay,close}:Props&{method:TeachingState['kind']}){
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
  const initialText=selected?.first||turns[0]?.text;
  const currentText=latest?.kind===method&&latest.step===count?turns.at(-1)?.text:selected?.latest;
  useLayoutEffect(()=>{stateRef.current={kind:method,session_id:key,step:count+1}},[method,key,count,stateRef]);
  const explain=method==='feynman';
  return <section className="wm-card wm-teach" aria-label={explain?'费曼学习':'苏格拉底式引导'}>
    <header><strong>{explain?'用自己的话讲':'一步一步推理'}</strong>
      <span>{count?'已记录 '+count+' 轮':'新话题'}</span>
      <button type="button" onClick={close}>切回直答</button></header>
    <p>{explain?(count?'根据反馈，在下方把刚才的概念再讲一遍。':'在下方用自己的话讲一个概念，想象听众第一次接触它。')
      :(count?'在下方回答刚才的问题，阿蓝会接着你的思路问。':'在下方说说你卡在哪一步，阿蓝每次只问一个问题。')}</p>
    {initialText&&<details><summary>{explain?(count>1?'比较我的两次讲解':'查看我的第一遍讲解'):'回看我的推理'}</summary>
      <div className="wm-compare"><article><b>第一轮</b><p>{initialText}</p></article>
        {count>1&&<article><b>第 {count} 轮</b><p>{currentText}</p></article>}</div></details>}
    <div className="wm-row">
      {history.length>0&&<select aria-label="继续上次讨论" value={selected?key:''} onChange={e=>select(e.target.value||crypto.randomUUID())}>
        <option value="">继续上次讨论</option>{history.map(h=><option key={h.id} value={h.id}>{date(h.updated)} · {h.first?.slice(0,38)}</option>)}
      </select>}
      {count>0&&<button type="button" onClick={()=>select(crypto.randomUUID())}>换个话题</button>}
    </div>
    {loadError&&<small role="status">历史讨论暂时打不开，当前输入已保留。</small>}
  </section>;
}

export function WorkspaceMethods(props:Props){
  const {method,user,conversationId,stateRef,replay}=props;
  const [generation,reset]=useState(0);
  useLayoutEffect(()=>{reset(n=>n+1)},[replay]);
  useLayoutEffect(()=>()=>{stateRef.current=undefined},[method,stateRef,user,conversationId]);
  const key=[user,conversationId,method,generation].join(':');
  if(method==='visual')return <WaveBench key={key} initialWave={replay?.state.kind==='wave'?replay.state:undefined}
    storageKey={'alan.wave.v1:'+user+':'+conversationId} stateRef={stateRef} send={props.send}
    disabled={props.disabled} conversationId={conversationId} close={props.close}/>;
  if(method==='feynman'||method==='socratic')return <Teaching key={key} {...props} method={method}/>;
  return null;
}

export function MethodFollowups({onAsk}:{onAsk:(text:string,conversation:string,state:MethodState)=>void}){
  const [cards,set]=useState<Saved[]>([]),[notice,note]=useState('');
  const [undo,retain]=useState<Saved>(),[changing,busy]=useState(false);
  useEffect(()=>{
    let live=true;
    listMethods('limit=5').then(rows=>{if(live)set(rows)}).catch(()=>{});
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
      <div className="wm-row">
        <button type="button" disabled={changing} onClick={()=>void change(card,'later')}>明天再看</button>
        <button type="button" disabled={changing} onClick={()=>void change(card,'done')}>完成</button>
        <button type="button" disabled={changing} onClick={()=>void change(card,'ignored')}>忽略</button>
      </div>
    </article>)}
    {undo&&<div className="wm-row" role="status">{undo.status==='later'?'明天再显示':undo.status==='done'?'已完成':'已忽略'}
      <button type="button" disabled={changing} onClick={()=>void change(undo,'active')}>撤销</button></div>}
    {notice&&<p role="alert">{notice}</p>}
  </section>;
}
