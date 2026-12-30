import {ink} from './course-ink.js';
import {highlights} from './course-highlights.js';
import {getDocument,GlobalWorkerOptions} from './pdfjs/build/pdf.min.js';
import {EventBus,PDFViewer,PDFLinkService,PDFFindController,FindState} from './pdfjs/web/pdf_viewer.js';

const params = new URLSearchParams(location.search);
const asset = params.get('asset');
const input = document.querySelector('#page'), status = document.querySelector('#status');
let desired = Math.max(1, Number(params.get('page')) || 1), ready = false;
const bus = new EventBus();
const links = new PDFLinkService({eventBus:bus, externalLinkTarget:2});
const container = document.querySelector('#viewerContainer');
const finder = new PDFFindController({linkService:links,eventBus:bus});
const viewer = new PDFViewer({container,eventBus:bus,linkService:links,findController:finder});
const searchInput = document.querySelector('#phrase');
const findStatus = document.querySelector('#find-status');
const outline = document.querySelector('#outline');
const outlineButton = document.querySelector('#outline-button');
const reader = document.querySelector('#reader');
const fullDownload = params.get('full') === '1';
let task;
window.addEventListener('pagehide', event => {
  if (!event.persisted) void task?.destroy().catch(() => {});
});
function showFailure() {
  parent.postMessage({type:'course-pdf-error'},location.origin);
  status.hidden = false;
  status.textContent = '暂时无法预览。可以下载原件，或';
  const retry = document.createElement('button');
  retry.textContent = fullDownload ? '重试' : '重新载入整份课件';
  retry.onclick = () => {
    const next = new URL(location.href);
    next.searchParams.set('full', '1');
    next.searchParams.set('page', ready ? viewer.currentPageNumber : desired);
    location.replace(next);
  };
  status.append(retry);
}
const more=document.querySelector('#pdf-more'), tools=document.querySelector('#pdf-extras');
function setMore(open){more.setAttribute('aria-expanded',String(open))}
more.onmousedown=e=>e.preventDefault();
more.onclick=()=>setMore(more.getAttribute('aria-expanded')!=='true');
document.addEventListener('pointerdown',e=>{if(!tools.contains(e.target)&&e.target!==more)setMore(false)});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&more.getAttribute('aria-expanded')==='true'){setMore(false);more.focus()}});
tools.addEventListener('click',e=>{if(!e.target.closest('form')&&e.target.closest('button,a'))setMore(false)});
let lastWidth = 0, resizeFrame = 0, fitting = false, autoSize=true;
function fitReadingArea(){
  viewer.currentScaleValue='page-width';
}
new ResizeObserver(([entry]) => {
  const width = Math.round(entry.contentRect.width);
  if (!ready || !width || width === lastWidth || (!autoSize && viewer.currentScaleValue !== 'page-width')) return;
  lastWidth = width;
  // PDF.js may still have the previous layout's page as its scroll anchor.
  // Keep the point at the top of the current page while the column reflows.
  const page = viewer.currentPageNumber;
  const sheet = viewer.getPageView(page-1)?.div;
  const box = sheet?.getBoundingClientRect();
  // A narrow viewport can show several complete slides. The space above
  // the active slide is not a negative offset inside that slide.
  const top = box?.height ? Math.max(0,(container.getBoundingClientRect().top-box.top)/box.height) : 0;
  cancelAnimationFrame(resizeFrame);
  resizeFrame = requestAnimationFrame(() => {
    if (!ready || (!autoSize && viewer.currentScaleValue !== 'page-width')) return;
    if(restore || page!==viewer.currentPageNumber || !sheet?.isConnected) {
      fitReadingArea();
      return;
    }
    // PDF.js emits pagechanging for an intermediate page as it recomputes
    // the scale. Publishing that value would reset the selection and make
    // the parent frame navigate back to it after the reflow is complete.
    fitting = true;
    try {
      fitReadingArea();
      if(viewer.currentPageNumber!==page)viewer.currentPageNumber=page;
      const after=sheet.getBoundingClientRect();
      container.scrollBy(0,after.top-container.getBoundingClientRect().top+top*after.height);
      viewer.update();
    } finally { fitting = false; }
    if(viewer.currentPageNumber!==page)publishPage(viewer.currentPageNumber);
    position();
  });
}).observe(container);

