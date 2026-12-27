// PDF.js recreates page layers at each zoom level. Store ratios, never screen pixels.
function selectionOnPage() {
  const selection = window.getSelection();
  if (!selection?.rangeCount || selection.isCollapsed) return;
  const range = selection.getRangeAt(0);
  const node = range.commonAncestorContainer;
  const layer = (node.nodeType === Node.ELEMENT_NODE ? node : node.parentElement)?.closest('.textLayer');
  const page = layer?.closest('.page');
  const quote = selection.toString().trim();
  if (!page || !quote || quote.length > 2000) return;
  const bounds = layer.getBoundingClientRect();
  const x = v => Math.max(0, Math.min(1, (v - bounds.left) / bounds.width));
  const y = v => Math.max(0, Math.min(1, (v - bounds.top) / bounds.height));
  const rects = [...range.getClientRects()].filter(r => r.width > 0 && r.height > 0)
    .map(r => [x(r.left), y(r.top), x(r.right), y(r.bottom)])
    .filter(([l,t,r,b]) => r > l && b > t);
  if (!rects.length || rects.length > 128) return;
  return {id:crypto.randomUUID().replaceAll('-',''),page:Number(page.dataset.pageNumber),quote,rects};
}

export function highlights(asset,bus,go) {
  const url = '/api/workspace/materials/'+asset+'/highlights';
  const add = document.querySelector('#add-highlight'), list = document.querySelector('#list-highlights');
  const dialog = document.querySelector('#highlights'), form = dialog.querySelector('form');
  const message = dialog.querySelector('[role=status]'), entries = dialog.querySelector('ol');
  const note = dialog.querySelector('textarea'), save = dialog.querySelector('[type=submit]');
  let items = [], pending, busy = false, reading = 0;
  function paint(page) {
    page.querySelector('.saved-highlights')?.remove();
    const marks = items.filter(m => m.page === Number(page.dataset.pageNumber));
    if (!marks.length) return;
    const overlay = document.createElement('div');
    overlay.className = 'saved-highlights';
    overlay.setAttribute('aria-hidden','true');
    for (const mark of marks) for (const [l,t,r,b] of mark.rects) {
      const box = document.createElement('span');
      Object.assign(box.style,{left:l*100+'%',top:t*100+'%',width:(r-l)*100+'%',height:(b-t)*100+'%'});
      overlay.append(box);
    }
    page.append(overlay);
  }
  function render() {
    document.querySelectorAll('.pdfViewer .page').forEach(paint);
    list.textContent = '高亮记录'+(items.length?' '+items.length:'');
    entries.replaceChildren();
    for (const mark of items.slice().sort((a,b)=>a.page-b.page||a.rects[0][1]-b.rects[0][1])) {
      const row = document.createElement('li');
      const jump = document.createElement('button'), remove = document.createElement('button');
      jump.textContent = '第 '+mark.page+' 页 · '+mark.quote;
      jump.onclick = ()=>{if(!busy){dialog.close();go(mark.page)}};
      remove.textContent = '删除';
      remove.onclick = async ()=>{
        if (busy || !confirm('删除这条高亮和附注？')) return;
        await write(mark,'DELETE');
      };
      row.append(jump,remove);
      if (mark.note) {
        const detail = document.createElement('p');
        detail.textContent = mark.note;
        row.append(detail);
      }
      entries.append(row);
    }
  }
  async function refresh() {
    const version = ++reading;
    try {
      const response = await fetch(url);
      if (!response.ok) throw Error();
      const loaded = await response.json();
      if (version !== reading || busy) return;
      items = loaded;
      render();
      if (dialog.open && !pending) message.textContent = items.length?'':'还没有高亮。选中同一页内的文字后点击“高亮选区”。';
    } catch {
      if (dialog.open && !pending) message.textContent = '高亮记录暂时不可用，请稍后重新打开。';
    }
  }
  async function write(mark,method) {
    if (busy) return;
    busy=true;save.disabled=true;note.disabled=true;reading++;
    message.textContent='正在同步…';
    try {
      const {id,...data}=mark;
      const response=await fetch(url+'/'+id,{
        method,headers:{'Content-Type':'application/json','X-Learning-Client':'1'},
        body:method==='PUT'?JSON.stringify(data):undefined
      });
      if(!response.ok) throw Error();
      const saved=method==='PUT'?await response.json():null;
      items=items.filter(item=>item.id!==id);
      if(saved) items.push(saved);
      render();
      if (saved) {dialog.close();window.getSelection()?.removeAllRanges()}
      else message.textContent='已删除';
    } catch {
      message.textContent='同步未成功，请检查网络后重试。';
    } finally {busy=false;save.disabled=false;note.disabled=false}
  }
  bus.on('pagerendered',event=>{if(event.source?.div) paint(event.source.div)});
  add.onmousedown=e=>e.preventDefault();
  add.onclick=()=>{
    pending=selectionOnPage();
    note.value='';
    form.hidden=!pending;entries.hidden=true;
    message.textContent=pending?'':'请在同一页内选中不超过 2000 字的文字。';
    dialog.querySelector('blockquote').textContent=pending?.quote||'';
    dialog.showModal();
    if(pending)note.focus();
  };
  list.onclick=()=>{
    pending=null;form.hidden=true;entries.hidden=false;
    message.textContent='正在读取…';dialog.showModal();void refresh();
  };
  dialog.querySelector('[aria-label=关闭]').onclick=()=>{if(!busy)dialog.close()};
  dialog.oncancel=e=>{if(busy)e.preventDefault()};
  form.onsubmit=e=>{
    e.preventDefault();
    if(pending)void write({...pending,note:note.value},'PUT');
  };
  void refresh();
}
