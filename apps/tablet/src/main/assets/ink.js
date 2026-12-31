'use strict';
const W=840,H=1188,undo=[],redo=[];
function view(name,canvas){
 const box=$('#'+name),v={box,canvas:$(canvas),over:box.querySelector('.overlay'),sheet:box.querySelector('.sheet'),pager:$('#'+name+'Pager'),zoom:1,x:0,y:0};
 buildPager(v);return v
}
const left=view('left','#reference'),right=view('right','#page');
right.canvas.width=1680;right.canvas.height=2376;
function background(ctx,type){
 ctx.fillStyle='#fff';ctx.fillRect(0,0,W,H);
 if(type==='plain')return;
 if(type==='dots'){
  ctx.fillStyle='#cfd9e7';ctx.beginPath();
  for(let y=12;y<H;y+=24)for(let x=12;x<W;x+=24){
   ctx.moveTo(x+1.18,y);ctx.arc(x,y,1.18,0,Math.PI*2)
  }
  ctx.fill();return
 }
 const grid=type==='grid',step=grid?36:48;
 ctx.lineWidth=grid?1:1.25;ctx.strokeStyle=grid?'#dbe4ec':'#d3dfef';ctx.beginPath();
 if(grid)for(let x=0;x<W;x+=step){ctx.moveTo(x,0);ctx.lineTo(x,H)}
 for(let y=0;y<H;y+=step){ctx.moveTo(0,y);ctx.lineTo(W,y)}ctx.stroke()
}
// Preserve the native PDF writer's #AARRGGBB format in stored annotations.
function inkColor(s){
 const c=s.color;
 return c.length===9?'#'+c.slice(3)+c.slice(1,3):c
}
function inkStyle(mode){
 if(mode==='highlighter')return {color:'#65ffc335',width:clamp(width*5,10,38),mark:true};
 if(mode==='red')return {color:'#d93845',width,mark:true};
 if(mode==='pencil'){
  const graphite=color.slice(1).match(/../g).map(c=>Math.round(parseInt(c,16)*.76+48).toString(16).padStart(2,'0')).join('');
  return {color:'#'+graphite,width:Math.max(1.3,width*.73),mark:false}
 }
 return {color,width,mark:false}
}
function writingMode(t){return ['pen','pencil','red','highlighter'].includes(t)}
function pressurePath(ctx,s,start=1){
 const pts=s.points;
 ctx.lineCap='round';ctx.strokeStyle=inkColor(s);
 for(let i=start;i<pts.length;i++){
  const [x,y,p]=pts[i-1],[u,v,q]=pts[i];
  ctx.lineWidth=s.width*(.32+.68*(p+q));
  ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(u,v);ctx.stroke()
 }
}
function stylusPoint(v,p,e){
 const point=paperPoint(v,p);
 if(e.pointerType==='pen'&&e.pressure>=0)point.push(Math.round(clamp(e.pressure,0,1)*100)/100);
 return point
}
function stroke(ctx,s){
 const pts=s.points;if(!pts.length)return;
 ctx.beginPath();ctx.lineCap='round';ctx.lineJoin='round';
 ctx.lineWidth=s.width;ctx.fillStyle=ctx.strokeStyle=inkColor(s);
 if(s.legacy){
  const [x,y]=pts[0],[u,v]=pts.at(-1);ctx.save();
  ctx.moveTo(x,y);
  if(s.tool==='arrow'){
   const angle=Math.atan2(v-y,u-x);
   ctx.lineTo(u,v);
   for(const a of [angle+.48,angle-.48]){
    ctx.moveTo(u,v);ctx.lineTo(u-W*.017*Math.cos(a),v-W*.017*Math.sin(a))
   }
  }else{
   for(const [a,b] of pts)ctx.lineTo(a,b);
   if(pts.length===1)ctx.lineTo(x+.1,y+.1)
  }
  if(s.tool==='erase')ctx.globalCompositeOperation='destination-out';
  ctx.stroke();ctx.restore();return
 }
 if(pts.length>1&&pts[0].length===3&&s.color.length===7)return pressurePath(ctx,s);
 let [x,y]=pts[0];ctx.moveTo(x,y);
 if(pts.length===1){ctx.arc(x,y,s.width/2,0,Math.PI*2);ctx.fill();return}
 for(let i=1;i<pts.length;i++){
  const [a,b]=pts[i];ctx.quadraticCurveTo(x,y,(x+a)/2,(y+b)/2);x=a;y=b
 }
 ctx.lineTo(x,y);ctx.stroke()
}
const backgrounds=new Map();
function paintPage(ctx,p,mark,ruled){
 background(ctx,ruled?p.paper:'plain');
 if(p.background&&/^data:image\/(png|jpeg|webp);base64,/.test(p.background)){
  let image=backgrounds.get(p.id);
  if(!image){image=new Image();backgrounds.set(p.id,image);image.onload=()=>{if(page()===p)drawInk()};image.src=p.background}
  if(image.naturalWidth){const scale=Math.min(W/image.naturalWidth,H/image.naturalHeight);ctx.drawImage(image,0,0,image.naturalWidth*scale,image.naturalHeight*scale)}
 }
 // Erasers in older PDF annotations cut only that transparent layer.
 let legacy;
 for(const s of p.strokes){
  if(s.mark&&!mark||s.layer==='revision'&&Assignment.hideEdits)continue;
  if(s.legacy){
   if(!legacy){legacy=document.createElement('canvas');legacy.width=W*2;legacy.height=H*2;legacy.getContext('2d').scale(2,2)}
   stroke(legacy.getContext('2d'),s)
  }else{
   if(legacy){ctx.drawImage(legacy,0,0,W,H);legacy=null}
   stroke(ctx,s)
  }
 }
 if(legacy)ctx.drawImage(legacy,0,0,W,H)
}
function drawInk(){
 if(!book)return;
 const ctx=right.canvas.getContext('2d');ctx.setTransform(2,0,0,2,0,0);paintPage(ctx,page(),showMark,true)
 drawCorrections()
}
// Extend the in-flight path without repainting all 4M pixels at stylus rate.
// Permanent ink and PDF use the same complete midpoint curve on pen-up.
function extendStroke(v,s,from){
 const pts=s.points;if(pts.length<=from)return;
 const ctx=v.over.getContext('2d');
 ctx.setTransform(2,0,0,2,0,0);
 if(pts[0].length===3&&s.color.length===7)return pressurePath(ctx,s,from);
 // A translucent stroke must be composited only once at its joins.
 if(s.color.length===9){ctx.clearRect(0,0,W,H);stroke(ctx,s);return}
 ctx.lineCap='round';ctx.lineJoin='round';ctx.lineWidth=s.width;ctx.strokeStyle=s.color;
 let [x,y]=pts[from-1];
 const [a,b]=pts[Math.max(0,from-2)];
 ctx.beginPath();ctx.moveTo((x+a)/2,(y+b)/2);
 for(let i=from;i<pts.length;i++){
  const [u,z]=pts[i];ctx.quadraticCurveTo(x,y,(x+u)/2,(y+z)/2);x=u;y=z
 }
 ctx.stroke()
}
function push(before){
 Assignment.record(before);undo.push(before);if(undo.length>70)undo.shift();redo.length=0;syncExplanation();rememberEditedStep();save();updateBar()
}
function moveHistory(a,b){
 if(!a.length)return;const before=page().strokes;b.push(before);page().strokes=a.pop();Assignment.record(before);drawInk();rememberEditedStep();save();updateBar()
}
on('#undo',()=>moveHistory(undo,redo));on('#redo',()=>moveHistory(redo,undo));
function setTool(t){
 if(!book)return;
 if(t==='red'||t==='highlighter'){showMark=true;drawInk()}
 tool=t;const selecting=t==='select'||t==='box';
 $('#guide').hidden=!selecting;
 if(selecting){
  const more=selectMode==='append'&&session?.images.length;
  const verb=t==='select'?'圈出':'框选';
  $('#guide span').textContent=more?'再'+verb+'一处，一起提问':verb+(selectMode==='grade'?'要批改的部分':'想问的内容，松开预览');
  $('#switchShape').textContent=t==='select'?'矩形框选':'自由圈选'
 }
 if(!selecting)for(const v of [left,right])clearTop(v);
 for(const v of [left,right])v.box.style.cursor=selecting?'crosshair':v===left||t==='pan'?'grab':t==='erase'?'cell':'crosshair';
 updateBar()
}
$$('[data-tool]').forEach(b=>b.onclick=()=>{
 const t=b.dataset.tool;
 if(['select','box'].includes(t)){
  if(t===tool)return cancelSelection();
  return startSelection(t,selectMode||'new')
 }
 if(['select','box'].includes(tool))cancelSelection();
 setTool(t)
});
on('#cancelSelection',()=>cancelSelection());
on('#switchShape',()=>setTool(tool==='box'?'select':'box'));
penColors.forEach((c,i)=>{
 const b=document.createElement('button');b.title=['墨黑','靛蓝','朱红','松绿'][i];b.className='swatch';b.dataset.color=c;b.style.color=c;b.innerHTML='<div style="background:'+c+'"></div>';b.onclick=()=>{color=c;setTool(tool==='pencil'?'pencil':'pen');save()};$('#colors').append(b)
});
on('#width',()=>{
 dialog('笔画粗细','<div class="row wrap">'+[1.8,2.6,3.6,5,7,10].map(w=>'<button class="weightOpt '+(width===w?'active':'')+'" data-w="'+w+'" style="width:29%;height:67px;flex-direction:column"><span style="height:'+w+'px;width:56%;border-radius:16px;background:'+color+'"></span>'+w+'</button>').join('')+'</div>');
 $$('.weightOpt').forEach(b=>b.onclick=()=>{width=+b.dataset.w;setTool(writingMode(tool)?tool:'pen');save();closeDialog()})
});
function resetView(v){v.zoom=1;v.x=0;v.y=homeOffset(v);position(v)}
function homeOffset(v){return v===left?16:innerWidth<=590?104:innerHeight<=500?65:innerWidth<1260?124:92}
function position(v){
 const w=v.box.clientWidth,h=v.box.clientHeight;if(!w||!h)return;
 const pad=v===right?0:w<450?9:16;
 v.w=(w-2*pad)*v.zoom;v.h=v.w*v.canvas.height/v.canvas.width;
 v.x=v.w<w?(w-v.w)/2:clamp(v.x,w-v.w-pad,pad);
 const top=homeOffset(v);
 v.y=v.h+top<h-62?Math.max(top,(h-v.h-44)/2):clamp(v.y,h-v.h-62,top);
 if(v===right){
  v.box.style.setProperty('--dotStep',24*v.w/W+'px');
  v.box.style.setProperty('--dotOrigin',v.x+'px '+v.y+'px')
 }
 Object.assign(v.sheet.style,{width:v.w+'px',height:v.h+'px',transform:'translate3d('+v.x+'px,'+v.y+'px,0)'});
 if(v.over.width!==v.canvas.width||v.over.height!==v.canvas.height){v.over.width=v.canvas.width;v.over.height=v.canvas.height}
 updatePager(v)
}
function zoomTo(v,z,x=v.box.clientWidth/2,y=v.box.clientHeight/2){
 const to=clamp(z,.68,3.2),ratio=to/v.zoom;v.x=x-(x-v.x)*ratio;v.y=y-(y-v.y)*ratio;v.zoom=to;position(v)
}
function clearTop(v,drawing=false){const ctx=v.over.getContext('2d');ctx.setTransform(1,0,0,1,0,0);ctx.clearRect(0,0,v.over.width,v.over.height);
 if(!drawing&&embedded&&v===right)window.Assignment?.repaint()
}
function geom(v,e){
 const b=v.box.getBoundingClientRect();return [e.clientX-b.left,e.clientY-b.top]
}
function fraction(v,point){return [(point[0]-v.x)/v.w,(point[1]-v.y)/v.h]}
function paperPoint(v,p){
 const f=fraction(v,p);return [Math.round(clamp(f[0],0,1)*W*10)/10,Math.round(clamp(f[1],0,1)*H*10)/10]
}
function eraseAt(pt){
 let gone=false;
 const list=page().strokes.filter(s=>{
  if(!showMark&&s.mark||s.layer==='revision'&&Assignment.hideEdits)return true;
  const rr=(Math.max(10,10*W/right.w)+s.width/2)**2;
  for(let i=0;i<s.points.length;i++){
   const [a,b]=s.points[i],[x,y]=s.points[i+1]||s.points[i],dx=x-a,dy=y-b;
   const t=clamp(((pt[0]-a)*dx+(pt[1]-b)*dy)/(dx*dx+dy*dy||1),0,1);
   if((a+dx*t-pt[0])**2+(b+dy*t-pt[1])**2<=rr){gone=true;return false}
  }return true
 });
 if(gone){page().strokes=list;drawInk()}
}
function markSelection(v,path,mode){
 clearTop(v,true);const c=v.over,x=c.getContext('2d');x.save();x.scale(c.width/v.w,c.height/v.h);
 const point=p=>[p[0]*v.w,p[1]*v.h];
 x.lineWidth=2;x.setLineDash([6,4]);x.strokeStyle='#345de2';x.fillStyle='rgba(39,83,233,.12)';x.beginPath();
 let [a,b]=point(path[0]),[u,z]=point(path[path.length-1]);
 if(mode==='box')x.rect(a,b,u-a,z-b);else{for(const p of path)x.lineTo(...point(p));x.closePath()}
 x.stroke();x.fill();x.restore()
}
// A two-corner drag is also natural on the lasso tool. Use the same shape for
// the live outline, the saved selection, and the image sent to the tutor.
function selectionShape(v,g){
 const path=g.path;
 if(g.mode==='box'||g.free)return g.mode;
 const [x,y]=path[0],[u,z]=path.at(-1);
 const dx=(u-x)*v.w,dy=(z-y)*v.h,length=Math.hypot(dx,dy);
 const tolerance=Math.max(6,length*.05);
 if(path.some(([a,b])=>length<1?Math.hypot((a-x)*v.w,(b-y)*v.h)>tolerance:
   Math.abs((a-x)*v.w*dy-(b-y)*v.h*dx)>tolerance*length))g.free=true;
 return g.free?'select':'box'
}
function snapshot(v,path=null,grading=false,previewMode='',shape=tool){
 const c=v.canvas;
 let x0=0,x1=1,y0=0,y1=1;
 if(path){
  x0=y0=1;x1=y1=0;
  for(const [x,y] of path){x0=Math.min(x0,x);x1=Math.max(x1,x);y0=Math.min(y0,y);y1=Math.max(y1,y)}
  if((x1-x0)*v.w<10||(y1-y0)*v.h<10)return null;
  x0=clamp(x0-4/v.w,0,1);x1=clamp(x1+4/v.w,0,1);y0=clamp(y0-4/v.h,0,1);y1=clamp(y1+4/v.h,0,1)
 }
 if(grading&&v===right)return gradingPicture([x0*W,y0*H,x1*W,y1*H],!path);
 const cx=(x1-x0)*c.width,cy=(y1-y0)*c.height;
 const tmp=document.createElement('canvas'),factor=Math.min(1,(previewMode?850:1550)/Math.max(cx,cy));
 tmp.width=Math.max(1,Math.round(cx*factor));tmp.height=Math.max(1,Math.round(cy*factor));
 const g=tmp.getContext('2d');g.fillStyle='#fff';g.fillRect(0,0,tmp.width,tmp.height);
 if((previewMode||shape)==='select'&&path?.length>2){
  g.beginPath();
  for(const [x,y] of path)g.lineTo((x-x0)*tmp.width/(x1-x0),(y-y0)*tmp.height/(y1-y0));
  g.closePath();g.clip()
 }
 g.drawImage(c,x0*c.width,y0*c.height,cx,cy,0,0,tmp.width,tmp.height);
 const image={url:tmp.toDataURL('image/jpeg',.93),side:v===left?'题目':'作答',number:v===left?srcNo():book.at+1,full:!path};
 if(v===right&&!previewMode){
  if(embedded && path){
   image.area={path,mode:shape};
   image.cropOnly=true;
   // Preserve the page as it looked when the student pointed. The answer can
   // refer to preceding algebra; the help ledger only counts the marked strokes.
   const sheet=document.createElement('canvas'),scale=Math.min(1,1560/Math.max(c.width,c.height));
   sheet.width=Math.round(c.width*scale);sheet.height=Math.round(c.height*scale);
   const art=sheet.getContext('2d');art.fillStyle='#fff';art.fillRect(0,0,sheet.width,sheet.height);
   art.drawImage(c,0,0,sheet.width,sheet.height);
   art.strokeStyle='#cf2552';art.lineWidth=3;
   if(shape==='select'){
    art.beginPath();for(const [x,y] of path)art.lineTo(x*sheet.width,y*sheet.height);
    art.closePath();art.stroke()
   }else art.strokeRect(x0*sheet.width,y0*sheet.height,(x1-x0)*sheet.width,(y1-y0)*sheet.height);
   image.contextUrl=sheet.toDataURL('image/jpeg',.94)
  }
  // Keep the ink shown in this exact crop, even if the user keeps writing.
  const strokes=page().strokes.filter(s=>s.tool!=='erase'&&!(s.layer==='revision'&&Assignment.hideEdits));
  image.inkIds=inkParts({strokes},[x0*W,y0*H,x1*W,y1*H]).map(part=>part.id).filter(Boolean)
 }
 return image
}
function attach(v){
 const pointers=new Map();let gesture=null,penId=null;
 v.editing=()=>!!gesture&&(writingMode(gesture.mode)||gesture.mode==='erase');
 function rollback(){
  if(gesture?.mode==='erase'){gesture.owner.strokes=gesture.before;drawInk()}
  gesture=null;clearTop(v)
 }
 function beginPinch(){
  if(pointers.size!==2)return;
  const [a,b]=Array.from(pointers.values());rollback();
  gesture={mode:'pinch',cx:(a[0]+b[0])/2,cy:(a[1]+b[1])/2,dist:Math.max(1,Math.hypot(a[0]-b[0],a[1]-b[1]))}
 }
 v.box.onpointerdown=e=>{
  if(!book||(v===left&&busy)||(e.button!==0&&e.button!==5))return;
  if(penId!==null&&e.pointerId!==penId)return;
  if(e.pointerType==='touch'&&Math.max(e.width,e.height)>=55)return;
  e.preventDefault();v.box.setPointerCapture(e.pointerId);
  if(e.pointerType==='pen'){penId=e.pointerId;rollback();pointers.clear()}
  const p=geom(v,e);pointers.set(e.pointerId,p);
  if(pointers.size>1)return beginPinch();
  let mode=tool;
  const f=fraction(v,p),inside=f.every(t=>t>=0&&t<=1);
  if(!inside||(!(mode==='select'||mode==='box')&&(v===left||(stylus&&e.pointerType==='touch'))))mode='pan';
  if(v===right&&e.button===5)mode='erase';
  gesture={mode,last:p,path:[f],before:page().strokes,owner:page()};
  if(v===right&&inside&&(writingMode(mode)||mode==='pan')){
   gesture.hit=correctionHit(paperPoint(v,p));gesture.start=p;
   if(writingMode(mode)&&activeExplanation(gesture.hit))gesture.hit=null;
  }
  if(writingMode(mode)){
   gesture.s={id:uid(),points:[stylusPoint(v,p,e)],...inkStyle(mode),requirement:book.assignment?.version||'',
    layer:['red','highlighter'].includes(mode)?'annotation':page().help?.length?'revision':'original'};
   const ctx=v.over.getContext('2d');ctx.setTransform(2,0,0,2,0,0);stroke(ctx,gesture.s)
  }
  if(mode==='erase')eraseAt(paperPoint(v,p))
 };
 function move(e){
  if(!gesture||!pointers.has(e.pointerId))return;
  const p=geom(v,e);pointers.set(e.pointerId,p);
  const g=gesture;
  if(g.owner&&v===right&&g.owner!==page())return rollback();
  if(g.mode==='pinch'){
   if(pointers.size!==2)return;
   const [a,b]=Array.from(pointers.values()),cx=(a[0]+b[0])/2,cy=(a[1]+b[1])/2,dist=Math.max(1,Math.hypot(a[0]-b[0],a[1]-b[1]));
   v.x+=cx-g.cx;v.y+=cy-g.cy;zoomTo(v,v.zoom*dist/g.dist,cx,cy);Object.assign(g,{cx,cy,dist});return
  }
  if(g.hit){
   if(Math.hypot(p[0]-g.start[0],p[1]-g.start[1])<7)return;
   g.hit=null
  }
  if(g.mode==='pan'){v.x+=p[0]-g.last[0];v.y+=p[1]-g.last[1];position(v)}
  else if(g.s){
   const pts=g.s.points,from=pts.length;
   const samples=e.getCoalescedEvents?.()||[];
   for(const ev of samples.length?samples:[e]){
    const q=stylusPoint(v,geom(v,ev),ev),prev=pts[pts.length-1];
    if(Math.hypot(q[0]-prev[0],q[1]-prev[1])>.45)pts.push(q)
   }
   extendStroke(v,g.s,from)
  }else if(g.mode==='erase')eraseAt(paperPoint(v,p));
  else{
   const f=fraction(v,p).map(n=>clamp(n,0,1));
   if(g.mode==='box')g.path.length=1;
   g.path.push(f);g.shape=selectionShape(v,g);markSelection(v,g.path,g.shape)
  }
  g.last=p
 }
 v.box.onpointermove=move;
 function finish(e,cancel=false){
  if(!pointers.has(e.pointerId))return;
  if(gesture?.owner&&gesture.owner!==page()&&v===right)rollback();
  if(!cancel&&gesture&&gesture.mode!=='pinch')move(e);
  if(e.pointerId===penId)penId=null;
  pointers.delete(e.pointerId);
  if(cancel)return rollback();
  if(gesture?.mode==='pinch'){
   if(pointers.size===1)gesture={mode:'pan',last:Array.from(pointers.values())[0]};else if(!pointers.size)gesture=null;
   return
  }
  const g=gesture;gesture=null;clearTop(v);
  if(v===right)Assignment.remember();
  if(!g)return;
  if(g.hit){showCorrection(g.hit);return}
  if(g.s){
   page().strokes=[...g.before,g.s];const ctx=right.canvas.getContext('2d');ctx.setTransform(2,0,0,2,0,0);stroke(ctx,g.s);push(g.before)
  }else if(g.mode==='erase'){if(page().strokes!==g.before)push(g.before)}
  else if(g.mode==='select'||g.mode==='box'){
    const grading=selectMode==='grade'||(selectMode==='append'&&session?.grade);
    const shape=g.shape||g.mode,path=shape==='box'?[g.path[0],g.path.at(-1)]:g.path;
    const img=snapshot(v,path,grading,'',shape);
    if(!img)return notify(grading?'请选择题目或已有作答笔迹':'选区太小，请拖出一个框或圈住内容');
    selectionReady(img);if(v===right&&embedded&&session?.images.includes(img))Assignment.select(path,shape)
  }
 }
 v.box.onpointerup=e=>finish(e);v.box.onpointercancel=e=>finish(e,true);
 v.box.onlostpointercapture=e=>{if(pointers.has(e.pointerId))finish(e,true)};
 v.box.onwheel=e=>{
  e.preventDefault();if(e.ctrlKey||e.metaKey)zoomTo(v,v.zoom*Math.exp(-e.deltaY*.002),...geom(v,e));
  else{v.x-=e.deltaX;v.y-=e.deltaY;position(v)}
 };
}
for(const v of [left,right]){attach(v);new ResizeObserver(()=>position(v)).observe(v.box)}
const rail=$('#rail');
// A fast stroke can start kinetic scrolling in Chromium and consume the
// following tap. Only prevent native scrolling on our own drag surfaces.
for(const el of [left.box,right.box,rail,$('#handle'),$('#resize')]){
 el.addEventListener('touchstart',e=>{
  if(e.cancelable&&!e.target.closest('button'))e.preventDefault()
 },{passive:false})
}
rail.onpointerdown=e=>{if(book){rail.setPointerCapture(e.pointerId);rail.classList.add('drag')}};
rail.onpointermove=e=>{if(rail.hasPointerCapture(e.pointerId)){
 const r=$('#split').getBoundingClientRect(),n=innerWidth<=590?(e.clientY-r.top)/r.height:e.clientX/r.width;
 book.split=clamp(Math.round(n*1000)/10,22,70);applySplit()
}};
rail.onlostpointercapture=()=>{rail.classList.remove('drag');save()};
