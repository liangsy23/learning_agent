import {useEffect, useRef} from 'react';

/** Bind the actual reading viewport to the same page used by questions and annotations. */
export function CoursePdf({asset, page, onPage,onReady}: {asset:string; page:number; onPage:(page:number)=>void;onReady?:(page:number)=>void}) {
  const frame = useRef<HTMLIFrameElement>(null);
  const current = useRef({page,onPage,onReady});
  current.current = {page,onPage,onReady};
  const first = useRef({asset,page});
  if(first.current.asset !== asset) first.current = {asset,page};
  useEffect(()=>{
    function moved(event:MessageEvent) {
      if(event.origin !== location.origin || event.source !== frame.current?.contentWindow) return;
      const next = event.data?.page;
      if(!Number.isInteger(next)||next<=0)return;
      if(event.data.type==='course-pdf-ready')current.current.onReady?.(next);
      if(event.data.type==='course-pdf-page' && next !== current.current.page)current.current.onPage(next);
    }
    window.addEventListener('message',moved);
    return ()=>window.removeEventListener('message',moved);
  },[]);
  useEffect(()=>{frame.current?.contentWindow?.postMessage({type:'course-pdf-go',page},location.origin);},[page,asset]);
  return <iframe ref={frame} title="课件原页" src={'/course-pdf.html?asset='+asset+'&page='+first.current.page}/>;
}

export function selectedPassage(container:HTMLElement|null) {
  const pdf = container?.querySelector<HTMLIFrameElement>('iframe[title="课件原页"]');
  const selection = pdf ? pdf.contentWindow?.getSelection() : window.getSelection();
  if(!selection?.rangeCount || (!pdf && !container?.contains(selection.getRangeAt(0).commonAncestorContainer))) return {};
  const text = selection?.toString().trim().slice(0,2000);
  const anchor = selection?.anchorNode;
  const page = pdf && text && anchor?.parentElement?.closest<HTMLElement>('[data-page-number]')?.dataset.pageNumber;
  return {text, page:page ? Number(page) : undefined};
}
