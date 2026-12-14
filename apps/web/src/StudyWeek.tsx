import {useEffect, useRef, useState} from 'react';
import {agentCall, AgentError} from './AgentClient';
import type {Activity} from './desktopData';
import type {StudyActions} from './PracticeCard';
import {StudySheet} from './StudySheet';
import {DesktopDialog} from './DesktopDialog';
import './StudyNow.css';

type Entry={id:string;kind:'quiz'|'draft'|'cards';title:string;status:string;date:string;
  course?:string;term?:string;location?:string;flag:string;changed:boolean};
type Summary={summary:string;records:Entry[]};
type Props=StudyActions&{anchor?:string;back?:()=>void};

export function StudyWeek({anchor,back,open,save,ask,changed,disabled}:Props){
  const [show,setShow]=useState(!!back);
  const [week,setWeek]=useState<Summary|null>(null),[entry,setEntry]=useState<Activity|null>(null);
  const [flagged,setFlagged]=useState(false),[limit,setLimit]=useState(6);
  const [error,setError]=useState(''),[busy,setBusy]=useState(''),[cycle,setCycle]=useState(0);
  const ticket=useRef(0);
  const query=anchor?'?anchor='+encodeURIComponent(anchor):'';
  const fail=(e:unknown)=>setError(e instanceof AgentError?e.message:'进度暂时没有同步，请重试。');
  useEffect(()=>{
    if(!show||entry)return;
    const controller=new AbortController();
    setWeek(null);setError('');
    void agentCall<Summary>('study-week'+query,{},controller.signal).then(data=>{
      if(!controller.signal.aborted)setWeek(data);
    }).catch(e=>{if(!controller.signal.aborted)fail(e);});
    return()=>controller.abort();
  },[show,!!entry,query,cycle]);

  function exit(){
    ticket.current++;setBusy('');setEntry(null);setShow(false);setError('');setWeek(null);
    setLimit(6);setFlagged(false);back?.();
  }
  async function inspect(item:Entry){
    if(busy)return;
    const current=++ticket.current;setBusy(item.id);setError('');
    try{
      const activity=await agentCall<Activity>('study-week/'+item.id+query,{},AbortSignal.timeout(12000));
      if(ticket.current===current)setEntry(activity);
    }catch(e){if(ticket.current===current)fail(e);}
    finally{if(ticket.current===current)setBusy('');}
  }
  if(!show)return <div className="next-link">
    <button type="button" disabled={disabled} onClick={()=>setShow(true)}>查看近 7 天的练习 →</button></div>;
  const rows=week?.records||[],marks=rows.filter(r=>r.flag!=='clear');
  const list=flagged?marks:rows;
  return <div className="next-dialog"><DesktopDialog title={entry?'查看练习':'近 7 天的练习'} close={exit}>
    {entry?<>
      <div className="next-link"><button type="button" onClick={()=>{setWeek(null);setEntry(null);}}>‹ 返回记录</button></div>
      <StudySheet item={entry} disabled={disabled} open={s=>{exit();open(s);}}
        save={save?(text,s)=>{exit();save(text,s);}:undefined}
        ask={ask?(text,h)=>{exit();ask(text,h);}:undefined}
        changed={value=>{setEntry(value);changed?.(value);}}/>
    </>:<>
      {back&&<div className="next-link"><button type="button" onClick={exit}>‹ 接着学</button></div>}
      {error&&<div className="next-note" role="alert">{error}
        <button type="button" onClick={()=>setCycle(v=>v+1)}>刷新</button></div>}
      {!week&&!error&&<p role="status">在核对记录…</p>}
      {week&&<div className="next-week">
        <p>{week.summary.replace(/^近 7 天[^\n]*\n\n/,'').split('\n\n').join(' ')}</p>
        {!!rows.length&&<div className="next-budget">
          <button type="button" aria-pressed={!flagged} onClick={()=>{setLimit(6);setFlagged(false);}}>全部 {rows.length}</button>
          <button type="button" aria-pressed={flagged} onClick={()=>{setLimit(6);setFlagged(true);}}>有说明 {marks.length}</button>
        </div>}
        {flagged&&!list.length&&<p>还没有加过说明，也可以照常练习。</p>}
        {list.slice(0,limit).map(r=><button className="next-record" type="button" key={r.id} onClick={()=>void inspect(r)} disabled={!!busy}>
          <span><span>{r.course||'自主练习'}{r.term?' · '+r.term:''}</span><time>{r.date}</time></span>
          <strong>{r.title}</strong>
          {r.location&&<small>{r.location}</small>}
          <span><b>{r.status}{r.changed?' · 后来已选对':''}</b><small>{busy===r.id?'核对中…':r.kind==='quiz'?'回看原答 ›':'继续 ›'}</small></span>
        </button>)}
        {list.length>limit&&<div className="next-link"><button type="button" onClick={()=>setLimit(n=>n+6)}>再看 6 条</button></div>}
      </div>}
    </>}
  </DesktopDialog></div>;
}
