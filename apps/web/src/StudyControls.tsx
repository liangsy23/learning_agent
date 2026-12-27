import {useState,useEffect} from 'react';
import type {Activity,StudyDraft} from './desktopData';
import './StudyControls.css';

export const advice={
  '检查思路':'判断方向，说明依据，不代做后续步骤',
  '指出疑点':'只指出值得检查的一处，不给改正结果',
  '只给提示':'只给一个方向，不给答案',
  '补一步':'补一个推导步骤，保留后面的计算',
  '完整讲解':'给出步骤、结论和核对方法'
};
export type Level=keyof typeof advice;
export function HelpSelect({value,change,disabled=false,auto=false}:{value:string;change:(s:string)=>void;disabled?:boolean;auto?:boolean}){
  return <label className="help-select">AI 帮助程度<select value={value} onChange={e=>change(e.target.value)} disabled={disabled} aria-label="AI 帮助程度">
    {auto&&<option value="">常规对话</option>}
    {Object.keys(advice).map(x=><option key={x}>{x}</option>)}
  </select></label>
}

export class WorkspaceError extends Error {
  constructor(readonly status:number,message:string){super(message)}
}
export async function workspaceApi(path:string,body?:unknown,method=body?'POST':'GET'){
  const res=await fetch('/api/workspace/'+path,{method,headers:{'X-Learning-Client':'1','Content-Type':'application/json'},
    body:body?JSON.stringify(body):undefined,signal:AbortSignal.timeout(155000)});
  if(res.status===204)return;
  const value=await res.json();
  if(!res.ok)throw new WorkspaceError(res.status,typeof value.detail==='string'?value.detail:'未能保存，请核对内容后重试。');
  return value;
}

type Aid={level:string;text:string;reason:string;requested:number;received:number;choice:number|null};
export function QuizHelp({card,draft,blocked}:{card:Activity;draft:StudyDraft;blocked:boolean}){
  const [level,select]=useState('只给提示'),[extra,add]=useState<Aid[]>([]);
  const [error,fail]=useState(''),[busy,setBusy]=useState(false);
  const events:Aid[]=[...(card.product.help_history||[]),...extra.filter(a=>!(card.product.help_history||[]).some((b:Aid)=>a.received===b.received))];
  async function help(){
    setBusy(true);fail('');
    try{
      const event=await workspaceApi('activities/'+card.id+'/help',{level,reason:draft.reason,choice:draft.choice});
      add(old=>[...old,event]);
    }catch(e){fail((e as Error).message)}finally{setBusy(false)}
  }
  if(card.source.basis==='recall')return null;
  if(card.answer&&!events.length)return null;
  return <details className="study-control">
    <summary>{card.answer?'提示后作答':'需要帮助'}{events.length?' · '+events.length+' 次':''}</summary>
    {!card.answer&&<>
      <HelpSelect value={level} change={select} disabled={busy}/>
      <p>{level==='完整讲解'?'完整讲解会在交卷后显示，当前答案仍可修改。':advice[level as Level]}</p>
      {level!=='完整讲解'&&<button type="button" disabled={blocked||busy} onClick={help}>{busy?'生成中…':'按所选程度求助'}</button>}
    </>}
    {events.map((e,i)=><article key={i}>
      <strong>{new Date(e.requested).toLocaleTimeString()} · {e.level}</strong>
      <p>求助前 · {e.choice==null?'未选择':String.fromCharCode(65+e.choice)}　{e.reason||'未填写理由'}</p>
      <div>{e.text}</div>
    </article>)}
    {error&&<p role="alert">{error}</p>}
  </details>
}

type Fix={kind:string;original:string;revision:string;created:number};
export function Corrections({source,id,position,basis='',onSave}:{source:'page'|'recording';id:string;position:number;basis?:string;onSave?:(e:Fix)=>void}){
  const path='corrections/'+source+'/'+id+'/'+position;
  const [kind,choose]=useState(source==='page'?'公式识别':'课堂转写');
  const [old,original]=useState(''),[next,revision]=useState(''),[history,show]=useState<Fix[]>([]);
  const [error,fail]=useState(''),[busy,lock]=useState(false),[opened,setOpen]=useState(false);
  useEffect(()=>{
    if(!opened)return;
    let active=true;
    workspaceApi(path).then(rows=>{if(active)show(rows)}).catch(e=>{if(active)fail(e.message)});
    return ()=>{active=false};
  },[path,opened]);
  async function save(){
    lock(true);fail('');
    try{
      const rows=await workspaceApi(path,{kind,original:old,revision:next});
      show(rows);onSave?.(rows[0]);original('');revision('');
    }catch(e){fail((e as Error).message)}finally{lock(false)}
  }
  return <details className="study-control fixes" onToggle={e=>setOpen(e.currentTarget.open)}>
    <summary>核对与纠正{history.length?' · '+history.length:''}</summary>
    <small>保留原文。主动选择此{source==='page'?'页':'片段'}进行文字提问或 AI 出题时，会将校订一并提供给学习服务。</small>
    <label>纠正类型<select aria-label="纠正类型" value={kind} onChange={e=>choose(e.target.value)}>
      {['公式识别','课堂转写','概念理解','教材符号','教师要求'].map(x=><option key={x}>{x}</option>)}
    </select></label>
    {basis&&<button type="button" onClick={()=>original(basis.slice(0,4000))}>引用原文</button>}
    <textarea aria-label="原始依据" placeholder="原式、原话或 AI 的原判断" rows={2} maxLength={4000} value={old} onChange={e=>original(e.target.value)}/>
    <textarea aria-label="纠正内容" placeholder="写下正确内容和适用条件" rows={2} maxLength={4000} value={next} onChange={e=>revision(e.target.value)}/>
    <button type="button" disabled={busy||!old.trim()||!next.trim()||old.trim()===next.trim()} onClick={save}>保存个人校订</button>
    {error&&<p role="alert">{error}</p>}
    {history.map((r,i)=><article key={i}>
      <strong>{r.kind} · {new Date(r.created).toLocaleString()}</strong>
      <p>原文　{r.original}</p><div>修订　{r.revision}</div>
      <button type="button" onClick={()=>{choose(r.kind);original(r.original);revision(r.revision)}}>继续修订</button>
    </article>)}
  </details>
}
