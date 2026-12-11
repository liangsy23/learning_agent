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
let lastWidth = 0;
new ResizeObserver(([entry]) => {
  const width = entry.contentRect.width;
  if (!ready || !width || width === lastWidth || viewer.currentScaleValue !== 'page-width') return;
  lastWidth = width;
  viewer.currentScaleValue = 'page-width';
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
    if (ready && viewer.currentPageNumber !== Math.min(desired, viewer.pagesCount)) {
      viewer.currentPageNumber = Math.min(desired, viewer.pagesCount);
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
bus.on('pagechanging', e => {
  if(!ready) return;
  input.value = String(e.pageNumber);
  parent.postMessage({type:'course-pdf-page',page:e.pageNumber},location.origin);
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
  document.querySelector('#original').href = url;
  GlobalWorkerOptions.workerSrc='/pdfjs/build/pdf.worker.min.js';
  const doc = await getDocument({url,cMapUrl:'/pdfjs/cmaps/',cMapPacked:true,standardFontDataUrl:'/pdfjs/standard_fonts/',
    wasmUrl:'/pdfjs/wasm/',iccUrl:'/pdfjs/iccs/',isEvalSupported:false}).promise;
  links.setDocument(doc);
  viewer.setDocument(doc);
  void doc.getOutline().then(entries => {
    if (entries?.length) {
      outline.append(outlineList(entries));
      outlineButton.hidden = false;
    }
  }).catch(() => {});
} catch {
  status.textContent = '这份课件暂时无法预览，可以打开原件。';
}
