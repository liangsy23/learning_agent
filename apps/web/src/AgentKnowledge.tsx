import {useEffect,useRef,useState} from 'react';
import {agentCall} from './AgentClient';
type Collection={id:string;title:string;state:string;error:string;progress:{percent?:number};assets?:File[]};
type File={id:string;name:string;size:number};
export function AgentKnowledge({selected,onChange,assets=[]}:{selected:string[];onChange:(ids:string[],titles:string[])=>void;assets?:{id:string;course?:string|null}[]}){
 const courses=new Map(assets.map(a=>[a.id,a.course]));
 const [rows,setRows]=useState<Collection[]>([]),[files,setFiles]=useState<File[]>([]),[creating,setCreating]=useState(false),[title,setTitle]=useState(''),[ids,setIds]=useState<string[]>([]),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const submission=useRef<{id:string;title:string;asset_ids:string[]}|null>(null);
 async function load(){setRows(await agentCall<Collection[]>('knowledge'));}
 useEffect(()=>{void load().catch(e=>setError(e.message));const t=setInterval(()=>void load().catch(e=>setError(e.message)),2000);return()=>clearInterval(t);},[]);
 async function prepare(){
  try{const response=await fetch('/api/files');if(!response.ok)throw new Error('资料列表未能读取');setFiles(await response.json());setTitle('');setIds([]);submission.current=null;setCreating(true);setError('');}catch(e){setError((e as Error).message);}
 }
 async function save(){
  setBusy(true);setError('');
  try{
   submission.current??={id:crypto.randomUUID(),title:title.trim(),asset_ids:ids};
   await agentCall('knowledge',{method:'POST',body:JSON.stringify(submission.current)});setCreating(false);submission.current=null;await load();
  }catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 const state=(r:Collection)=>r.state==='ready'?'可以使用':r.state==='queued'?'正在排队':r.state==='indexing'?`正在准备${r.progress.percent?' · '+Math.round(r.progress.percent)+'%':''}`:r.error||'需要重新准备';
 return <div className="agent-knowledge">
 {creating?<><label>资料组名称<input value={title} maxLength={160} disabled={busy||!!submission.current} onChange={e=>setTitle(e.target.value)} placeholder="例如：电路实验讲义"/></label><div className="agent-knowledge-list">{files.map(file=><label key={file.id}><input type="checkbox" checked={ids.includes(file.id)} disabled={busy||!!submission.current} onChange={()=>setIds(old=>old.includes(file.id)?old.filter(v=>v!==file.id):[...old,file.id])}/><span>{file.name}</span></label>)}</div>{!files.length&&<p className="calm-muted">先通过加号上传资料，再在这里选择。</p>}<button type="button" className="agent-card-submit" disabled={busy||!title.trim()||!ids.length} onClick={()=>void save()}>{submission.current?'核对并重试':'准备这组资料'}</button></>:<><p className="calm-muted">选定后，阿蓝会从这些资料中查找内容。</p><div className="agent-knowledge-list">{rows.map(row=><label key={row.id}><input type="checkbox" checked={selected.includes(row.id)} disabled={row.state!=='ready'&&!selected.includes(row.id)} onChange={()=>{const next=selected.includes(row.id)?selected.filter(v=>v!==row.id):[...selected,row.id];onChange(next,rows.filter(r=>next.includes(r.id)).map(r=>r.title));}}/><span><strong>{row.title}</strong><small>{state(row)}{row.assets?.length?' · '+row.assets.length+' 份资料':''}</small>
   {row.assets?.map(file=><small key={file.id} className="chat-group-member">
     {file.name}{courses.get(file.id)&&<span> · {courses.get(file.id)}</span>}
   </small>)}</span></label>)}</div><button type="button" className="plain" onClick={()=>void prepare()}>添加一组资料</button></>}
 {error&&<p role="alert">{error}</p>}
 </div>;
}
