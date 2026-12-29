'use strict';
const $=s=>document.querySelector(s), $$=s=>Array.from(document.querySelectorAll(s));
function glyph(name){return '<svg aria-hidden="true" class="ico" viewBox="0 0 24 24">'+(window.GLYPHS[name]||'')+'</svg>'}
function icons(el=document){el.querySelectorAll('[data-i]').forEach(i=>i.outerHTML=glyph(i.dataset.i))}
function escapeHTML(t){return String(t).replace(/[&<>"']/g,k=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[k]))}
const clamp=(v,min,max)=>Math.max(min,Math.min(max,v)), uid=()=>Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
function on(sel,fn){$(sel).onclick=fn}
function notify(s,ms=2700){clearTimeout(notify.timer);$('#toast').textContent=s;$('#toast').hidden=false;notify.timer=setTimeout(()=>$('#toast').hidden=true,ms)}
function fail(e){notify(e?.message||'操作未完成，请重试',3700)}
function dialog(title,html){
  $('.dialogTop h2').textContent=title;$('#content').innerHTML=html;$('#content').scrollTop=0;$('#modal').hidden=false;icons($('#content'));
}
function closeDialog(){$('#modal').hidden=true;$('#content').replaceChildren()}
function actions(text){return '<div class="actions"><button id="cancel">取消</button><button class="primary" id="submit">'+text+'</button></div>'}
function submit(fn){on('#cancel',closeDialog);on('#submit',fn)}
icons();on('#close',closeDialog);on('#modal',e=>{if(e.target===$('#modal'))closeDialog()});
const pending=new Map();
window.alanResult=(id,ok,result)=>{
 const task=pending.get(id);if(!task)return;pending.delete(id);
 if(ok) task.resolve(result);else task.reject(new Error(typeof result==='string'?result:'操作未完成'))
};
function native(method,params={}){
 if(embedded && method==='ask' && !params.mainChat && book?.sources?.length){
  params={...params,sources:book.sources}
 }
 return new Promise((resolve,reject)=>{
  if(!window.AlanNative){reject(new Error('请在安卓安装包内使用此功能'));return}
  const id=uid();pending.set(id,{resolve,reject});
  try{
   const raw=JSON.stringify({id,method,params});
   if(method==='exportPdf'&&raw.length>8*1024*1024){pending.delete(id);reject(new Error('笔迹较多，请选择指定页码，分批导出。'));return}
   window.AlanNative.call(raw)
  }catch(e){pending.delete(id);reject(new Error('本机接口未就绪，请重试'))}
 })
}
const workbookParams=new URLSearchParams(location.search);
const embedded=workbookParams.get('embedded')==='1';
const scopeId=workbookParams.get('scope')||'';
if(embedded)document.documentElement.classList.add('embedded');
const demo=embedded?{id:'blank',name:'题目资料',kind:'blank',count:1}:{id:'sample',name:'数学练习 · 示例',kind:'sample',count:2};
const sheet=()=>({id:uid(),strokes:[],paper:'dots'});
function blank(name){return {id:uid(),name,pages:[sheet()],at:0,docs:[],active:demo.id,locations:{},updated:Date.now(),split:45}}
let db,book,books=[],busy=false,loadCode=0,slideDoc,tool='pen',color='#182c4a',width=3.6,showMark=true,stylus=false;
let currentApi={enabled:false},saveNo=0,openBusy=false;
const page=()=>book.pages[book.at],source=()=>book.docs.find(d=>d.id===book.active)||demo;
const srcNo=()=>clamp(book.locations[book.active]||1,1,source().count);
const penColors=['#182c4a','#245bd5','#da3d45','#10806c'];
const cache={
 open(){return new Promise((resolve,reject)=>{
  if(embedded&&!/^[A-Za-z0-9_-]{1,128}$/.test(scopeId)){
   reject(Error('无法识别当前账号，请重新登录。'));return
  }
  const req=indexedDB.open(embedded?'alan-exercise:'+scopeId:'alan-exercise',2);
  req.onupgradeneeded=()=>{for(const t of ['books','notes','chats','prefs','courses'])if(!req.result.objectStoreNames.contains(t))req.result.createObjectStore(t,{keyPath:'id'})};
  req.onblocked=()=>notify('请关闭旧版作业本，再打开此页面。',6000);
  req.onsuccess=()=>{db=req.result;db.onversionchange=()=>db.close();resolve()};req.onerror=()=>reject(req.error)
 })},
 read(t,id){return new Promise((resolve,reject)=>{const st=db.transaction(t).objectStore(t);const q=id===undefined?st.getAll():st.get(id);q.onsuccess=()=>resolve(q.result);q.onerror=()=>reject(q.error)})},
 write(name,data,remove=false){return new Promise((resolve,reject)=>{
  const tx=db.transaction(name,'readwrite'),st=tx.objectStore(name);
  if(remove)st.delete(data?.id??data);else st.put(data);
  tx.oncomplete=resolve;tx.onabort=()=>reject(tx.error)
 })}
};
function saveStatus(text,error=false){$('#save span').textContent=text;$('#save').classList.toggle('fail',error)}
function save(removedPageId=null){
 if(!book||!db)return;
 const revision=++saveNo;book.updated=Math.max(Date.now(),book.updated+1);
 const {pages,...meta}=book;meta.pageIds=pages.map(p=>p.id);
 const index=books.findIndex(b=>b.id===book.id);if(index>=0)books.splice(index,1);books.unshift(meta);
 try{
  const tx=db.transaction(['books','notes','prefs'],'readwrite');
  tx.objectStore('books').put(meta);
  tx.objectStore('notes').put(page());
  if(typeof removedPageId==='string')tx.objectStore('notes').delete(removedPageId);
  tx.objectStore('prefs').put({id:'current',key:book.id,stylus,width,color});
  tx.oncomplete=()=>{
    if(revision===saveNo)saveStatus(embedded?'已存本机，待同步':'已保存');
    if(embedded)window.AlanSync?.schedule(meta.id)
  };
  tx.onabort=()=>{saveStatus('保存失败',true);notify('存储空间不足或写入失败，请先导出 PDF',6000)};
  saveStatus('保存中')
 }catch(e){saveStatus('未保存',true);notify('本机保存失败，请先导出 PDF')}
}
async function openBook(meta){
 if(openBusy)return;openBusy=true;
 try{
  const pages=meta.pageIds?await Promise.all(meta.pageIds.map(id=>cache.read('notes',id))):meta.pages;
  if(!pages?.length||pages.some(p=>!p))throw Error('无法读取此作业，已保留原档');
  if(book){Assignment.remember();closeTutor(true)}
  $('#guide').hidden=true;
  book={...meta,pages};delete book.pageIds;
  book.at=clamp(book.at,0,pages.length-1);closeDialog();undo.length=redo.length=0;
  showMark=true;tool='pen';applySplit();Assignment.restore();drawInk();updateBar();
  if(!meta.pageIds&&!meta.unsaved)save();
  await loadSource();return true
 }catch(e){fail(e)}finally{openBusy=false}
}
async function setup(){
 try{
  await cache.open();
  if(embedded)await window.AlanSync?.pull();
  books=await cache.read('books');books.sort((a,b)=>b.updated-a.updated);
  const pref=await cache.read('prefs','current');if(pref){stylus=!!pref.stylus;width=pref.width||width;color=pref.color||color}
  const initial=books.find(b=>b.id===pref?.key)||books[0]||{...blank('我的作业'),unsaved:embedded};
  if(!await openBook(initial))await openBook(blank('临时作业'));
  await AlanHub.start();
  Assignment.ready();
  if(embedded)window.AlanSync?.resume();
  if(window.AlanNative)await refreshConfig()
 }catch(e){
  fail(e);
  if(!book)await openBook(blank('临时作业'));
  if($('#hub').hidden)document.body.classList.remove('hub-open');
  if(!db){saveStatus('未保存',true);notify('本机存储暂时不可用，请先导出 PDF。',8000)}
 }
}
function applySplit(){
 const thin=innerWidth<=590;
 const val=clamp(book.split,thin?20:27,thin?72:69);
 document.documentElement.style.setProperty('--left',val+'%')
}
function updateBar(){
 if(embedded)window.dispatchEvent(new Event('alan-book-position'));
 $('#boot').hidden=true;Assignment.refresh();
 $('#bookName').textContent=book.name;$('#sourceName').textContent=source().name;
 $('#undo').disabled=!undo.length;$('#redo').disabled=!redo.length;
 $$('[data-tool]').forEach(b=>b.classList.toggle('active',tool===b.dataset.tool));
 $$('.swatch').forEach(b=>b.classList.toggle('chosen',color===b.dataset.color&&tool!=='red'));
 $('#weight').style.height=width+'px';$('#weight').style.background=tool==='red'?'#d93845':color;
 $('#layer').textContent=tool==='red'?'批注层':'';
 $('#eye').hidden=!page().strokes.some(s=>s.mark)&&!activeCorrections(page()).length;$('#eye').innerHTML=glyph(showMark?'Eye':'EyeOff')+'批注';
 $('#eye').title=showMark?'隐藏批注':'显示批注';
 for(const v of [left,right])updatePager(v);
 window.AlanWriter?.sync()
}
function updatePager(v){
 if(!book)return;
 const pg=v===left?srcNo():book.at+1,total=v===left?source().count:book.pages.length;
 v.pager.querySelector('.nr').textContent=pg+' / '+total;
 v.pager.querySelector('.prev').disabled=pg<=1;
 v.pager.querySelector('.next').disabled=pg>=total;
 v.pager.querySelector('.zoom').textContent=Math.round(v.zoom*100)+'%';
}
function go(v,n){
 if(!book)return;
 if(v===left){
  const ix=clamp(n,1,source().count);if(ix===srcNo())return;
  book.locations[book.active]=ix;save();loadSource()
 }else{
  if(book.at===n-1||n<1||n>book.pages.length)return;
  Assignment.remember();book.at=n-1;undo.length=redo.length=0;
  Assignment.restore();drawInk();updateBar();save()
 }
}
function buildPager(v){
 v.pager.innerHTML='<button class="prev" title="上一页">'+glyph('ChevronLeft')+'</button><button class="nr" title="跳转到页"></button><button class="next" title="下一页">'+glyph('ChevronRight')+'</button><span class="divider"></span><button class="minus" title="缩小">'+glyph('Minus')+'</button><button class="zoom" title="恢复适合宽度"></button><button class="plus" title="放大">'+glyph('Plus')+'</button>';
 v.pager.onclick=e=>{
  const btn=e.target.closest('button');if(!btn||!book)return;
  const num=v===left?srcNo():book.at+1,total=v===left?source().count:book.pages.length;
  switch(btn.className){
   case 'prev':go(v,num-1);break;case 'next':go(v,num+1);break;
   case 'plus':zoomTo(v,v.zoom*1.23);break;case 'minus':zoomTo(v,v.zoom/1.23);break;
   case 'zoom':resetView(v);break;
   case 'nr':
    dialog(v===left?'跳转题目页':'跳转答题页','<div class="row">第<input type="number" min="1" max="'+total+'" value="'+num+'">页，共 '+total+' 页</div>'+actions('确定'));
    submit(()=>{const n=Number($('#content input').value);if(!Number.isInteger(n)||n<1||n>total)return notify('页码超出范围');go(v,n);closeDialog()});break
  }
 }
}
async function loadSource(){
 const token=++loadCode,doc=source(),num=srcNo();
 busy=true;$('#reading').hidden=false;$('#warning').hidden=true;updateBar();
 try{
  if(doc.kind==='blank'){
   const canvas=left.canvas;canvas.width=840;canvas.height=500;
   const ctx=canvas.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,840,500);
   ctx.fillStyle='#64748b';ctx.font='32px sans-serif';ctx.textAlign='center';
   ctx.fillText('从本机打开题目、图片或课件',420,240)
  }else if(doc.kind==='sample'){
   samplePage(left.canvas,num)
  }else{
   let image;
   if(doc.kind==='pptx'||doc.kind==='ppt'){
    if(slideDoc?.id!==doc.id){
     const file=await native('binary',{id:doc.id});
     const data=file.url?new Uint8Array(await (await fetch(file.url)).arrayBuffer()):file.base64;
     const deck=await AlanSlides.open(data,doc.name);
     if(token!==loadCode)return;slideDoc={id:doc.id,deck};doc.count=deck.count;save()
    }
    const deck=slideDoc.deck;
    image=await deck.render(clamp(num,1,deck.count),1680);
    if(deck.warning){$('#warning').hidden=false;on('#warning',()=>{dialog('课件简化预览','<p>'+escapeHTML(deck.warning)+'</p><p>复杂公式、动画和图形请对照原始文件。也可将课件另存为 PDF 后打开。</p>')})}
   }else image=await native('page',{id:doc.id,page:num,width:1780});
   if(token!==loadCode)return;
   const img=new Image();await new Promise((ok,no)=>{img.onload=ok;img.onerror=()=>no(Error('页面解码失败'));img.src=image.url});
   if(token!==loadCode)return;
   const c=left.canvas;c.width=img.naturalWidth;c.height=img.naturalHeight;
   const x=c.getContext('2d');x.fillStyle='white';x.fillRect(0,0,c.width,c.height);x.drawImage(img,0,0)
  }
  resetView(left)
 }catch(e){
  if(token!==loadCode)return;
  const c=left.canvas;c.width=840;c.height=1000;const x=c.getContext('2d');
  x.fillStyle='#53698b';x.font='25px sans-serif';x.fillText('暂时无法显示此页，请重新打开资料。',85,330);
  resetView(left);fail(e)
 }finally{if(token===loadCode){busy=false;$('#reading').hidden=true;updateBar()}}
}
function useSource(id){
 if(source().id!==id)slideDoc=null;book.active=id;closeDialog();save();
 if(embedded)AlanWriter.focus(null);
 loadSource()
}
async function importFile(camera=false){
 closeDialog();if(importFile.lock)return;importFile.lock=true;
 const target=book.id;
 try{
  const d=await native('pick',{camera:camera===true});
  if(!d||target!==book.id)return;
  d.count=d.count||1;book.docs.unshift(d);useSource(d.id)
 }catch(e){fail(e)}finally{importFile.lock=false}
}
function titleForm(create=false){
 dialog(create?'新建作业':'作业名称','<input id="rename" maxlength="55" autocomplete="off">'+actions(create?'新建':'保存'));
 const field=$('#rename');field.value=create?'作业 '+(books.length+1):book.name;field.select();
 submit(()=>{const val=field.value.trim();if(!val)return notify('请输入作业名称');
 if(create)openBook(blank(val));else{book.name=val;save();updateBar();closeDialog()}});
 field.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)$('#submit').click()}
}
on('#title',()=>titleForm());
on('#books',()=>AlanHub.go('tasks'));
on('#import',importFile);
on('#sourceTitle',()=>{
 const list=embedded?book.docs:[...book.docs,demo];
 dialog('题目资料','<button id="pick" class="wide tint">'+glyph('FolderOpen')+'从本机打开</button><p>支持 PDF、图片和 PowerPoint。老师发来的题目截图也可以直接打开。导入的文件会复制到应用内。</p>'+
 list.map((d,i)=>'<button class="wide ref-link" data-ix="'+i+'">'+glyph(d.kind==='image'?'FileImage':'FileText')+'<div><b>'+escapeHTML(d.name)+'</b><small>第 '+(book.locations[d.id]||1)+' 页 / '+d.count+' 页</small></div>'+(source().id===d.id?glyph('Check'):'')+'</button>').join(''));
 on('#pick',importFile);$$('.ref-link').forEach(b=>b.onclick=()=>useSource(list[b.dataset.ix].id))
});
function newPage(){
 const p=sheet();p.paper=page().paper;
 book.pages.splice(book.at+1,0,p);go(right,book.at+2);closeDialog();notify('已插入第 '+(book.at+1)+' 页')
}
on('#add',newPage);
on('#eye',()=>{showMark=!showMark;if(!showMark&&['red','highlighter'].includes(tool))setTool('pen');drawInk();updateBar()});
on('#layout',()=>{
 dialog('答题纸','<p>只更改当前页，手写内容会保留。</p><div class="grid"></div><h3>书写方式</h3><label><input type="checkbox" id="penOnly">仅触控笔落笔，手指用于移动</label><p>双指可缩放或移动。开启仅触控笔模式可减少手掌误触。</p>');
 for(const [type,label] of [['dots','点阵'],['grid','方格'],['line','横线'],['plain','白纸']]){
   const b=document.createElement('button');b.innerHTML='<canvas width="168" height="204"></canvas>'+label;
   const ctx=b.firstChild.getContext('2d');ctx.scale(.2,.2);background(ctx,type);b.classList.toggle('active',page().paper===type);
   b.onclick=()=>{page().paper=type;drawInk();save();closeDialog()};$('#content .grid').append(b)
 }
 $('#penOnly').checked=stylus;$('#penOnly').onchange=e=>{stylus=e.target.checked;save()}
});
on('#pages',()=>{
 dialog('答题页','<div class="grid"></div><div class="actions"><button id="dropPage" class="danger">移除当前页</button><button class="tint" id="insertPage">在本页后加页</button></div>');
 book.pages.forEach((p,i)=>{
   const b=document.createElement('button');b.innerHTML='<canvas width="168" height="238"></canvas>第 '+(i+1)+' 页';
   const ctx=b.firstChild.getContext('2d');ctx.scale(.2,.2);paintPage(ctx,p,true,true);
   b.classList.toggle('active',p===page());b.onclick=()=>{go(right,i+1);closeDialog()};$('#content .grid').append(b)
 });
 on('#insertPage',newPage);on('#dropPage',()=>{
  dialog('移除第 '+(book.at+1)+' 页？','<p>这一页的作答和手动批注将一起移除，操作无法撤销。</p>'+actions('确认移除'));
  submit(()=>{const id=page().id;book.pages.splice(book.at,1);if(!book.pages.length)book.pages.push(sheet());
   book.at=Math.min(book.at,book.pages.length-1);undo.length=redo.length=0;Assignment.restore();drawInk();updateBar();save(id);closeDialog()})
 })
});

