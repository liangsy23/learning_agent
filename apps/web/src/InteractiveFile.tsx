import {useEffect,useRef,useState} from 'react';
import {createPortal} from 'react-dom';
import type {ChatFile} from './AgentClient';

export function InteractiveFile({file,close,ready}:{file:ChatFile;close:()=>void;ready?:()=>void}){
  const dialog=useRef<HTMLDialogElement>(null);
  const [zoom,setZoom]=useState(1), [reload,setReload]=useState(0);
  useEffect(()=>{
    const el=dialog.current!;
    el.showModal();
    return()=>el.close();
  },[]);
  const [body,setBody]=useState(''), [error,setError]=useState('');
  useEffect(()=>{
    const abort=new AbortController();
    void fetch('/api/agent/files/'+encodeURIComponent(file.id)+'/interactive',{signal:abort.signal})
      .then(async r=>{
        if(!r.ok||!r.headers.get('Content-Type')?.includes('text/html'))throw Error();
        const html=await r.text();
        if(!abort.signal.aborted)setBody(html);
      }).catch(()=>{if(!abort.signal.aborted)setError('暂时无法打开交互文件，请检查网络和资料权限，或下载原件。')});
    return()=>abort.abort();
  },[file.id]);
  const policy="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; connect-src 'none'; frame-src 'none'; base-uri 'none'; form-action 'none'";

  return createPortal(<dialog className="interactive-file" ref={dialog} onCancel={close} aria-label={file.name}>
    <div><strong>{file.name}</strong>
      <button onClick={()=>setZoom(z=>Math.max(.5,z-.25))} aria-label="缩小">−</button>
      <button onClick={()=>setZoom(z=>Math.min(3,z+.25))} aria-label="放大">＋</button>
      <button onClick={()=>{setReload(n=>n+1);setZoom(1)}}>复位</button>
      <button onClick={close}>返回</button></div>
    <section>{body?<iframe key={reload} onLoad={ready} srcDoc={'<meta http-equiv="Content-Security-Policy" content="'+policy+'">'+body} sandbox="allow-scripts" referrerPolicy="no-referrer"
      title={file.name} style={{transform:'scale('+zoom+')'}}/>:<p role="status">{error||'正在读取交互文件…'}</p>}</section>
  </dialog>,document.body);
}
