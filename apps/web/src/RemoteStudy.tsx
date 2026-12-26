import {useState,useEffect} from 'react';
import {workspaceApi} from './StudyControls';
import {snapshotKey,type Snapshot} from './VisualStudy';
import type {CourseAsset} from './CourseFiles';

type Entry={id:string;asset:string;page:number;updated:number;level:string;revision:number};
export function RemoteStudy({user,assets,resume}:{user:string;assets:CourseAsset[];resume:(s:Snapshot)=>void}){
  const [rows,setRows]=useState<Entry[]>([]),[error,fail]=useState(''),[busy,lock]=useState(false);
  const refresh=()=>workspaceApi('checkpoints').then(v=>{setRows(v);fail('')}).catch(e=>fail(e.message));
  useEffect(()=>{void refresh()},[]);
  async function restore(row:Entry){
    lock(true);
    try{
      const {strokes,...value}=await workspaceApi('checkpoints/'+row.id);
      const key='alan-ink:'+user+':'+value.asset+':'+value.page;
      const old=localStorage.getItem(key);
      const ink=strokes.map(({tool,points}:{tool:string;points:number[][]})=>({page:value.page,tool,points}));
      if(old&&JSON.parse(old).length&&JSON.stringify(JSON.parse(old).map(({tool,points}:any)=>({tool,points})))!==JSON.stringify(strokes)
        &&!confirm('本机这一页还有不同笔迹。要用已同步的笔迹替换吗？'))return;
      localStorage.setItem(key,JSON.stringify(ink));
      if(value.selection)sessionStorage.setItem('alan-restore:'+user+':'+value.asset,JSON.stringify({page:value.page,selection:value.selection}));
      try{localStorage.setItem(snapshotKey(user),JSON.stringify(value))}catch{/* Server copy remains available. */}
      resume(value);
    }catch(e){fail((e as Error).message)}finally{lock(false)}
  }
  async function remove(r:Entry){
    if(!confirm('移除这份同步现场？课件、笔记和本机笔迹都会保留。'))return;
    try{await workspaceApi('checkpoints/'+r.id+'?revision='+r.revision,undefined,'DELETE');void refresh()}catch(e){fail((e as Error).message)}
  }
  return <details className="study-control remote-study" style={{margin:'12px auto',maxWidth:810,width:'94%'}} onToggle={e=>{if(e.currentTarget.open)void refresh()}}>
    <summary>跨设备接续 · {rows.length} 份近期现场</summary>
    <small>在另一台设备的圈选伴读中点「同步现场」，再用相同账号打开这里。</small>
    <button type="button" onClick={()=>void refresh()}>刷新列表</button>
    {rows.map(r=><article key={r.id}>
      <strong>{assets.find(a=>a.id===r.asset)?.name||'课件'} · 第 {r.page} 页</strong>
      <p>{new Date(r.updated).toLocaleString()} · {r.level} · 版本 {r.revision}</p>
      <button disabled={busy} onClick={()=>void restore(r)}>恢复学习现场</button>　<button disabled={busy} onClick={()=>void remove(r)}>移除同步记录</button>
    </article>)}
    {error&&<p role="alert">{error}</p>}
  </details>
}
