// Page-relative coordinates survive PDF.js canvas replacement, zoom and split-view resizing.
export function ink(asset,user,bus,viewer) {
  const $=id=>document.getElementById(id);
  const tools=$('ink-tools'),tip=$('ink-tip'),ask=$('ink-ask'),undo=$('undo');
  const pages=new Map(), key=page=>'alan-ink:'+user+':'+asset+':'+page;
  const restoreKey='alan-restore:'+user+':'+asset;
  let restore;
  try{
    restore=JSON.parse(sessionStorage.getItem(restoreKey)||'null');
    sessionStorage.removeItem(restoreKey);
  } catch {tip.textContent='无法恢复选区';}
  let tool='pen',selection=null,drag=null,active=1;
  function strokes(page){
    if(!pages.has(page)){
      try { pages.set(page,JSON.parse(localStorage.getItem(key(page))||'[]')); }
      catch { pages.set(page,[]);tip.textContent='无法读回本机笔迹'; }
    }
    return pages.get(page);
  }
  function save(page){
    try {
      localStorage.setItem(key(page),JSON.stringify(strokes(page)));
      tip.textContent='第 '+page+' 页 · 笔迹已存本机';
    } catch { tip.textContent='本机存储不足，当前笔迹未保存'; }
  }
  function stroke(ctx,line){
    const {width:w,height:h}=ctx.canvas;
    const points=line.points.map(([x,y])=>[x*w,y*h]);
    const [x,y]=points[0],[u,v]=points.at(-1);
    const area=['rect','lasso'].includes(line.tool);
    ctx.save();
    ctx.lineCap=ctx.lineJoin='round';
    ctx.lineWidth=w*(area ? .002 : .0034);
    ctx.strokeStyle=line.tool==='arrow'?'#de5424':area?'#2166dd':'#1749ae';
    ctx.beginPath();ctx.moveTo(x,y);
    if(line.tool==='rect')ctx.rect(x,y,u-x,v-y);
    else if(line.tool==='arrow'){
      ctx.lineTo(u,v);
      const angle=Math.atan2(v-y,u-x);
      for(const a of [angle+.48,angle-.48]){
        ctx.moveTo(u,v);ctx.lineTo(u-w*.017*Math.cos(a),v-w*.017*Math.sin(a));
      }
    } else {
      for(const point of points)ctx.lineTo(...point);
      if(points.length===1)ctx.lineTo(x+.1,y+.1);
    }
    if(area){
      ctx.closePath();ctx.setLineDash([w*.007,w*.004]);
      ctx.fillStyle='#2964f009';ctx.fill();
    }
    if(line.tool==='erase'){
      ctx.globalCompositeOperation='destination-out';ctx.lineWidth=w*.026;
    }
    ctx.stroke();ctx.restore();
  }
  function draw(page,withSelection=true){
    const el=viewer.getPageView(page-1)?.div.querySelector('.ink-layer');
    if(!el)return;
    const ctx=el.getContext('2d');
    ctx.clearRect(0,0,el.width,el.height);
    for(const line of strokes(page))stroke(ctx,line);
    if(selection?.page===page && withSelection)stroke(ctx,selection);
    if(drag?.page===page)stroke(ctx,drag);
    undo.disabled=!selection&&!strokes(active).length;
    ask.disabled=!selection;
    return el;
  }
  function reset(){
    const old=selection?.page;
    selection=drag=null;ask.disabled=true;
    if(old)draw(old);
    draw(active);
  }
  function choose(mode){
    tool=mode;
    for(const btn of tools.querySelectorAll('[data-tool]'))btn.setAttribute('aria-pressed',String(mode===btn.dataset.tool));
    tip.textContent=({pen:'直接在原页书写，写完请圈选',erase:'擦去手写笔迹',arrow:'拖动标注推导位置',rect:'拖出矩形，松开后点「问这里」',lasso:'沿问题外围画一圈，再点「问这里」'})[mode];
  }
  function toggle(open){
    tools.hidden=!open;
    $('ink').setAttribute('aria-expanded',String(open));
    $('reader').classList.toggle('drawing',open);
    reset();choose('pen');
  }
  $('ink').hidden=false;
  $('ink').onclick=()=>toggle(tools.hidden);
  $('ink-close').onclick=()=>toggle(false);
  tools.querySelectorAll('[data-tool]').forEach(btn=>btn.onclick=()=>choose(btn.dataset.tool));
  undo.onclick=()=>{
    if(selection){reset();return;}
    strokes(active).pop();save(active);draw(active);
  };
  function addPoint(e,canvas){
    const r=canvas.getBoundingClientRect();
    const ratio=n=>Math.round(Math.max(0,Math.min(n,1))*100000)/100000;
    const point=[ratio((e.clientX-r.x)/r.width),ratio((e.clientY-r.y)/r.height)];
    if(drag.points.length>1&&['rect','arrow'].includes(drag.tool))drag.points.pop();
    drag.points.push(point);
  }
  function mount(page){
    const view=viewer.getPageView(page-1),base=view?.canvas;
    if(!base||!base.width)return;
    let canvas=view.div.querySelector('.ink-layer');
    if(!canvas){
      canvas=document.createElement('canvas');canvas.className='ink-layer';
      view.div.append(canvas);
      canvas.onpointerdown=e=>{
        if(drag||e.button!==0||tools.hidden)return;
        active=page;reset();canvas.setPointerCapture(e.pointerId);
        drag={page,tool,id:e.pointerId,points:[]};
        addPoint(e,canvas);draw(page);
      };
      canvas.onpointermove=e=>{
        if(drag?.id!==e.pointerId||drag.page!==page)return;
        const events=e.getCoalescedEvents?.();
        for(const event of events?.length?events:[e])addPoint(event,canvas);
        draw(page);
      };
      canvas.onpointercancel=()=>{drag=null;draw(page)};
      canvas.onpointerup=e=>{
        if(drag?.id!==e.pointerId||drag.page!==page)return;
        addPoint(e,canvas);
        const line=drag;drag=null;
        if(['rect','lasso'].includes(line.tool)){
          const bounds=box(line);
          if(bounds.w*canvas.width<16||bounds.h*canvas.height<16)tip.textContent='选区过小，请重新选择';
          else {selection=line;tip.textContent='第 '+page+' 页 · 已选中，点击问这里';}
        }else{
          strokes(page).push(line);save(page);
        }
        draw(page);
      };
    }
    if(restore?.page===page){
      active=page;toggle(true);choose('lasso');
      selection={...restore.selection,page};
      restore=null;
      tip.textContent='已接回上次选区和笔迹';
    }
    canvas.width=Math.min(2200,Math.max(1450,base.width));
    canvas.height=Math.min(3200,Math.round(canvas.width*base.height/base.width));
    draw(page);
  }
  function box(line){
    let x=1,y=1,u=0,v=0;
    for(const [a,b] of line.points){
      x=Math.min(x,a);y=Math.min(y,b);u=Math.max(u,a);v=Math.max(v,b);
    }
    return {x,y,w:u-x,h:v-y};
  }
  bus.on('pagerendered',e=>{if(!e.error)mount(e.pageNumber)});
  bus.on('pagechanging',e=>{active=e.pageNumber;if(!drag)reset()});
  ask.onclick=()=>{
    if(!selection)return;
    const {page}=selection,base=viewer.getPageView(page-1)?.canvas;
    const layer=draw(page,false);
    if(!layer||!base?.width){tip.textContent='请等待页面渲染完成';draw(page);return;}
    // A lasso selects its bounding rectangle. Show exactly this snapshot before sending.
    const {x,y,w,h}=box(selection);
    const crop=document.createElement('canvas');
    const factor=Math.min(1500/Math.max(w*layer.width,h*layer.height),2);
    crop.width=Math.round(w*layer.width*factor);crop.height=Math.round(h*layer.height*factor);
    const ctx=crop.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,crop.width,crop.height);
    for(const src of [base,layer]){
      ctx.drawImage(src,x*src.width,y*src.height,w*src.width,h*src.height,0,0,crop.width,crop.height);
    }
    draw(page);
    const image=crop.toDataURL('image/png');
    if(image.length>2800000||Math.min(crop.width,crop.height)<12){
      tip.textContent='请重新选择较小且完整的区域';return;
    }
    parent.postMessage({type:'course-crop',page,image,selection:{tool:selection.tool,points:selection.points}},location.origin);
    tip.textContent='右侧为选区快照，修改后请重新圈选';
  };
}
