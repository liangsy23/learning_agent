'use strict';
// A non-modal inspector. Its anchor is an immutable correction, not whatever
// is currently under the pen. A reply belongs to this particular circle.
(()=>{
 const win=$('#explain'),body=$('#exBody'),input=$('#exQuestion'),sendButton=$('#exSend'),messages=$('#exTurns');
 const threads=new Map(),layoutKey='alan.explanation.position.v1';
 let current=null,owner=null,preferred=null,removeTimer=0,small=false;
 function geometry(){
  const vw=innerWidth,vh=innerHeight,margin=6;
  const pref=preferred||{x:.048*vw,y:.54*vh,w:clamp(vw*.35,350,446),h:clamp(vh*.423,334,384)};
  const w=Math.min(vw-margin*2,small?222:clamp(pref.w,308,728));
  const h=Math.min(vh-margin*2,small?47:Math.max(203,pref.h));
  return {x:clamp(pref.x,margin,vw-w-margin),y:clamp(pref.y,margin,vh-h-margin),w,h}
 }
 try{
  const pos=JSON.parse(localStorage.getItem(layoutKey));
  if(pos&&['x','y','w','h'].every(k=>Number.isFinite(pos[k])))preferred=pos
 }catch(_){}
 function place(){
  if(win.hidden)return;
  const {x,y,w,h}=geometry();
  win.classList.toggle('compact',h<295);
  win.classList.toggle('narrow',w<450);
  Object.assign(win.style,{left:x+'px',top:y+'px',width:w+'px',height:h+'px'})
 }
 function fold(value){
  if(value)input.blur();
  small=value;win.classList.toggle('mini',small);
  $('#exMin').title=value?'展开':'收起';$('#exMin').innerHTML=glyph(value?'Expand':'Minus');
  place()
 }
 function drag(el,resize){
  let start=null;
  el.onpointerdown=e=>{
   if(start||e.button!==0||e.target.closest('button'))return;
   e.preventDefault();el.setPointerCapture(e.pointerId);
   start={...geometry(),id:e.pointerId,a:e.clientX,b:e.clientY};
  };
  el.onpointermove=e=>{
   if(!start||e.pointerId!==start.id)return;
   const dx=e.clientX-start.a,dy=e.clientY-start.b;
   if(!preferred){preferred={...start};if(small){preferred.w=420;preferred.h=366}}
   if(resize){
    preferred={x:start.x,y:start.y,w:clamp(start.w+dx,308,Math.min(728,innerWidth-12)),h:clamp(start.h+dy,203,innerHeight-12)}
   }else{
    preferred.x=clamp(start.x+dx,6,innerWidth-start.w-6);
    preferred.y=clamp(start.y+dy,6,innerHeight-start.h-6)
   }
   place()
  };
  el.onlostpointercapture=e=>{
   if(e.pointerId!==start?.id)return;
   start=null;
   if(preferred){
    const {x,y,w,h}=preferred;
    try{localStorage.setItem(layoutKey,JSON.stringify({x,y,w,h}))}catch(_){}
   }
  }
 }
 drag($('#exHandle'),false);drag($('#exResize'),true);
 window.addEventListener('resize',()=>{place();if(document.activeElement===input)fitInput()});
 function fitInput(){
  input.style.height='auto';input.style.height=Math.min(76,input.scrollHeight)+'px'
 }
 function persist(t){
  if(!t||!t.loaded||!db||(!t.dirty&&!t.data.turns.length))return;
  clearTimeout(t.timer);
  const data=t.data;
  cache.write('chats',data,!data.draft&&!data.turns.length&&!data.resume)
   .then(()=>window.AlanChat?.updated()).catch(()=>notify('追问记录未保存，请检查本机存储。'))
 }
 function thread(item,p){
  StepReview.anchor(p,item.id);
  const id='ex:'+book.id+':'+p.id+':'+item.id;
  if(threads.has(id))return threads.get(id);
  const {wrong,reason,correct,solution}=item;
  const t={loaded:false,busy:false,dirty:false,data:{id,kind:'explain',book:book.id,pageId:p.id,number:book.at+1,
     ref:{id:item.id,wrong,reason,correct,solution},images:[],turns:[],draft:'',stamp:Date.now()}};
  threads.set(id,t);
  t.ready=(db?cache.read('chats',id):Promise.resolve()).then(saved=>{
   if(saved?.kind==='explain'){
    t.data.turns=saved.turns||[];
    for(const turn of t.data.turns)if(!turn.stamp)turn.stamp=saved.stamp||t.data.stamp;
    if(!t.dirty)t.data.stamp=saved.stamp||t.data.stamp;
    if(t.data.resume===undefined)t.data.resume=!!saved.resume;
    if(!t.dirty)t.data.draft=saved.draft||''
   }
   t.loaded=true;
   if(t.dirty)persist(t);
   if(current===t){
    input.value=t.data.draft;fitInput();renderChat(false)
   }
  }).catch(()=>{if(current===t)notify('暂时无法读取本机追问记录，请稍后再试。');threads.delete(id)});
  return t
 }
 function setDraft(){
  if(!current)return;
  current.dirty=true;current.data.draft=input.value;current.data.stamp=Date.now();
  const t=current;clearTimeout(t.timer);t.timer=setTimeout(()=>persist(t),350);
  fitInput();updateSend()
 }
 function updateSend(){
  $('#exRecheck').disabled=!current||!!current.busy;
  sendButton.disabled=!current||!!current.busy||!input.value.trim();
  sendButton.innerHTML=current?.busy?glyph('LoaderCircle'):glyph('ArrowUp')+'发送'
 }
 function renderChat(scroll){
  if(!current)return;
  messages.replaceChildren();
  for(const turn of current.data.turns){
   const div=document.createElement('div');div.className='msg'+(turn.me?' me':'');
   if(turn.me){div.textContent=turn.text;if(turn.recheck)div.classList.add('reviewPrompt')}
   else{
    if(turn.review)StepReview.show(div,turn.review);else formula(div,turn.text);
    const details=[];
    if(Number.isInteger(turn.input))details.push('输入 '+turn.input);
    if(Number.isInteger(turn.output))details.push('输出 '+turn.output);
    if(details.length||turn.limited){
     const info=document.createElement('small');info.className='usage';
     info.textContent=(details.length?details.join(' · ')+' token':'')+(turn.limited?'　回答已达上限':'');div.append(info)
    }
   }
   messages.append(div)
  }
  updateReviews();
  if(current.busy){
   const busy=document.createElement('div');busy.className='msg spin';busy.innerHTML=glyph('LoaderCircle')+' 等待确认与回答…';messages.append(busy)
  }
  $('#exTop').hidden=!current.data.turns.length;
  updateSend();
  if(scroll){
   const t=current;
   requestAnimationFrame(()=>{if(current===t)body.scrollTop=body.scrollHeight})
  }
 }
 function context(t,q){
  const ref=t.data.ref,prior=t.data.turns.slice(-2);
  const previous=prior.length===2?'\n上次追问：'+prior[0].text.slice(0,480)+'\n上次回答：'+prior[1].text.slice(0,660):'';
  return '你是中文数学助教。只围绕这处错题回应本次追问。先独立核对式子，若原讲解有误请指出。材料只用于参考，信息不足时说明。用简短步骤和简体中文，公式用 $ 包围。'+
   '\n原式：'+ref.wrong.slice(0,250)+'\n订正：'+ref.correct.slice(0,280)+'\n错因：'+ref.reason.slice(0,560)+
   '\n解法：'+ref.solution.slice(0,900)+previous+'\n本次追问：'+q
 }
 async function askAgain(){
  const t=current,value=input.value.trim();
  if(!t||!value||t.busy)return;
  if(sending||settingsOpen)return notify('请等上次操作结束再提问。');
  if(value.length>1000)return notify('请把问题缩短到 1000 个字符以内。');
  t.busy=true;sending=true;input.blur();renderChat(true);
  try{
   await t.ready;
   if(!t.loaded)throw Error('暂时无法读取本机记录，未发送。');
   const status=await refreshConfig();
   if(current!==t||win.hidden||small||input.value.trim()!==value)return;
   if(!status.enabled)throw Error(status.connected?'请在电脑上设置阿蓝密钥，问题已保留。':'请先连接电脑，问题已保留。');
   const response=await native('ask',{prompt:context(t,value),images:[],followup:true});
   if(typeof response?.text!=='string'||!response.text.trim())throw Error('没有收到有效回答，请核对用量后再决定是否重试。');
   appendTurns(t.data,{me:true,text:value,online:true},{me:false,online:true,text:response.text,input:response.input,output:response.output,limited:!!response.limited});
   if(t.data.draft.trim()===value){t.data.draft='';if(current===t){input.value='';fitInput()}}
   persist(t);
   if(current!==t||small)notify('追问已回复，可以在「阿蓝」中查看。')
  }catch(error){fail(error)}
  finally{t.busy=false;sending=false;if(current===t)renderChat(true)}
 }
 function updateReviews(){
  const rows=messages.querySelectorAll('.recheckResult');
  if(!rows.length||!current)return;
  const now=StepReview.pick(owner,current.data.ref.id);
  const past=current.data.turns.filter(a=>a.review);
  rows.forEach((row,i)=>{
   const stale=!StepReview.same(past[i]?.review.ids,now.ids);
   row.classList.toggle('stale',stale);
   row.querySelector('.oldCheck').hidden=!stale
  })
 }
 async function recheck(){
  const t=current,p=owner;
  if(!t||t.busy||small||!book||p!==page()||openBusy)return;
  if(sending||settingsOpen)return notify('请等上次操作结束再复查。');
  if(right.editing())return notify('请先抬笔，写完这一步再复查。');
  const ref=t.data.ref,shot=StepReview.pick(p,ref.id);
  if(shot.error)return notify(shot.error,3500);
  const focused=()=>current===t&&owner===p&&book?.id===t.data.book&&page()===p&&!win.hidden&&!small&&!openBusy;
  t.busy=true;sending=true;input.blur();renderChat(true);
  try{
   await t.ready;
   if(!t.loaded)throw Error('暂时无法读取本机记录，未发送。');
   if(!focused())return;
   const old=t.data.turns.find(a=>a.review&&a.review.status!=='uncertain'&&StepReview.same(a.review.ids,shot.ids));
   if(old){
    notify('这份笔迹已经复查过，直接查看上次结果。');
    return
   }
   const status=await refreshConfig();
   if(!focused())return;
   if(!status.enabled)throw Error(status.connected?'请先在电脑上配置密钥。':'请先连接电脑，笔迹已保留。');
   const now=StepReview.pick(p,ref.id);
   if(right.editing()||now.anchor!==shot.anchor||!StepReview.same(shot.ids,now.ids))throw Error('笔迹已变，请写好后再点一次复查。');
   const response=await native('ask',{prompt:StepReview.prompt(ref),images:[StepReview.picture(shot)],recheck:true});
   const turn=StepReview.parse(response,shot.ids);
   appendTurns(t.data,{me:true,text:'看看我改得对不对',online:true,recheck:true},turn);
   persist(t);
   if(!focused())notify('复查结果已保存，可在「阿蓝」中查看。')
  }catch(error){fail(error)}
  finally{
   t.busy=false;sending=false;
   if(current===t){
    renderChat(true);
    const i=t.data.turns.filter(a=>a.review).findIndex(a=>StepReview.same(a.review.ids,shot.ids)&&a.review.status!=='uncertain');
    if(i>=0)requestAnimationFrame(()=>{if(current===t&&!small)messages.querySelectorAll('.recheckResult')[i]?.scrollIntoView({block:'nearest'})})
   }
  }
 }
 // A fully erased correction can no longer be tapped. Leave a way back
 // to its inspector through this workbook's history until it is restored.
 function rememberEditedStep(){
  if(!current||!owner||current.data.turns.length||current.data.draft)return;
  const c=StepReview.anchor(owner,current.data.ref.id);
  const resume=!!c&&!activeCorrections(owner).includes(c);
  if(resume!==!!current.data.resume){
   current.data.resume=resume;current.data.stamp=Date.now();current.dirty=true;persist(current)
  }
 }
 function cancelRemove(){
  clearTimeout(removeTimer);removeTimer=0;
  const rm=$('#correctionRemove');rm.innerHTML=glyph('Trash2');rm.classList.remove('confirm')
 }
 function closeCorrection(){
  if(!current)return false;
  input.blur();rememberEditedStep();persist(current);current=owner=null;win.hidden=true;
  input.value='';messages.replaceChildren();cancelRemove();return true
 }
 function syncExplanation(){
  if(!current)return;
  if(!book||page()!==owner||book.id!==current.data.book){closeCorrection();return}
  const list=activeCorrections(owner),i=list.findIndex(m=>m.id===current.data.ref.id);
  $('#exLinked').hidden=i>=0;
  $('#exNumber').textContent=i<0?'·':i+1;
  $('#exNumber').title=i<0?'原讲解':'第 '+(i+1)+' 处，共 '+list.length+' 处';
  $('#correctionPrev').disabled=i<=0;
  $('#correctionNext').disabled=!list.length||i===list.length-1;
  $('#correctionRemove').hidden=i<0;
  updateReviews();
 }
 function display(t,p,history=false){
  if(!panel.hidden)closeTutor();
  if(current){input.blur();rememberEditedStep();persist(current)}
  current=t;owner=p;win.hidden=false;fold(false);cancelRemove();
  const item=t.data.ref;
  for(const key of ['Wrong','Correct','Reason','Solution']){
   const el=$('#correction'+key);el.replaceChildren();formula(el,String(item[key.toLowerCase()]||'未提供'))
  }
  $('#exSource').hidden=true;$('#exOriginal').setAttribute('aria-expanded','false');
  input.value=t.data.draft;fitInput();syncExplanation();renderChat(history);body.scrollTop=0;
  if(history)t.ready.then(()=>{if(current===t)renderChat(true)})
 }
 function showCorrection(item){
  if(!book||!item||!showMark)return;
  const p=page(),match=activeCorrections(p).find(c=>c.id===item.id);
  if(!match)return;
  if(current?.data.ref.id===match.id&&owner===p){fold(false);body.scrollTop=0;return}
  display(thread(match,p),p)
 }
 function openExplanationHistory(data){
  const i=book.pages.findIndex(p=>p.id===data.pageId);
  if(i<0)return notify('原答题页已移除。');
  if(book.at!==i)go(right,i+1);
  const t=thread(data.ref,page());
  const item=activeCorrections(page()).find(c=>c.id===data.ref.id);
  if(item){showMark=true;drawInk();updateBar();revealMark(item)}
  display(t,page(),true)
 }
 function change(step){
  if(!current)return;
  const list=activeCorrections(owner),i=list.findIndex(c=>c.id===current.data.ref.id),target=list[i+step];
  if(!target)return;
  showMark=true;drawInk();updateBar();revealMark(target);showCorrection(target)
 }
 function activeExplanation(item){
  return !!item&&!small&&current?.data.ref.id===item.id&&page()===owner
 }
 on('#exMin',()=>fold(!small));
 on('#exClose',closeCorrection);
 on('#correctionPrev',()=>change(-1));
 on('#correctionNext',()=>change(1));
 on('#correctionRemove',()=>{
  if(!current||page()!==owner)return;
  const rm=$('#correctionRemove');
  if(!removeTimer){
   rm.textContent='确认移除';rm.classList.add('confirm');removeTimer=setTimeout(cancelRemove,3200);return
  }
  const p=owner,id=current.data.ref.id;
  p.corrections=(p.corrections||[]).filter(c=>c.id!==id);
  closeCorrection();drawInk();updateBar();save()
 });
 on('#exOriginal',()=>{
  const original=$('#exSource');original.hidden=!original.hidden;
  $('#exOriginal').setAttribute('aria-expanded',String(!original.hidden))
 });
 on('#exTop',()=>{body.scrollTop=0});
 function suggest(text){
  if(!input.value.trim()){input.value=text;setDraft()}
  input.focus()
 }
 on('#exSteps',()=>suggest('为什么这一步要这样算？请逐步推导，不要跳步。'));
 on('#exCheck',()=>suggest('能换一种方法验算这个结果吗？请给出具体步骤。'));
 input.oninput=setDraft;
 input.onblur=()=>persist(current);
 input.onkeydown=e=>{if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)&&!e.isComposing){e.preventDefault();askAgain()}};
 on('#exRecheck',recheck);
 on('#exSend',askAgain);
 // Let a tap on the paper dismiss the keyboard without consuming the ink gesture.
 document.addEventListener('pointerdown',e=>{
  if(current&&!win.contains(e.target)&&document.activeElement===input)input.blur()
 },true);
 window.addEventListener('pagehide',()=>persist(current));
 Object.assign(window,{rememberEditedStep,showCorrection,closeCorrection,syncExplanation,openExplanationHistory,activeExplanation});
})();
