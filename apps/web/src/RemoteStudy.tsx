import {useState,useEffect} from 'react';
import {workspaceApi} from './StudyControls';
import type {InkStroke} from './CoursePdf';
import {type Snapshot} from './VisualStudy';
import type {CourseAsset} from './CourseFiles';

// Stroke IDs identify edits, not appearance. Ignore old transient pointer IDs and
// JSON property order when checking for potentially destructive replacements.
function appearance(lines:InkStroke[]){
  return JSON.stringify(lines.map(({tool,points,color,width})=>[tool,points,color,width]));
}

type Entry={id:string;asset:string;page:number;updated:number;level:string;revision:number};
export function RemoteStudy({user,assets,resume}:{user:string;assets:CourseAsset[];resume:(s:Snapshot)=>void}){
  const [rows,setRows]=useState<Entry[]>([]),[error,fail]=useState(''),[busy,lock]=useState(false);
  const refresh=()=>workspaceApi('checkpoints').then(v=>{setRows(v);fail('')}).catch(e=>fail(e.message));
  useEffect(()=>{void refresh()},[]);
  async function restore(row:Entry){
    lock(true);
    try{
      const value:Snapshot=await workspaceApi('checkpoints/'+row.id);
      const key='alan-ink:'+user+':'+value.asset+':'+value.page;
      const strokes=value.strokes;
      if(!Array.isArray(strokes))throw Error('此现场缺少笔迹数据，未更改本机内容。');
      const replace=()=>{
        const local:InkStroke[]=JSON.parse(localStorage.getItem(key)||'[]');
        if(local.length&&appearance(local)!==appearance(strokes)
          &&!confirm('本机这一页还有不同笔迹。要用已同步的笔迹替换吗？'))return false;
        localStorage.setItem(key,JSON.stringify(strokes));
        return true;
      };
      // Use the same page lock as the PDF editor. A cancelled restore writes nothing.
      if(!(await (navigator.locks?navigator.locks.request(key,replace):replace())))return;
      const selectionKey='alan-restore:'+user+':'+value.asset;
      try{
        if(value.selection)sessionStorage.setItem(selectionKey,JSON.stringify({page:value.page,selection:value.selection}));
        else sessionStorage.removeItem(selectionKey);
      }catch{/* The saved image still shows the selection. */}
      resume(value);
    }catch(e){fail((e as Error).message)}finally{lock(false)}
  }
  async function remove(r:Entry){
    if(!confirm('移除这份同步现场？课件、笔记和本机笔迹都会保留。'))return;
    try{await workspaceApi('checkpoints/'+r.id+'?revision='+r.revision,undefined,'DELETE');void refresh()}catch(e){fail((e as Error).message)}
  }
  if(!rows.length&&!error)return null;
  return <details className="study-control remote-study" style={{margin:'12px auto',maxWidth:810,width:'94%'}} onToggle={e=>{if(e.currentTarget.open)void refresh()}}>
    <summary>在其他设备上保留的课件{rows.length?` · ${rows.length} 份`:''}</summary>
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
