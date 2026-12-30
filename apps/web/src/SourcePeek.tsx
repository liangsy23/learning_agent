import {useEffect,useRef,useState} from 'react';
import {CoursePdf} from './CoursePdf';
import type {StudySource} from './StudyWorkspace';
import {CalmIcon} from './CalmIcon';

// A temporary reading surface keeps the live conversation, its draft and
// the material selected for the next question untouched.
export function SourcePeek({source,close,study}:{
  source:StudySource;close:()=>void;study:(s:StudySource)=>void
}){
  const dialog=useRef<HTMLDialogElement>(null);
  const [page,setPage]=useState(source.page||1);
  const [target,setTarget]=useState(()=>({key:crypto.randomUUID(),page,selection:source.selection}));
  const [failed,fail]=useState(false);
  const back=useRef(close);
  back.current=close;
  useEffect(()=>{
    const el=dialog.current!;
    el.showModal();
    function key(e:MessageEvent){
      if(e.origin===location.origin&&e.source===el.querySelector('iframe')?.contentWindow&&
        e.data?.type==='course-escape')back.current();
    }
    window.addEventListener('message',key);
    return ()=>{el.close();window.removeEventListener('message',key)};
  },[]);
  function jump(){
    setPage(source.page||1);
    setTarget({key:crypto.randomUUID(),page:source.page||1,selection:source.selection});
  }
  return <dialog ref={dialog} className="source-peek" aria-label="查看原文"
    onCancel={e=>{e.preventDefault();close()}} onClick={e=>{
      if(e.target===dialog.current&&e.clientX<dialog.current.getBoundingClientRect().left)close()
    }}>
    <div className="peek-header">
      <button type="button" className="peek-back" onClick={close} aria-label="返回对话"><CalmIcon name="back"/>返回对话</button>
      <strong title={source.name}>{source.name}</strong>
      {page!==source.page&&<button type="button" onClick={jump}>回到第 {source.page} 页</button>}
      <button type="button" aria-label="在学习中打开" onClick={()=>study({...source,page,selection:page===source.page?source.selection:undefined})}>去学习</button>
    </div>
    {failed?<div className="peek-error">这次没能打开原页。<button onClick={close}>返回查看摘录</button></div>:
      <CoursePdf asset={source.asset_id!} page={page} target={target} onPage={setPage} onFailure={()=>fail(true)}/>}
  </dialog>;
}
