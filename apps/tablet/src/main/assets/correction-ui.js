'use strict';
(() => {
 const red='#d93242',weight=3.1,radius=13;
 const valid=p=>activeCorrections(p).filter(c=>Array.isArray(c?.box)&&c.box.length===4&&c.box.every(Number.isFinite));

 // All geometry is in paper units. Zoom and pan belong to the sheet.
 function ellipse(item){
  const [x0,y0,x1,y1]=item.box,w=Math.abs(x1-x0),h=Math.abs(y1-y0);
  const rx=clamp(w/2+11+Math.min(21,w*.09),18,W/2-4);
  const ry=clamp(h/2+8+Math.min(14,h*.12),16,H/2-4);
  // Keep even a tiny mark at a paper corner inside its ring.
  const cx=clamp((x0+x1)/2,rx*.66,W-rx*.66),cy=clamp((y0+y1)/2,ry*.66,H-ry*.66);
  return {item,cx,cy,rx,ry}
 }
 function outline({cx,cy,rx,ry}){
  const points=[];
  // A short, slightly offset overlap at the top mimics lifting the pen.
  for(let i=0;i<=72;i++){
   const t=-1.66+i*(2*Math.PI+.44)/72;
   const x=cx+rx*Math.cos(t)+1.1*Math.sin(3*t+.4);
   const y=cy+ry*Math.sin(t)-Math.min(3,ry*.07)*Math.cos(t)+.85*Math.sin(2*t)+Math.max(0,i-67)*.55;
   points.push([clamp(x,2,W-2),clamp(y,2,H-2)])
  }
  return {points,color:red,width:weight}
 }
 function correctionStrokes(p){return valid(p).map(item=>outline(ellipse(item)))}

 function markers(p){
  const list=valid(p).map(ellipse);
  for(const m of list){
   const {cx,cy,rx,ry}=m;
   // Prefer the top right, then try the other corners near margins or adjacent notes.
   for(const [a,b] of [[1,-1],[-1,-1],[1,1],[-1,1]]){
    const x=clamp(cx+a*(rx*.78+9),radius+2,W-radius-2);
    const y=clamp(cy+b*(ry*.63+8),radius+2,H-radius-2);
    if(list.some(n=>n.badge&&Math.hypot(n.badge[0]-x,n.badge[1]-y)<radius*2+3))continue;
    if(!m.badge)m.badge=[x,y];
    if(!list.some(({item:{box:[l,t,r,d]}})=>x>l-radius&&x<r+radius&&y>t-radius&&y<d+radius)){
     m.badge=[x,y];break
    }
   }
   if(!m.badge)m.badge=[clamp(cx+rx,radius+2,W-radius-2),cy]
  }
  return list
 }
 function correctionHit([x,y]){
  if(!book||!showMark)return null;
  const list=markers(page());
  let best=null,distance=20;
  for(const {item,badge:[u,v]} of list){
   const d=Math.hypot(x-u,y-v);
   if(d<=distance){distance=d;best=item}
  }
  if(best)return best;
  distance=1;
  for(const {item,cx,cy,rx,ry} of list){
   const d=((x-cx)/(rx+4))**2+((y-cy)/(ry+5))**2;
   if(d<=distance){distance=d;best=item}
  }
  return best
 }

 function svg(name,attrs){
  const el=document.createElementNS('http://www.w3.org/2000/svg',name);
  for(const [k,v] of Object.entries(attrs))el.setAttribute(k,v);
  return el
 }
 function drawCorrections(){
  syncExplanation();
  const existing=right.sheet.querySelector('.correction-layer');
  const list=book&&showMark?markers(page()):[];
  if(!list.length){existing?.remove();return}
  const layer=svg('svg',{class:'correction-layer',viewBox:'0 0 '+W+' '+H,'aria-hidden':'true'});
  for(const m of list){
   const s=outline(m);
   layer.append(svg('polyline',{points:s.points.join(' '),fill:'none',stroke:s.color,'stroke-width':s.width,
    'stroke-linejoin':'round','stroke-linecap':'round'}))
  }
  list.forEach(({badge:[x,y]},i)=>{
   const number=svg('text',{x,y:y+5,'text-anchor':'middle','font-size':i<9?15:13,'font-weight':700,fill:'white'});
   number.textContent=i+1;
   layer.append(svg('circle',{cx:x,cy:y,r:radius,fill:red,stroke:'white','stroke-width':2}),number)
  });
  if(existing)existing.replaceWith(layer);else right.sheet.insertBefore(layer,right.over)
 }

 Object.assign(window,{drawCorrections,correctionHit,correctionStrokes})
})();
