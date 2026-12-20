(function(){
'use strict';
const C=window.AlanCore, base=window.ALAN_BOOK, send=window.ALAN_SEND, local=window.ALAN_MODE==='offline';
const router=window.AlanSkills.createRouter(window.ALAN_PACKS);
const $=s=>document.querySelector(s), by=id=>document.getElementById(id);
const h=t=>String(t??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const paths={
  plus:'M12 5v14M5 12h14', arrow:'M5 12h14m-6-6 6 6-6 6',up:'M12 20V4m-7 7 7-7 7 7',right:'m9 6 6 6-6 6',down:'m6 9 6 6 6-6', x:'M6 6l12 12M6 18 18 6',
  book:'M12 6q-4-3-10-1v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14', laptop:'M4 16V5q0-1 1-1h14q1 0 1 1v11M2 17h20l-2 3H4z',
  clip:'M8 12.5l6.8-7A3.4 3.4 0 0 1 20 10L10.2 20a5.1 5.1 0 0 1-7-7.4L14 2m3 6-9 9a1.5 1.5 0 0 1-2-2L14 7',
  clock:'M12 3a9 9 0 1 0 .01 0M12 7v5l4 2', back:'M20 12H4m7 7-7-7 7-7',
  note:'M7 3h11a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zm1 0v18m4-13h5m-5 4h3',
  save:'M5 5q0-2 2-2h10q2 0 2 2v16l-7-5-7 5z', check:'M4 12l5 5L20 6',menu:'M4 6h16M4 12h12M4 18h16',
  chat:'M4 17a8.6 8.6 0 0 1-2-5.5C2 6.8 6.4 3 12 3s10 3.8 10 8.5S17.6 20 12 20q-2 0-4-.7L3 21l1-4M8 10h8m-8 4h5',
  graph:'M7 11l9-5M7 13l9 5M7 12a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0M21 5a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0M21 19a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0',
  list:'M4 6h1m4 0h11M4 12h1m4 0h11M4 18h1m4 0h11',
  download:'M12 3v12m-5-5 5 5 5-5M4 16v3q0 2 2 2h12q2 0 2-2v-3',
  moon:'M20 14a8.5 8.5 0 0 1-10-11 9 9 0 1 0 10 11z',
  sun:'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
  play:'M8 4l12 8-12 8z',restart:'M4 10a8 8 0 1 1 1 7M4 4v6h6', info:'M12 3a9 9 0 1 0 .01 0M12 11v6m0-10v.35',
  lab:'M8 3h8m-6 0v6L4 19q-.9 2 1.8 2h12.4q2.7 0 1.8-2L14 9V3m-7 12h10',
  target:'M12 3a9 9 0 1 0 .01 0M12 8a4 4 0 1 0 .01 0M12 12h.1',
  file:'M14 3H6q-2 0-2 2v14q0 2 2 2h12q2 0 2-2V9zM14 3v6h6M8 13h8m-8 4h5',
  pen:'M16 4l4 4M4 20l2-6L17.5 2.5l4 4L10 18l-6 2',
  magic:'M10 4q1 8 8 8-7 0-8 8-1-8-8-8 7 0 8-8M19 2v6m-3-3h6',
  compass:'M12 3a9 9 0 1 0 .01 0M16 8l-2.5 5.5L8 16l2.5-5.5z',
  layers:'m3 8 9-5 9 5-9 5zM3 12l9 5 9-5M3 16l9 5 9-5', cycle:'M20 8a9 9 0 0 0-16-1m16-4v5h-5M4 16a9 9 0 0 0 16 1M4 21v-5h5',
  collapse:'M3 5q0-2 2-2h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2zM9 3v18',
  bin:'M4 6h16M9 6V3h6v3m3 0-1 15H7L6 6m4 4v7m4-7v7',
  bubble:'M6 17l-2 4 6-2h7a5 5 0 0 0 5-5V9a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v4q0 3 4 4z'
};
const I=(id,size=18)=>'<svg aria-hidden="true" class="svg" width="'+size+'" height="'+size+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[id]+'"/></svg>';
const b=(act,inside,cl='',value='',attrs='')=>'<button type="button" data-act="'+act+'" data-v="'+h(value)+'" class="'+cl+'" '+attrs+'>'+inside+'</button>';
const btn=(act,text,ico,cl='',v='',attrs='')=>b(act,(ico?I(ico):'')+h(text),cl,v,attrs);
const ib=(act,ico,text,v='')=>b(act,I(ico),'ico',v,'aria-label="'+h(text)+'" title="'+h(text)+'"');
const cover=(name)=>'<img class="avatar" alt="'+h(name)+'" src="'+window.ALAN_ICON+'">';
const key='alan.study.review.2.0';
const now=()=>new Date().toISOString();
const uid=()=> 'a'+Array.from(crypto.getRandomValues(new Uint32Array(3))).map(n=>n.toString(36)).join('');
const opfields=d=>({op:d.op,topic:d.topic,version:d.version,edge:d.edge,qid:d.qid});
const num=n=>(n<10?'0':'')+n;
const builtins=Object.keys(base);
let toastTimer,busy=false,volatile=false,clash=false,dirty=false, fault='', custom=null, pasteValue='', selectedNode='', notesBefore=null;
const mem = {read(){try {return JSON.parse(localStorage.getItem(key));}catch {volatile=true;return null;}},
  write(value){try{localStorage.setItem(key,JSON.stringify(value,(k,v)=>k==='input'&&typeof v==='string'&&(v.includes('\n')||v.length>1000)?'':v));return true;}catch{volatile=true;return false;}}};
function fresh(doc){
  return {user:doc.prompt,lead:doc.intro,edge:doc.key==='eng'?'force':doc.edges[0]?.id||'',
    view:doc.edges.length?'map':'raw',format:'map',draft:null,attempts:[],history:[],input:'',tune:doc.key==='bsc'?25:8.2,
    english:0,visited:[],paused:false,queue:0,notes:[],time:now(),lastPlan:['map'],savedAt:'',msg:'',reviewNoSpoil:false};
}
function empty(){return {ver:2,stamp:'',topic:'bsc',byTopic:Object.fromEntries(builtins.map(k=>[k,fresh(base[k])])),mode:'system',quiet:false};}
const before=mem.read();
let state=before?.ver===2&&builtins.every(k=>Array.isArray(before.byTopic?.[k]?.attempts))&&builtins.includes(before.topic)?before:empty();
let topic=state.topic,doc=base[topic],w=state.byTopic[topic];
const getEdge=()=>doc.edges.find(e=>e.id===w.edge)||doc.edges[0];
const node=id=>doc.nodes.find(n=>n.id===id);
const edgeName=e=>e?node(e.a).term+' '+e.rel+' '+node(e.b).term:doc.title;
const notesCount=()=>Object.values(state.byTopic).reduce((s,x)=>s+x.notes.length,0)+(custom?.w.notes.length||0);
const activeDraft=()=>w.draft&&!w.paused;
function persist(){
  if(topic!=='mine')state.topic=topic;
  if(clash)return false;
  const previous=mem.read();
  if(previous&&previous.stamp!==state.stamp){conflicted();return false;}
  state.stamp=uid(); const ok=mem.write(state);
  if(!ok && by('privacy')) privacy();
  return ok;
}
function conflicted(){
  clash=true;
  by('privacy').innerHTML=btn('resolve','另一个窗口有改动，本页暂存中。保留我的草稿','info','warning');
}
window.addEventListener('storage',ev=>{if(ev.key===key&&mem.read()?.stamp!==state.stamp)conflicted();});
function say(text){const el=by('toast');el.textContent=text;el.classList.add('show');clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.classList.remove('show'),3500);}
function modal(title,body,cl=''){
  const box=by('dialog');
  box.className=cl;
  box.innerHTML='<div class="mhead"><h2 id="dialogTitle">'+h(title)+'</h2>'+ib('close','x','关闭')+'</div><div class="mbody">'+body+'</div>';
  if(!box.open)box.showModal();
  box.querySelector('.mbody').scrollTop=0;
}
const close=()=>by('dialog').close();
function notice(text,act,tip){return '<div class="notice">'+I('info')+'<span>'+h(text)+'</span>'+(act?btn(act,tip,null,'textbtn'):'')+'</div>';}
function snapshot(){
  if(!w.user&&!w.lead)return;
  w.history.unshift({user:w.user,lead:w.lead,edge:w.edge,view:w.view,at:w.time,op:w.draft?.op||w.activeOp});
  if(w.history.length>40)w.history.length=40;
}
function turn(user,lead,view,plan=[]){
  snapshot();w.user=user;w.lead=lead;w.view=view;w.time=now();w.msg='';w.lastPlan=plan;w.activeOp='';w.savedAt='';selectedNode='';
}
function activate(k){
  if(!Object.hasOwn(base,k)&&!(k==='mine'&&custom))return;
  topic=k;doc=k==='mine'?custom.doc:base[k];w=k==='mine'?custom.w:state.byTopic[k];selectedNode='';
  if(!doc.edges.length)w.view='raw';
}
function privacy(){
  if(clash){conflicted();return;}
  by('privacy').textContent=(local?'离线样机':'本机评分样机')+'  ·  规则与样题，未接入模型  ·  '+
    (topic==='mine'?'粘贴内容仅留在此页':volatile?'浏览器无法保存，关闭前请导出':'本浏览器保留进度');
}

function rail(){
  const courses=Object.values(base).concat(custom?[custom.doc]:[]);
  return '<div class="brand">'+cover('')+'<strong>阿蓝</strong><span>学习样机</span></div>'+
    '<nav aria-label="常用">'+btn('paste','用我的资料','plus','new')+btn('history','最近对话','clock','nav')+
    b('notes',I('note')+'我的笔记'+(notesCount()?'<em>'+notesCount()+'</em>':''),'nav')+
    btn('review','练习记录','target','nav')+btn('return','下次打开','compass','nav','next')+'</nav>'+
    '<div class="overline">继续学习</div><div class="courses">'+courses.map((d,i)=>{
      const v=d.custom?custom.w:state.byTopic[d.key];
      return b('topic','<i class="dot c'+i+'"></i><span><strong>'+h(d.title)+'</strong><small>'+h(v.draft?'有一道待答题':v.attempts.length?v.attempts.length+' 次作答':d.unit)+'</small></span>',
        'course '+(d.key===topic?'active':''),d.key,d.key===topic?'aria-current="page"':'');
    }).join('')+'</div><div class="railBottom">'+btn('tests','试试中断与恢复','cycle','nav')+
    btn('about','实验说明与设置','info','nav')+'</div>';
}
function theme(){
  const dark=state.mode==='system'?matchMedia('(prefers-color-scheme:dark)').matches:state.mode==='dark';
  document.documentElement.dataset.mode=dark?'dark':'light';return dark;
}
function bar(){
  const dark=theme();
  return '<div class="barstart"><span class="mob">'+ib('rail','menu','展开学习空间')+'</span>'+
    b('switch','<span>'+h(doc.course)+'</span>'+I('down',15),'barcourse')+
    '<span class="crumb">'+I('right',14)+h(doc.unit)+'</span></div><div class="barextra">'+
      '<span class="navQuick">'+ib('history','clock','最近对话')+'</span>'+btn('sources','原文','book','topaction')+ib('notes','note','打开笔记')+
      ib('theme',dark?'sun':'moon',dark?'切换浅色':'切换深色')+ib('about','info','实验范围与设置')+'</div>';
}
const actionNames={map:'梳理关系',lab:'交互验证',quiz:'单题训练',review:'回顾作答',hint:'一步提示',source:'查原文',save:'存笔记',explain:'就地讲解',read:'回忆原句',grade:'核对选择',resume:'继续练习'};
function planBadge(){
  if(!w.lastPlan?.length)return '';
  const label=w.lastPlan.map(k=>actionNames[k]).filter(Boolean).join(' · ');
  return b('plan',I('layers',14)+'<span>'+h(label)+'</span>'+I('right',13),'badge');
}
function availableChoices(){
  const visible=router.available(doc,getEdge()).filter(s=>
    (s.slot!=='save'||(!w.draft&&['map','lab','result','source','explain'].includes(w.view)))&&
    (s.slot!=='review'||w.attempts.length));
  return '<div class="lessonsList">'+visible.map(s=>b('ask','<strong>'+h(s.title)+'</strong><span>'+h(s.utterance)+I('arrow',14)+'</span>','lessonLink',s.utterance)).join('')+'</div>';
}
function skillChoices(){
  modal('用这份材料还能做什么','<p class="sub">当前是「'+h(doc.title)+'」。下面每一句都可以直接说，点击就按这句话试一次。</p>'+
    availableChoices()+'<p class="fine">只显示这份材料能做的局部操作。需要保存时，可以明确说保存哪条、在什么条件下保存。</p>');
}
function planDetails(){
  const shared={grade:['practice.check','读取原题，在评分端校验选项标识，理由单独保留。'],resume:['practice.resume','重用当前练习编号。']};
  const desc=w.lastPlan.map(k=>{
    const role=router.pick(k,doc,getEdge());
    const common=shared[k];
    if(!role&&!common)return '';
    const id=role?.id||common[0], why=role?.description||common[1];
    const state=k==='save'?(w.draft?.saveAfter?'需要等交卷后核对保存条件。':w.savedAt?'本页已生成笔记。':'以笔记里的记录为准。'):'';
    return '<div class="lineitem"><strong>'+h(role?.title||actionNames[k])+'</strong><small>'+h(id)+'</small><p>'+h(why)+' '+h(state)+'</p></div>';
  }).join('');
  modal('阿蓝这次做了什么','<p class="sub">本次按你的说法和材料类型选择操作。实验使用本地规则，没有请求外部模型。</p>'+
    desc+'<p class="fine">计划中的动作要以提交回执和实际保存结果为准。打开图谱不会被记为学会。</p>'+
    btn('available','看看这里还能做什么','layers','outline'));
}
function titleBlock(label,sub,controls=''){
  return '<div class="cardhead"><div class="title"><h2>'+h(label)+'</h2><div class="small">'+h(sub)+'</div></div><div class="row">'+controls+'</div></div>';
}
function strip(){return '<div class="user"><span>'+h(w.user)+'</span></div>'+
  '<div class="response">'+cover('')+'<div class="bubble"><div class="who"><strong>阿蓝</strong>'+planBadge()+'</div><p>'+h(w.lead)+'</p></div></div>';}
function navEdges(e){
  const index=doc.edges.findIndex(x=>x.id===e.id);
  return '<div class="sequence" aria-label="切换关系">'+ib('edgeprev','back','上一条关系')+
    b('edges',num(index+1)+' / '+num(doc.edges.length)+I('down',13),'edgecount','', 'aria-label="查看全部关系"')+ib('edgenext','arrow','下一条关系')+'</div>';
}
function chips(e){
  return '<div class="sources">'+e.refs.map((r,i)=>b('cite',I(doc.refs[r].kind==='模拟读数'?'file':'book',14)+h(doc.refs[r].loc),'source',r,'title="'+h(doc.refs[r].title)+'"')).join('')+'</div>';
}
function actRow(){
  const practice=doc.custom?'回忆这句':w.draft?'接着答题':'就这条考我';
  return '<div class="row wrap actions">'+btn('quiz',practice,'target','primary')+
    (doc.custom?btn('deck','导出挖空练习','download','outline'):btn('lab',topic==='bsc'?'调一调 p':topic==='rc'?'看曲线':'换词试试',topic==='eng'?'pen':'lab','outline'))+'</div>';
}
function edgePanel(e){
  const stat=C.countState(w.attempts,e.id);
  if(selectedNode){
    const n=node(selectedNode);
    return '<div class="inspector" id="inspector"><div class="kicker">概念速读'+ib('edge','x','返回关系',e.id)+'</div>'+
      '<h3>'+h(n.term)+'</h3><p>'+h(n.detail)+'</p><div class="tiny">相邻关系</div><div class="neighbors">'+
      doc.edges.filter(t=>[t.a,t.b].includes(n.id)).map(t=>b('edge',h(edgeName(t))+I('right',14),'near',t.id)).join('')+'</div>'+
      (doc.custom?btn('pivot','围绕这个词读','graph','outline',n.id):'')+btn('nodequiz',doc.custom?'从这句回忆':'围绕它考我','target','primary',n.id)+'</div>';
  }
  return '<div class="inspector" id="inspector"><div class="kicker"><span class="eyebrow">'+h(e.label)+'</span>'+(stat==='未作答'?'':'<span>'+h(stat)+'</span>')+'</div>'+
    '<h3>'+h(node(e.a).term)+I('arrow',17)+h(node(e.b).term)+'</h3><p>'+h(e.claim)+'</p>'+
    '<details><summary>在什么条件下成立</summary><p>'+h(e.bound)+'</p></details>'+chips(e)+actRow()+'</div>';
}
function edgeList(e,all=false) {
  return '<div class="edgelist">'+doc.edges.map((r,i)=>b('edge','<span class="ordinal">'+num(i+1)+'</span><span class="triple">'+h(node(r.a).term)+' <em>'+h(r.rel)+'</em> '+h(node(r.b).term)+'</span><span class="state">'+h(C.countState(w.attempts,r.id)==='未作答'?'':C.countState(w.attempts,r.id))+'</span>'+I('right',15),
    'rowedge'+(e?.id===r.id?' cur':''),r.id,'aria-pressed="'+(e?.id===r.id)+'"')).join('')+'</div>';
}
function graph(e) {
  // 三份样课各有两条分支和一条交叉关系。个人笔记根据实际原句生成局部图。
  const portrait=matchMedia('(max-width:585px)').matches;
  const point=portrait?[[50,13],[24,49],[24,86],[76,49],[76,86]]:[[14,50],[50,22],[86,22],[50,78],[86,78]];
  const mid=portrait?[[24,31],[24,67.5],[76,31],[76,67.5],[50,86]]:[[32,26],[68,22],[32,74],[68,78],[86,50]];
  const paths=portrait?['M50 13H29Q24 13 24 19V49','M24 49V86','M50 13H71Q76 13 76 19V49','M76 49V86','M24 86H76']:
    ['M14 50 C29 50 21 22 38 22 H50','M50 22H86','M14 50 C29 50 21 78 38 78 H50','M50 78H86','M86 22V78'];
  const lit=doc.edges.map(r=>selectedNode?[r.a,r.b].includes(selectedNode):e.id===r.id);
  const at=([x,y])=>'style="left:'+x+'%;top:'+y+'%"';
  return '<div class="plane" role="group" aria-label="概念关系图，选概念查看相邻关系，选线上的关系词查看依据">'+
    '<svg class="lines" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">'+paths.map((p,i)=>'<path vector-effect="non-scaling-stroke" class="'+(lit[i]?'lit':'')+'" d="'+p+'"/>').join('')+'</svg>'+
    doc.nodes.map((n,i)=>{
      const on=selectedNode?selectedNode===n.id:[e.a,e.b].includes(n.id);
      const other=selectedNode&&doc.edges.some((r,j)=>lit[j]&&[r.a,r.b].includes(n.id));
      return b('node','<span>'+h(n.tag)+'</span><strong>'+h(n.term)+'</strong>','node'+(on?' lit':'')+(other?' adjacent':'')+(n.id===selectedNode?' chosen':''),n.id,at(point[i])+' aria-pressed="'+(selectedNode===n.id)+'"');
    }).join('')+
    doc.edges.map((r,i)=>b('edge',h(r.rel)+I((portrait?i!==4:i===4)?'down':'right',12),'edge'+(lit[i]?' lit':'')+(C.countState(w.attempts,r.id)==='答错过'?' revisit':''),r.id,
      at(mid[i])+' aria-label="'+h(edgeName(r))+'" aria-pressed="'+(r.id===e.id)+'"')).join('')+'</div>';
}
function noteGraph(e){
  const g=C.localGraph(doc,e.id,w.pivot);
  const concept=(id,main=false)=>b('node',h(node(id).term),'stem'+(main?' core':'')+(id===selectedNode?' chosen':''),id,'aria-pressed="'+(id===selectedNode)+'"');
  const branch=(edges,up)=>{
    if(!edges.length)return '';
    return '<div class="canopy '+(up?'incoming':'outgoing')+'" style="--branches:'+edges.length+'">'+edges.map(r=>{
      const current=r.id===e.id;
      const term=concept(up?r.a:r.b);
      const link=b('edge',h(r.rel)+I('down',13),'joint'+(current?' on':''),r.id,'aria-pressed="'+current+'" aria-label="'+h(edgeName(r))+'"');
      return '<div class="twig'+(current?' chosen':'')+'">'+(up?term+link:link+term)+'</div>';
    }).join('')+'</div>';
  };
  return '<div class="paperTree" role="group" aria-label="我的原句关系图，箭头从上往下读">'+
    '<div class="treehead"><span>原句关系</span><small>当前展示 '+g.shown+' / '+g.total+' 条</small></div>'+
    '<div class="growth">'+branch(g.above,true)+concept(g.pivot,true)+branch(g.below,false)+'</div>'+
    (g.other.length?btn('edges','查看全部关系，另有 '+g.other.length+' 条','list','textbtn other'):'')+'</div>';
}
function mapCard(){
  const e=getEdge(), list=w.format==='list'||w.fallback;
  if(!e)return rawCard();
  const toggle='<div class="switch">'+btn('format','关系图','graph',list?'':'on','map','aria-pressed="'+!list+'"')+btn('format','按顺序读','list',list?'on':'','list','aria-pressed="'+!!list+'"')+'</div>';
  return '<article class="card mapcard">'+titleBlock(doc.title,doc.custom?doc.edges.length+' 条原句关系 · 未改原文':doc.nodes.length+' 个概念 · '+doc.edges.length+' 条关系',toggle+ib('save','save','存入笔记'))+
    (w.fallback?notice('关系图显示失败，保留全部关系、来源和练习。','restore','恢复关系图'):'')+
    '<div class="mapgrid"><div class="graphside">'+(list?edgeList(e):doc.custom?noteGraph(e):graph(e))+
    '<div class="graphfooter"><small>'+(list?'选择一条关系看依据':doc.custom?'向下读，点关系词查原句':'点概念看解释，点连线上的词查依据')+'</small>'+navEdges(e)+'</div></div>'+edgePanel(e)+'</div></article>';
}

function plot(spec) {
  const {maxX,maxY,fn,xp,unitx,unity,points=[]}=spec;
  const x=t=>40+400*t/maxX, y=t=>196-162*t/maxY;
  const d=Array.from({length:121},(_,i)=>{
    const t=maxX*i/120;return (i?'L':'M')+x(t).toFixed(2)+' '+y(fn(t)).toFixed(2);
  }).join(' ');
  return '<svg class="chart" role="img" aria-label="'+h(spec.alt)+'" viewBox="0 0 470 236">'+
    [0,.25,.5,.75,1].map(a=>'<path class="gridline" d="M40 '+y(a*maxY)+'H440"/><text text-anchor="end" x="32" y="'+(y(a*maxY)+4)+'">'+(a*maxY)+'</text><text text-anchor="middle" x="'+x(a*maxX)+'" y="216">'+(a*maxX)+'</text>').join('')+
    '<text x="36" y="18">'+h(unity)+'</text><text x="462" text-anchor="end" y="235">'+h(unitx)+'</text>'+
    '<path class="area" d="'+d+' L440 196H40Z"/><path class="path" d="'+d+'"/>'+
    '<path class="cursor" d="M'+x(xp)+' 196V'+y(fn(xp))+'H40"/><circle class="ball" cx="'+x(xp)+'" cy="'+y(fn(xp))+'" r="5.5"/>'+
    points.map(([t,v])=>'<circle class="reading" cx="'+x(t)+'" cy="'+y(v)+'" r="3.6"><title>'+t+' ms · '+v+' V</title></circle>').join('')+'</svg>';
}
function labMetrics(){
  if(topic==='bsc'){
    const p=w.tune/100,v=C.capacity(p),m=p===.5?'输出与输入独立。逐位取反也找不回丢掉的信息。':p===0?'原样收到每一位。没有随机翻转，容量达到 1。':p===1?'每一位都翻转。把输出逐位取反，就能无差错还原。':p<.5?'多数位原样到达。把 p 换成 '+(1-p).toFixed(2)+'，容量会相同。':'多数位都会翻转。先把输出取反，相当于通过 p = '+(1-p).toFixed(2)+' 的信道。';
    return {alt:'容量在概率为 0.5 时取最小值 0，当前为 '+v.toFixed(4),formula:'C = 1 − H₂(p)',label:'翻转概率 p',value:p.toFixed(2),
      big:v.toFixed(4),unit:'比特 / 次',body:m,aux:'H₂(p) = '+C.entropy(p).toFixed(4)+' 比特',
      plot:{maxX:1,maxY:1,fn:C.capacity,xp:p,unitx:'翻转概率 p',unity:'C  /  比特每次使用'}};
  }
  const m=C.circuit(w.tune),value=m.volt(.82),matches=Math.abs(w.tune-8.2)<.001;
  return {alt:'固定 C = 100 nF，预测时间常数为 '+m.tau.toFixed(2)+' 毫秒。十个采样点始终不变。',formula:'τ = R × 100 nF',label:'假设电阻 R',value:w.tune.toFixed(1)+' kΩ',
    big:m.tau.toFixed(2),unit:'ms',body:'在 0.82 ms 处，预测 '+value.toFixed(3)+' V，原始读数 0.632 V。'+(matches?'更正值与这行记录相符。':'只改变假设，原记录保持不变。'),aux:'理论截止频率约 '+m.hz.toFixed(1)+' Hz',
    plot:{maxX:4,maxY:1,fn:m.volt,xp:m.tau,unitx:'时间 / ms',unity:'输出 / V',points:doc.refs.table.lines.slice(1).map(line=>{const [t,,v]=line.split(',');return [+t,+v];})}};
}
function patchLab(){
  const m=labMetrics();
  by('value').textContent=m.value;by('plot').innerHTML=plot({...m.plot,alt:m.alt});
  by('outcome').innerHTML='<div class="eyebrow">'+m.formula+'</div><div class="big">'+m.big+' <small>'+m.unit+'</small></div><div class="small">'+m.aux+'</div><p>'+h(m.body)+'</p>';
  by('slider').setAttribute('aria-valuetext',m.value);
  document.querySelectorAll('[data-act="preset"]').forEach(el=>el.setAttribute('aria-pressed',Number(el.dataset.v)===w.tune));
}
const english=[
  ['Some respondents said they studied longer on campus.','能支持','保留了自述、部分人群和在校学习时间三个边界。','e1'],
  ['All students said they studied longer on campus.','范围扩大了','第 2 句只有 52 名受访者作出这项自述。all students 把范围扩大到了全体。','e1'],
  ['Some respondents achieved higher grades.','换了指标','调查没问成绩。即使保留 some respondents，也不能推出分数更高。','e2'],
  ['Longer hours caused better results.','因果越界','没有比较组，还存在期末截止日期这种可能解释。cannot show whether 保留了因果判断。','e3']
];
function labCard(){
  if(doc.custom)return mapCard();
  const isEng=topic==='eng',p=topic==='bsc',e=getEdge();
  let inside='';
  if(isEng){
    const [phrase,judge,reason,ref]=english[w.english];
    inside='<div class="engGrid"><div><div class="tiny">第 2 句 · 自编练习</div><blockquote lang="en">'+h(doc.refs.e1.lines[1])+'</blockquote>'+
      '<div class="tiny">换一个说法</div><div class="row wrap">'+['保留原意','换成所有人','换成成绩','换成因果'].map((x,i)=>btn('word',x,null,'outline',i,'aria-pressed="'+(w.english===i)+'"')).join('')+'</div></div>'+
      '<div class="explain"><blockquote lang="en">'+h(phrase)+'</blockquote><strong>'+h(judge)+'</strong><p>'+h(reason)+'</p>'+btn('cite','对照'+doc.refs[ref].loc,'book','source',ref)+'</div></div>';
  }else{
    const m=labMetrics(), presets=p?[[0,'0'],[25,'0.25'],[50,'0.5'],[75,'0.75'],[100,'1']]:[[4.7,'印刷 4.7'],[8.2,'更正 8.2'],[16.4,'加倍 16.4']];
    inside='<div class="experiment"><div class="plotbox"><div id="plot"></div><div class="legend"><span>理论曲线</span>'+(p?'':'<span>原始采样</span>')+'</div>'+
    '<div class="sliderlabel"><label for="slider">'+h(m.label)+'</label><output id="value"></output></div>'+
    '<input id="slider" type="range" min="'+(p?'0':'1')+'" max="'+(p?'100':'20')+'" step="'+(p?'1':'.1')+'" value="'+w.tune+'">'+
    '<div class="row wrap presets">'+presets.map(([n,t])=>btn('preset',t,null,'outline',n)).join('')+'</div></div>'+
    '<div class="explain"><div id="outcome"></div>'+chips({refs:p?['p2','formula']:['table','correction','model']})+
    (p?btn('mirror','比较 1 − p','cycle','outline'):btn('cite','查看 10 行读数','file','outline','table'))+'</div></div>';
  }
  return '<article class="card">'+titleBlock(isEng?'这句话，原文支持吗？':p?'翻转越多，容量越小吗？':'用哪一组参数解释这条曲线？',
    isEng?'每次改变结论中的一处条件':p?'二元对称信道 · 逐位独立翻转':'一阶低通 · 1 V 阶跃 · C = 100 nF',ib('save','save','存入笔记'))+inside+
    '<div class="cardfoot"><div>'+btn('map','回到关系图','graph','textbtn')+'</div>'+btn('quiz',w.draft?'接着作答':'出一道题','target','primary')+'</div></article>';
}
function quizCard(){
  const d=w.draft;
  if(!d)return reviewCard();
  const e=doc.edges.find(x=>x.id===d.edge);
  if(d.me){
    return '<article class="card narrow">'+titleBlock('试着回忆原句','自查 · 不判分')+
      '<div class="pad"><p class="q">'+h(node(e.a).term)+' '+h(e.rel)+' ______</p><label class="small" for="why">写下你的想法，也可以在心里想</label>'+
      '<textarea id="why" maxlength="560" rows="3" '+(d.revealed?'readonly':'')+'>'+h(d.reason)+'</textarea>'+
      (d.revealed?'<div class="explain"><div class="tiny">笔记原句</div><p>'+h(e.claim)+'</p></div>':'')+'</div>'+
      '<div class="cardfoot">'+btn('pause','稍后再说',null,'textbtn')+(d.revealed?btn('self','已对照原句','check','primary'):btn('show','揭开原句','book','primary'))+'</div></article>';
  }
  return '<article class="card narrow question">'+titleBlock(w.queue?'先答这道，再来一道':'针对这条关系练习',
    (d.seen?'同题重做 · ':'')+doc.title+' · 单选',btn('pause','稍后继续','clock','textbtn'))+
    '<div class="pad"><h3 class="q" id="question">'+h(d.item.question)+'</h3>'+
    '<div class="options" role="group" aria-labelledby="question">'+d.item.options.map(o=>b('choose','<em>'+o.id+'</em><span>'+h(o.text)+'</span>'+(d.choice===o.id?I('check'):''),
    'option',o.id,'aria-pressed="'+(d.choice===o.id)+'"'+(d.unknown?' disabled':''))).join('')+'</div>'+
    '<label for="why" class="small">理由（选填，单独保留，不自动判分）</label><textarea rows="2" id="why" placeholder="我这样选，是因为…" maxlength="560" '+(d.unknown?'readonly':'')+'>'+h(d.reason)+'</textarea>'+
    (d.hint?'<div class="hint">'+I('magic')+h(e.hint)+'</div>':'')+
    (d.unknown?notice('提交后没有收到回执，保留这次选择。再查一次不会重复记分。','submit','核对回执'):'')+
    '</div><div class="cardfoot"><div class="row wrap">'+btn('hint',d.hint?'再看提示':'给点提示','magic','textbtn','',d.unknown?'disabled':'')+
    btn('skip','跳过',null,'textbtn','',d.unknown?'disabled':'')+'</div>'+btn('submit',d.unknown?'核对回执':d.choice?'提交 '+d.choice:'提交答案','check','primary','',d.choice?'':'disabled')+'</div></article>';
}
function attemptInfo(a,noSpoil=false){
  const title=a.self?'本人已自查':noSpoil?'我的作答':a.correct?(a.hint?'提示后选对':'本题选对'):'这题选错了';
  return '<div class="lineitem"><div class="row wrap"><strong class="'+((a.correct||a.self||noSpoil)?'good':'warn')+'">'+title+'</strong><small>'+
    h(a.when?.slice(0,10)||'')+'</small></div><h3 class="q">'+h(a.question)+'</h3>'+
    (a.self?'':'<p>你选了 <b>'+h(a.choice)+'</b>　'+h(a.selected)+'</p>')+
    (a.reason?'<div class="reason">你的原话　'+h(a.reason)+'</div>':'')+
    (a.diagnostic&&!noSpoil?'<div class="diagnostic"><strong>为什么 '+h(a.choice)+' 不成立</strong><p>'+h(a.diagnostic)+'</p></div>':'')+
    (a.self||noSpoil?'':'<div class="explanation"><strong>正确项 '+h(a.answer)+'　'+h(a.answerText)+'</strong><p>'+h(a.explanation)+'</p></div>')+
    '</div>';
}
function resultCard(){
  const a=w.attempts.find(t=>t.op===w.activeOp)||w.attempts.at(-1);
  if(!a)return reviewCard();
  const e=doc.edges.find(x=>x.id===a.edge);
  return '<article class="card narrow">'+titleBlock(a.self?'回忆记录':'作答回执',doc.title+' · '+(a.self?'自查，不计分':'只核对选择，不推断掌握程度'),ib('save','save','存入笔记'))+
    '<div class="pad">'+attemptInfo(a)+chips(e)+'</div>'+
    '<div class="cardfoot">'+btn('map','回到这条关系','graph','textbtn')+'<div class="row wrap">'+(!doc.custom?btn('verify',topic==='eng'?'换词验证':'动手验证','lab','outline',a.qid):'')+btn('quiz',w.queue&&w.nextOp===a.op?'下一题':a.self?'再回忆一句':'换个条件再试','cycle','primary')+'</div>'+'</div></article>';
}
function reviewCard(){
  const shown=w.onlyWrong?w.attempts.filter(a=>a.correct===false):w.attempts;
  return '<article class="card narrow">'+titleBlock(w.onlyWrong?'选错的题':'练习记录',doc.course+' · 当前材料 · '+shown.length+' 次',btn('reviewall',w.onlyWrong?'全部记录':'只看错题','list','textbtn'))+
    '<div class="pad">'+(shown.length?shown.slice().reverse().map(a=>attemptInfo(a,w.reviewNoSpoil)+
       '<div class="row wrap">'+btn('attempt','回到关系','graph','outline',a.op)+btn('detail',a.self?'查看记录':'查看解析','book','outline',a.op)+
       (w.draft?'':btn('variant',a.self?'再回忆一次':'换一道','cycle','outline',a.op))+'</div>').join(''):'<p>'+(w.onlyWrong?'目前没有选错的记录。':'本课还没有已提交的作答。打开讲义、看过提示或跳过题目都不会记成答错。')+'</p>')+'</div>'+
    '<div class="cardfoot">'+btn('map','返回学习','back','textbtn')+(doc.edges.length?btn('quiz',w.draft?'继续练习':doc.custom?'回忆一句':'试一道题','target','primary'):'')+'</div></article>';
}

function refBlock(ref,expanded=false) {
  const item=doc.refs[ref];
  if(!item)return notice('这段材料无法打开，暂不作为依据。');
  const rows=item.lines;
  const inside=ref==='table'?'<table><thead><tr><th>时间 / ms</th><th>输入 / V</th><th>输出 / V</th></tr></thead><tbody>'+
    rows.slice(1).map(l=>'<tr'+(l.startsWith('0.82,')?' class="emphasis"':'')+'>'+l.split(',').map(v=>'<td>'+h(v)+'</td>').join('')+'</tr>').join('')+'</tbody></table>':
    rows.map((line,i)=>'<div class="sourceline"><small>'+num(i+1)+'</small><span>'+h(line)+'</span></div>').join('');
  return '<details class="ref" '+(expanded?'open':'')+'><summary><div><strong>'+h(item.title)+'</strong><span>'+h(item.loc)+' · '+h(item.kind)+'</span></div></summary><div class="textpage">'+inside+'</div></details>';
}
function sources(ref) {
  if(doc.custom&&!ref)return modal('我粘贴的资料','<div class="paper">'+h(doc.text)+'</div>'+btn('paste','换一段','pen','outline'));
  const list=ref?[ref]:Object.keys(doc.refs);
  modal(ref?'核对出处':'本次材料',list.map((id,i)=>refBlock(id,i===0)).join('')+
    '<p class="fine">'+h(doc.custom?'原文临时存放在本页。':topic==='eng'?'本次自编短文，只用于测试阅读推理。':'原文摘自第一步的模拟学习材料。保留原页或行号，计算补充单列。')+'</p>'+
    '<div class="row wrap">'+(ref?btn('sources','查看全部','list','outline'):'')+btn('close','回到对话','back','primary')+'</div>');
}
function searchCard(){
  const matches=C.findSentences(doc,w.term);
  const nodes=matches.map(({line,i})=>{
    const affected=doc.edges.find(e=>e.refs.includes('u'+i));
    return '<div class="lineitem"><div class="eyebrow">第 '+(i+1)+' 句</div><p>'+h(line)+'</p>'+
      (affected?btn('historyedge','看这句的关系','graph','textbtn',affected.id)+btn('fromMatch','回忆后半句','target','outline',affected.id):'')+'</div>';
  }).join('');
  return '<article class="card narrow">'+titleBlock('查找「'+w.term+'」',matches.length+' 句包含这段文字')+
    '<div class="pad">'+(nodes||'<p>没在原句中找到这些字。可以少输几个字试试，没有自动补写其他来源。</p>')+
    '<div class="row wrap">'+btn('sources','全部原文','book','outline')+btn('map','回到材料','back','textbtn')+'</div></div></article>';
}
function recallExport(){
  if(!doc.custom||!doc.edges.length)return;
  const safe=s=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/([\[\]\\*_])/g,'\\$1');
  const front=doc.edges.map((e,i)=>num(i+1)+'　'+safe(node(e.a).term)+'　'+safe(e.rel)+'　______').join('\n\n');
  const back=doc.edges.map((e,i)=>num(i+1)+'　'+safe(e.claim)+'　（'+doc.refs[e.refs[0]].loc+'）').join('\n\n');
  download('原句回忆练习','# 原句回忆练习\n\n依据你提供的笔记提取，仅供自查。\n\n## 先试着回忆\n\n'+front+'\n\n---\n\n## 对照原句\n\n'+back+'\n');
}
async function takeFile(file){
  if(!file)return;
  const err=by('pasteError'),area=by('paste');
  try{
    if(!/\.(?:txt|md|markdown)$/i.test(file.name)||file.size>65536)throw Error('请选择 64 KiB 以内的 UTF-8 纯文字或 Markdown 文件。');
    const text=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
    if(text.length>6000||!text.trim()||text.includes('\0'))throw Error('请截取一段 1 到 6000 字符的笔记粘贴进来。原文件没有改动。');
    area.value=pasteValue=text;err.textContent='';
  }catch(e){err.textContent=e instanceof TypeError?'无法按 UTF-8 读取，可以直接粘贴原文。':e.message;}
}

function rawCard() {
  return '<article class="card narrow">'+titleBlock('先保留原文',doc.lines?.length+' 句 · 未抽取关系')+
    '<div class="pad"><p>这段话没有找到能稳妥拆开的关系。你可以直接看原文，或试用另一段定义和说明。</p><div class="paper">'+h(doc.text)+'</div></div>'+
    '<div class="cardfoot">'+btn('paste','换一段资料','pen','outline')+btn('export','导出原文','download','primary')+'</div></article>';
}
function directCard(){
  const e=getEdge();
  if(!e)return rawCard();
  if(w.view==='hint')return '<article class="card narrow"><div class="pad"><div class="eyebrow">只给一步</div><h3 class="q">'+h(e.hint)+'</h3>'+
    '<div class="row wrap">'+btn('explain','现在解释','book','outline')+btn('quiz',w.draft?'回去作答':doc.custom?'回忆原句':'动手试试','target','primary')+'</div></div></article>';
  if(w.view==='source')return '<article class="card narrow">'+titleBlock('这次用到的原句',doc.title,ib('save','save','存入笔记'))+'<div class="pad">'+
    e.refs.map(r=>refBlock(r,true)).join('')+'</div><div class="cardfoot">'+btn('map','回到关系','graph','textbtn')+btn('quiz',doc.custom?'回忆原句':'出一道题','target','primary')+'</div></article>';
  return '<article class="card narrow"><div class="pad">'+
    '<div class="eyebrow">'+h(e.label)+'</div><h3 class="q">'+h(e.claim)+'</h3><p>'+h(e.bound)+'</p>'+chips(e)+
    '</div><div class="cardfoot">'+btn('map','放回图里看','graph','textbtn')+actRow()+'</div></article>';
}
function recoverCard(){
  const suggestions={
    unsupported:['可以回到当前材料，或者换成有对应依据的样课。没有发题或写入。',btn('available','这里能做什么','layers','outline')],
    missing:['粘贴这门课的原文后，我可以按原句整理关系。',btn('paste','粘贴材料','plus','primary')],
    unknown:['可以试试下面的说法。样机只识别这几类任务，未调用外部模型。',btn('ask','这章帮我梳理一下','graph','outline','这章帮我梳理一下')+btn('ask','先考我一道','target','outline','先考我一道')],
    exam:['样机不处理正在进行的考试，可以回到独立练习。',''],
    discuss:['没有发题、写入或启动研究。你可以先看这次材料能做什么。',btn('available','查看能做的事','layers','outline')],
    boundary:['没有外发或设置提醒。你可以导出当前材料，在设备上自己使用。',btn('export','下载 Markdown','download','outline')],
    research:['样机没有检索或研究执行器，可以先打开本地原文。',btn('sources','查看已有材料','book','outline')],
    clarify:['请选本次要用的材料，之前的进度会按课程保留。',Object.values(base).map(d=>btn('topic',d.title,'book','outline',d.key)).join('')],
    paused:['练习仍在，选择与理由都已保留。你可以离开，回来后从原题继续。',btn('resume','继续作答','play','primary')],
    broken:['这次结果没有完整选项，没法作答。当前关系和出处都保留了。',btn('retry','只重试这一题','restart','primary')],
    failed:['题卡没有完成校验。保留材料，随时从这一条重试。',btn('retry','重试','restart','primary')]
  };
  const [desc,actions]=suggestions[w.view]||suggestions.unknown;
  return '<article class="card narrow"><div class="pad"><p>'+h(desc)+'</p><div class="row wrap">'+actions+btn('map','返回材料','back','textbtn')+'</div></div></article>';
}
function renderQuick(){
  if(w.view==='quiz'&&w.draft&&!w.draft.me&&matchMedia('(max-width:780px)').matches){
    const d=w.draft;
    by('quick').innerHTML='<div class="dock">'+btn('hint','给点提示','magic','textbtn','',d.unknown?'disabled':'')+btn('skip','跳过',null,'textbtn','',d.unknown?'disabled':'')+
      btn('submit',d.unknown?'核对回执':d.choice?'提交 '+d.choice:'提交答案','check','primary','',d.choice?'':'disabled')+'</div>';return;
  }
  if(state.quiet){by('quick').innerHTML='';return;}
  let links=[];
  if(w.view==='quiz')links=doc.custom?[['pause','保留这题，稍后继续','clock'],['map','回到关系图','graph']]:[['hint','只给一句提示','magic'],['pause','保留这题，稍后继续','clock']];
  else if(w.view==='raw')links=[['paste','换一段','pen'],['export','导出原文','download']];
  else {
    if(w.draft)links.push(['resume','接着答刚才那题','play']);
    else if(!doc.custom)links.push(['ask',w.view==='result'?'再来一道变式题':'考我两道，等我回答','target']);
    if(w.view!=='map'&&w.view!=='raw')links.push(['map','回到关系图','graph']);
    if(doc.custom&&!w.draft)links.push(['quiz','回忆这句','magic']);
    if(!w.draft&&w.view==='map'&&!doc.custom)links.push(['ask',topic==='rc'?'核对原始数据':topic==='eng'?'换个词试试':'给我做个交互图','lab']);
    if(w.attempts.length)links.push(['ask','我刚才选了什么？','clock']);
    else if(w.view==='map')links.push(['source','从哪儿看出来的？','book']);
    if(w.view!=='raw')links.push(['save','收进笔记','save']);
  }
  by('quick').innerHTML=links.map(([a,t,i])=>btn(a,t,i,'suggest',t)).join('');
}
function render(pos='top',focus){
  const el=by('thread'),top=el.scrollTop;
  by('rail').innerHTML=rail();by('bar').innerHTML=bar();
  document.title=doc.title+' · 阿蓝学习样机';
  const views={search:searchCard,map:mapCard,quiz:quizCard,result:resultCard,review:reviewCard,lab:labCard,raw:rawCard,explain:directCard,source:directCard,hint:directCard};
  let card;
  try{card=(views[w.view]||recoverCard)();}
  catch(err){console.error(err);w.format='list';w.fallback=true;w.view='map';card=mapCard();}
  const banner=(w.msg?notice(w.msg,w.savedAt?'notes':'',w.savedAt?'看笔记':''):'')+
    (w.draft&&w.view!=='quiz'&&w.view!=='paused'?notice('有一道题还留着，随时可以继续。','resume','回到原题'):'')+
    (w.lastPlan?.includes('map')&&w.view==='quiz'?notice('图已整理好。先答题，交卷后再看这条关系。'):'');
  let prior=w.history.length?b('history',I('clock',13)+'前面的 '+w.history.length+' 轮','prior'):'';
  by('turn').innerHTML=prior+strip()+banner+card;
  if(w.view==='lab'&&by('slider'))patchLab();
  renderQuick();privacy();by('ask').value=w.input||'';resizeInput();
  el.scrollTop=pos==='same'?top:0;
  if(focus){
    const next=$('#turn '+focus);
    if(next){next.focus({preventScroll:true}); if(next.getBoundingClientRect().bottom>el.getBoundingClientRect().bottom||next.getBoundingClientRect().top<el.getBoundingClientRect().top) next.scrollIntoView({block:'nearest'});}
  }
  by('announce').textContent=w.lead+' '+(by('turn').querySelector('h2')?.textContent||'');
}
function update(pos='top',focus){persist();render(pos,focus);}
function resizeInput(){
  const a=by('ask');a.style.height='auto';a.style.height=Math.min(a.scrollHeight+2,121)+'px';
  by('send').disabled=!a.value.trim()||busy;
}
function goMap(eid=w.edge,user='把这条关系放回图里看。',lead='点关系词看答案的依据，或者选一个概念继续。'){
  if(!doc.edges.length){w.view='raw';update();return;}
  w.edge=eid;turn(user,lead,'map',['map']);update();
}
function selectEdge(id,pos='same'){
  const clicked=doc.edges.find(e=>e.id===id);
  if(!clicked)return;
  selectedNode='';w.edge=id;
  if(doc.custom&&![clicked.a,clicked.b].includes(w.pivot))w.pivot='';
  if(!w.visited.includes(id))w.visited.push(id);
  if(w.view!=='map')goMap(id);else update(pos,'[data-act="edge"][data-v="'+id+'"]');
  if(matchMedia('(max-width:780px)').matches)by('inspector')?.scrollIntoView({block:'nearest'});
}
function review(onlyWrong=false,noSpoil=false,ask='刚才练过什么？'){
  w.onlyWrong=onlyWrong;w.reviewNoSpoil=noSpoil;
  turn(ask,noSpoil?'只列出你提交过的内容。':'我把这份材料的作答放在这里，最近的一次排在最前。','review',['review']);update();
}
function showHistory(){
  modal('这一段对话',(w.history.length?'<p class="small">保留本材料最近 40 轮摘要。题目与实际选择可从练习记录找回。</p>':'<p>还没有更早的对话。</p>')+
    w.history.map(x=>'<div class="lineitem"><strong>'+h(x.user)+'</strong><p>'+h(x.lead)+'</p>'+
     (w.attempts.some(a=>a.op===x.op)?btn('detail','作答回执','target','textbtn',x.op):w.draft&&x.op===w.draft.op?btn('resume','回到题目','target','textbtn'):doc.edges.length?btn('historyedge','查看当时的关系','graph','textbtn',x.edge):'')+'</div>').join(''));
}

function noteData(){
  const e=getEdge();
  if(!e)return null;
  let refs=[...e.refs],content=e.claim+'\n'+e.bound;
  let view=w.view==='lab'?'lab':w.view==='result'?'result':'map';
  let title=node(e.a).term+' → '+node(e.b).term;
  if(view==='lab'){
    if(topic==='eng'){
      const [sentence,name,reason,ref]=english[w.english];
      content=sentence+'\n'+name+'。'+reason;refs=[ref,'e1'];title='阅读判断 · '+name;
    }else{
      const m=labMetrics();
      content=m.label+' = '+m.value+'\n'+m.formula+'　'+m.big+' '+m.unit+'\n'+m.aux+'\n'+m.body;
      refs=topic==='bsc'?['p2','formula']:['correction','manual','table','model'];
      title=topic==='bsc'?'p = '+m.value+' 时的容量':m.value+' 下的理论响应';
    }
  }
  const answer=w.attempts.find(a=>a.op===w.activeOp);
  if(answer&&view==='result'){
    content=answer.question+'\n'+(answer.self?'自查原句':('我的选择 '+answer.choice+'　'+answer.selected+'\n'+(answer.correct?'选对':'选错')+'。'+(answer.diagnostic||'')+answer.explanation))+
      (answer.reason?'\n我的理由　'+answer.reason:'');
    title=answer.self?'原文回忆':'作答复盘 · '+node(e.a).term;
  }
  return {title,topic,version:doc.version,edge:e.id,view,content,refs:C.unique(refs),tune:w.tune,english:w.english,
    op:view==='result'?answer?.op||'':'',pivot:w.pivot,format:w.format,at:now(),id:uid()};
}
function saveNote(){
  if(!router.pick('save',doc,getEdge())){say('先选一条能定位出处的内容。');return;}
  if(w.draft&&w.view==='quiz'){say('先保留作答草稿。交卷后再存这道题的回执。');return;}
  const entry=noteData();
  if(!entry){say('请先选一条有出处的关系。');return;}
  if(w.notes.some(a=>a.view===entry.view && a.edge===entry.edge && a.content===entry.content&&a.op===entry.op)){
    say('同一份内容已在笔记中。');return;
  }
  w.notes.unshift(entry);w.savedAt=entry.id;
  const saved=persist();
  w.msg=(doc.custom?'已暂存到本页，可以在我的笔记中导出。':saved?'已保存，原来的交互也保留了。':'本次只能暂存，离开前请先导出。');
  render('same');say(w.msg);
}
function markdown(entry,d){
  const clean=t=>String(t??'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/([\[\]\\*_])/g,'\\$1');
  return '## '+clean(entry.title)+'\n\n'+clean(entry.content)+'\n\n'+
    '**来源与版本**　'+clean(d.title)+' / v'+entry.version+' / '+entry.edge+'\n\n'+entry.refs.map(id=>{
      const r=d.refs[id];
      return r?'### '+clean(r.title+' · '+r.loc+'（'+r.kind+'）')+'\n\n'+r.lines.map(x=>'> '+clean(x)).join('\n>\n'):'此来源已失效';
    }).join('\n\n')+'\n\n';
}
function download(name,content){
  const url=URL.createObjectURL(new Blob(['\ufeff'+content],{type:'text/markdown;charset=utf-8'}));
  const a=document.createElement('a');a.href=url;a.download='阿蓝-'+name+'.md';document.body.appendChild(a);
  a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
}
function exportCurrent(){
  const n=noteData();
  download(doc.title,n?'# '+doc.course+'\n\n'+markdown(n,doc):'# 我的原文\n\n'+doc.lines.map(line=>'    '+line).join('\n'));
}
function allNotes(){
  return Object.values(state.byTopic).flatMap(x=>x.notes).concat(custom?.w.notes||[]).sort((a,b)=>b.at.localeCompare(a.at));
}
function notes(){
  const all=allNotes();
  modal('我的笔记','<p class="small">'+(all.length?'打开时回到原来那条关系、实验参数或作答。导出的是可独立阅读的文字和出处。':'还没存过笔记。学到想留住的地方，点书签即可。')+'</p>'+
    '<div class="row wrap">'+(all.length?btn('exportall','导出全部笔记','download','outline'):'')+btn('export','导出当前关系','download','outline')+'</div>'+
    all.map(n=>'<div class="lineitem"><div class="row between"><strong>'+h(n.title)+'</strong>'+ib('remove','bin','移除这条笔记',n.id)+'</div>'+
    '<p class="paperclip">'+h(n.content)+'</p><small>'+h((base[n.topic]||custom?.doc)?.course)+' · '+n.refs.length+' 处依据'+(n.topic==='mine'?' · 仅当前页面':'')+'</small>'+
    '<div class="row wrap">'+btn('openNote',n.view==='map'?'打开关系':n.view==='lab'?'复现实验':'作答回执','arrow','textbtn',n.id)+
    btn('exportNote','下载','download','textbtn',n.id)+'</div></div>').join('')+(notesBefore?btn('undoNote','撤销刚才的移除','restart','outline'):''));
}
function openNote(id){
  const n=allNotes().find(n=>n.id===id);if(!n)return;
  activate(n.topic);
  if(doc.version!==n.version||!doc.edges.some(e=>e.id===n.edge)){modal('来源版本已变','<p>此前记录仍在，当前关系需要重新核对。</p>');return;}
  w.edge=n.edge;w.tune=n.tune;w.english=n.english;w.format=n.format;w.pivot=n.pivot||'';
  turn('打开存过的「'+n.title+'」。','回到当时这条关系，原始材料也在这里。',n.view,['source']);w.activeOp=n.op;
  update();
}
function paste(){
  const example='数据链路层负责相邻节点之间的传输。\n帧是数据链路层传输的基本单位。\n差错检测用于发现传输中发生的差错。\n循环冗余校验属于差错检测。';
  modal('贴一段自己的课堂笔记','<p class="sub">能识别“属于、需要、是、用于、导致”等简单关系，最多取前 12 条候选。保留原句，可以遮住后半句自己回忆。</p>'+
    '<div class="pick"><label for="pick">也可以直接打开 .txt 或 .md 文件</label><input type="file" id="pick" accept=".md,.txt,.markdown,text/plain,text/markdown"></div>'+
    '<label for="paste" class="small">只在当前页面处理，刷新后清除。请勿输入隐私信息。</label>'+
    '<textarea id="paste" rows="8" maxlength="6000" placeholder="把一段课堂笔记粘贴到这里…">'+h(pasteValue)+'</textarea>'+
    (custom?'<p class="warn">换材料会替换上一段临时练习和临时笔记。需要时先在笔记中导出。</p>':'')+
    '<div class="row wrap between">'+btn('sample','填入一段示例','pen','textbtn',example)+btn('import','帮我梳理','arrow','primary')+'</div><div id="pasteError" role="alert"></div>');
  by('paste').focus();
}
function tomorrow(mode='next'){
  const t=C.summaryPolicy({attempts:w.attempts,draft:w.draft,hasSource:!!doc.edges.length,
    rest:mode==='rest'||state.quiet,paused:w.paused,changed:mode==='changed',days:mode==='week'?8:1});
  const edge=doc.edges.find(e=>e.id===t.edge);
  const r=w.attempts.slice().reverse().find(a=>a.edge===t.edge);
  const skipped=w.paused||state.quiet;
  const choices={quiet:['今天没有要追着你做的练习',mode==='rest'||skipped?'休息或暂缓期间不追加建议。已有的内容仍能从学习空间主动打开。':mode==='week'?'已经隔了一段时间，旧错题不能代表今天的情况。':'没有未完成的题或仍有依据的错项。需要时从上次看过的关系继续。',''],
    resume:['继续上一题，保留你的想法','上次在「'+(edge?node(edge.a).term:'原材料')+'」停了下来。'+(w.draft?.choice?'你选了 '+w.draft.choice+'，还没有交。':'没有记分。'),btn('resume','从这一题继续','play','primary')],
    variant:['换一道题，看看现在会不会','你在「'+(edge?node(edge.a).term:'这个概念')+'」的最近一次选择是 '+(r?.choice||'')+'，当时没有选对。一次错误只用来挑这道练习。',r?btn('variant','来一道对照题','target','primary',r.op):''],
    verify:['先确认依据，暂缓旧题','如果老师已经修订了材料，旧练习保留历史，不继续据此推荐。此处模拟版本变化，没有真的更改原文。',btn('sources','核对现有原文','book','outline')]};
  const [title,why,act]=choices[t.action];
  modal('下一次打开阿蓝','<p class="sub">按本课实际操作回放，不改变系统时间。仅模拟学习建议，未登记任何系统提醒。</p>'+
    '<div class="row wrap">'+[['next','隔天'],['week','八天后'],['rest','休息中'],['changed','资料更新']].map(([v,t])=>btn('return',t,null,'outline',v,'aria-pressed="'+(v===mode)+'"')).join('')+'</div>'+
    '<div class="returnbox"><div class="eyebrow">'+h(doc.course)+'</div><h3>'+h(title)+'</h3><p>'+h(why)+'</p>'+
    '<div class="row wrap">'+act+btn('close','先放着',null,'textbtn')+'</div></div>'+
    '<div class="small">这一轮新增通知 0 · 待办 0 · 自动生成练习 0</div>');
}

function showAbout(){
  modal('实验范围与设置','<div class="aboutintro">'+cover('')+'<div><strong>阿蓝 · 主对话学习实验室</strong><p>架构复审 2.0 · 2026 年 12 月</p></div></div>'+
    '<p>这是可操作的设计样本，使用局部规则、人工标注的关系与配对题。不会检索真实账号、联网上传、叫醒手机或调用模型。</p>'+
    '<p>'+(local?'单文件内含题库。界面提交前不展示答案，查看源码仍可看到。要检查答案分离，请用实验源码中的本机评分服务。':'题库在本机进程。答题只发给当前回环地址，选项与理由分别保存。进程关闭后评分会话失效。')+'</p>'+
    '<p>每门课保留近 40 轮摘要，以及本机的练习、理由和笔记。粘贴的资料与对应练习仅留在网页内存。三门课的材料都是模拟数据。</p>'+
    '<p>直接问“你能做什么”，可看到当前材料能用的操作。点击回答旁的步骤，可以看为什么选用这些技能。</p>'+
    '<p>也可以在主对话第一行写“帮我画个图”，按 Shift + Enter 换行再贴短笔记。只有第一行用于选择任务。后文只当资料，在本页处理。</p>'+
    '<h3>可以这样试</h3><div class="examples">'+['这章太乱，画个图再考我两道','这一条只给提示','我刚才选了什么，不要说正确答案','这次别给我出练习题，只讲定义'].map(x=>btn('ask',x,'arrow','textbtn',x)).join('')+'</div>'+
    '<div class="lineitem">'+btn('quiet',state.quiet?'恢复自选下一步':'隐藏可选的下一步','moon','outline')+'<p class="small">不影响主动发问与草稿，无推送。</p></div>'+
    btn('confirmReset','清空本机样机进度','bin','textbtn warn'));
}
function tests(){
  modal('试试中断与恢复','<p>用模拟故障检查学生还能做什么。所有操作只影响这份样机。</p>'+
    '<div class="lineitem"><strong>图没能画出来</strong><p>保留当前关系、解释、来源和练习，改为顺序阅读。</p>'+btn('failmap','切到文字路径','list','outline')+'</div>'+
    '<div class="lineitem"><strong>引擎说完成，却没给完整选项</strong><p>拒绝空题卡，保留原来的关系，只重试这一题。</p>'+btn('failquiz','模拟缺选项','target','outline')+'</div>'+
    '<div class="lineitem"><strong>提交后丢失回执</strong><p>评分已发生，浏览器第一次没收到。再次核对，仍然只有一份记录。</p>'+btn('failreceipt','下一次交卷时模拟','cycle','outline')+'</div>'+
    '<p class="fine">提交中断与题卡故障适用于三门样课。恢复草稿还可以直接刷新页面。</p>');
}

async function ensureOpen(d) {
  const ready=await send({kind:'open',...opfields(d)});
  if(d.hint&&!ready.seenHint&&!ready.receipt)await send({kind:'hint',op:d.op});
  return ready;
}
function addAttempt(result){
  if(!w.attempts.some(a=>a.op===result.op))w.attempts.push({...result,when:now()});
  const saveAfter=w.draft?.saveAfter;
  w.nextOp=w.queue?result.op:'';w.nextSave=w.queue?saveAfter:false;w.retrySave=false;
  w.draft=null;w.paused=false;w.edge=result.edge;
  turn(result.self?'我对照过原句了。':'我选 '+result.choice+(result.reason?'。'+result.reason:'。'),
    result.self?'这次按原句自查，没有自动评分。':result.correct?'这一题选对了。对照一下你的思路。':'先找出这道题里最容易混淆的一步。','result',result.self?['read']:['grade']);
  w.activeOp=result.op;
  const save=saveAfter&&(saveAfter!=='wrong'||result.correct===false&&!result.self);
  if(saveAfter==='wrong'&&!save)w.msg='你让阿蓝只保存错题，这次没有写入笔记。';
  update();if(save)saveNote();
}
async function startQuiz({ask='就这条关系考我。',count=1,plan=['quiz'],over=false,saveAfter=false}={}){
  if(w.draft){if(saveAfter)w.draft.saveAfter=saveAfter;resume();if(saveAfter)say(saveAfter==='wrong'?'仅在这题答错后保存。':'等这题交卷后保存。');return;}
  if(!doc.edges.length){w.view='raw';update();return;}
  const e=getEdge();
  const recipe=router.pick('quiz',doc,e);
  if(!recipe){turn(ask,'还没有足够依据生成可答练习。','unsupported');update();return;}
  const self=recipe.id==='recall.cloze';
  const pending=self?{}:C.nextQuestion(e,w.attempts);
  const d={op:uid(),topic,edge:e.id,version:doc.version,qid:pending.qid,choice:'',hint:false,reason:'',me:self,seen:pending.seen,saveAfter};
  w.paused=false; w.queue=Math.max(0,count-1);w.nextOp='';w.nextSave=false;w.retrySave=saveAfter;
  if(!self){
    if(fault==='missing'){
      fault='';turn(ask,'我收到了不完整的题目，没有把这次记为成功。','broken',['quiz']);update();return;
    }
    try{
      const ready=await ensureOpen(d);
      if(!ready.item?.options?.length)throw Error('empty');
      d.item=ready.item;
    }catch(err){turn(ask,'暂时没拿到可作答的题。','failed',['quiz']);update();return;}
  }
  const lead=self?'不看后半句，回想它说了什么。':(count>1?'一次来一道。':'')+'选完再讲。写不写理由都可以。';
  turn(ask,lead,'quiz',self?(plan.includes('map')?['map','read']:['read']):plan);w.draft=d;
  if(over)w.msg='这条关系只有两道配对样题，先做这两道。';
  if(saveAfter)w.msg=saveAfter==='wrong'?'只在这道题答错后存入笔记。答对或跳过都不写入。':'这题提交后再存入笔记。跳过不保存。';
  if(doc.custom&&saveAfter==='wrong'){d.saveAfter=false;w.msg='原句自查不能判定对错。如果需要，可以完成后手动保存。';}
  if(fault==='lost')w.msg='已开启模拟。这次提交后需要再核对一次回执。';
  update();
}
function resume(){
  if(!w.draft){goMap(w.edge,'继续上次的学习。','上次停在这里，目前没有未提交的练习。');return;}
  w.edge=w.draft.edge;w.paused=false;
  if(w.view!=='quiz')turn('继续刚才那一道。','保留了你的选择和想法。','quiz',['resume']);
  update();
}
async function hint(show=true){
  if(!w.draft||w.draft.me){
    if(show){turn('只给我一个提示。','先想这一个问题。','hint',['hint']);update();}
    return;
  }
  const d=w.draft;
  if(!d.hint&&!d.unknown){
    try{
      const r=await ensureOpen(d);
      if(r.receipt){addAttempt(r.receipt);return;}
      await send({kind:'hint',op:d.op});d.hint=true;persist();
    }catch{say('提示状态暂时没有同步。');return;}
  }
  if(show){w.view='quiz';w.paused=false;update('same');$('.hint')?.scrollIntoView({block:'nearest'});}
}
async function grade(){
  const d=w.draft;
  if(!d||d.me||!d.choice)return;
  try{
    const info=await ensureOpen(d);
    if(info.receipt){
      if(info.receipt.choice!==d.choice || info.receipt.reason!==d.reason){
        d.unknown=true;persist();modal('已有不同作答','<p>这份题已经交过。当前选择与理由先保留，原回执不覆盖。</p><p>本页选择 '+h(d.choice)+'　'+h(d.reason)+'</p>'+btn('draftExport','下载本页草稿','download','outline')+btn('existing','读取已有回执','book','textbtn'));return;
      }
      addAttempt(info.receipt);return;
    }
    const r=await send({kind:'submit',...opfields(d),choice:d.choice,reason:d.reason});
    if(fault==='lost'){fault='';throw Error('dropped');}
    addAttempt(r.receipt);
  }catch(err){
    d.unknown=true; w.msg='';update('same');
    say('没有收到回执，保留了原选择。');
  }
}
async function pause(){
  if(w.draft){
    w.paused=true;
    turn('先放一下。','已留住这道题。','paused');update();
  }else{turn('先停一下。','没有待交的题，也没有创建提醒。','discuss');update();}
}
async function skip(){
  if(!w.draft||w.draft.unknown)return;
  if(!w.draft.me){
    try{await ensureOpen(w.draft);await send({kind:'cancel',op:w.draft.op});}
    catch{say('未确认取消，保留原题。');return;}
  }
  w.draft=null;w.paused=false;w.queue=0;fault='';
  goMap(w.edge,'跳过这一题。','已跳过，没有记分。可以从原关系换个角度看。');
}
function captureChoice(choice){
  if(w.draft&&w.view==='quiz'&&!w.draft.unknown&&!w.draft.me&&w.draft.item.options.some(o=>o.id===choice)){
    w.draft.choice=choice;update('same','[data-act="choose"][data-v="'+choice+'"]');
  }
}
function useMaterial(d){
  custom={doc:d,w:fresh(d)};notesBefore=null;pasteValue=d.text;
  custom.w.lead=d.edges.length?'点一个词可以看它和哪几句话相关，也可以说“找一下”加关键词。':'没能稳妥拆出关系，先保留原文。你仍可以说“找一下”加关键词。';
  custom.w.lastPlan=d.edges.length?['map']:['source'];
  activate('mine');
}
async function fromMessage(data){
  const fallback=message=>{
    pasteValue=data.text;
    paste();by('pasteError').textContent=message;
    by('pasteError').setAttribute('role','status');
    by('pasteError').scrollIntoView({block:'nearest'});
  };
  if(data.text.length>6000){say('这段超过 6000 个字符。请截取当前需要的一节，原输入已保留。');return;}
  if(data.mode==='preview')return fallback('这条消息有多行。已按原文放在这里，你可以先删去要求或无关句。');
  if(custom&&custom.doc.text!==data.text)return fallback('已有一份临时资料。请先导出需要的笔记。确认换入后，可以按原句练习。');
  const d=C.fromText(data.text);
  w.input='';by('ask').value='';
  if(!custom)useMaterial(d);else activate('mine');
  w.input='';w.user=data.head;w.edge=d.edges[0]?.id||'';w.pivot='';
  w.lead=d.edges.length?'按原句整理了 '+d.edges.length+' 条关系。点击词语看相邻原句，也可以直接考自己。':'没能稳妥拆出关系，先保留原文。你仍可以说“找一下”加关键词。';
  if(d.edges.length&&data.steps.includes('quiz')){
    await startQuiz({ask:data.head,count:Math.min(data.count,d.edges.length),plan:data.steps});return;
  }
  w.fallback=false;w.format='map';w.view=d.edges.length?'map':'raw';w.lastPlan=d.edges.length?['map']:['source'];w.msg='';selectedNode='';
  update();
}
async function askMsg(raw) {
  raw=raw.trim(); if(!raw)return;
  const material=C.noteRequest(raw);
  if(material)return fromMessage(material);
  let p=C.intent(raw,topic,!!w.draft&&!w.draft.me);
  // 有些很短的表达由技能登记提供。只读动作可补充既有规则，不能改写禁止、讨论和停止条件。
  if(p.mode==='unknown'){
    const entry=router.example(raw,doc,getEdge());
    if(entry?.permission==='R')p={...p,mode:'run',param:null,steps:[entry.slot]};
  }
  w.input='';by('ask').value='';
  if(doc.custom&&C.sourceQuery(raw)){w.term=C.sourceQuery(raw);turn(raw,'按贴入笔记的原句查找，忽略大小写和空格。','search',['source']);update();return;}
  if(/^(?:你|你都|这里|你这里|这里都)?(?:能做什么|能做啥|能怎么学|能帮我做什么|有什么功能|能干嘛|还能做什么|还能怎么学|有什么学习工具)[？?。!！]?$/.test(raw)){
    persist();skillChoices();return;
  }
  if(p.mode==='return'){tomorrow();return;}
  if(!w.draft&&w.nextSave&&/取消保存|不保存|别存|不要保存|别记|先不存/.test(raw)){w.nextSave=false;w.msg='下一题不会自动存入笔记。';update('same');return;}
  if(!w.draft&&w.view==='result'&&w.nextOp===w.activeOp&&w.queue&&/^(?:继续|下一题|继续下一题|接着答)[。！! ]*$/.test(raw))return action('quiz');
  if(p.mode==='pause')return pause();
  if(p.mode==='resume')return resume();
  if(w.retrySave&&['broken','failed'].includes(w.view)&&/取消保存|不保存|别存|不要保存|别记|先不存/.test(raw)){w.retrySave=false;w.msg='重试后不会自动保存。';update('same');return;}
  if(w.draft?.saveAfter && /取消保存|不保存|别存|不要保存|别记|先不存/.test(raw)){
    w.draft.saveAfter=false;w.msg='已取消交卷后保存。练习本身还在。';update('same');return;
  }
  if(p.mode==='choice'){
    if(w.draft.unknown){resume();say('正在核对回执，保留上次交卷时的选择。');return;}
    if(p.reason)w.draft.reason=p.reason;
    resume();captureChoice(p.choice);if(p.reason)say('已填入选择和理由，确认后再提交。');return;
  }
  if(p.mode!=='run'){
    const msg={discuss:'我先说明能做的范围，不执行这句话里的操作。',boundary:'这里没有连接提醒、外发和真实工作区。',unknown:'这句话超出了本地样机能理解的范围。',clarify:'这句话涉及不止一门课。',research:'研究任务还没有在样机中接入。',exam:'我不能代答正在进行的考试。',missing:'这个主题没有配套的样课。'};
    turn(raw,msg[p.mode],p.mode);update();return;
  }
  if(p.topic!==topic){
    // 当前自带资料优先。除非学生在列表里主动切换，不拿样题代替他粘贴的课内原句。
    if(!doc.custom)activate(p.topic);
  }
  if(!doc.edges.length){turn(raw,'这次先按原文阅读。','raw',['source']);update();return;}
  const newEdge=C.focusFor(doc,raw,w.edge);
  const contextEdge=doc.edges.find(e=>e.id===newEdge)||getEdge();
  const {selections,missing}=router.resolve(p.steps,doc,contextEdge);
  if(missing.length){
    turn(raw,missing.includes('lab')?'这份资料没有可以直接计算或逐词对照的模型。':'这份资料还缺少所需的依据。','unsupported');update();return;
  }
  const steps=selections.map(s=>s.slot);
  const after=p.saveAfter&&p.wrongOnly?'wrong':p.saveAfter;
  if(steps.includes('review')){
    const wrong=w.attempts.slice().reverse().find(a=>a.correct===false);
    if(steps.includes('quiz')&&wrong&&!w.draft){w.edge=wrong.edge;return startQuiz({ask:raw,plan:['review','quiz'],count:p.count,saveAfter:after});}
    review(/错|没得/.test(raw),p.noSpoil,raw);return;
  }
  if(steps.includes('hint')){
    if(w.draft)return hint();w.edge=newEdge;turn(raw,'先想这一个问题。','hint',['hint']);update();return;
  }
  if(steps.includes('quiz')){
    if(!w.draft)w.edge=newEdge;
    if(steps.includes('save')&&!p.saveAfter&&!w.draft){w.view='map';saveNote();}
    return startQuiz({ask:raw,count:p.count,plan:steps.filter(k=>k!=='lab'),over:p.asked>2,saveAfter:after});
  }
  if(steps.length===1&&steps[0]==='save'){
    if(w.draft&&(/答完|交卷后|选完|提交后|作答后/.test(raw)||p.wrongOnly)){
      w.draft.saveAfter=p.wrongOnly?'wrong':true;w.msg=p.wrongOnly?'只在这道题答错后存入笔记。':'已保留这个要求，等这题交卷后再保存。';update('same');return;
    }
    if(w.view==='review'||w.view==='hint'){say('请从一条具体关系或一份回执保存。');return;}
    if(p.wrongOnly&&(w.view!=='result'||w.attempts.find(a=>a.op===w.activeOp)?.correct!==false)){say('这次没有可保存的错项。');return;}
    saveNote();return;
  }
  if(w.draft&&w.view==='quiz')await hint(false);
  w.edge=newEdge;
  const e=getEdge();
  let view=steps.includes('lab')&&!doc.custom?'lab':steps.includes('source')?'source':steps.includes('explain')?'explain':'map';
  let intro=doc.intro;
  if(view==='lab'){
    intro=topic==='bsc'?'拖动 p，留意 0.5 两侧。':topic==='rc'?'实测点保持原样。调整假设电阻，看哪条曲线更贴近记录。':'只换一个词试试，看看这句话还能不能成立。';
    if(p.param!==null&&topic==='bsc'){
      if(p.param<0||p.param>1){turn(raw,'翻转概率应在 0 和 1 之间，保留上一次的值。','lab',['lab']);update();return;}
      w.tune=Math.round(p.param*100);
    }
    if(topic==='rc'&&/数据|读数|测量/.test(raw))w.edge='measure';
  }else if(view==='explain'){
    intro='按当前课程，只讲这一点。';
    if(topic==='bsc'&&p.param!==null&&p.param>=0&&p.param<=1&&/容量/.test(raw)){
      intro='p = '+p.param+' 时，容量约为 '+C.capacity(p.param).toFixed(4)+' 比特每次使用。';w.edge='limit';w.tune=Math.round(p.param*100);
    }
  }else if(view==='source')intro='原句和补充推导分开列在下面。';
  else if(raw!==doc.prompt)intro=doc.custom?'按原文的出现顺序列在这里。':'我先标出这条关系。你可以点概念、对照出处，或者从这里出题。';
  if(view==='map'&&steps.includes('map')&&!w.fallback)w.format='map';
  turn(raw,intro,view,steps);update();
  if(steps.includes('save')&&!p.wrongOnly)saveNote();
}
function openLab(){
  if(!router.pick('lab',doc,getEdge())){skillChoices();return;}
  const focus=topic==='bsc'?'调一调翻转概率。':topic==='rc'?'换一个电阻再看。':'把结论改一个词试试。';
  turn(focus,topic==='bsc'?'概率和容量的关系可以直接算。':topic==='rc'?'改变假设参数，原始记录保持不动。':'每个判断都可以回到原句。','lab',['lab']);update();
}

async function action(a,v){
  if(a!=='close'&&a!=='sample'&&a!=='import'&&by('dialog').open)close();
  if(a==='close')return close();
  if(a==='topic'){activate(v);update();}
  if(a==='rail')modal('学习空间',rail(),'railbox');
  if(a==='switch')modal('换一份材料',Object.values(base).concat(custom?[custom.doc]:[]).map(d=>b('topic','<span><strong>'+h(d.title)+'</strong><small>'+h(d.course)+'</small></span>'+I('right'),'course '+(topic===d.key?'active':''),d.key)).join('')+btn('paste','用我的资料','plus','new'));
  if(a==='theme'){state.mode=theme()?'light':'dark';update('same');}
  if(a==='quiet'){state.quiet=!state.quiet;update('same');say(state.quiet?'已隐藏可选步骤。':'已恢复可选步骤。');}
  if(a==='ask')await askMsg(v);
  if(a==='node'){
    selectedNode=selectedNode===v?'':v;render('same','[data-act="node"][data-v="'+v+'"]');
    if(matchMedia('(max-width:780px)').matches)by('inspector')?.scrollIntoView({block:'nearest'});
  }
  if(a==='pivot'&&doc.custom){
    const target=[getEdge(),...doc.edges].find(e=>e.a===v||e.b===v);
    if(!target)return;
    w.pivot=v;selectedNode='';w.format='map';w.fallback=false;w.edge=target.id;
    update('same');$('.paperTree')?.scrollIntoView({block:'nearest'});
  }
  if(a==='edge')selectEdge(v);
  if(a==='edges')modal('选择一条关系',edgeList(getEdge()));
  if(a==='edgenext'||a==='edgeprev'){
    const n=doc.edges.length,i=doc.edges.findIndex(r=>r.id===w.edge);
    selectEdge(doc.edges[(i+n+(a==='edgenext'?1:-1))%n].id);
  }
  if(a==='format'||a==='restore'){w.fallback=false;w.format=v||'map';selectedNode='';update('same','[data-act="format"][data-v="'+w.format+'"]');}
  if(a==='map')goMap();
  if(a==='source'){turn('依据在哪里？','这是当前关系引用的材料。','source',['source']);update();}
  if(a==='sources'||a==='cite'){
    if(w.view==='quiz'&&w.draft&&!w.draft.me&&!w.draft.hint){
      modal('查看材料会保留提示标记','<p>原文可能直接提到答案。你也可以先独立作答。</p><div class="row wrap">'+btn('close','继续答题','back','primary')+btn('hintsource','看材料','book','outline',v)+'</div>');
    }else sources(a==='cite'?v:'');
  }
  if(a==='hintsource'){await hint(false);sources(v);}
  if(a==='plan')planDetails();
  if(a==='available')skillChoices();
  if(a==='explain'){turn('把这条解释一下。','结合当前依据来讲。','explain',['explain']);update();}
  if(a==='lab')openLab();
  if(a==='verify'){
    if(topic==='bsc')w.tune=({recover1:100,recover2:50,residual1:100,residual2:50,uncertain1:75,uncertain2:50,limit1:25,limit2:90,best1:50,best2:0}[v]??25);
    if(topic==='rc')w.tune=v==='change1'?4.7:8.2;
    if(topic==='eng')w.english=['scope','report'].includes(w.edge)?1:w.edge==='contrast'?2:3;
    openLab();w.lead='按这道题所属的关系做一个对照。实验只改变这里标明的变量。';update();
  }
  if(a==='word'){
    w.english=Number(v);w.edge=['report','scope','contrast','force'][w.english];update('same','[data-act="word"][data-v="'+v+'"]');
  }
  if(a==='mirror'||a==='preset'){
    w.tune=a==='mirror'?100-w.tune:Number(v);by('slider').value=w.tune;patchLab();persist();
  }
  if(a==='review')review();
  if(a==='reviewall'){w.onlyWrong=!w.onlyWrong;update();}
  if(['variant','detail','attempt'].includes(a)){
    const x=w.attempts.find(r=>r.op===v);if(!x)return;w.edge=x.edge;
    if(a==='variant')await startQuiz({ask:'换一个条件再考我。'});
    if(a==='attempt')goMap(x.edge);
    if(a==='detail'){turn('我这题选了什么？','按当时的记录回看。','result',['review']);w.activeOp=x.op;update();}
  }
  if(a==='nodequiz'){
    if(![getEdge().a,getEdge().b].includes(v))w.edge=(doc.edges.find(e=>e.a===v)||doc.edges.find(e=>e.b===v)).id;
    await startQuiz({ask:'就「'+node(v).term+'」考我。'});
  }
  if(a==='quiz'||a==='retry'){
    const followup=w.view==='result'&&w.nextOp===w.activeOp&&w.queue;
    const saveAfter=a==='retry'?w.retrySave:followup?w.nextSave:false;
    if(doc.custom&&w.view==='result'&&doc.edges.length>1)w.edge=doc.edges[(doc.edges.findIndex(e=>e.id===w.edge)+1)%doc.edges.length].id;
    await startQuiz({ask:a==='retry'?'只重试这一题。':followup?'下一题。':doc.custom?'我想回忆这句。':w.view==='result'?'换个条件再考我。':'就这条关系考我。',count:a==='retry'&&w.queue?2:1,saveAfter});
  }
  if(a==='choose')captureChoice(v);
  if(a==='hint')await hint();
  if(a==='skip')await skip();
  if(a==='pause')await pause();
  if(a==='resume')resume();
  if(a==='submit')await grade();
  if(a==='existing'){const r=await send({kind:'get',op:w.draft.op});if(r.receipt)addAttempt(r.receipt);}
  if(a==='draftExport')download('作答草稿','选择 '+w.draft.choice+'\n\n'+w.draft.reason);
  if(a==='show'&&w.draft?.me){w.draft.revealed=true;update('same');}
  if(a==='self'&&w.draft?.revealed)addAttempt({op:w.draft.op,edge:w.edge,self:true,reason:w.draft.reason,question:getEdge().claim});
  if(a==='history')showHistory();
  if(a==='historyedge')goMap(v);
  if(a==='save')saveNote();
  if(a==='notes')notes();
  if(a==='openNote')openNote(v);
  if(a==='export')exportCurrent();
  if(a==='exportall'||a==='exportNote'){
    const list=allNotes().filter(n=>a==='exportall'||n.id===v);
    download('学习笔记','# 学习笔记\n\n'+list.map(n=>markdown(n,base[n.topic]||custom.doc)).join('\n\n'));
  }
  if(a==='remove'){
    const n=allNotes().find(i=>i.id===v);
    if(n){const obj=n.topic==='mine'?custom.w:state.byTopic[n.topic];
      notesBefore={n,obj,index:obj.notes.indexOf(n)};obj.notes=obj.notes.filter(t=>t.id!==n.id);obj.msg='';update('same');notes();}
  }
  if(a==='undoNote'&&notesBefore){
    const {n,obj,index}=notesBefore;obj.notes.splice(index,0,n);notesBefore=null;update('same');notes();
  }
  if(a==='paste')paste();
  if(a==='deck')recallExport();
  if(a==='fromMatch'){w.edge=v;w.view='map';await startQuiz({ask:'回忆刚才找到的这一句。'});}
  if(a==='sample')by('paste').value=pasteValue=v;
  if(a==='import'){
    try{
      const text=by('paste').value;
      if(text.length>6000)throw Error('这段超过 6000 个字符，请先选其中一节。');
      const d=C.fromText(text),duplicate=custom&&custom.doc.text===d.text;
      if(by('ask').value.includes('\n'))w.input='';
      if(!duplicate)useMaterial(d);else activate('mine');
      close();update();
    }catch(err){by('pasteError').textContent=err.message;}
  }
  if(a==='tests')tests();
  if(a==='failmap'){w.fallback=true;goMap(w.edge,'图如果没画出来呢？','保留内容，按顺序一条条看。');}
  if(a==='failquiz'||a==='failreceipt'){
    if(doc.custom)return say('请切到任意内置样课验证题卡故障。');
    if(a==='failquiz'&&w.draft)return say('先交卷或跳过保留的那一题。');
    fault=a==='failquiz'?'missing':'lost';await startQuiz();
    if(fault==='lost')say('下次提交将模拟丢失回执。');
  }
  if(a==='about')showAbout();
  if(a==='return')tomorrow(v||'next');
  if(a==='resolve')modal('保留本页内容','<p>另一个窗口已经保存了新进度。本页没有覆盖它。先下载本页的临时记录，再重新打开。</p>'+
    btn('copylocal','下载当前页记录','download','outline')+btn('reload','按另一窗口恢复','restart','textbtn'));
  if(a==='copylocal')download('未合并记录','# 本页实验记录\n\n    '+JSON.stringify(w,null,2).split('\n').join('\n    '));
  if(a==='reload')location.reload();
  if(a==='confirmReset')modal('清空实验进度？','<p>只清除这份样机的对话、笔记和作答，不能恢复。</p><div class="row wrap">'+btn('close','保留',null,'outline')+btn('reset','清空实验进度','bin','danger')+'</div>');
  if(a==='reset'){
    if(!local){try{await send({kind:'reset'});}catch{}}
    try{localStorage.removeItem(key);}catch{}
    location.reload();
  }
}
async function run(fn){
  if(busy)return;
  busy=true;by('send').disabled=true;
  try{await fn();}catch(e){console.error(e);say('这次操作没有完成，原有材料仍然保留。');}
  finally{busy=false;resizeInput();}
}
document.addEventListener('click',e=>{
  const el=e.target.closest('button[data-act]');
  if(el&&!el.disabled)run(()=>action(el.dataset.act,el.dataset.v));
});
by('form').addEventListener('submit',event=>{event.preventDefault();run(()=>askMsg(by('ask').value));});
by('ask').addEventListener('keydown',e=>{
  if(e.key==='Enter'&&!e.isComposing&&!e.shiftKey&&e.keyCode!==229){e.preventDefault();by('form').requestSubmit();}
});
document.addEventListener('change',ev=>{if(ev.target.id==='pick')takeFile(ev.target.files[0]);});
document.addEventListener('input',ev=>{
  const el=ev.target;
  if(el.id==='paste')pasteValue=el.value;
  if(el.id==='slider'){w.tune=Number(el.value);patchLab();persist();}
  if(el.id==='why'&&w.draft&&!w.draft.unknown){w.draft.reason=el.value;persist();}
  if(el.id==='ask'){w.input=el.value;resizeInput();
    if(!doc.custom)persist();}
});
by('dialog').addEventListener('click',e=>{if(e.target===by('dialog')){
  const r=e.target.getBoundingClientRect();
  if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)close();
}});
by('send').innerHTML=I('up',20);
by('add').innerHTML=I('plus',21);
matchMedia('(max-width:780px)').addEventListener('change',renderQuick);
matchMedia('(max-width:585px)').addEventListener('change',()=>{if(w.view==='map')render('same');});
matchMedia('(prefers-color-scheme:dark)').addEventListener('change',()=>{if(state.mode==='system')render('same');});
for(const d of Object.values(base)){
  const checked=C.validateGraph(d);
  if(checked.issues.length){
    d.edges=checked.edges;d.nodes=checked.nodes;
    const work=state.byTopic[d.key];work.format='list';work.fallback=true;work.msg='有关系没有通过来源校验，已隐藏。';
  }
}
render();
})();
