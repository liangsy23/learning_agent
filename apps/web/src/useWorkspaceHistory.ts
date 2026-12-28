import {useEffect,useRef,useState} from 'react';

// Browser history only receives an opaque key. Search text, reading positions
// and account-specific references live in this mounted workspace.
export function useWorkspaceHistory<T extends {label:string}>(capture:()=>T,restore:(saved?:T)=>void){
  const pages=useRef(new Map<string,T>());
  const current=useRef(crypto.randomUUID() as string);
  const [previous,setPrevious]=useState<string>();
  const callbacks=useRef({capture,restore});callbacks.current={capture,restore};
  useEffect(()=>{
    history.replaceState({workspace:current.current},'');
    const pop=(event:PopStateEvent)=>{
      pages.current.set(current.current,callbacks.current.capture());
      const key=event.state?.workspace;
      current.current=typeof key==='string'?key:crypto.randomUUID();
      setPrevious(event.state?.previous);
      callbacks.current.restore(pages.current.get(current.current));
    };
    window.addEventListener('popstate',pop);
    return()=>window.removeEventListener('popstate',pop);
  },[]);
  function push(path:string){
    const previous=current.current;
    pages.current.set(previous,callbacks.current.capture());
    current.current=crypto.randomUUID();
    history.pushState({workspace:current.current,previous},'',path);
    setPrevious(previous);
  }
  function replace(path:string){history.replaceState(history.state,'',path);}
  const back=previous?pages.current.get(previous):undefined;
  return {push,replace,back};
}