function find(previous, repeat) {
  bus.dispatch('find', {
    source: searchInput,
    type: repeat ? 'again' : '',
    query: searchInput.value.trim(),
    caseSensitive: false,
    entireWord: false,
    highlightAll: true,
    findPrevious: previous,
    matchDiacritics: false,
  });
}
searchInput.addEventListener('input', () => { findStatus.textContent = ''; find(false, false); });
document.querySelector('#find').addEventListener('submit', event => {
  event.preventDefault();
  find(false, true);
});
document.querySelector('#find-prev').onclick = () => find(true, true);
function countMatches({current, total}) {
  if (total) findStatus.textContent = current + ' / ' + total;
}
bus.on('updatefindmatchescount', event => countMatches(event.matchesCount));
bus.on('updatefindcontrolstate', event => {
  if (event.state === FindState.NOT_FOUND) findStatus.textContent = searchInput.value.trim() ? '无匹配' : '';
  else countMatches(event.matchesCount);
});
document.querySelector('#fit-small').onclick = document.querySelector('#fit').onclick = () => { autoSize=false;fitReadingArea(); };

function outlineList(entries) {
  const list = document.createElement('ul');
  for (const entry of entries) {
    const item = document.createElement('li');
    if (entry.dest) {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = entry.title;
      button.onclick = () => {
        if (matchMedia('(max-width: 520px)').matches) setOutline(false);
        void links.goToDestination(entry.dest);
      };
      item.append(button);
    } else {
      const label = document.createElement('span');
      label.textContent = entry.title;
      item.append(label);
    }
    if (entry.items.length) item.append(outlineList(entry.items));
    list.append(item);
  }
  return list;
}
function setOutline(open) {
  outline.hidden = !open;
  reader.classList.toggle('has-outline', open);
  outlineButton.setAttribute('aria-expanded', String(open));
}
outlineButton.onclick = () => setOutline(outline.hidden);
links.setViewer(viewer);
const askPassage=document.querySelector('#ask-passage'),savePassage=document.querySelector('#save-passage');
savePassage.onmousedown=e=>e.preventDefault();
savePassage.onclick=()=>parent.postMessage({type:'course-pdf-save',page:viewer.currentPageNumber},location.origin);
document.addEventListener('selectionchange',()=>{
  savePassage.hidden=askPassage.hidden=!params.has('ink')||!getSelection()?.toString().trim();
});
askPassage.onmousedown=e=>e.preventDefault();
askPassage.onclick=()=>parent.postMessage({type:'course-pdf-ask',page:viewer.currentPageNumber},location.origin);

