// The PDF canvas is replaceable. Only page-relative points and widths are durable.
const isArea = tool => tool === 'rect' || tool === 'lasso';
const isPoint = p => Array.isArray(p) && p.length === 2 &&
  p.every(v => Number.isFinite(v) && v >= 0 && v <= 1);
const validLine = line => ['pen','arrow','erase'].includes(line?.tool) &&
  Array.isArray(line.points) && line.points.length && line.points.every(isPoint);

function decodePage(raw) {
  const lines = JSON.parse(raw || '[]');
  if (!Array.isArray(lines) || !lines.every(validLine)) throw Error('Invalid strokes');
  // The first release saved transient, numeric pointer IDs. Never treat them as stroke IDs.
  return lines.map(({tool,points,id,color,width}) => {
    const line = {tool,points};
    if (typeof id === 'string' && /^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(id)) line.id = id;
    if (/^#[a-f0-9]{6}$/i.test(color)) line.color = color;
    if (Number.isFinite(width) && width >= .0005 && width <= .1) line.width = width;
    return line;
  });
}

function applyEdits(lines, edits) {
  for (const {add,line,recover} of edits) {
    if (recover) {
      if (JSON.stringify(lines)===JSON.stringify(decodePage(recover.written))) {
        lines=applyEdits(decodePage(recover.remote),recover.edits);
      }
      continue;
    }
    if (add) {
      // A restored snapshot from another tab may already include this unsaved edit.
      if (!line.id || !lines.some(current=>current.id===line.id)) lines.push(line);
    } else {
      // Undo the stroke the user saw, even if another tab has appended one since.
      const at = lines.findLastIndex(current => line.id ? line.id === current.id :
        !current.id && JSON.stringify(current) === JSON.stringify(line));
      if (at !== -1) lines.splice(at,1);
    }
  }
  return lines;
}

function box(line) {
  let x=1,y=1,u=0,v=0;
  for (const [a,b] of line.points) {
    x=Math.min(x,a); y=Math.min(y,b); u=Math.max(u,a); v=Math.max(v,b);
  }
  return {x,y,w:u-x,h:v-y};
}

function stroke(ctx,line) {
  const {width:w,height:h}=ctx.canvas;
  const points=line.points, area=isArea(line.tool);
  const x=points[0][0]*w,y=points[0][1]*h,u=points.at(-1)[0]*w,v=points.at(-1)[1]*h;
  ctx.save();
  ctx.lineCap=ctx.lineJoin='round';
  ctx.lineWidth=w*(area ? .002 : line.width ?? (line.tool==='erase' ? .026 : .0034));
  ctx.strokeStyle=area?'#2166dd':line.color||(line.tool==='arrow'?'#de5424':'#1749ae');
  ctx.beginPath();ctx.moveTo(x,y);
  if(line.tool==='rect')ctx.rect(x,y,u-x,v-y);
  else if(line.tool==='arrow'){
    ctx.lineTo(u,v);
    const angle=Math.atan2(v-y,u-x);
    for(const a of [angle+.48,angle-.48]){
      ctx.moveTo(u,v);ctx.lineTo(u-w*.017*Math.cos(a),v-w*.017*Math.sin(a));
    }
  } else {
    for(const [a,b] of points)ctx.lineTo(a*w,b*h);
    if(points.length===1)ctx.lineTo(x+.1,y+.1);
  }
  if(area){
    ctx.closePath();ctx.setLineDash([w*.007,w*.004]);
    ctx.fillStyle='#2964f009';ctx.fill();
  }
  if(line.tool==='erase')ctx.globalCompositeOperation='destination-out';
  ctx.stroke();ctx.restore();
}

export function ink(asset,user,bus,viewer) {
  const $=id=>document.getElementById(id);
  const tools=$('ink-tools'),tip=$('ink-tip'),ask=$('ink-ask'),undo=$('undo'),redo=$('redo');
  const warning=$('ink-warning'), reader=$('reader'), width=$('ink-width'), snapshot=$('ink-page');
  const pages=new Map(), prefix='alan-ink:'+user+':'+asset+':';
  const restoreKey='alan-restore:'+user+':'+asset;
  let tool='pen',color='#1749ae',selection=null,drag=null,active=1,restore;
  try {
    restore=JSON.parse(sessionStorage.getItem(restoreKey)||'null');
    sessionStorage.removeItem(restoreKey);
  } catch {tip.textContent='无法恢复选区';}

  function warnings(){
    const failed=[...pages.values()].filter(s=>s.error);
    warning.hidden=!failed.length;
    if(failed.length){
      const list=failed.map(s=>s.page).join('、');
      const issue=failed.some(s=>s.error==='read')?'无法读取原笔迹':'本机存储不足或不可用';
      warning.querySelector('span').textContent=issue+'。第 '+list+' 页有未读回或未保存的笔迹。请勿关闭，可用「整页快照」同步当前页。';
    }
  }

  function state(page){
    if(!pages.has(page)){
      const s={page,key:prefix+page,lines:[],redo:[],pending:[],saving:false,error:''};
      pages.set(page,s);
      try {s.lines=decodePage(localStorage.getItem(s.key));}
      catch {s.error='read';warnings();}
    }
    return pages.get(page);
  }

  // Keep unsaved operations in memory, even when storage is full. Under a page lock
  // rebase only these operations onto the latest stored copy, never the cached array.
  function refresh(s,save){
    let previous;
    try {
      previous=localStorage.getItem(s.key);
      s.lines=applyEdits(decodePage(previous),s.pending);
    } catch {
      s.error='read';warnings();return;
    }
    if(save && s.pending.length){
      try {
        const written=JSON.stringify(s.lines);
        localStorage.setItem(s.key,written);
        s.lastCommit={previous,written,edits:s.pending};
        s.pending=[];
        if(active===s.page&&!selection&&!drag)tip.textContent='第 '+s.page+' 页 · 笔迹已存本机';
      } catch {s.error='write';}
    }
    if(!s.pending.length)s.error='';
    if(drag?.page===s.page)drag.background=null;
    warnings();draw(s.page);
  }

  function save(s){
    if(s.saving)return;
    const commit=()=>{s.saving=false;refresh(s,true);};
    if(!navigator.locks){commit();return;}
    s.saving=true;
    navigator.locks.request(s.key,commit).catch(()=>{
      s.saving=false;s.error='write';warnings();
    });
  }

  function edit(page,line,add){
    const s=state(page),change={line,add};
    s.pending.push(change);
    applyEdits(s.lines,[change]);
    draw(page);save(s);
  }

  $('ink-retry').onclick=()=>{for(const s of pages.values())if(s.error)save(s)};
  window.addEventListener('beforeunload',event=>{
    if([...pages.values()].some(s=>s.pending.length)){
      event.preventDefault();event.returnValue='';
    }
  });
  window.addEventListener('storage',event=>{
    if(event.storageArea!==localStorage)return;
    for(const s of pages.values())if(event.key===s.key||event.key===null){
      s.redo.length=0;
      // Chromium can grant the next lock before propagating the preceding tab's
      // storage change. If both writes used the same base and ours won, replay
      // just our edits on that missing version. Never undo a newer replacement.
      const last=s.lastCommit;
      s.lastCommit=null;
      if(last&&event.key===s.key&&event.oldValue===last.previous&&event.newValue!==last.written){
        s.pending.unshift({recover:{...last,remote:event.newValue}});
        save(s);
      }
      refresh(s,false);
    }
  });
  window.addEventListener('pageshow',event=>{
    if(event.persisted)for(const s of pages.values())refresh(s,false);
  });

  function controls(){
    const s=pages.get(active);
    undo.disabled=!!drag||(!selection&&!s?.lines.length);
    redo.disabled=!!drag||!!selection||!s?.redo.length;
    ask.disabled=!selection||!!drag;
    snapshot.disabled=!!drag;
  }
  function draw(page,withSelection=true){
    const el=viewer.getPageView(page-1)?.div.querySelector('.ink-layer');
    controls();
    if(!el)return;
    const ctx=el.getContext('2d');
    ctx.clearRect(0,0,el.width,el.height);
    const current=drag?.page===page?drag:null;
    if(current?.background)ctx.drawImage(current.background,0,0);
    else {
      for(const line of state(page).lines)stroke(ctx,line);
      if(current){
        // Repaint only the gesture on pointer moves. Release the buffer on pointerup.
        current.background=document.createElement('canvas');
        current.background.width=el.width;current.background.height=el.height;
        current.background.getContext('2d').drawImage(el,0,0);
      }
    }
    if(selection?.page===page && withSelection)stroke(ctx,selection);
    if(current)stroke(ctx,current.line);
    return el;
  }
  function reset(){
    const old=selection?.page??drag?.page;
    if(selection?.tool==='rect')parent.postMessage({type:'course-region',page:selection.page},location.origin);
    selection=drag=null;
    if(old)draw(old);
    controls();
  }
  function choose(mode){
    if(selection?.tool==='rect'&&mode!=='rect')reset();
    tool=mode;
    tools.classList.toggle('selecting',mode==='rect');
    $('ink-close').textContent=mode==='rect'?'取消框选':'收起';
    parent.postMessage({type:'course-tool',tool:tools.hidden?'':tool},location.origin);
    reader.classList.toggle('drawing',!tools.hidden&&mode!=='pan');
    reader.classList.toggle('erasing',mode==='erase');
    for(const btn of tools.querySelectorAll('[data-tool]'))btn.setAttribute('aria-pressed',String(mode===btn.dataset.tool));
    tip.textContent=({pen:'用笔、手指或鼠标书写',pan:'滑动翻页，点手写继续',erase:'只擦除手写笔迹',arrow:'拖动绘制箭头',rect:'拖框后直接问，发送后自动清除',lasso:'圈选后点「问这里」'})[mode];
  }
  function toggle(open,mode="pen"){
    tools.hidden=!open;
    $('ink').setAttribute('aria-expanded',String(open));
    reset();choose(mode);
  }
  window.addEventListener('message',e=>{
    if(e.source!==parent||e.origin!==location.origin)return;
    if(e.data?.type==='course-tool'&&['rect','pen'].includes(e.data.tool)){
      const next=e.data.tool;
      toggle(tools.hidden||next!==tool,next);
    }
    if(e.data?.type==='course-release-selection'){
      if(selection?.tool==='rect'&&e.data.page===selection.page)toggle(false);
      getSelection()?.removeAllRanges();
    }
  });
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!tools.hidden)toggle(false)});
  $('ink').hidden=true;
  $('ink').onclick=()=>toggle(tools.hidden);
  $('ink-close').onclick=()=>toggle(false);
  tools.querySelectorAll('[data-tool]').forEach(btn=>btn.onclick=()=>choose(btn.dataset.tool));
  const colors=tools.querySelectorAll('[data-color]');
  for(const btn of colors){
    btn.style.setProperty('--swatch',btn.dataset.color);
    btn.setAttribute('aria-pressed',String(color===btn.dataset.color));
    btn.onclick=()=>{
      color=btn.dataset.color;
      for(const b of colors)b.setAttribute('aria-pressed',String(b===btn));
      if(tool!=='arrow')choose('pen');
    };
  }
  undo.onclick=()=>{
    if(selection){reset();return;}
    const s=state(active),line=s.lines.at(-1);
    if(line){s.redo.push(line);edit(active,line,false);}
  };
  redo.onclick=()=>{
    const line=state(active).redo.pop();
    if(line)edit(active,line,true);
  };
  window.addEventListener('keydown',e=>{
    if(tools.hidden||e.isComposing||e.target.closest('input,textarea,select,[contenteditable]'))return;
    if(e.key==='Escape'){if(selection||drag)reset();else toggle(false);return;}
    if(!e.metaKey&&!e.ctrlKey)return;
    const key=e.key.toLowerCase();
    if(key==='z'||key==='y'){e.preventDefault();(key==='y'||e.shiftKey?redo:undo).click();}
  });

  function addPoint(e,canvas){
    const r=canvas.getBoundingClientRect();
    if(!r.width||!r.height)return;
    const ratio=n=>Math.round(Math.max(0,Math.min(n,1))*100000)/100000;
    const point=[ratio((e.clientX-r.x)/r.width),ratio((e.clientY-r.y)/r.height)];
    const {points,tool}=drag.line;
    if(points.at(-1)?.[0]===point[0]&&points.at(-1)?.[1]===point[1])return;
    if(points.length>1&&['rect','arrow'].includes(tool))points.pop();
    points.push(point);
    // A very long, uninterrupted gesture must remain valid for checkpoint sync.
    if(points.length>32000)drag.line.points=points.filter((_,i)=>i%2===0);
  }
  function attach(page,canvas){
    // Suppress the browser's fling after a stroke, while keeping native scroll in pan mode.
    canvas.addEventListener('touchstart',event=>{
      if(reader.classList.contains('drawing')&&event.cancelable)event.preventDefault();
    },{passive:false});
    const owns=e=>drag?.pointer===e.pointerId&&drag.page===page;
    canvas.onpointerdown=e=>{
      const eraser=e.pointerType==='pen'&&e.button===5;
      if(drag||(!eraser&&e.button!==0)||tools.hidden||tool==='pan'||!e.isPrimary)return;
      active=page;reset();canvas.setPointerCapture(e.pointerId);
      const kind=eraser?'erase':tool;
      const line={tool:kind,points:[]};
      if(!isArea(kind)){
        line.id=crypto.randomUUID?.();
        line.width=Number(width.value)*(kind==='erase'?8:1);
        line.color=color;
      }
      drag={page,pointer:e.pointerId,line};
      addPoint(e,canvas);draw(page);
    };
    canvas.onpointermove=e=>{
      if(!owns(e))return;
      const events=e.getCoalescedEvents?.();
      for(const event of events?.length?events:[e])addPoint(event,canvas);
      draw(page);
    };
    canvas.onpointercancel=canvas.onlostpointercapture=e=>{if(owns(e))reset()};
    canvas.onpointerup=e=>{
      if(!owns(e))return;
      addPoint(e,canvas);
      const {line}=drag;drag=null;
      if(isArea(line.tool)){
        const bounds=box(line);
        if(bounds.w*canvas.width<16||bounds.h*canvas.height<16)tip.textContent='选区过小，请重新选择';
        else {
          selection={...line,page};
          if(line.tool==='rect'){
            tip.textContent='框选仅用于下一问';
            parent.postMessage({type:'course-region',page,bounds,rotation:viewer.getPageView(page-1)?.viewport?.rotation,strokes:state(page).lines},location.origin);
          }else tip.textContent='第 '+page+' 页 · 已圈选，点击问这里';
        }
        draw(page);
      }else{
        state(page).redo.length=0;edit(page,line,true);
      }
    };
  }
  function mount(page){
    const view=viewer.getPageView(page-1),base=view?.canvas;
    if(!base?.width||!base.height)return;
    if(drag?.page===page)reset();
    let canvas=view.div.querySelector('.ink-layer');
    if(!canvas){
      canvas=document.createElement('canvas');canvas.className='ink-layer';
      view.div.append(canvas);attach(page,canvas);
    }
    state(page);
    const scale=Math.min(2200/Math.max(base.width,1),3200/base.height,Math.max(1,1450/base.width));
    canvas.width=Math.max(1,Math.round(base.width*scale));
    canvas.height=Math.max(1,Math.round(base.height*scale));
    if(restore?.page===page&&isArea(restore.selection?.tool)&&restore.selection.points?.length&&restore.selection.points.every(isPoint)){
      active=page;toggle(true);choose(restore.selection.tool);
      selection={...restore.selection,page};
      restore=null;
      tip.textContent='已接回上次选区和笔迹';
    }
    draw(page);
  }
  bus.on('pagerendered',e=>{if(!e.error)mount(e.pageNumber)});
  bus.on('coursepagechanged',e=>{
    active=e.pageNumber;
    if(selection?.page===active)return;
    reset();tip.textContent=tool==='rect'?'拖框后直接问，发送后自动清除':'第 '+active+' 页';
  });
  function capture(area,wholePage){
    if(!area||drag)return;
    const {page,tool,points}=area,base=viewer.getPageView(page-1)?.canvas;
    const layer=draw(page,false);
    if(!layer||!base?.width){tip.textContent='请等待页面渲染完成';draw(page);return;}
    // Capture the exact in-memory page used for the image, including unsaved strokes.
    const strokes=state(page).lines;
    const {x,y,w,h}=box(area);
    const crop=document.createElement('canvas');
    let factor=Math.min(1500/Math.max(w*layer.width,h*layer.height),2);
    let image;
    // Detailed scans can exceed the PNG limit. Resample the original layers,
    // leaving the page-relative vector data intact for editing after restore.
    do {
      crop.width=Math.round(w*layer.width*factor);crop.height=Math.round(h*layer.height*factor);
      if(Math.min(crop.width,crop.height)<12)break;
      const ctx=crop.getContext('2d',{alpha:false});
      ctx.fillStyle='white';ctx.fillRect(0,0,crop.width,crop.height);
      for(const src of [base,layer]){
        ctx.drawImage(src,x*src.width,y*src.height,w*src.width,h*src.height,0,0,crop.width,crop.height);
      }
      image=crop.toDataURL('image/png');
      factor*=.9*Math.sqrt(2500000/image.length);
    } while(image.length>2500000);
    draw(page);
    if(!image?.startsWith('data:image/png;base64,')||image.length>2500000){
      tip.textContent='请重新选择较小且完整的区域';return;
    }
    parent.postMessage({type:'course-crop',page,image,rotation:viewer.getPageView(page-1)?.viewport?.rotation,strokes,selection:{tool,points}},location.origin);
    tip.textContent=wholePage?'已生成第 '+page+' 页快照，可点「同步现场」':'右侧为选区快照，修改后请重新圈选';
  }
  ask.onclick=()=>capture(selection,false);
  snapshot.onclick=()=>{
    reset();
    capture({page:active,tool:'rect',points:[[0,0],[1,1]]},true);
  };
}
