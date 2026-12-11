/* Render local math and ordinary inline formatting without interpreting HTML. */
function alanInline(parent,text) {
  const pattern=/\*\*([^*\n]+)\*\*|`([^`\n]+)`|\$(?!\$)([^$\n]+)\$|\\\(([^\n]+?)\\\)/g;
  let offset=0;
  for(const match of text.matchAll(pattern)) {
    parent.append(document.createTextNode(text.slice(offset,match.index)));
    const node=document.createElement(match[1]?'strong':match[2]?'code':'span');
    if(match[1])alanInline(node,match[1]);
    else if(match[2])node.textContent=match[2];
    else katex.render(match[3]||match[4],node,{displayMode:false,throwOnError:false,trust:false});
    parent.append(node);offset=match.index+match[0].length;
  }
  parent.append(document.createTextNode(text.slice(offset)));
}
let alanGeneration=0,alanMeasurementQueued=false,alanResizeObserver;
function alanMeasure(){const root=document.getElementById('formula');return Math.ceil(Math.max(root.scrollHeight,root.getBoundingClientRect().height)+18);}
function alanFitDisplay(root){
  const formula=root.querySelector('.katex-display > .katex');
  if(!formula || !root.clientWidth)return;
  formula.style.fontSize='';
  formula.style.whiteSpace='';
  if(root.scrollWidth<=root.clientWidth)return;
  const scale=(root.clientWidth-1)/root.scrollWidth;
  if(scale<.85){
    // KaTeX keeps fractions and terms together and provides breaks at operators.
    formula.style.whiteSpace='normal';
  }else{
    formula.style.fontSize=`${parseFloat(getComputedStyle(formula).fontSize)*scale}px`;
  }
}
function alanScheduleMeasurement(){
  if(alanMeasurementQueued)return;
  alanMeasurementQueued=true;
  Promise.resolve(document.fonts?.ready).then(()=>requestAnimationFrame(()=>{
    alanMeasurementQueued=false;
    const root=document.getElementById('formula');
    alanFitDisplay(root);
    const multiline=root.getBoundingClientRect().height>parseFloat(getComputedStyle(root).lineHeight)+1;
    if(window.AlanMath)window.AlanMath.measured(alanGeneration,alanMeasure(),multiline);
  }));
}
function alanRender(text,inline,generation=0) {
  alanGeneration=generation;
  const root=document.getElementById('formula');root.replaceChildren();
  if(inline)alanInline(root,text);
  else katex.render(text,root,{displayMode:true,throwOnError:false,trust:false});
  // scrollHeight rounds to integer CSS pixels. Include fractional glyph/line
  // bounds and a small rounding allowance when converting CSS pixels to dp.
  if(!alanResizeObserver&&window.ResizeObserver){alanResizeObserver=new ResizeObserver(alanScheduleMeasurement);alanResizeObserver.observe(root);}
  alanScheduleMeasurement();
  return alanMeasure();
}
window.addEventListener('resize',alanScheduleMeasurement);