// A return anchor is separate from the page shown in a sent question. Save
// offsets relative to this page so changing the sidebar width does not move it.
let restore,focus;
function position(){
  if(!ready||restore||fitting)return;
  const page=viewer.currentPageNumber,el=viewer.getPageView(page-1)?.div;
  if(!el?.clientHeight)return;
  const box=el.getBoundingClientRect(),host=container.getBoundingClientRect();
  const zoom=viewer.currentScaleValue==='page-width'?'page-width':viewer.currentScale;
  parent.postMessage({type:'course-pdf-position',page,zoom,top:(host.top-box.top)/box.height,
    left:(host.left-box.left)/box.width},location.origin);
}
bus.on('updateviewarea',position);
function showTarget(page){
  if(!ready||viewer.currentPageNumber!==page||!rendered.has(page))return;
  const view=viewer.getPageView(page-1),el=view?.div;
  if(!el?.clientHeight||!view.pdfPage)return;
  el.querySelector('.reference-focus')?.remove();
  let first;
  if(focus?.page===page&&focus.selection?.rects?.length){
    const layer=document.createElement('div');
    layer.className='reference-focus';layer.setAttribute('aria-hidden','true');
    for(const [x,y,w,h] of focus.selection.rects){
      const box=document.createElement('span');
      const [left,top,width,height]=view.viewport.rotation===90?[1-y-h,x,h,w]:
        view.viewport.rotation===180?[1-x-w,1-y-h,w,h]:view.viewport.rotation===270?[y,1-x-w,h,w]:[x,y,w,h];
      Object.assign(box.style,{left:left*100+'%',top:top*100+'%',width:width*100+'%',height:height*100+'%'});
      first??=box;layer.append(box);
    }
    el.append(layer);
  }
  if(restore?.page!==page)return;
  const target=restore;restore=null;
  if(target.position){
    const box=el.getBoundingClientRect(),host=container.getBoundingClientRect();
    container.scrollBy(box.left-host.left+target.position.left*box.width,box.top-host.top+target.position.top*box.height);
  }else if(first){
    const bounds=first.getBoundingClientRect(),host=container.getBoundingClientRect();
    if(bounds.top<host.top||bounds.bottom>host.bottom||bounds.left<host.left||bounds.right>host.right)
      first.scrollIntoView({block:'center',inline:'nearest'});
  }
  position();
  parent.postMessage({type:'course-pdf-restored',page,key:target.key},location.origin);
}
function restoreTarget(target){
  if(!ready||!Number.isInteger(target.page)||target.page<1||target.page>viewer.pagesCount)return;
  document.querySelectorAll('.reference-focus').forEach(el=>el.remove());
  focus=target;restore=target;
  const zoom=target.position?.zoom;
  if(zoom==='page-width'||Number.isFinite(zoom)&&zoom>0){autoSize=false;viewer.currentScaleValue=zoom}
  go(target.page);
  requestAnimationFrame(()=>showTarget(target.page));
}
function go(page) {
  if (Number.isInteger(page) && page > 0) {
    desired = page;
    if (ready) {
      const target = Math.min(desired, viewer.pagesCount);
      if (viewer.currentPageNumber !== target) viewer.currentPageNumber = target;
      else if (desired !== target) parent.postMessage({type:'course-pdf-page',page:target},location.origin);
    }
  }
  input.value = String(viewer.currentPageNumber || desired);
}
window.addEventListener('message', event => {
  if(event.origin!==location.origin||event.source!==parent)return;
  if(event.data?.type==='course-pdf-go')go(event.data.page);
  if(event.data?.type==='course-pdf-restore')restoreTarget(event.data);
});
const previousPage=document.querySelector('#previous-page'),nextPage=document.querySelector('#next-page');
previousPage.onclick=()=>go(Math.max(1,viewer.currentPageNumber-1));
nextPage.onclick=()=>go(Math.min(viewer.pagesCount,viewer.currentPageNumber+1));
input.addEventListener('change', () => go(input.valueAsNumber));
input.addEventListener('keydown', e => {if(e.key === 'Enter') input.blur();});
document.querySelector('#smaller').onclick = () => {autoSize=false;viewer.decreaseScale()};
document.querySelector('#larger').onclick = () => {autoSize=false;viewer.increaseScale()};
const rendered = new Set();
const reportReady = page => parent.postMessage({type:'course-pdf-ready',page},location.origin);
function publishPage(page) {
  previousPage.disabled=page<=1;
  nextPage.disabled=page>=viewer.pagesCount;
  input.value = String(page);
  bus.dispatch('coursepagechanged',{pageNumber:page});
  parent.postMessage({type:'course-pdf-page',page},location.origin);
  if(rendered.has(page))reportReady(page);
}
bus.on('pagechanging', e => { if(ready && !fitting)publishPage(e.pageNumber) });
bus.on('pagerendered', event => {
  if (event.error && event.pageNumber === viewer.currentPageNumber) showFailure();
  if (!event.error) {
    event.source.div.dataset.pdfRotation=String(event.source.viewport.rotation);
    rendered.add(event.pageNumber);
    showTarget(event.pageNumber);
    if(ready && event.pageNumber === viewer.currentPageNumber)reportReady(event.pageNumber);
  } else rendered.delete(event.pageNumber);
});
bus.on('pagesinit', () => {
  fitReadingArea();
  ready = true;
  go(desired);
  parent.postMessage({type:'course-pdf-init',page:viewer.currentPageNumber},location.origin);
  input.max = document.querySelector('#total').textContent = String(viewer.pagesCount);
  input.disabled = false;
  status.hidden = true;
});
try {
  if (!/^[a-f0-9-]{36}$/i.test(asset || '')) throw new Error('no asset');
  const url = '/api/workspace/materials/' + asset + '/pdf';
  document.querySelector('#original').href = '/api/files/' + asset;
  document.querySelector('#original').hidden = false;
  GlobalWorkerOptions.workerSrc='/pdfjs/build/pdf.worker.min.js';
  // Do not race a full stream against hundreds of small range requests.
  // Unseekable responses (including converted slides) still load as a whole.
  let doc;
  for(let attempt=0; ;attempt++){
    task = getDocument({url,cMapUrl:'/pdfjs/cmaps/',cMapPacked:true,standardFontDataUrl:'/pdfjs/standard_fonts/',
      disableAutoFetch:true,disableStream:!fullDownload,disableRange:fullDownload,rangeChunkSize:1024*1024,
      wasmUrl:'/pdfjs/wasm/',iccUrl:'/pdfjs/iccs/',isEvalSupported:false});
    try{
      doc = await task.promise;
      break;
    }catch(error){
      // The library worker may already be rendering this newly uploaded slide deck.
      if(error?.status!==409||attempt>=30)throw error;
      status.textContent = '正在转换幻灯片，完成后会自动打开。';
      await task.destroy();
      await new Promise(resolve=>setTimeout(resolve,2000));
    }
  }
  highlights(asset,bus,go);
  if(params.has('ink')) ink(asset,params.get('ink'),bus,viewer);
  links.setDocument(doc);
  viewer.setDocument(doc);
  void doc.getOutline().then(entries => {
    if (entries?.length) {
      outline.append(outlineList(entries));
      outlineButton.hidden = false;
    }
  }).catch(() => {});
} catch {
  if (task) showFailure();
  else status.textContent = '这份课件的链接无效，请从资料库重新打开。';
}

window.addEventListener('keydown',event=>{
  if(event.key==='Escape'&&!event.defaultPrevented&&!params.has('ink'))
    parent.postMessage({type:'course-escape'},location.origin);
});
