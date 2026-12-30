'use strict';
window.Assignment=(()=>{
 const android=workbookParams.get('client')==='android';
 const esc=escapeHTML;
 let ready=false,jump,selection,hideEdits=false,legacy=[];
 const posKey=()=>['alan.view',scopeId,book.id,page().id].join(':');
 function remember(){
  if(!book||!page()||!embedded)return;
  const {zoom,x,y}=right;
  try{localStorage.setItem(posKey(),JSON.stringify({zoom,x,y,selection}))}catch{}
 }
 function restore(){
  hideEdits=false;selection=null;clearTop(right);resetView(right);
  if(!embedded)return;
  try{
   const s=JSON.parse(localStorage.getItem(posKey()));
   const {zoom,x,y}=s||{};
   if([zoom,x,y].every(Number.isFinite)){Object.assign(right,{zoom,x,y});position(right)}
   if(s?.selection){selection=s.selection;markSelection(right,selection.path,selection.mode)}
  }catch{}
  // Restore undo only for an uninterrupted suffix of still-applicable operations.
  const history=Object.values(page().events||{}).sort((a,b)=>b.at-a.at);
  let current=page().strokes;
  for(const e of history.slice(0,70)){
   const next=current.filter(s=>!e.added.includes(s.id));
   if(next.length+e.added.length!==current.length||e.removed.some(r=>next.some(s=>s.id===r.stroke.id)))break;
   for(const r of e.removed)next.splice(r.index,0,r.stroke);
   undo.unshift(next);current=next
  }
 }
 function record(before){
  const p=page(),a=new Set(before.map(s=>s.id)),b=new Set(p.strokes.map(s=>s.id));
  const removed=[];
  before.forEach((stroke,index)=>{if(!b.has(stroke.id))removed.push({stroke,index})});
  p.events||={};
  p.events[uid()]={at:Date.now(),removed,added:p.strokes.filter(s=>!a.has(s.id)).map(s=>s.id),requirement:book.assignment?.version||''}
 }
 function refresh(){
  if(!embedded||!book)return;
  const a=book.assignment||{},changed=page().strokes.some(s=>!s.mark&&(s.requirement||'')!==(a.version||''));
  const label=[a.number,a.requirement||a.question||'题面与要求',changed?'有旧条件下的步骤':''].filter(Boolean).join(' · ');
  $('#assignmentTitle').textContent=label;$('#assignmentTitle').title=label;
  $('#range').textContent=selection?'选区 ×':'第 '+(book.at+1)+' 页';
  $('#range').hidden=!selection;
  $('#review').setAttribute('aria-label',sendingWork?.job?'停止检查':selection?'检查选区':'检查当前页');
  $('#review span').textContent=sendingWork?.job?'停止检查':'检查';
 }
 function repaint(){
  if(selection && right.w>0 && right.h>0)markSelection(right,selection.path,selection.mode)
 }
 function select(path,mode){
  selection=path?{path,mode}:null;
  if(selection)markSelection(right,path,mode);else clearTop(right);
  remember();refresh()
 }
 function setRequirement(text,previous){
  if(!book)return;
  const a=book.assignment||{};
  const prior=previous||a;
  if(text===(prior.requirement||'')&&(a.question||'')===(prior.question||'')&&(a.number||'')===(prior.number||''))return;
  book.assignment={...a,requirement:text,version:uid(),previous:[...(a.previous||[]),
    {version:prior.version||'',text:[prior.number,prior.question,prior.requirement].filter(Boolean).join(' · ')||'原题',sources:[...(book.sources||[])],at:Date.now()}]};
  refresh();save()
 }
 function details(){
  const a=book.assignment||{};
  dialog('题面与要求','<div class="assignmentForm"><label>题号<input id="taskNo" maxlength="100" value="'+esc(a.number||'')+'"></label>'+
   '<label>所属课程<select id="assignCourse"></select></label>'+
   '<label>原题<textarea id="taskText" rows="3" maxlength="6000">'+esc(a.question||'')+'</textarea></label>'+
   '<label>本次要求及与原题的差异<textarea id="taskChange" rows="3" maxlength="6000">'+esc(a.requirement||'')+'</textarea></label>'+
   (a.previous||[]).map(item=>'<details><summary>旧条件 · '+new Date(item.at).toLocaleString()+'</summary>'+esc(item.text)+'<p>涉及 '+page().strokes.filter(s=>!s.mark&&(s.requirement||'')===item.version).length+' 笔</p></details>').join('')+
   (a.image?'<img class="preview" alt="原页选区">':'')+
   '<div class="row wrap"><button id="taskCopy">按本题另写</button><button id="taskPhoto">拍题</button><button id="taskLoad">导入题图</button><button id="taskPast">送审稿与帮助</button></div>'+
   '<div class="row wrap"><button id="reviewLayers">分层对照</button><button id="layers">'+(hideEdits?'显示订正':'隐藏订正')+'</button><button id="taskGuide">轻度提示</button><button id="taskPlot">波形试算</button><button id="taskOptions">更多批改方式</button></div></div>'+actions('保存'));
  if(a.image)$('#content img').src=a.image;
  AlanHub.fillCoursePicker($('#assignCourse'),book.courseId);
  const commit=()=>{
   book.courseId=$('#assignCourse').value;
   book.assignment={...a,number:$('#taskNo').value.trim(),question:$('#taskText').value.trim()};
   setRequirement($('#taskChange').value.trim(),a);save();refresh();closeDialog()
  };
  submit(commit);
  on('#taskCopy',()=>{commit();copy()});on('#taskPhoto',()=>{commit();importFile(true)});on('#taskLoad',()=>{commit();importFile()});
  on('#taskPast',()=>history().catch(fail));
  on('#taskOptions',()=>reviewOptions());on('#taskGuide',()=>{commit();review(true)});
  on('#reviewLayers',()=>{commit();reviewLayers()});
  on('#layers',()=>{hideEdits=!hideEdits;drawInk();closeDialog()});
  on('#taskPlot',()=>{commit();plot()})
 }
 function reviewLayers(){
  const p=page(),all=new Map(p.strokes.map(s=>[s.id,s]));
  for(const event of Object.values(p.events||{}))for(const {stroke} of event.removed)all.set(stroke.id,stroke);
  const layers=[['first','首稿'],['manual','手动批注'],['ai','AI 示范'],['revision','本人订正']];
  const first=p.firstReview||p.strokes.filter(s=>!s.mark&&s.layer!=='revision').map(s=>s.id);
  const attempts=(p.help||[]).filter(h=>h.text);
  dialog('分层对照 · 第 '+(book.at+1)+' 页','<div class="row wrap">'+layers.map(([id,label])=>
   '<label><input type="checkbox" checked id="layer-'+id+'"> '+label+'</label>').join('')+
   '</div><p>浅灰为首稿，蓝色为后续订正。取消勾选可单独核对。</p><canvas id="layerPage" style="width:100%;background:white"></canvas><div id="layerAnswers"></div>');
  const canvas=$('#layerPage');canvas.width=W;canvas.height=H;
  function render(){
   const enabled=id=>$('#layer-'+id).checked;
   const ctx=canvas.getContext('2d');ctx.clearRect(0,0,W,H);
   if(enabled('first'))for(const id of first){
    const s=all.get(id);if(s)stroke(ctx,{...s,color:'#8493a5'})
   }
   if(enabled('manual'))for(const s of p.strokes)if(s.mark)stroke(ctx,s);
   if(enabled('revision'))for(const s of p.strokes)if(!s.mark&&!first.includes(s.id))stroke(ctx,{...s,color:'#164dbc'});
   const answers=$('#layerAnswers');answers.replaceChildren();
   if(enabled('ai')){
    for(const c of p.corrections||[]){
     const [x,y,r,b]=c.box||[];if(!Number.isFinite(x))continue;
     ctx.strokeStyle='#c14323';ctx.lineWidth=3;ctx.strokeRect(x-4,y-4,r-x+8,b-y+8);
     ctx.font='22px sans-serif';ctx.fillStyle='#af401d';
     ctx.fillText('示范 · '+(c.correct||'').replaceAll('$',''),Math.min(x,W*.65),Math.min(b+34,H-8),W*.34)
    }
    for(const row of attempts.slice().reverse()){
     const entry=document.createElement('details'),title=document.createElement('summary'),answer=document.createElement('div');
     title.textContent=row.kind+' · '+new Date(row.at).toLocaleString();
     formula(answer,row.text);entry.append(title,answer);answers.append(entry)
    }
    if(!attempts.length)answers.textContent='本页还没有提示或示范。'
   }
  }
  for(const [id] of layers)$('#layer-'+id).onchange=render;
  render()
 }
 function plot(){
  const a=book.assignment||{};
  const payload={text:[a.question,a.requirement].filter(Boolean).join('\n'),id:book.id,pageId:page().id,course_id:book.courseId||undefined,
   title:[a.number,book.name,'作业第 '+(book.at+1)+' 页'].filter(Boolean).join(' · '),
   source:book.sources?.find(s=>s.selection?.text||s.selection?.rects?.length)||book.sources?.[0]};
  // Only the local preview gets this image. Saved trials and chat use the
  // numerical parameters, never the full sheet or the student's handwriting.
  if(selection)payload.selectionImage=snapshot(right,selection.path,false,selection.mode)?.url;
  if(android)native('wave',payload).catch(fail);
  else parent.postMessage({type:'book-wave',payload},location.origin)
 }
 function copy(){
  const fresh=blank((book.name+' · 另写').slice(0,100));
  Object.assign(fresh,{courseId:book.courseId,assignment:{...book.assignment,previous:[]},sources:[...(book.sources||[])],
    docs:[...book.docs],locations:{...book.locations},active:book.active,derivedFrom:book.id});
  return AlanHub.openWork(fresh.id,null,null,fresh)
 }
 function create(courseId){
  const empty=()=>AlanHub.newWork('作业 '+(books.length+1),courseId);
  const task=book?.assignment;
  if(!book||!books.some(b=>b.id===book.id)||(courseId&&book.courseId!==courseId)||
     !(task?.question||task?.requirement||task?.number||book.sources?.length||book.docs?.length))return empty();
  dialog('新建作业','<button class="wide tint" id="emptyBook">新建空白本</button><button class="wide" id="copyBook">按当前题面另写 · '+esc(book.assignment?.number||book.name)+'</button><p>带入题目、要求及依据，原来的笔迹和批注留在旧稿。</p>');
  on('#emptyBook',()=>empty().catch(fail));on('#copyBook',copy)
 }
 async function history(){
  const id=book.id,rows=(await cache.read('chats')).filter(s=>s.book===id&&s.kind!=='main').sort((a,b)=>b.stamp-a.stamp);
  if(book.id!==id)return;
  dialog('送审稿与帮助',rows.map((s,i)=>'<button class="wide" data-attempt="'+i+'"><div><b>第 '+(book.pages.findIndex(p=>p.id===s.pageId)+1)+' 页 · '+esc(s.help||'问答')+'</b><small>'+new Date(s.stamp).toLocaleString()+' · '+esc(s.requirement||'原题')+'</small></div></button>').join('')||'<p>本机还没有送审记录。</p>');
  $$('[data-attempt]').forEach(b=>b.onclick=()=>{const row=rows[+b.dataset.attempt];closeDialog();AlanHub.openWork(id,row.pageId,row)})
 }
 function cancel(){
  const s=sendingWork;
  if(!s?.job)return;
  const job=s.job;
  s.cancelled=true;native('cancelAsk',{job}).catch(()=>{});
  s.empty=false;storeSession(s);notify('已停止接收结果，送审稿已保留')
 }
 function review(light=false){
  if(sendingWork?.job)return cancel();
  if(sending)return;
  if(!page().strokes.some(s=>!s.mark))return notify('请先写下作答');
  const image=snapshot(right,selection?.path,true);if(!image)return;
  const original=book.assignment?.image;
  const pictures=original?[{url:original,side:'题目',full:false,number:1},image]:[image];
  closeDialog();createSession(pictures,true);
  const p=page();
  session.firstReview=p.strokes.filter(s=>!s.mark).map(s=>s.id);
  session.requirement=book.assignment?.requirement||book.assignment?.question||'';
  const touched=e=>e.ids?.some(id=>image.gradeMap.ids.includes(id))||
   e.regions?.some(box=>image.gradeMap.regions.some(r=>overlapBox(r.box,box)));
  session.help=light?'受助 · 提示':p.help?.some(e=>e.assisted!==false&&touched(e))?'受助后检查':'独立检查';
  session.draft=light?'只指出第一处错误，先问一个关键问题，只给线索，不提供答案或示范。若是脉冲反射方向或极性问题，先问纵轴表示什么。':'核对我的作答，标出第一处错误和订正方法。';
  question.value=session.draft;
  session.empty=false;storeSession();send()
 }
 async function courses(rows){
  if(!db||!Array.isArray(rows)||!rows.length)return;
  const old=await cache.read('courses');
  let changed=false;
  for(const {id,name} of rows){
   const prior=old.find(c=>c.id===id);
   if(id&&name&&name!==prior?.name){
    await cache.write('courses',{docs:[],...prior,id,name,main:true});changed=true
   }
  }
  if(changed)await AlanHub.coursesChanged()
 }
 let loadingCourses;
 function refreshCourses(){
  if(!android||!ready||loadingCourses)return;
  loadingCourses=native('bookCourses').then(courses).catch(()=>{}).finally(()=>{loadingCourses=null})
 }
 async function open(data){
  if(!ready){jump=data;return}
  if(data.create)return create($('#taskCourse')?.value||'');
  if(data.id && book?.id===data.id && page()?.id===data.pageId && !document.body.classList.contains('hub-open'))return;
  if(data.id)return AlanHub.openWork(data.id,data.pageId);
  if(!data.source&&!data.text&&!data.image&&!data.strokes)return;
  const existing=data.legacyId&&books.find(b=>b.legacyId===data.legacyId);
  if(existing)return AlanHub.openWork(existing.id);
  const fresh=blank((data.title||data.source?.name||'课件练习').slice(0,100));
  fresh.sources=data.source?[data.source]:[];fresh.courseId=data.source?.course_id||'';
  fresh.legacyId=data.legacyId||'';
  fresh.assignment={question:data.text||data.source?.selection?.text||'',image:data.legacyId?'':data.image||''};
  if(data.legacyId&&data.image)fresh.pages[0].background=data.image;
  if(Array.isArray(data.strokes))fresh.pages[0].strokes=data.strokes;
  await AlanHub.openWork(fresh.id,null,null,fresh)
 }
 function shelf(root){
  if(!embedded)return;
  const button=(label,fn)=>{
   const b=document.createElement('button');b.className='sh-link';b.textContent=label;b.onclick=fn;
   root.querySelector('.sh-hint').append(b)
  };
  if(legacy.length)button('导入旧稿 · '+legacy.length,()=>{
   dialog('从本机旧稿继续写','<p>选择后建立独立作业并随账号同步。旧稿保留在原处。</p>'+legacy.map((v,i)=>'<button class="wide" data-old="'+i+'">'+esc(v.title)+'</button>').join(''));
   $$('[data-old]').forEach(b=>b.onclick=()=>open(legacy[+b.dataset.old]).catch(fail))
  })
 }
 function init(){
  ready=true;
  if(android)refreshCourses();
  else if(embedded)parent.postMessage({type:'book-ready'},location.origin);
  if(jump)open(jump).catch(fail)
 }
 if(embedded){
  const panel=document.createElement('div');panel.id='assignmentBar';
  panel.innerHTML='<button id="assignmentTitle" aria-label="题面与要求"></button><button id="range"></button>';
  $('#paperPane').append(panel);
  if(!android){
   const links=document.createElement('div'),button=document.createElement('button');
   links.id='bookSources';button.textContent='作业依据';
   button.onclick=()=>parent.postMessage({type:'book-open-sources'},location.origin);
   links.append(button);$('#paperPane').append(links)
  }
  on('#assignmentTitle',details);on('#range',()=>{
   if(session&&!$('#tutor').hidden&&!session.busy){
    const i=session.images.findIndex(image=>image.side==='作答'&&image.pageId===page().id&&
     image.area&&JSON.stringify(image.area.path)===JSON.stringify(selection?.path));
    if(i>=0){session.images.splice(i,1);renderTutor();storeSession()}
   }
   select(null)
  });
  on('#review',()=>review());
  addEventListener('pagehide',remember);
  addEventListener('message',e=>{
   if(android||e.origin!==location.origin||e.source!==parent)return;
   if(e.data?.type==='book-legacy'){legacy=e.data.legacy;if(AlanHub.visible())AlanHub.changed()}
   if(e.data?.type==='book-courses')courses(e.data.courses).catch(fail);
   if(e.data?.type==='book-jump')open(e.data.payload).catch(fail);
   if(e.data?.type==='book-checked'&&e.data.id===book?.id)setRequirement(e.data.text)
  })
 }
 on('#camera',()=>importFile(true));
 return {shelf,remember,restore,record,select,repaint,refresh,refreshCourses,setRequirement,create,ready:init,open,cancel,plot,get initialized(){return ready},get hideEdits(){return hideEdits}}
})();
