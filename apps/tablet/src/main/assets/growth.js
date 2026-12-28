'use strict';
// Derive the timeline from the learner's own records. Never count an older
// successful review as an endorsement of a later version of the handwriting.
const AlanGrowth=(()=>{
 let events=[],state=new Map(),period=0,subject='',rev=0;
 const labelFor={correct:'复查通过',incorrect:'还需订正',uncertain:'笔迹待确认'};
 const clean=t=>String(t||'').trim().slice(0,230);
 const status=meta=>meta.done?'已完成':state.get(meta.id)||'进行中';
 function when(t){
  if(!t)return '早期记录';
  const now=new Date(),d=new Date(t);
  return (now.getFullYear()===d.getFullYear()?'':d.getFullYear()+' 年 ')+(d.getMonth()+1)+' 月 '+d.getDate()+' 日'
 }
 // Project chat metadata through a cursor rather than retaining every screenshot.
 async function collect(){
  const rows=[];
  await new Promise((resolve,reject)=>{
   const tx=db.transaction('chats'),r=tx.objectStore('chats').openCursor();
   tx.oncomplete=resolve;tx.onabort=()=>reject(tx.error);
   r.onsuccess=()=>{
    const cur=r.result;if(!cur)return;
    const {id,book,pageId,ref,turns,kind,stamp,grade,images,sources}=cur.value;
    if(turns?.length)rows.push({id,book,pageId:pageId||images?.[0]?.gradeMap?.pageId,ref,kind,stamp,grade,sources,
     turns:turns.map(t=>({me:t.me,review:t.review,stamp:t.stamp,text:clean(t.text)}))});
    cur.continue()
   }
  });
  return rows
 }
 async function refresh(){
  const mine=++rev,rows=await collect(),list=[],states=new Map(),explained=new Map();
  const index=new Map(books.map(b=>[b.id,b]));
  for(const r of rows){
   const meta=index.get(r.book),q=r.turns.find(x=>x.me);
   if(r.kind==='explain'){
    explained.set(r.id,r);
    for(const turn of r.turns){
     if(turn.review){
      const rv=turn.review;
      list.push({meta,pageId:r.pageId,stamp:turn.stamp||r.stamp,chat:r.id,
       title:labelFor[rv.status]||'复查',icon:rv.status==='correct'?'CheckCircle2':'FilePenLine',
       success:rv.status==='correct',before:r.ref?.wrong,after:rv.observed,
       detail:'识别为 '+clean(rv.observed)+'。'+clean(rv.reason)})
     }else if(turn.me&&!turn.text.startsWith('看看我改得对不对')){
      list.push({meta,pageId:r.pageId,stamp:turn.stamp||r.stamp,chat:r.id,title:'追问了这一步',icon:'MessageSquareText',detail:turn.text})
     }
    }
   }else if(!r.grade){
    const linked=(r.sources||[]).map(s=>index.get(s.book)).filter(Boolean);
    const topics=new Set([meta,...linked].filter(Boolean).map(m=>m.courseId).filter(Boolean));
    for(const turn of r.turns.filter(t=>t.me)){
     list.push({meta:meta||linked[0],pageId:r.pageId,stamp:turn.stamp||r.stamp,chat:r.id,
      topics,main:r.kind==='main',icon:'MessageSquareText',title:topics.size>1?'在对话中关联了不同课程':r.kind==='main'?'向阿蓝提问':'作业问答',detail:turn.text})
    }
   }else if(q&&r.turns.some(t=>!t.me)){
    list.push({meta,pageId:r.pageId,stamp:q.stamp||r.stamp,chat:r.id,title:'查看批改反馈',icon:'ClipboardCheck',detail:clean(r.turns.find(t=>!t.me)?.text)})
   }
  }
  const legacyDates=new Map();
  for(const r of rows)if(r.grade&&r.pageId)legacyDates.set(r.pageId,Math.max(legacyDates.get(r.pageId)||0,r.turns[0]?.stamp||r.stamp||0));
  for(const meta of books){
   let outstanding=0,resolved=0,ink=0;
   const ids=meta.pageIds||meta.pages?.map(p=>p.id)||[];
   for(const id of ids){
    if(mine!==rev)return;
    const p=book?.id===meta.id?book.pages.find(pg=>pg.id===id):meta.pages?.find(pg=>pg.id===id)||await cache.read('notes',id);
    if(!p?.strokes)continue;
    ink+=p.strokes.filter(s=>!s.mark).length;
    for(const c of p.corrections||[]){
     const key='ex:'+meta.id+':'+p.id+':'+c.id,linked=explained.get(key);
     const v=StepReview.pick(p,c.id);
     const checked=linked?.turns.slice().reverse().find(t=>t.review&&StepReview.same(t.review.ids,v.ids));
     const ok=checked?.review.status==='correct';
     if(ok)resolved++;else outstanding++;
     list.push({meta,pageId:p.id,stamp:c.gradedAt||legacyDates.get(p.id)||0,mark:c.id,
      title:'第 '+(ids.indexOf(id)+1)+' 页 · '+(ok?'已订正':'错题记录'),icon:'PenLine',
      before:c.wrong,after:c.correct,detail:clean(c.reason)||'查看原作业中的批改位置。'})
    }
   }
   states.set(meta.id,outstanding?'待订正':resolved?'已订正':'进行中');
   if(meta.done)list.push({meta,stamp:meta.doneAt||meta.updated,title:'完成作业',icon:'CheckCheck',detail:meta.name});
   else if(ink&&!outstanding&&!resolved)list.push({meta,stamp:meta.updated,icon:'NotebookPen',
     title:'手写作业',detail:meta.name+'　·　'+ids.length+' 页，'+ink+' 笔正文'})
  }
  if(mine!==rev)return;
  events=list.reverse().sort((a,b)=>(b.stamp||0)-(a.stamp||0));
  state=states
 }
 async function jump(e){
  if(e.main||!e.meta){
   await AlanHub.go('chat');
   if(e.chat)window.AlanChat?.reveal?.(e.chat,e.stamp);
   return
  }
  const r=e.chat?await cache.read('chats',e.chat):null;
  if(!await AlanHub.openWork(e.meta.id,e.pageId,r))return;
  if(e.mark){
   const p=page(),ref=p.corrections?.find(x=>x.id===e.mark);
   if(!ref)return notify('此处批改已更新，请查看当前作业。');
   revealMark(ref);
   openExplanationHistory({pageId:p.id,ref})
  }
 }
 function render(host){
  if(!AlanHub.courses.some(c=>c.id===subject))subject='';
  host.innerHTML='<div class="growthPanel"><div class="growthTop"><h1>学习成长</h1><div class="space"></div>'+
    '<select aria-label="筛选课程" id="growthCourse"><option value="">全部课程</option></select>'+
    '<select aria-label="筛选时间" id="growthPeriod"><option value="0">全部时间</option><option value="7">最近 7 天</option><option value="30">最近 30 天</option></select></div>'+
    '<div class="growthHero"></div><div class="growthList"></div></div>';
  if(embedded){
   const back=document.createElement('button');
   back.innerHTML=glyph('ChevronLeft')+'作业本';
   back.onclick=()=>AlanHub.go('tasks');
   host.querySelector('.growthTop h1').replaceWith(back)
  }
  const channel=host.querySelector('#growthCourse'),range=host.querySelector('#growthPeriod');
  for(const c of AlanHub.courses)channel.add(new Option(c.name,c.id));
  channel.value=subject;range.value=period;
  const hero=host.querySelector('.growthHero'),box=host.querySelector('.growthList');
  const refreshView=()=>{
   subject=channel.value;period=Number(range.value);
   const start=new Date();start.setHours(0,0,0,0);start.setDate(start.getDate()-period+1);
   const shown=events.filter(e=>(!period||e.stamp>=start.getTime())&&(!subject||e.meta?.courseId===subject||e.topics?.has(subject)));
   const best=shown.find(e=>e.success&&e.before&&e.after)||shown.find(e=>e.mark&&e.before&&e.after);
   box.replaceChildren();hero.replaceChildren();
   if(!shown.length){
    hero.innerHTML='<div><small>学习回顾</small><h2>'+(subject||period?'这段时间还没有相应记录':'从第一份手写作业开始')+'</h2><p>这里会保留提问、作答和订正的过程。</p></div><button class="tint">我的作业 '+glyph('ChevronRight')+'</button>';
    hero.querySelector('button').onclick=()=>AlanHub.go('tasks');return
   }
   const count=shown.filter(e=>e.success).length;
   hero.innerHTML='<div class="grIntro"><small>'+(best?.success?'复查通过记录':best?'错题回顾':'学习回顾')+'</small><h2></h2><p></p></div>';
   hero.querySelector('h2').textContent=best?best.meta?.name||'回顾订正':shown.length+' 条学习记录';
   hero.querySelector('p').textContent=best?(AlanHub.courseName(best.meta?.courseId)||'我的作业')+' · '+when(best.stamp):count+' 次复查通过';
   if(best){
    const proof=document.createElement('div');proof.className='growthProof';
    proof.innerHTML='<span></span>'+glyph('ArrowRight')+'<span></span>';
    formula(proof.firstChild,best.before);formula(proof.lastChild,best.after);hero.append(proof)
   }
   let pos=0;
   const more=document.createElement('button');more.textContent='查看更多';more.className='tint grMore';
   function batch(){
    more.remove();
    for(const e of shown.slice(pos,pos+30)){
     const line=document.createElement('div');line.className='growthEvt'+(e.success?' passed':'');
     line.innerHTML='<div class="grWhen">'+when(e.stamp)+'<small></small></div><div class="grTrack"><span>'+glyph(e.icon)+'</span></div>'+
      '<div class="grInfo"><b></b><div class="grText"></div><button></button></div>';
     line.querySelector('small').textContent=AlanHub.courseName(e.meta?.courseId)||e.meta?.name||'阿蓝';
     line.querySelector('b').textContent=e.title;
     formula(line.querySelector('.grText'),e.detail||'查看原记录');
     const link=line.querySelector('button');
     link.innerHTML=(e.main||!e.meta?'回到学习对话':e.mark?'查看当时的错处':e.chat?'查看问答与笔迹':'打开作业')+glyph('ArrowUpRight');
     link.onclick=()=>jump(e).catch(fail);box.append(line)
    }
    pos+=30;if(pos<shown.length)box.append(more)
   }
   more.onclick=batch;batch()
  };
  channel.onchange=range.onchange=refreshView;refreshView()
 }
 return {status,render,refresh}
})();
