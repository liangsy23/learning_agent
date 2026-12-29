import {useEffect,useRef,useState} from 'react';

// Browser history only receives an opaque key. Search text, reading positions
// and account-specific references live in this mounted workspace.
export function useWorkspaceHistory<T extends {label:string}>(capture:()=>T,restore:(saved?:T,layerOnly?:boolean)=>void){
  const pages=useRef(new Map<string,T>());
  // A drawer shares its underlying page. Closing it must not remount the PDF,
  // discard a live selection or seek the audio back to when the drawer opened.
  const roots=useRef(new Map<string,string>());
  const root=(key:string)=>roots.current.get(key)||key;
  const current=useRef(crypto.randomUUID() as string);
  const [previous,setPrevious]=useState<string>();
  const callbacks=useRef({capture,restore});callbacks.current={capture,restore};
  useEffect(()=>{
    history.replaceState({workspace:current.current},'');
    const pop=(event:PopStateEvent)=>{
      const leaving=root(current.current);
      pages.current.set(current.current,callbacks.current.capture());
      const key=event.state?.workspace;
      current.current=typeof key==='string'?key:crypto.randomUUID();
      setPrevious(event.state?.previous);
      callbacks.current.restore(pages.current.get(current.current),leaving===root(current.current));
    };
    window.addEventListener('popstate',pop);
    return()=>window.removeEventListener('popstate',pop);
  },[]);
  function push(path:string,layer=false){
    const previous=current.current;
    pages.current.set(previous,callbacks.current.capture());
    current.current=crypto.randomUUID();
    if(layer)roots.current.set(current.current,root(previous));
    history.pushState({workspace:current.current,previous},'',path);
    setPrevious(previous);
  }
  function replace(path:string){history.replaceState(history.state,'',path);}
  const back=previous?pages.current.get(previous):undefined;
  return {push,replace,back,layer:roots.current.has(current.current),pushLayer:()=>push(location.href,true)};
}
