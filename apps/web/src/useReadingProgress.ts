import {useEffect,useLayoutEffect,useRef,useState,type RefObject} from 'react';
import type {Api} from './CalmApp';
import type {StudySource} from './StudyWorkspace';

const path='workspace/reading-state';
function locationOf(source?:StudySource) {
  if(source?.note_id)return source.note_id==='new'?'':'note:'+source.note_id;
  if(source?.asset_id)return [source.asset_id,source.page||1,source.recording_id,source.segment||0,source.start_ms].join(':');
  return '';
}

/** A PDF owns its scroll inside an iframe. Once the selected page is actually
 * rendered, its position can be saved even if the parent never scrolls. */
export function useReadingProgress(request:Api,source:StudySource,title:string,ready:boolean,
  scroll:RefObject<HTMLDivElement|null>) {
  const key=locationOf(source);
  const [failed,setFailed]=useState(false);
  const latest=useRef({source,title,request,key,ready});
  latest.current={source,title,request,key,ready};
  const last=useRef(''), writing=useRef(false), pending=useRef(false), alive=useRef(true);
  const disturbed=useRef(false),timer=useRef(0),restored=useRef(false);
  const save=()=>{
    const data=latest.current;
    if(!data.key||!data.ready||!alive.current)return;
    if(writing.current){pending.current=true;return;}
    const position=Math.max(0,Math.round(scroll.current?.scrollTop||0));
    const stamp=data.key+':'+position;
    if(last.current===stamp)return;
    writing.current=true;
    void data.request(path,{method:'PUT',keepalive:true,headers:{'Content-Type':'application/json'},
      body:JSON.stringify({source:data.source,title:data.title.slice(0,240),position})}).then(()=>{
        last.current=stamp;
        if(alive.current)setFailed(false);
      }).catch(()=>{if(alive.current&&latest.current.key===data.key)setFailed(true);})
      .finally(()=>{
        writing.current=false;
        if(pending.current){pending.current=false;save();}
      });
  };
  const schedule=()=>{
    window.clearTimeout(timer.current);
    if(!document.hidden&&latest.current.ready)timer.current=window.setTimeout(save,1200);
  };
  useLayoutEffect(()=>{
    alive.current=true;
    window.addEventListener('pagehide',save);
    return()=>{
      window.removeEventListener('pagehide',save);
      window.clearTimeout(timer.current);
      save();
      alive.current=false;
    };
  },[]);
  useEffect(()=>{
    if(!key||!ready)return;
    let cancelled=false;
    disturbed.current=false;
    setFailed(false);
    if(!restored.current) {
      restored.current=true;
      void latest.current.request(path+'?history=true').then(result=>{
        const state=result?.history?.find((entry:{source:StudySource})=>locationOf(entry.source)===key)||result;
        if(cancelled||disturbed.current||key!==latest.current.key||locationOf(state?.source)!==key)return;
        if(scroll.current)scroll.current.scrollTop=state.position||0;
        last.current=key+':'+Math.round(scroll.current?.scrollTop||0);
      }).catch(()=>{});
    }
    schedule();
    const visibility=()=>document.hidden?save():schedule();
    document.addEventListener('visibilitychange',visibility);
    return()=>{cancelled=true;window.clearTimeout(timer.current);document.removeEventListener('visibilitychange',visibility);};
  },[key,ready]);
  useEffect(()=>{
    if(!failed)return;
    window.addEventListener('online',save);
    return()=>window.removeEventListener('online',save);
  },[failed]);
  return {save,failed,onScroll:()=>{disturbed.current=true;schedule();}};
}
