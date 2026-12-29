import {useEffect, useRef} from 'react';

/** Bind the actual reading viewport to the same page used by questions and annotations. */
export type InkStroke={
  tool:'pen'|'erase'|'arrow'; points:number[][]; id?:string; color?:string; width?:number;
};
// Older snapshots only have the raster image and must not be paired with new page strokes.
export type ReaderSelection={kind:'text'|'region';text?:string;rects?:number[][]};
export type PdfPosition={page:number;zoom:number|'page-width';left:number;top:number};
export type ReaderTarget={key:string;page:number;position?:PdfPosition;selection?:ReaderSelection};

// PDF.js displays a page after applying its own rotation. Normalize every
// corner back into the unrotated page before passing it to the workspace.
function region(left:number,top:number,right:number,bottom:number,rotation:number){
  const w=right-left,h=bottom-top;
  if(rotation===90)return [top,1-right,h,w];
  if(rotation===180)return [1-right,1-bottom,w,h];
  if(rotation===270)return [1-bottom,left,h,w];
  return [left,top,w,h];
}

export type Crop={region?:number[];page:number;image:string;strokes?:InkStroke[];selection?:{tool:string;points:number[][]}};
export function CoursePdf({asset, page, onPage,onReady,onFailure,userKey,onCrop,target,onPosition,onAskSelection,onSaveSelection,onTargetReady}: {
  target?:ReaderTarget;onTargetReady?:(key:string)=>void;onPosition?:(position:PdfPosition)=>void;onAskSelection?:()=>void;onSaveSelection?:()=>void;userKey?:string;onCrop?:(crop:Crop)=>void;onFailure?:()=>void;asset:string; page:number; onPage:(page:number)=>void;onReady?:(page:number)=>void}) {
  const frame = useRef<HTMLIFrameElement>(null);
  const current = useRef({page,onPage,onReady,onFailure,onCrop,onPosition,onAskSelection,onSaveSelection,target,onTargetReady});
  current.current = {page,onPage,onReady,onFailure,onCrop,onPosition,onAskSelection,onSaveSelection,target,onTargetReady};
  const first = useRef({asset,page});
  if(first.current.asset !== asset) first.current = {asset,page};
  function restore(){
    const target=current.current.target;
    if(target&&target.page===current.current.page)
      frame.current?.contentWindow?.postMessage({type:'course-pdf-restore',...target},location.origin);
  }
  useEffect(restore,[target?.key]);
  useEffect(()=>{
    function moved(event:MessageEvent) {
      if(event.origin !== location.origin || event.source !== frame.current?.contentWindow) return;
      if(event.data?.type==='course-pdf-error'){current.current.onFailure?.();return}
      const next = event.data?.page;
      if(!Number.isInteger(next)||next<=0)return;
      if(event.data.type==='course-pdf-init')restore();
      if(event.data.type==='course-pdf-restored'&&current.current.target?.key===event.data.key)
        current.current.onTargetReady?.(event.data.key);
      if(event.data.type==='course-pdf-save')current.current.onSaveSelection?.();
      if(event.data.type==='course-pdf-ask')current.current.onAskSelection?.();
      if(event.data.type==='course-pdf-position'&&next===current.current.page){
        const {left,top,zoom}=event.data;
        if(Number.isFinite(left)&&Number.isFinite(top)&&(zoom==='page-width'||Number.isFinite(zoom)))
          current.current.onPosition?.({page:next,left,top,zoom});
      }
      if(event.data.type==='course-crop' && typeof event.data.image==='string' && event.data.image.startsWith('data:image/png;base64,') && event.data.image.length<=2800000){
        const points=event.data.selection?.points||[];
        const xs=points.map((p:number[])=>p[0]),ys=points.map((p:number[])=>p[1]);
        const bounds=points.length?region(Math.min(...xs),Math.min(...ys),Math.max(...xs),Math.max(...ys),event.data.rotation):undefined;
        current.current.onCrop?.({region:bounds,page:next,image:event.data.image,selection:event.data.selection,strokes:event.data.strokes});
      }
      if(event.data.type==='course-pdf-ready')current.current.onReady?.(next);
      if(event.data.type==='course-pdf-page' && next !== current.current.page)current.current.onPage(next);
    }
    window.addEventListener('message',moved);
    return ()=>window.removeEventListener('message',moved);
  },[]);
  useEffect(()=>{frame.current?.contentWindow?.postMessage({type:'course-pdf-go',page},location.origin);},[page,asset]);
  return <iframe ref={frame} title="课件原页" src={'/course-pdf.html?asset='+encodeURIComponent(asset)+'&page='+first.current.page+(userKey&&onCrop?'&ink='+encodeURIComponent(userKey):'')}/>;
}

export function selectedPassage(container:HTMLElement|null) {
  const pdf = container?.querySelector<HTMLIFrameElement>('iframe[title="课件原页"]');
  const selection = pdf ? pdf.contentWindow?.getSelection() : window.getSelection();
  if(!selection?.rangeCount || (!pdf && !container?.contains(selection.getRangeAt(0).commonAncestorContainer))) return {};
  const text=selection.toString().trim();
  if(!text)return {};
  if(text.length>2000)return {error:'请将选段缩短到 2000 字以内。'};
  if(!pdf)return {text};
  const range=selection.getRangeAt(0);
  const node=range.commonAncestorContainer;
  const layer=(node.nodeType===1?node as Element:node.parentElement)?.closest('.textLayer');
  const parent=layer?.closest<HTMLElement>('[data-page-number]');
  if(!layer||!parent)return {error:'请在同一页内选中文字。'};
  const box=layer.getBoundingClientRect(),rotation=Number(parent.dataset.pdfRotation)||0;
  const ratio=(n:number)=>Math.max(0,Math.min(1,n));
  const rects=Array.from(range.getClientRects()).map(r=>region(
    ratio((r.left-box.left)/box.width),ratio((r.top-box.top)/box.height),
    ratio((r.right-box.left)/box.width),ratio((r.bottom-box.top)/box.height),rotation
  )).filter(r=>r[2]>0&&r[3]>0);
  // Avoid dropping the focus overlay on dense, glyph-by-glyph text layers.
  const compact:number[][]=[];
  const step=Math.max(1,Math.ceil(rects.length/64));
  for(let i=0;i<rects.length;i+=step){
    const row=rects.slice(i,i+step);
    const x=Math.min(...row.map(r=>r[0])),y=Math.min(...row.map(r=>r[1]));
    compact.push([x,y,Math.max(...row.map(r=>r[0]+r[2]))-x,Math.max(...row.map(r=>r[1]+r[3]))-y]);
  }
  return {text,page:Number(parent.dataset.pageNumber),rects:compact};
}
