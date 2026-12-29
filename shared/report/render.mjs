import {marked} from 'marked';
import DOMPurify from 'dompurify';
import katex from 'katex';
import mermaid from 'mermaid';

mermaid.initialize({startOnLoad:false,securityLevel:'strict',theme:'neutral',flowchart:{htmlLabels:false},suppressErrorRendering:true});
window.alanReportReady=false;
window.alanRenderReport=async function(document){
 const root=window.document.getElementById('report'),math=[];
 const source=String(document.markdown||'').split(/(```[\s\S]*?```|`[^`\n]+`)/g).map((part,i)=>i%2?part:part.replace(/\$\$([\s\S]+?)\$\$|\\\[([\s\S]+?)\\\]|\\\(([^\n]+?)\\\)|\$(?!\$)([^$\n]+)\$/g,(_,a,b,c,d)=>{
  const token='ALANMATHPLACEHOLDER'+math.length+'END';math.push({token,text:a||b||c||d,display:!!(a||b)});return token;
 })).join('');
 root.innerHTML=DOMPurify.sanitize(marked.parse(source,{gfm:true,breaks:false}),{FORBID_TAGS:['img','iframe','style','script','form','input','button']});
 // Substitute formulas in text nodes only, after Markdown sanitization.
 const walker=window.document.createTreeWalker(root,NodeFilter.SHOW_TEXT),nodes=[];
 while(walker.nextNode())nodes.push(walker.currentNode);
 for(const node of nodes){
  if(!node.textContent.includes('ALANMATHPLACEHOLDER'))continue;
  const fragment=window.document.createDocumentFragment();let offset=0;
  for(const m of node.textContent.matchAll(/ALANMATHPLACEHOLDER(\d+)END/g)){
   fragment.append(window.document.createTextNode(node.textContent.slice(offset,m.index)));
   const value=math[Number(m[1])],span=window.document.createElement(value.display?'div':'span');
   if(value)katex.render(value.text,span,{displayMode:value.display,trust:false,throwOnError:false});
   fragment.append(span);offset=m.index+m[0].length;
  }
  fragment.append(window.document.createTextNode(node.textContent.slice(offset)));node.replaceWith(fragment);
 }
 for(const link of root.querySelectorAll('a')){
  if(link.getAttribute('href')?.startsWith('#')){
   link.addEventListener('click',event=>{
    const target=window.document.getElementById(decodeURIComponent(link.getAttribute('href').slice(1)));
    if(target){event.preventDefault();const details=target.closest('details');if(details)details.open=true;(target.closest('p')||target).scrollIntoView({block:'center'});}
   });
  }else{link.target='_blank';link.rel='noopener noreferrer';}
 }
 let failures=0,index=0;
 for(const code of root.querySelectorAll('pre code.language-mermaid')){
  const diagram=window.document.createElement('div');diagram.className='report-diagram';
  try{const rendered=await mermaid.render('alan-diagram-'+(++index),code.textContent);diagram.innerHTML=DOMPurify.sanitize(rendered.svg);code.parentElement.replaceWith(diagram);}
  catch{failures++;code.parentElement.dataset.diagramError='true';const note=window.document.createElement('p');note.textContent='这幅图未能排版，下面保留原始图示内容。';code.parentElement.before(note);}
 }
 // Local navigation is available only to the authenticated viewer. Never
 // turn a URL in the report into a classroom or file request.
 if(document.private_materials?.length){
  for(const p of root.querySelectorAll('p,li,blockquote')){
   if(p.querySelector('p,li'))continue;
   const text=p.textContent,compact=text.replace(/\s+/g,'');
   const explicit=/【本课依据\d+】/.test(text);
   document.private_materials.forEach(({marker,match,label},index)=>{
    if(!(text.includes(marker)||!explicit&&match&&compact.includes(match.replace(/\s+/g,''))))return;
    const link=window.document.createElement('a');
    link.textContent='查看 · '+label;link.className='course-reference';
    link.style.cssText='display:inline-block;font-size:.86em;margin:4px 5px;padding:0 6px;background:#eef4ff;border-radius:5px;text-decoration:none';
    link.href='https://appassets.androidplatform.net/report/material/'+index;
    if(parent!==window)link.addEventListener('click',event=>{
     event.preventDefault();parent.postMessage({type:'alan-report-material',index},'*')
    });
    p.append(link);
   })
  }
 }
 if(document.references?.length){
  const details=window.document.createElement('details'),summary=window.document.createElement('summary');summary.textContent='参考资料';details.append(summary);
  const anchors=new Set();
  for(const ref of document.references){
   if(!/^https?:\/\//i.test(ref.url))continue;
   const p=window.document.createElement('p'),link=window.document.createElement('a');
   for(const id of ref.anchors||[]){if(/^ref-[a-zA-Z0-9_-]{1,120}$/.test(id)&&!anchors.has(id)){anchors.add(id);const span=window.document.createElement('span');span.id=id;p.append(span);}}
   link.href=ref.url;link.textContent=ref.title||ref.url;link.target='_blank';link.rel='noopener noreferrer';p.append(link);details.append(p);
  }
  root.append(details);
 }
 root.dataset.diagramFailures=String(failures);window.document.title=document.title||'研究报告';window.alanReportReady=true;
};
window.addEventListener('message',event=>{if(event.source===parent&&event.data?.type==='alan-report')void window.alanRenderReport(event.data.document);});
