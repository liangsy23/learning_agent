import {useEffect,useRef,useState,type FormEvent} from 'react';
import {agentCall} from './AgentClient';
import type {StudySource} from './StudyWorkspace';

type Recipient={id:string;name:string};
type ReportVersion={file_id:string|null;name:string;sha256:string};
type ReportDocument={title:string;markdown:string;references:unknown[];partial?:boolean};
const message=(e:unknown)=>e instanceof Error?e.message:'暂时无法读取，请重试';

export function ReportFrame({document,onSource}:{document:unknown;onSource?:(source:StudySource)=>void}){
 const frame=useRef<HTMLIFrameElement>(null);
 const details=document as {private_materials?:{source:StudySource;label:string;match:string;marker:string}[]};
 const display={...details,private_materials:onSource?details.private_materials?.map(({label,match,marker})=>({label,match,marker})):undefined};
 useEffect(()=>{
   const select=(e:MessageEvent)=>{
     if(e.source!==frame.current?.contentWindow||e.data?.type!=='alan-report-material'||!Number.isInteger(e.data?.index))return;
     const origin=details.private_materials?.[e.data.index]?.source;
     if(origin)onSource?.(origin)
   };
   window.addEventListener('message',select);
   return()=>window.removeEventListener('message',select)
 },[document,onSource]);
 return <iframe ref={frame} title="研究报告" src="/report/index.html" sandbox="allow-scripts allow-popups allow-popups-to-escape-sandbox"
   referrerPolicy="no-referrer" onLoad={()=>frame.current?.contentWindow?.postMessage({type:'alan-report',document:display},'*')}/>;
}

export function ReportSharing({route,selected,onSelect,previewReady}:{route:string;selected:string;onSelect:(id:string)=>void;previewReady:boolean}){
 const [versions,setVersions]=useState<ReportVersion[]|null>(null),[error,setError]=useState('');
 useEffect(()=>{
   const c=new AbortController();
   agentCall<ReportVersion[]>(route+'/versions',{},c.signal).then(items=>{
     if(!c.signal.aborted)setVersions(items);
   }).catch(e=>{if(!c.signal.aborted)setError(message(e))});
   return()=>c.abort();
 },[route]);
 return <section className="report-shares" aria-label="报告分享">
   {error&&<p role="alert">{error}</p>}
   {versions===null&&!error&&<p role="status">正在读取可分享的版本…</p>}
   {versions&&versions.length>1&&<label>分享版本<select value={selected} onChange={e=>onSelect(e.target.value)}>
     {versions.map(v=><option key={v.file_id||'original'} value={v.file_id||''}>{v.name}</option>)}
   </select></label>}
   {versions&&<ReportRecipients key={selected} route={route+'/shares'} fileId={selected} previewReady={previewReady}/>}
 </section>;
}

function ReportRecipients({route,fileId,previewReady}:{route:string;fileId:string;previewReady:boolean}){
 const [rows,setRows]=useState<Recipient[]|null>(null),[name,setName]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState(''),[link,setLink]=useState(''),[copied,setCopied]=useState(false);
 const linkInput=useRef<HTMLInputElement>(null);
 const version=fileId?'?file_id='+encodeURIComponent(fileId):'';
 useEffect(()=>setCopied(false),[link]);
 useEffect(()=>{const c=new AbortController();agentCall<Recipient[]>(route+version,{},c.signal).then(r=>{if(!c.signal.aborted)setRows(r)}).catch(e=>{if(!c.signal.aborted)setError(message(e))});return()=>c.abort()},[route,version]);
 async function grant(event:FormEvent){
  event.preventDefault();if(!name.trim()||busy||!previewReady)return;
  setBusy(true);setError('');
  try{const row=await agentCall<Recipient>(route+version,{method:'POST',body:JSON.stringify({name:name.trim()})});
   setRows(old=>[...(old||[]).filter(r=>r.id!==row.id),row]);setName('');setLink(row.id);
  }catch(e){setError(message(e))}finally{setBusy(false)}
 }
 async function revoke(row:Recipient){
  setBusy(true);setError('');
  try{const response=await fetch('/api/agent/'+route+'/'+row.id+version,{method:'DELETE',headers:{'X-Learning-Client':'1'}});
   if(!response.ok)throw Error('撤回失败，请重试');
   setRows(old=>(old||[]).filter(r=>r.id!==row.id));if(link===row.id)setLink('');
  }catch(e){setError(message(e))}finally{setBusy(false)}
 }
 const url=link?new URL('/?sharedReport='+encodeURIComponent(link),location.origin).href:'';
 async function copyLink(){
  try{await navigator.clipboard.writeText(url);setCopied(true)}
  catch{linkInput.current?.focus();linkInput.current?.select()}
 }
 return <>
   <form onSubmit={grant}><label>分享给学习账号<input value={name} maxLength={80} onChange={e=>setName(e.target.value)}/></label>
     <button disabled={busy||!rows||!name.trim()||!previewReady}>允许阅读</button></form>
   {rows?.map(r=><div className="report-recipient" key={r.id}><span>{r.name}</span><button type="button" onClick={()=>setLink(r.id)}>查看链接</button><button type="button" disabled={busy} onClick={()=>void revoke(r)}>撤回</button></div>)}
   {url&&<div className="report-recipient"><label>对方登录后可阅读<input ref={linkInput} aria-label="报告分享链接" value={url} readOnly onFocus={e=>e.target.select()}/></label>
     <button type="button" onClick={()=>void copyLink()}>{copied?'已复制':'复制链接'}</button></div>}
   {error&&<p role="alert">{error}</p>}
 </>;
}

export function SharedReport({grant}:{grant:string}){
 const [document,setDocument]=useState<ReportDocument|null>(null),[error,setError]=useState('');
 useEffect(()=>{
  const c=new AbortController();let pending=false;
  async function load(){
   if(pending||c.signal.aborted)return;
   pending=true;
   try{const next=await agentCall<ReportDocument>('shared-reports/'+encodeURIComponent(grant),{},c.signal);
    if(!c.signal.aborted){setDocument(next);setError('')}
   }catch(e){if(!c.signal.aborted){setDocument(null);setError(message(e))}}finally{pending=false}
  }
  void load();const timer=window.setInterval(()=>{if(!window.document.hidden)void load()},15000);
  window.addEventListener('focus',load);return()=>{c.abort();clearInterval(timer);window.removeEventListener('focus',load)};
 },[grant]);
 return <main className="shared-report"><header><strong>共享报告</strong><a href="/">返回阿蓝</a></header>
   {document?.partial&&<p role="status">这份报告的部分研究尚未完成。</p>}
   {document?<ReportFrame document={document}/>:<p role="status">{error||'正在读取报告…'}</p>}</main>;
}
