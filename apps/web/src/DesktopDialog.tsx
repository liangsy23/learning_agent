import {useEffect,useRef,type ReactNode} from 'react';
import {CalmIcon} from './CalmIcon';

export function DesktopDialog({title,close,children,open=true}:{title:string;close:()=>void;children:ReactNode;open?:boolean}){
 const box=useRef<HTMLElement>(null),closeRef=useRef(close);closeRef.current=close;
 useEffect(()=>{
  if(!open)return;
  const previous=document.activeElement as HTMLElement|null;
  (box.current?.querySelector<HTMLElement>('[data-initial-focus]')||box.current?.querySelector<HTMLElement>('input,select,textarea,button'))?.focus();
  const key=(e:KeyboardEvent)=>{
   if(e.key==='Escape'){e.preventDefault();closeRef.current();}
   if(e.key==='Tab'){
    const list=Array.from(box.current?.querySelectorAll<HTMLElement>('button:not(:disabled),input:not(:disabled),select:not(:disabled),textarea:not(:disabled),a[href]')||[]).filter(el=>el.getClientRects().length);
    const first=list[0],last=list.at(-1);
    if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus();}
    else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus();}
   }
  };
  document.addEventListener('keydown',key);
  return()=>{document.removeEventListener('keydown',key);if(previous?.isConnected)previous.focus();};
 },[open]);
 return <div className="desktop-overlay" hidden={!open} onMouseDown={e=>{if(e.target===e.currentTarget)close()}}><section ref={box} className="desktop-dialog" role="dialog" aria-modal="true" aria-label={title}><header><h2>{title}</h2><button type="button" aria-label="关闭" onClick={close}><CalmIcon name="close"/></button></header>{children}</section></div>;
}
