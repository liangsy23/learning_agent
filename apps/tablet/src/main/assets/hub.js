'use strict';
// One device-local learner. Switching destinations never creates another chat.
(()=>{
 const hub=$('#hub'),nav=$('#hubSide'),main=$('#hubMain');
 let view='write',courses=[],generation=0,loading=false,refreshMaterial=false;
 const is=name=>view===name;
 function setFold(value){
  hub.classList.toggle('fold',value);
  $('#hubFold').title=value?'展开导航':'收起导航';
  $('#hubFold').innerHTML=glyph(value?'PanelLeftOpen':'PanelLeftClose')
 }
 on('#hubFold',()=>{
  const value=!hub.classList.contains('fold');setFold(value);
  try{localStorage.setItem('alan.hub.fold',value?'yes':'no')}catch(_){}
 });
 on('#hubSettings',()=>$('#settings').click());
 function visible(){return !hub.hidden}
 function displayHub(value){
  hub.hidden=!value;document.body.classList.toggle('hub-open',value);
  if(embedded){
   if(workbookParams.get('client')==='android')window.AlanNative?.workspaceView?.(!value);
   window.dispatchEvent(new CustomEvent('alan-workbook-view',{detail:{view}}));
   if(value)cache.write('prefs',{id:'workspace',view:'tasks'}).catch(fail)
  }
  for(const s of ['#top','#tools','#split'])if($(s))$(s).inert=value;
  for(const b of nav.querySelectorAll('[data-hub]')){
   if(b.dataset.hub===view)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')
  }
 }
 async function readCourses(){
  courses=(await cache.read('courses')).sort((a,b)=>(a.created||0)-(b.created||0))
 }
 function fillCoursePicker(picker,id){
  const options=courses.map(c=>new Option(c.name,c.id));
  if(id&&!courses.some(c=>c.id===id))options.push(new Option('原课程（暂未载入）',id));
  picker.replaceChildren(new Option('未分科',''),...options);
  picker.value=id||''
 }
 async function coursesChanged(){
  await readCourses();
  // A slow catalogue may arrive after the student has already started editing.
  const picker=$('#assignCourse')||$('#shSubject');
  if(picker)fillCoursePicker(picker,picker.value);
  if(view==='tasks'&&main.firstElementChild)AlanShelves.tasks(main.firstElementChild)
 }
 async function show(name){
  if(loading)return;
  if(embedded&&name==='chat')name='tasks';
  if(name==='write')return openWork(book?.id);
  if(!['chat','courses','tasks','growth'].includes(name))return;
  const id=++generation;
  if(view==='write'){
   Assignment.remember();
   if(['select','box'].includes(tool))cancelSelection();
   closeCorrection();closeTutor(true);
   window.AlanWriter?.back()
  }
  closeDialog();view=name;displayHub(true);
  const host=document.createElement('div');
  host.className='hubView';host.dataset.view=name;
  main.replaceChildren(host);main.scrollTop=0;
  host.setAttribute('aria-busy','true');
  try{
   await readCourses();
   if(name!=='chat')await AlanGrowth.refresh();
   if(id!==generation)return;
   if(name==='chat')await AlanChat.render(host);
   else if(name==='courses')await AlanShelves.courses(host);
   else if(name==='tasks')await AlanShelves.tasks(host);
   else await AlanGrowth.render(host)
  }catch(e){
   if(id!==generation)return;
   host.innerHTML='<div class="hubError"><p>这一页暂时打不开，已保留原有记录。</p><button class="tint">重新加载</button></div>';
   host.querySelector('button').onclick=()=>show(name);fail(e)
  }finally{host.removeAttribute('aria-busy')}
 }
 // Metadata is shared with desk.js. Only edit the requested fields, never
 // replace sheets or the preference record when filing an existing book.
 async function patchBook(id,update){
  const at=books.findIndex(b=>b.id===id);
  if(at<0)throw Error('原作业已不在本机。');
  const delta={};
  for(const key of ['name','courseId','done','docs','active','locations','doneAt'])if(Object.hasOwn(update,key))delta[key]=update[key];
  if(delta.courseId&&!courses.some(c=>c.id===delta.courseId))await readCourses();
  if(delta.courseId&&!courses.some(c=>c.id===delta.courseId))throw Error('请先选择本机课程');
  if(delta.name!==undefined&&!String(delta.name).trim())throw Error('请输入作业名称');
  if(delta.done!==undefined)delta.doneAt=delta.done?Date.now():0;
  const next={...books[at],...delta,updated:Date.now()};
  await cache.write('books',next);
  if(embedded)window.AlanSync?.schedule(id);
  const current=books.findIndex(b=>b.id===id);
  if(current!==-1)books[current]=next;
  books.sort((a,b)=>b.updated-a.updated);
  if(book?.id===id){
   Object.assign(book,delta);
   if(delta.active||delta.docs)refreshMaterial=true;
   updateBar()
  }
  return next
 }
 async function openWork(id,pageId,record,newMeta){
  if(loading||openBusy)return false;
  let meta=newMeta||books.find(b=>b.id===id);
  if(!meta && embedded){
   loading=true;
   try{
    meta=await window.AlanSync?.findBook(id);
    if(meta && !books.some(b=>b.id===id))books.push(meta);
   }catch{notify('没能取回这份作业，请检查网络或确认仍有访问权限。');return false}
   finally{loading=false}
  }
  if(!meta){notify('找不到这份作业，仍可返回原处。');return false}
  loading=true;
  const prior=view;++generation;
  try{
   closeDialog();closeCorrection();closeTutor(true);view='write';displayHub(false);
   if(newMeta||book?.id!==meta.id){
    if(!await openBook(meta))throw Error('打开失败，原作业已保留。');
   }else if(refreshMaterial){slideDoc=null;await loadSource()}
   refreshMaterial=false;
   if(pageId){
    const ix=book.pages.findIndex(p=>p.id===pageId);
    if(ix>=0)go(right,ix+1);
    else notify('原答题页已移除，已打开作业。')
   }
   if(db)await cache.write('prefs',{id:'current',key:book.id,stylus,width,color});
   if(embedded){
    AlanWriter.focus(source().kind==='blank'?right:null);
    await cache.write('prefs',{id:'workspace',view:'write',book:book.id});
    native('bookOpened',{id:book.id}).catch(()=>{});
   }
   main.replaceChildren();applySplit();position(left);position(right);updateBar();
   if(record)await AlanChat.openRecord(record);
   return true
  }catch(e){
   fail(e);
   if(prior!=='write'&&main.firstChild){view=prior;displayHub(true)}
   return false
  }finally{loading=false}
 }
 async function newWork(name,courseId,doc){
  const title=String(name||'').trim();
  if(!title)throw Error('请输入作业名称');
  const fresh=blank(title);
  fresh.courseId=courseId||'';
  if(doc?.id){fresh.docs=[{...doc}];fresh.active=doc.id}
  const entered=await openWork(fresh.id,null,null,fresh);
  return entered?book:null
 }
 function back(){
  if(document.activeElement?.matches('input,textarea')){document.activeElement.blur();return true}
  if(embedded){
   if(view==='tasks')return false;
   show('tasks');return true
  }
  if(view!=='chat'){show('chat');return true}
  return false
 }
 async function start(){
  try{setFold(localStorage.getItem('alan.hub.fold')==='yes')}catch(_){}
  const last=embedded&&await cache.read('prefs','workspace');
  if(last?.view==='write'&&books.some(b=>b.id===last.book)){
   await readCourses();
   if(await openWork(last.book))return
  }
  await show(embedded?'tasks':'chat')
 }
 for(const btn of nav.querySelectorAll('[data-hub]'))btn.onclick=()=>show(btn.dataset.hub);
 window.AlanHub={start,back,visible,go:show,is,openWork,newWork,patchBook,fillCoursePicker,coursesChanged,get switching(){return loading||openBusy},
  get courses(){return courses},
  courseName:id=>courses.find(c=>c.id===id)?.name||'',
  status:meta=>AlanGrowth.status(meta),
  changed:()=>view==='write'?readCourses():show(view)
 };
})();
