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
let lastWidth = 0;
let resizeFrame = 0;
new ResizeObserver(([entry]) => {
  const width = Math.round(entry.contentRect.width);
  if (!ready || !width || width === lastWidth || viewer.currentScaleValue !== 'page-width') return;
  lastWidth = width;
  cancelAnimationFrame(resizeFrame);
  resizeFrame = requestAnimationFrame(() => {
    if (ready && viewer.currentScaleValue === 'page-width') viewer.currentScaleValue = 'page-width';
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
document.querySelector('#fit').onclick = () => { viewer.currentScaleValue = 'page-width'; };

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
  if(event.origin === location.origin && event.source === parent && event.data?.type === 'course-pdf-go') go(event.data.page);
});
input.addEventListener('change', () => go(input.valueAsNumber));
input.addEventListener('keydown', e => {if(e.key === 'Enter') input.blur();});
document.querySelector('#smaller').onclick = () => viewer.decreaseScale();
document.querySelector('#larger').onclick = () => viewer.increaseScale();
const rendered = new Set();
const reportReady = page => parent.postMessage({type:'course-pdf-ready',page},location.origin);
bus.on('pagechanging', e => {
  if(!ready) return;
  input.value = String(e.pageNumber);
  parent.postMessage({type:'course-pdf-page',page:e.pageNumber},location.origin);
  if(rendered.has(e.pageNumber))reportReady(e.pageNumber);
});
bus.on('pagerendered', event => {
  if (event.error && event.pageNumber === viewer.currentPageNumber) showFailure();
  if (!event.error) {
    rendered.add(event.pageNumber);
    if(ready && event.pageNumber === viewer.currentPageNumber)reportReady(event.pageNumber);
  } else rendered.delete(event.pageNumber);
});
bus.on('pagesinit', () => {
  viewer.currentScaleValue = 'page-width';
  ready = true;
  go(desired);
  input.max = document.querySelector('#total').textContent = String(viewer.pagesCount);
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
