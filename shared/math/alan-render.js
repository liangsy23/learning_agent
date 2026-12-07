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
function alanRender(text,inline) {
  const root=document.getElementById('formula');root.replaceChildren();
  if(inline)alanInline(root,text);
  else katex.render(text,root,{displayMode:true,throwOnError:false,trust:false});
  return Math.ceil(root.scrollHeight+16);
}
