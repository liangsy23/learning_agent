'use strict';
window.AlanShelves=(()=>{
 const hub=()=>window.AlanHub;
 const esc=escapeHTML;
 const names=['蓝色','青色','杏色','紫色'],symbols=['∫','∿','Ω','λ'];
 const coverPaths=new Map();
 let byCourse='',selected='',filter='全部',order='updated',pending=false;
 const status=meta=>hub().status(meta);
 const courseList=()=>[...hub().courses].sort((a,b)=>(a.created||0)-(b.created||0));
 const tone=c=>Number.isInteger(c?.tone)&&names[c.tone]?c.tone:0;
 const subject=(id,list=courseList())=>list.find(c=>c.id===id);
 const chosen=b=>b.docs?.find(d=>d.id===b.active);
 const newest=(a,b)=>(b.updated||0)-(a.updated||0);
 const title=d=>d.name.replace(/\.(pdf|pptx?|png|jpe?g|webp)$/i,'')||d.name;

 // Keep the original four course cover designs independent of course names.
 function graph(i){
  if(coverPaths.has(i))return coverPaths.get(i);
  let html='<svg aria-hidden="true" viewBox="0 0 224 105" fill="none" stroke="currentColor" stroke-width="1.3">';
  for(let n=0;n<10;n++){
   let d='';
   for(let x=-2;x<=226;x+=2){
    const y=[46-(x-83)**2*.0024+Math.sin(x/42+n*.15)*23+n*4.7,
      47+31*Math.sin(x*.046-n*.19)+n*3,
      85-60*Math.exp(-((x+n*6)%72)*.052)+n*2.4,
      60+Math.sin((x+n)*.38)*Math.cos((x-n)*.03)*33+n*2][i];
    d+=(x===-2?'M':'L')+x+' '+y.toFixed(1)
   }
   html+='<path d="'+d+'" opacity="'+(.27+n*.043)+'"/>'
  }
  coverPaths.set(i,html+'</svg>');
  return coverPaths.get(i)
 }
 function dateLabel(time){
  if(!time)return '';
  const now=new Date(),d=new Date(time);
  const day=t=>Date.UTC(t.getFullYear(),t.getMonth(),t.getDate());
  const age=(day(now)-day(d))/86400000;
  if(age===0)return '今天';
  if(age===1)return '昨天';
  if(age>1&&age<7)return '周'+'日一二三四五六'[d.getDay()];
  return (now.getFullYear()===d.getFullYear()?'':d.getFullYear()+'/')+(d.getMonth()+1)+'/'+d.getDate()
 }

 // A course owns its imports. Books also bring their own documents, without
 // copying the underlying Android material or merging files by name.
 function library(list){
  const rows=new Map(),byId=new Map(list.map(c=>[c.id,c]));
  function add(course,doc,work){
   if(!doc?.id||doc.id==='sample')return;
   const key=(course?.id||'')+':'+doc.id;
   const row=rows.get(key)||{course,doc,updated:0};
   if(work){
    const active=work.active===doc.id;
    if(!row.work||(+active>+row.active)||(active===row.active&&work.updated>row.work.updated)){
     row.work=work;row.active=active;row.doc=doc
    }
    if(active)row.updated=Math.max(row.updated,work.updated||0)
   }
   row.updated=Math.max(row.updated,doc.imported||0);
   rows.set(key,row)
  }
  for(const course of list)for(const doc of course.docs||[])add(course,doc);
  for(const work of books)for(const doc of work.docs||[])add(byId.get(work.courseId),doc,work);
  return [...rows.values()].sort(newest)
 }
 function action(act,text,icon,kind='link'){
  return '<button type="button" class="sh-'+kind+'" data-sh="'+act+'">'+(icon?glyph(icon):'')+text+'</button>'
 }
 function fileRow({course,doc,work,updated},index){
  const kind=doc.kind==='image'?'图片':String(doc.kind||'').toUpperCase();
  const loc=work?.locations?.[doc.id]||1;
  const location=kind==='图片'?'':work?'第 '+loc+' 页':doc.count>1?'共 '+doc.count+' 页':'';
  return `<button class="sh-file" data-sh="file" data-index="${index}">
   <span class="sh-docicon">${glyph(doc.kind==='image'?'FileImage':'FileText')}</span>
   <span class="sh-stack"><b>${esc(title(doc))}</b><small>${esc([course?.name||'未分科',kind,location].filter(Boolean).join('　·　'))}</small></span>
   <span class="sh-date">${dateLabel(updated)}</span>${glyph('ChevronRight')}</button>`
 }
 function coverTask(work,list){
  const name=subject(work.courseId,list)?.name,stat=status(work),total=work.pageIds?.length||work.pages?.length||1;
  const date=dateLabel(work.updated);
  const detail=[name,total>1?total+' 页':'',date].filter(Boolean).join(' · ');
  return `<div class="sh-task" data-book="${esc(work.id)}">
    <button class="sh-open" data-sh="open">
     <canvas class="hand-cover" width="230" height="144" aria-hidden="true"></canvas>
     <span class="sh-stack"><b>${esc(work.name)}</b><small>${esc(detail)}</small></span>
     <span class="sh-meta"><span data-state="${esc(stat)}">${esc(stat)}</span></span>
    </button>
    <button class="sh-edit" data-sh="edit" title="修改名称、课程或完成状态" aria-label="编辑作业 ${esc(work.name)}，${esc(stat)}">${glyph('PenLine')}</button>
   </div>`
 }
 async function drawCover(canvas,work){
  const id=work.pageIds?.[work.at||0]||work.pageIds?.[0];
  const p=work.pages?.[work.at||0]||(id?await cache.read('notes',id):null);
  if(!p||!canvas.isConnected)return;
  const ctx=canvas.getContext('2d'),marks=p.strokes.filter(s=>s.tool!=='erase'&&s.points.length>0);
  ctx.fillStyle='#fff';ctx.fillRect(0,0,230,144);ctx.strokeStyle='#e6edf8';ctx.lineWidth=1;
  for(let x=9;x<230;x+=20){ctx.beginPath();ctx.moveTo(x,0);ctx.lineTo(x,144);ctx.stroke()}
  for(let y=11;y<144;y+=20){ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(230,y);ctx.stroke()}
  if(marks.length){
   let x0=W,y0=H,x1=0,y1=0;
   for(const s of marks)for(const [x,y] of s.points){
    x0=Math.min(x0,x);y0=Math.min(y0,y);x1=Math.max(x1,x);y1=Math.max(y1,y)
   }
   const scale=Math.min(1.6,Math.max(.46,201/Math.max(1,x1-x0)),Math.max(.46,118/Math.max(1,y1-y0)));
   ctx.save();ctx.translate(Math.max(12,(230-(x1-x0)*scale)/2),Math.max(10,(144-(y1-y0)*scale)/2));
   ctx.scale(scale,scale);ctx.translate(-x0,-y0);
   for(const s of marks)stroke(ctx,{...s,width:Math.max(s.width,1.7/scale)});
   ctx.restore()
  }else if(p.background&&/^data:image\/(png|jpeg|webp);base64,/.test(p.background)){
   const im=new Image();im.onload=()=>ctx.drawImage(im,0,0,230,230*im.naturalHeight/im.naturalWidth);im.src=p.background
  }else{
   ctx.fillStyle='#60789b';ctx.font='22px system-ui';ctx.textAlign='center';
   ctx.fillText((work.assignment?.question||'空白页').slice(0,9),115,79,210)
  }
 }
 function taskRow(work,list){
  const c=subject(work.courseId,list),doc=chosen(work),s=status(work);
  const count=work.pageIds?.length||work.pages?.length||1;
  const hint=work.assignment?.question||work.assignment?.requirement||'';
  const detail=[doc?title(doc):hint||(!c?'未分科':''),count+' 页作答'].filter(Boolean).join(' · ');
  const label=(c?c.name+' · ':'')+work.name;
  const token=c?symbols[tone(c)]:glyph('NotebookPen');
  return `<div class="sh-task" data-book="${esc(work.id)}">
   <button class="sh-open" data-sh="open">
    <span class="sh-token sh-tone${c?tone(c):'Plain'}">${token}</span>
    <span class="sh-stack"><b>${esc(label)}</b><small>${esc(detail)}</small>
      <span class="sh-meta"><span data-state="${esc(s)}">${esc(s)}</span><time>${dateLabel(work.updated)}</time></span>
    </span>
   </button>
   <button class="sh-edit" data-sh="edit" title="修改名称、课程或完成状态" aria-label="编辑作业 ${esc(work.name)}，${esc(s)}">${glyph('PenLine')}</button>
  </div>`
 }
 function mount(host,html,click){
  host.innerHTML='<div class="alanShelf">'+html+'</div>';
  const root=host.firstElementChild;
  root.onclick=e=>{
   const button=e.target.closest('button[data-sh]');
   if(!button||pending)return;
   const id=button.closest('[data-book]')?.dataset.book;
   if(id){
    const work=books.find(b=>b.id===id);
    if(!work)return notify('暂时无法读取此作业。');
    if(button.dataset.sh==='open')return run(()=>hub().openWork(id));
    if(button.dataset.sh==='edit')return workForm(work)
   }
   click(button.dataset.sh,button)
  };
  return root
 }
 function courses(host){
  const list=courseList(),current=subject(selected,list),all=library(list);
  const files=current?all.filter(f=>f.course===current):all;
  const works=current?books.filter(b=>b.courseId===current.id).sort(newest):[];
  const cards=list.map(c=>{
   const cnt=books.filter(b=>b.courseId===c.id).length;
   return `<button class="sh-textbook sh-tone${tone(c)}" data-sh="course" data-id="${esc(c.id)}" aria-pressed="${current===c}">
    <span class="sh-cover"><strong>${esc(c.name)}</strong>${graph(tone(c))}</span>
    <span class="sh-count">${all.filter(f=>f.course===c).length} 份资料　·　${cnt} 次作业</span>
   </button>`
  }).join('');
  const section=current?`<div class="sh-heading sh-subhead">
   <h2>${esc(current.name)}</h2>${action('rename','编辑课程','PenLine')}${action('all','全部课程','LayoutGrid')}
  </div><div class="sh-heading sh-detail"><h3>课程资料</h3>${action('pick','导入资料','FolderOpen','cta')}</div>`:
    '<div class="sh-heading sh-subhead"><h2>最近使用的作业资料</h2></div>';
  const homework=current?`<div class="sh-heading sh-subhead sh-detail"><h3>课程作业</h3>
   ${books.some(b=>b.courseId!==current.id)?action('bind','关联作业','NotebookText'):''}
   ${action('new','新建作业','Plus','cta')}</div>
   ${works.map(w=>taskRow(w,list)).join('')||'<p class="sh-empty">这门课还没有作业。</p>'}`:'';
  const root=mount(host,`<div class="sh-heading sh-head"><h1>我的课程</h1>${action('create','添加课程','Plus','cta')}</div>
   ${cards?'<div class="sh-covers">'+cards+'</div>':'<div class="sh-welcome">'+glyph('BookOpen')+'<strong>添加第一门课程</strong><span>把教材、课件和对应的作业放在一起。</span></div>'}
   <div class="sh-section">${section}
    ${files.map(fileRow).join('')||'<p class="sh-empty">'+(current?'可导入 PDF、图片或 PowerPoint 课件。':'打开过的作业资料会显示在这里。')+'</p>'}
    ${homework}
   </div>`,(act,b)=>{
    switch(act){
     case 'course':
      selected=selected===b.dataset.id?'':b.dataset.id;
      courses(host);
      if(selected)host.querySelector('.sh-section').scrollIntoView({block:'nearest'});
      break;
     case 'all':selected='';courses(host);host.querySelector('.sh-head').scrollIntoView({block:'nearest'});break;
     case 'create':courseForm();break;
     case 'rename':courseForm(current);break;
     case 'new':workForm(null,current);break;
     case 'bind':bindForm(current);break;
     case 'pick':run(()=>importInto(current));break;
     case 'file':openFile(files[Number(b.dataset.index)]);break
    }
   });
  return root
 }
 function tasks(host){
  const list=courseList(),states=['全部','进行中','待订正','已订正','已完成'];
  if(byCourse&&!subject(byCourse,list))byCourse='';
  const rows=books.filter(b=>(!byCourse||b.courseId===byCourse)&&(filter==='全部'||status(b)===filter));
  if(order==='course')rows.sort((a,b)=>(subject(a.courseId,list)?.name||'未分科').localeCompare(subject(b.courseId,list)?.name||'未分科','zh-CN')||newest(a,b));
  else if(order==='name')rows.sort((a,b)=>a.name.localeCompare(b.name,'zh-CN',{numeric:true}));
  else rows.sort(newest);
  const tabs=states.filter(s=>s!=='已订正'||filter===s||books.some(b=>status(b)===s)).map(s=>
   '<button data-sh="filter" aria-pressed="'+(s===filter)+'">'+s+'</button>').join('');
  const coursePicker=embedded&&list.length?`<label class="sh-course"><select id="taskCourse" aria-label="按课查找作业">${option('','全部课程')+list.map(c=>option(c.id,c.name)).join('')}</select>${glyph('ChevronDown')}</label>`:'';
  if(embedded){
   const statePicker=`<label class="sh-sort"><select id="workStatus" aria-label="按状态查看">${states.map(s=>option(s,s==='全部'?'全部状态':s)).join('')}</select>${glyph('ChevronDown')}</label>`;
   const root=mount(host,`<div class="sh-toolbar">
     ${coursePicker}${statePicker}
     <span class="work-count">共 ${rows.length} 份</span>
     <label class="sh-sort order"><select id="workOrder" aria-label="作业排序">
       <option value="updated">最近编辑</option><option value="name">作业名称</option><option value="course">所属课程</option>
     </select>${glyph('ChevronDown')}</label>
    </div>
    <div class="sh-rows">${rows.map(b=>coverTask(b,list)).join('')||'<p class="sh-empty">'+(filter!=='全部'?'没有「'+filter+'」的作业。':byCourse?'这门课还没有作业。':'点「新建作业」，从一张空白纸开始。')+'</p>'}</div>
    <div class="sh-hint">${books.length?action('growth','订正记录','ClipboardCheck'):''}</div>`,
     act=>{if(act==='growth')hub().go('growth')});
   root.classList.add('work-index');
   Assignment.shelf(root);
   for(const [id,value,apply] of [['taskCourse',byCourse,v=>byCourse=v],['workOrder',order,v=>order=v],['workStatus',filter,v=>filter=v]]){
    const el=root.querySelector('#'+id);if(!el)continue;
    el.value=value;el.onchange=()=>{apply(el.value);tasks(host)}
   }
   const watcher=new IntersectionObserver(entries=>{
    if(!root.isConnected){watcher.disconnect();return}
    for(const e of entries)if(e.isIntersecting){
     watcher.unobserve(e.target);
     const work=rows.find(w=>w.id===e.target.closest('[data-book]').dataset.book);
     if(work)drawCover(e.target,work).catch(()=>{})
    }
   },{rootMargin:'200px'});
   root.querySelectorAll('canvas').forEach(c=>watcher.observe(c));
   return root
  }
  const root=mount(host,`<div class="sh-toolbar">
    ${embedded?'':'<h1>我的作业</h1>'}
    ${coursePicker}
    <div class="sh-sort"><select aria-label="作业排序"><option value="updated">最近编辑</option><option value="name">作业名称</option><option value="course">所属课程</option></select>${glyph('ChevronDown')}</div>
    ${action('new','新建作业','Plus','cta')}
   </div>
   <div class="sh-filters"><div class="sh-tabs">${tabs}</div></div>
   <div class="sh-rows">${rows.map(b=>taskRow(b,list)).join('')||'<p class="sh-empty">'+(filter!=='全部'?'没有「'+filter+'」的作业。':byCourse?'这门课还没有作业。':'还没有作业。')+'</p>'}</div>
   <div class="sh-hint">${action('growth','查看订正记录','ClipboardCheck')}</div>`,(act,b)=>{
     if(act==='new'){
      if(!embedded)return workForm();
      filter='全部';
      return Assignment.create(byCourse)
     }
     if(act==='growth')hub().go('growth');
     if(act==='filter'){filter=b.textContent;tasks(host)}
    });
  Assignment.shelf(root);
  const c=root.querySelector('#taskCourse');
  if(c){c.value=byCourse;c.onchange=()=>{byCourse=c.value;tasks(host)}}
  const picker=root.querySelector('.sh-sort select');
  picker.value=order;picker.onchange=()=>{order=picker.value;tasks(host)};
  return root
 }
 async function run(fn){
  if(pending)return;
  pending=true;
  try{await fn()}catch(e){if(e?.message!=='已取消导入')fail(e)}
  finally{pending=false}
 }
 function form(label,markup,ok,saveForm){
  dialog(label,'<div class="alanShelfForm">'+markup+'</div>'+actions(ok));
  const button=$('#submit');
  submit(()=>run(async()=>{
   button.disabled=true;
   try{await saveForm()}finally{button.disabled=false}
  }));
  const field=$('#content .alanShelfForm input[type=text]');
  if(field){
   field.select();
   field.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)button.click()}
  }
 }
 const option=(id,label)=>'<option value="'+esc(id)+'">'+esc(label)+'</option>';
 function courseForm(existing){
  const list=courseList();
  let index=existing?tone(existing):list.length%names.length;
  const styles=names.map((name,i)=>`<button aria-label="${name}封面" aria-pressed="${i===index}" class="sh-tone${i}" data-tone="${i}">${symbols[i]}</button>`).join('');
  form(existing?'编辑课程':'添加课程',`<label for="shCourseName">课程名称</label>
   <input id="shCourseName" type="text" maxlength="40" autocomplete="off" placeholder="例如，高等数学" value="${esc(existing?.name||'')}">
   <span>课程封面</span><div class="sh-swatches">${styles}</div>`,existing?'保存':'添加',async()=>{
    const name=$('#shCourseName').value.trim();
    if(!name)return notify('请输入课程名称。');
    if(list.some(c=>c.id!==existing?.id&&c.name.trim()===name))return notify('已有同名课程，请换一个名称。');
    const course=existing||{id:uid(),created:Date.now(),docs:[]};
    await cache.write('courses',{...course,name,tone:index});
    selected=course.id;closeDialog();await hub().changed()
   });
  const buttons=$$('#content [data-tone]');
  for(const b of buttons)b.onclick=()=>{
   index=Number(b.dataset.tone);
   for(const btn of buttons)btn.setAttribute('aria-pressed',String(b===btn))
  }
 }
 async function importInto(c){
  const doc=await native('pick');
  if(!doc?.id)return;
  const latest=await cache.read('courses',c.id);
  if(!latest)throw Error('找不到这门课程。');
  const docs=[{...doc,count:doc.count||1,imported:Date.now()},...(latest.docs||[])];
  await cache.write('courses',{...latest,docs});
  await hub().changed();
  notify('资料已添加，点开可搭配作业。')
 }
 function bindForm(c){
  const list=courseList(),choices=books.filter(b=>b.courseId!==c.id).sort((a,b)=>
    Number(!!subject(a.courseId,list))-Number(!!subject(b.courseId,list))||newest(a,b));
  form('关联已有作业',`<p>作业将归到「${esc(c.name)}」，保留原有笔迹和资料。</p>
   <select id="shBind" aria-label="选择作业">${choices.map(b=>option(b.id,(subject(b.courseId,list)?.name||'未分科')+' · '+b.name)).join('')}</select>`,'确定关联',async()=>{
    const id=$('#shBind').value;
    await hub().patchBook(id,{courseId:c.id});
    closeDialog();await hub().changed()
   })
 }
 function withDoc(work,doc){
  if(!doc||doc.id===work.active)return {};
  const docs=work.docs||[];
  return {docs:docs.some(d=>d.id===doc.id)?docs:[{...doc},...docs],active:doc.id}
 }
 async function openWith(work,doc){
  closeDialog();
  if(work.active!==doc.id)await hub().patchBook(work.id,withDoc(work,doc));
  await hub().openWork(work.id)
 }
 function openFile(row){
  const {work,doc,course}=row;
  if(work)return run(()=>openWith(work,doc));
  const choices=books.filter(b=>b.courseId===course?.id).sort(newest);
  if(!choices.length)return workForm(null,course,doc);
  dialog('搭配作业打开','<p>'+esc(doc.name)+'</p><button id="shPairNew" class="wide tint">'+glyph('Plus')+
   '新建作业</button><h3>选择本课程中的作业</h3>'+choices.map((b,i)=>
    '<button class="wide" data-sh-pair="'+i+'">'+glyph('NotebookPen')+'<div><b>'+esc(b.name)+'</b></div>'+glyph('ChevronRight')+'</button>').join(''));
  on('#shPairNew',()=>workForm(null,course,doc));
  for(const b of $$('#content [data-sh-pair]'))b.onclick=()=>run(()=>openWith(choices[Number(b.dataset.shPair)],doc))
 }
 function workForm(work,initial,sourceDoc){
  const list=courseList(),all=library(list),courseId=initial?.id||work?.courseId||'';
  const count=books.filter(b=>(b.courseId||'')===courseId).length;
  const name=work?.name||(sourceDoc?title(sourceDoc).slice(0,55):courseId?'第 '+(count+1)+' 次作业':'作业 '+(books.length+1));
  const mark=work?'<label class="sh-finish"><input id="shDone" type="checkbox" '+(work.done?'checked':'')+'>标记为已完成</label><small class="sh-status-help">待订正和已订正会随订正记录自动更新。</small>':'';
  let choices=[];
  form(work?'编辑作业':'新建作业',`<label for="shWorkName">作业名称</label>
   <input type="text" id="shWorkName" value="${esc(name)}" maxlength="55" autocomplete="off">
   <label for="shSubject">所属课程</label><select id="shSubject"></select>
   <div id="shChoice"><label for="shSource">左侧资料</label><select id="shSource"></select></div>${mark}`,
   work?'保存':'新建并打开',async()=>{
    const value=$('#shWorkName').value.trim(),id=$('#shSubject').value;
    if(!value)return notify('请输入作业名称。');
    const chosenDoc=choices.find(d=>d.id===$('#shSource').value);
    if(work){
     const patch={name:value,...withDoc(work,chosenDoc)};
     if(id!==(work.courseId||''))patch.courseId=id;
     if(!!work.done!==$('#shDone').checked)patch.done=$('#shDone').checked;
     await hub().patchBook(work.id,patch);
     closeDialog();await hub().changed()
    }else{
     closeDialog();filter='全部';
     await hub().newWork(value,id,chosenDoc?{...chosenDoc}:undefined)
    }
   });
  const subj=$('#shSubject'),src=$('#shSource');
  function refresh(id){
   const related=subj.value?all.filter(f=>f.course?.id===subj.value).map(f=>f.doc):[];
   choices=[...new Map([...related,...(work?.docs||[])].map(d=>[d.id,d])).values()];
   $('#shChoice').hidden=!choices.length;
   const current=chosen(work||{});
   src.innerHTML=(current?'':option('','暂不选择'))+choices.map(d=>option(d.id,d.name)).join('');
   src.value=choices.some(d=>d.id===id)?id:current?.id||''
  }
  hub().fillCoursePicker(subj,courseId);
  subj.onchange=()=>refresh(src.value);
  refresh(sourceDoc?.id||work?.active)
 }
 return {courses,tasks,status}
})();
