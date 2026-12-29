import {useEffect,useState} from 'react';
import {type Api,jsonBody} from './CalmApp';
import {DesktopDialog} from './DesktopDialog';
import './pageAnnotation.css';

type Mark={asset_id:string;page:number;annotation:string;annotation_version:string;previous_annotation?:string};
type Draft={base:Mark;text:string};
type Options={request:Api;asset?:string;page:number;ready:boolean;material?:Mark;sync:number;onSaved:()=>void};

/** Keep the edited page independent of the reader's current page. A page
 * change or a delayed badge request must never reset an open draft. */
export function usePageAnnotation({request,asset,page,ready,material,sync,onSaved}:Options){
  const [badge,setBadge]=useState<Mark|null>(null);
  const [opened,setOpened]=useState<number|null>(null);
  const [draft,setDraft]=useState<Draft|null>(null);
  const [conflict,setConflict]=useState<Mark|null>(null);
  const [retry,setRetry]=useState(0);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState('');
  const current=badge&&badge.asset_id===asset&&badge.page===page?badge:null;
  const lookup=async(id:string,n:number,signal?:AbortSignal):Promise<Mark>=>{
    const result=await request('workspace/materials/'+id+'?page='+n+'&annotation_only=true',{signal});
    if(result.asset_id!==id||result.page!==n||!result.annotation_version)throw Error('资料已更新，请重新打开这一页。');
    return result;
  };

  useEffect(()=>{
    if(!asset||!ready||opened!==null)return;
    if(material?.page===page&&material.asset_id===asset){setBadge(material);return;}
    const c=new AbortController();
    // While skimming, skip transient pages. A missing badge never blocks the reader.
    const timer=window.setTimeout(()=>{void lookup(asset,page,c.signal).then(m=>{
      if(!c.signal.aborted)setBadge(m);
    }).catch(()=>{});},450);
    return()=>{window.clearTimeout(timer);c.abort();};
  },[asset,page,ready,opened,sync,material]);
  useEffect(()=>{
    if(!asset||opened===null||draft)return;
    const c=new AbortController();
    void lookup(asset,opened,c.signal).then(base=>{
      if(!c.signal.aborted){setDraft({base,text:base.annotation});setBadge(base);}
    }).catch(e=>{if(!c.signal.aborted)setError(e.message||'批注暂时没有取回。');});
    return()=>c.abort();
  },[opened,asset,retry,!!draft]);

  function close(){
    if(busy||draft&&draft.text!==draft.base.annotation&&!confirm('放弃这次修改？'))return;
    setOpened(null);setDraft(null);setConflict(null);setError('');
  }
  function saved(mark:Mark){
    setBadge(mark);setOpened(null);setDraft(null);setConflict(null);setError('');onSaved();
  }
  async function save(revert=false){
    if(!draft||busy||conflict)return;
    const {base}=draft;
    const text=revert?base.previous_annotation:draft.text;
    if(text===undefined)return;
    setBusy(true);setError('');
    try{
      const result=await request('workspace/annotation',jsonBody({asset_id:base.asset_id,page:base.page,
        version:base.annotation_version,content:text},'PUT'));
      saved(result);
    }catch(e){
      try{
        const latest=await lookup(base.asset_id,base.page);
        if(latest.annotation===text){saved(latest);return;}
        if(latest.annotation_version!==base.annotation_version){setConflict(latest);return;}
      }catch{ /* Keep the editor and its original version available to retry. */ }
      setError((e as Error).message||'还没确认保存结果，请重试。');
    }finally{setBusy(false);}
  }
  const button=asset?<button type="button" className="page-annotation-button" disabled={!ready}
    onClick={()=>{setError('');setDraft(null);setOpened(page);}}>{current?.annotation?'查看批注':'本页批注'}</button>:null;
  const editor=opened!==null?<div className="next-dialog page-annotation"><DesktopDialog
    title={'第 '+opened+' 页批注'} close={close}>
    {draft?<><label>批注内容<textarea rows={6} maxLength={8000} disabled={busy}
      value={draft.text} onChange={e=>setDraft({...draft,text:e.target.value})}/></label>
      {draft.text.length>=7800&&<small>{draft.text.length} / 8000</small>}
      {!conflict&&draft.text===draft.base.annotation&&draft.base.previous_annotation!==undefined&&
        <details><summary>上一次写入前的批注</summary>
          <blockquote>{draft.base.previous_annotation||'原来没有批注'}</blockquote>
          <button type="button" disabled={busy} onClick={()=>void save(true)}>撤销上次写入</button>
        </details>}
      {conflict?<section aria-label="比较两份批注">
        <p>另一端已更新。这里保留了你的修改，下面是另一端的版本。</p>
        <blockquote>{conflict.annotation||'另一端已清空这条批注。'}</blockquote>
        <button type="button" onClick={()=>{setDraft({base:conflict,text:conflict.annotation});setConflict(null);}}>采用另一端版本</button>
        <button type="button" onClick={()=>{setDraft({...draft,base:conflict});setConflict(null);}}>保留我的，继续编辑</button>
      </section>:<button disabled={busy||draft.text===draft.base.annotation} type="button" className="desktop-primary"
        onClick={()=>void save()}>{busy?'保存中…':'保存批注'}</button>}
      {busy&&<p role="status">正在同步批注，首次保存大文件可能需要一点时间。</p>}
    </>:!error&&<p role="status">正在取回这一页的批注…</p>}
    {error&&<p role="alert">{error} {!draft&&<button type="button" onClick={()=>{setError('');setRetry(n=>n+1);}}>重试</button>}</p>}
  </DesktopDialog></div>:null;
  return {button,editor};
}