on('#export',()=>{
 const pages=book.pages;
 const marks=pages.some(p=>p.strokes.some(s=>s.mark)||activeCorrections(p).length);
 dialog('导出作业 PDF','<p>仅导出右侧答题纸。题目、提问框与聊天内容不会出现在文件中。</p><h3>文件名</h3><input id="pdfName" maxlength="72"><h3>导出范围</h3><select id="exportRange"><option>全部 '+pages.length+' 页</option><option>仅当前第 '+(book.at+1)+' 页</option><option>指定页码</option></select><div id="customRange" class="row" hidden>第<input id="from" type="number" min="1" value="1">至<input id="to" type="number" value="'+pages.length+'">页</div><label><input type="checkbox" id="ruled">保留点阵、方格或横线底纹</label><label><input type="checkbox" id="withMarks" '+(!marks?'disabled':'')+'>保留手动批注和批改红圈</label><p>默认 A4 白纸，适合提交作业。</p>'+actions('选择保存位置'));
 $('#pdfName').value=book.name;
 $('#exportRange').onchange=()=>{$('#customRange').hidden=$('#exportRange').selectedIndex!==2};
 submit(async()=>{
  const index=$('#exportRange').selectedIndex, start=+$('#from').value,end=+$('#to').value;
  if(index===2&&(!Number.isInteger(start)||!Number.isInteger(end)||start<1||end<start||end>pages.length))return notify('请检查起止页码');
  const list=index===1?[page()]:index===2?pages.slice(start-1,end):pages,withMarks=$('#withMarks').checked,lined=$('#ruled').checked;
  const name=($('#pdfName').value.trim()||'我的作业').replace(/[\\/:*?"<>|]/g,'_').replace(/\.pdf$/i,'')+'.pdf';
  if(list.length>200)return notify('一次最多 200 页，请指定范围分批导出');
  const params={name,pages:list.map(p=>({paper:lined?p.paper:'plain',strokes:p.strokes.filter(s=>withMarks||!s.mark).map(({color,width,points})=>({color,width,points})).concat(withMarks?correctionStrokes(p):[])}))};
  if(!params.pages.some(p=>p.strokes.length))return notify('没有可导出的笔迹，请检查页码或批注选项');
  closeDialog();notify('正在准备 '+list.length+' 页作业…');
  try{const result=await native('exportPdf',params);notify('已保存 '+(result.name||name),4000)}catch(e){fail(e)}
 })
});
let configRequest=null,settingsOpen=false;
function apiStatus(){
 return currentApi.enabled?'已登录阿蓝':'登录阿蓝 · 可离线验算'
}
function refreshConfig(){
 if(!configRequest)configRequest=native('config').catch(()=>({connected:false,enabled:false})).then(status=>{
  currentApi=status;updateConfig();window.AlanChat?.syncStatus();return status
 }).finally(()=>{configRequest=null});
 return configRequest
}
window.addEventListener('alan-cloud',async()=>{
 // If the app was already querying config, read again after that older result.
 if(configRequest)await configRequest;
 await refreshConfig()
});
async function apiSettings(){
 if(settingsOpen)return;
 settingsOpen=true;
 try{await refreshConfig();await native('settings');await refreshConfig();notify(apiStatus())}catch(e){fail(e)}finally{settingsOpen=false}
}
on('#settings',()=>{
 dialog('设置与帮助','<button class="wide tint" id="setApi">'+glyph('Settings')+'<div><b>阿蓝账号</b><small>'+apiStatus()+'</small></div>'+glyph('ChevronRight')+'</button>'+
 '<p>识图和批改使用当前阿蓝账号。</p>'+
 '<p>导入的本机题目文件不会随笔迹上传。提问时发送预览中的文字、截图和作业依据。</p>'+
 '<h3>怎样使用作业本？</h3><p>在作业列表新建或切换作业。左边打开题目，右边手写。拖动中间的分隔条可改变宽度，双指移动和缩放。拖动笔盒左侧的手柄可调整位置，双击手柄复位。钢笔和铅笔写正文，红笔与荧光笔写批注。</p>'+
 '<p>点错题红圈看讲解。拖标题栏移动，拖右下角调大小。追问只发送这处讲解、本次问题及最近一轮追问节选，不重复上传截图。</p><p>点「圈选提问」后，在任一侧围住内容。拖动浮窗顶部移动，拖动右下角调整大小。点「批改」可检查作答，也可离线复核手动转录的一元一次方程。</p>'+
 '<p>手动批注单独保存，隐藏批注即可看原稿。导出 PDF 时可以选择是否附上批注。请在清除应用数据或卸载前先导出。</p>'+
 '<h3>本机存储</h3><p>资料、作业、笔迹和学习记录保存在本机。复杂课件可另存为 PDF 后导入。</p>');
 refreshConfig();
 on('#setApi',()=>{closeDialog();apiSettings()})
});
window.alanBack=()=>{
 if(!$('#modal').hidden){closeDialog();return true}
 if(window.AlanHub?.visible())return AlanHub.back();
 if(['select','box'].includes(tool)){cancelSelection();return true}
 if(closeCorrection())return true;
 if(!$('#tutor').hidden){closeTutor();return true}
 if(window.AlanWriter?.back())return true;
 if(tool!=='pen'){setTool('pen');return true}AlanHub.go('tasks');return true
};
window.addEventListener('keydown',e=>{
 if(e.key==='Escape'){window.alanBack();return}
 if(window.AlanHub?.visible()||e.target.closest('textarea,input,select'))return;
 if(e.ctrlKey&&e.key==='z')$('#undo').click();if(e.ctrlKey&&e.key==='y')$('#redo').click()
});
document.addEventListener('DOMContentLoaded',setup);
