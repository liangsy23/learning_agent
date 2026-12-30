'use strict';
// The floating toolbox stays in viewport coordinates; paper strokes never do.
(()=>{
 const split=$('#split'),tools=$('#tools'),grip=$('#penGrip'),paper=$('#paperPane'),bar=$('#top');
 const positions='alan.penbox.v1',dock={};
 try{Object.assign(dock,JSON.parse(localStorage.getItem(positions)||'{}'))}catch(_){}
 function savePosition(){try{localStorage.setItem(positions,JSON.stringify(dock))}catch(_){}}
 const orientation=()=>innerWidth>=innerHeight?'wide':'tall';
 const bounds=()=>({x:8,y:bar.offsetHeight+5,w:Math.max(0,split.clientWidth-tools.offsetWidth-16),h:Math.max(0,innerHeight-tools.offsetHeight-bar.offsetHeight-13)});
 function place(){
  const b=bounds(),pos=dock[orientation()];
  const p=paper.getBoundingClientRect(),fits=p.width>=tools.offsetWidth+12,phone=innerWidth<=590;
  let x=fits?p.left+(p.width-tools.offsetWidth)/2:split.clientWidth-tools.offsetWidth-12;
  // When the tray spans both panes keep the document controls clickable.
  let y=phone&&p.width?p.top+8:fits?p.top+(innerHeight<=500?6:22):$('#sourcePane .bar').getBoundingClientRect().bottom+7;
  if(pos&&[pos.x,pos.y].every(Number.isFinite)){x=b.x+b.w*pos.x;y=b.y+b.h*pos.y}
  tools.style.left=Math.round(clamp(x,b.x,b.x+b.w))+'px';tools.style.top=Math.round(clamp(y,b.y,b.y+b.h))+'px'
 }
 let moving=null,lastTap=0;
 function reset(){delete dock[orientation()];savePosition();place()}
 grip.onpointerdown=e=>{
  if(moving||e.button!==0)return;
  e.preventDefault();grip.setPointerCapture(e.pointerId);
  moving={id:e.pointerId,x:e.clientX,y:e.clientY,l:tools.offsetLeft,t:tools.offsetTop,moved:false}
 };
 grip.onpointermove=e=>{
  if(!moving||moving.id!==e.pointerId)return;
  const d=moving,b=bounds(),dx=e.clientX-d.x,dy=e.clientY-d.y;
  if(!d.moved&&Math.hypot(dx,dy)<4)return;
  tools.classList.add('drag');d.moved=true;
  dock[orientation()]={x:clamp((d.l+dx-b.x)/(b.w||1),0,1),y:clamp((d.t+dy-b.y)/(b.h||1),0,1)};
  place()
 };
 grip.onlostpointercapture=e=>{
  if(moving?.id!==e.pointerId)return;
  tools.classList.remove('drag');
  if(moving.moved){savePosition();lastTap=0}
  else{
   const now=Date.now();if(now-lastTap<420)reset();lastTap=now
  }
  moving=null
 };
 grip.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();reset()}};
 const ro=new ResizeObserver(place);
 for(const node of [bar,tools,paper])ro.observe(node);
 window.addEventListener('resize',place);
 function choose(m){
  if(['select','box'].includes(tool))cancelSelection();
  setTool(m);save()
 }
 on('#moreInks',()=>{
  const colors=[...penColors,'#6553bf','#bd4a85','#ad632d','#6e7384','#197882','#a43a45','#412c68','#202124'];
  const names=['墨黑','靛蓝','朱红','松绿','紫罗兰','莓红','赭石','石墨灰','孔雀蓝','暗红','墨紫','碳黑'];
  dialog('选择墨水','<div id="inkChoices"></div>');
  colors.forEach((c,i)=>{
   const btn=document.createElement('button');btn.classList.toggle('active',color===c);
   const swatch=document.createElement('i');swatch.style.color=c;swatch.style.backgroundColor=c;
   btn.append(swatch,names[i]);$('#inkChoices').append(btn);
   btn.onclick=()=>{color=c;choose(tool==='pencil'?'pencil':'pen');closeDialog()}
  })
 });
 $$('[data-stroke]').forEach(b=>b.onclick=()=>{width=+b.dataset.stroke;choose(writingMode(tool)?tool:'pen')});
 function iconButton(name,desc,cls,click){
  const btn=document.createElement('button');btn.title=desc;btn.setAttribute('aria-label',desc);
  btn.className=cls;btn.innerHTML=glyph(name);btn.onclick=click;return btn
 }
 const sourceBar=$('#sourcePane .bar'),paperBar=$('#paperPane .bar');
 $('#import').innerHTML=glyph('FolderOpen');$('#import').title='打开资料';$('#import').setAttribute('aria-label','打开资料');
 $('#layout').title='设置答题纸';$('#layout').setAttribute('aria-label','设置答题纸');
 if(embedded){
  const open=iconButton('FolderOpen','打开题目资料','open-question',()=>book.docs.length?$('#sourceTitle').click():importFile());
  paperBar.prepend(open)
 }
 const focusButtons=[];
 function focus(v){
  split.classList.toggle('focusLeft',v===left);split.classList.toggle('focusRight',v===right);
  for(const [view,btn] of focusButtons){
   btn.innerHTML=glyph(v===view?'PanelRightOpen':'Maximize2');
   btn.title=v===view?'恢复分屏':view===left?'只看题目':'专注书写';
   btn.setAttribute('aria-label',btn.title)
  }
  requestAnimationFrame(()=>{place();for(const view of [left,right])position(view)})
 }
 for(const v of [left,right]){
  const cls=v===left?'focusLeft':'focusRight';
  const b=iconButton('Maximize2',v===left?'只看题目':'专注书写','widePane',()=>focus(split.classList.contains(cls)?null:v));
  focusButtons.push([v,b]);(v===left?sourceBar:paperBar).append(b);
  const pager=v.pager,div=pager.querySelector('.divider');div.classList.add('zoomLine');
  const toggle=iconButton('ZoomIn','显示缩放工具','viewMore',()=>{
   const visible=pager.classList.toggle('zoomOpen');toggle.setAttribute('aria-expanded',String(visible));
   toggle.title=visible?'收起缩放工具':'显示缩放工具';toggle.setAttribute('aria-label',toggle.title);
   toggle.innerHTML=glyph(visible?'X':'ZoomIn')
  });
  toggle.setAttribute('aria-expanded','false');
  pager.append(toggle);
  if(v===right){
   const plus=$('#add'),divider=document.createElement('span');divider.className='divider';
   pager.append(divider,plus)
  }
 }
 function closeZoom(except){
  let changed=false;
  for(const v of [left,right])if(v.pager!==except&&v.pager.classList.contains('zoomOpen')){
   v.pager.querySelector('.viewMore').click();changed=true
  }
  return changed
 }
 document.addEventListener('pointerdown',e=>closeZoom(e.target.closest('.pager')),true);
 function sync(){
  if(!book)return;
  paper.dataset.paper=page().paper;
  $('#layer').textContent=tool==='red'?'红笔批注':tool==='highlighter'?'荧光批注':'';
  if(tool==='highlighter')$$('#colors .swatch').forEach(b=>b.classList.remove('chosen'));
  const box=$('#moreInks');
  box.style.setProperty('--custom',color);box.classList.toggle('custom',!penColors.includes(color)&&!['highlighter','red'].includes(tool));
  for(const b of $$('.penWeights button'))b.classList.toggle('isWidth',b.id==='width'?![1.8,7].includes(width):+b.dataset.stroke===width);
  for(const b of $$('[data-tool]'))b.setAttribute('aria-pressed',String(tool===b.dataset.tool));
  if(tool==='highlighter'&&!showMark){showMark=true;drawInk()}
 }
 function back(){
  if(closeZoom(null))return true;
  if(split.classList.contains('focusLeft')||split.classList.contains('focusRight')&&(!embedded||source().kind!=='blank')){focus(null);return true}
  return false
 }
 window.AlanWriter={sync,back,reset,focus};
 place()
})();
