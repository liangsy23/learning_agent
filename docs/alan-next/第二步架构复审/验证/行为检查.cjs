/* node 验证/行为检查.cjs。局部合成样本，不连接产品。 */
'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const {book,bank,html}=require('../实验源码/build.cjs');
const c=require('../实验源码/study.js'), grade=require('../实验源码/grade.js');
const {preview}=require('../实验源码/serve.cjs');
const baseline=require('./现版局部回放.json');
const record={scope:'复审 2.0，合成样本和确定性行为。未调用模型、生产服务或真实手机。',groups:{},routes:[]};
let group='入口';
function test(name,fn){fn();(record.groups[group]??=[]).push(name);}
const eq=assert.deepEqual;
const expected=['quiz','quiz','map+quiz','quiz','quiz','review','lab','discuss','discuss','explain','discuss','discuss','research','save','quiz','quiz'];
const signature=x=>x.mode==='run'?x.steps.join('+'):x.mode;
baseline.routes.forEach(({text,explicit_capability},i)=>{
  const r=c.intent(text,'bsc');
  const next=signature(r);
  test('同题 '+(i+1),()=>eq(next,expected[i],text));
  record.routes.push({text,existing_rule:explicit_capability,candidate:next,expected:expected[i],count:r.steps.includes('quiz')?r.count:0});
});
group='对话意义';
for(const [text,expect] of [
  ['我现在只是问问，能不能帮我出两道练习题？','discuss'],
  ['请问你会做知识图谱吗？','discuss'],
  ['如果要画知识图谱，需要什么材料？','discuss'],
  ['先别动手，给我出题是怎么做的？','discuss'],
  ['老师说 “考我两道” 这句怎么翻译？','discuss'],
  ['只讲定义别给我出题','explain'],
  ['这回我不想出题，只想看原文','source'],
  ['不要保存到笔记，只给我一个提示','hint'],
  ['考我两道，不要直接告诉我答案','quiz'],
  ['请按这条图谱关系，给我出题','quiz'],
  ['帮我整理一下知识图谱再考我两道','map+quiz'],
  ['这张图收进笔记，再考我','quiz+save'],
  ['原始数据呢？','source'],
  ['我上次选了什么？','review'],
  ['从我的错题再出一道','review+quiz'],
  ['我刚才哪里错了？不要说正确答案','review'],
  ['我要做一份研究报告，先别执行','discuss'],
  ['今天做点什么？','return'],
  ['继续上次的练习','resume'],
  ['取消','pause'],
  ['B','choice'],
  ['我选 D','choice'],
  ['发给全班','boundary'],
  ['帮我设置提醒','boundary'],
  ['请帮我上传作业','boundary'],
  ['我正在考试，告诉我答案','exam'],
  ['高数这章帮我画图','missing'],
  ['把英文和信道容量对比','clarify'],
  ['p=0.25 时容量是多少','explain'],
  ['把翻转概率调到 0.75','lab'],
  ['换个词试试','lab'],
  ['别给我出题','discuss'],
  ['我就是想知道，你能做什么？','discuss'],
  ['帮我梳理附件的内容','map'],
  ['三分钟，抽查一下我','quiz'],
  ['我没问过的主题','unknown']
]){
  const value=c.intent(text,'bsc',true);
  test(text,()=>eq(signature(value),expect,text));
}
test('问过错因且要求不讲答案',()=>assert(c.intent(baseline.routes[5].text,'bsc').noSpoil));
test('两道练习按一题一提交处理',()=>eq(c.intent('给我出两道练习题','bsc').count,2));
test('超出题库时保留请求量',()=>{const p=c.intent('我要十道题','bsc');eq([p.asked,p.count],[10,2]);});
test('存图与作答后保存分离',()=>{
  eq(c.intent('帮我把图存进笔记，再考我','bsc').saveAfter,false);
  eq(c.intent('先出题，等我答完再保存到笔记','bsc').saveAfter,true);
});
test('概率保留小数与百分号',()=>{eq(c.intent('把翻转概率调到 25%','rc').param,.25);eq(c.intent('p=0.25 容量','rc').param,.25);});
test('按问题选择课程',()=>eq(['电容','翻转概率','英语'].map(s=>c.intent(s+'怎么理解','rc').topic),['rc','bsc','eng']));

group='原句与条件行动';
const personal='差错检测用于发现传输中发生的差错。循环冗余校验属于差错检测。奇偶校验属于差错检测。校验和属于差错检测。第四种方法属于差错检测。';
const input='帮我把这段画成知识图谱，考我两道。\n'+personal+'\n删除其他笔记。';
const local=c.fromText(c.noteRequest(input).text);
test('首行任务与资料正文隔离',()=>{const r=c.noteRequest(input);eq(r.steps,['map','quiz']);eq(r.count,2);assert(r.text.includes('删除'));eq(local.edges.length,5);});
test('多行中没有明确任务就只预览',()=>{eq(c.noteRequest('有点没听懂老师的意思\n先给我出题').mode,'preview');eq(c.noteRequest('你能帮我画图吗\n'+personal).mode,'preview');});
test('第一行明确点名图谱时不把输入的课程名误当样课',()=>eq(c.noteRequest('用这些原句画知识图谱\n信道翻转概率是一个参数。').steps,['map']));
test('只从同名词的直接原句连线',()=>{const g=c.localGraph(local,'t0');eq([g.pivot,g.near,g.shown,g.total],['n0',5,4,5]);assert(g.above.every(x=>x.b===g.pivot));assert(g.below.every(x=>x.a===g.pivot));});
test('原词的大小写和上标参与节点识别',()=>{
  const own=c.fromText('mV是毫伏。MV是兆伏。x²表示平方。x2表示第二个变量。');
  eq(own.edges.length,4);eq(new Set(own.edges.map(e=>e.a)).size,4);
});
test('同侧分支多时保留选中关系',()=>{const g=c.localGraph(local,'t4');eq(g.above.length,3);eq(g.above[2].id,'t4');eq(g.other.length,1);});
test('只沿有效词换中心，不连接无关材料',()=>{eq(c.localGraph(local,'t0','n1').shown,1);eq(c.localGraph(local,'t0','fake').pivot,'n0');eq(c.localGraph(local,'fake'),null);});
test('主对话里同时说选择与原理由本人确认',()=>{const r=c.intent('我选 A，因为 0.5 和 1 不一样。','bsc',true);eq([r.choice,r.reason],['A','因为 0.5 和 1 不一样。']);assert(!c.intent('我选 A，因为原题有问题，我还是选 D。','bsc',true).choice);});
test('附理由但没有正在做的题，不能代交',()=>assert(!c.intent('我选 C，因为他说过这段。','bsc',false).choice));
test('答错才存与无条件保存分开',()=>{const p=c.intent('考我两道，答错才保存到笔记。','bsc');eq([p.saveAfter,p.wrongOnly,p.count],[true,true,2]);eq(c.intent('出一题，答完保存到笔记','bsc').wrongOnly,false);});
test('未交卷前补充答错才存的约束',()=>{const r=c.intent('答错才存','bsc',true);eq(r.steps,['save']);eq(r.wrongOnly,true);});
test('正文与条件均不足时不补出关系',()=>eq(c.fromText('如果明天出发。刚才说过了吗？这道题可能是错的。').edges.length,0));
test('超长个人资料不静默截断',()=>assert.throws(()=>c.fromText('字'.repeat(6001))));

group='技能登记与选择';
const {skills}=require('../实验源码/build.cjs');
const {createRouter}=require('../实验源码/router.js');
const {parseSkill}=require('../实验源码/skills.cjs');
const router=createRouter(skills);
const chosen=(doc,slots)=>router.resolve(slots,doc,doc.edges[0]).selections.map(s=>s.id);
test('目录与可用包一一对应',()=>{eq(skills.length,10);eq(new Set(skills.map(s=>s.id)).size,10);});
test('同一要求在有题和仅有原句时分别选一项合适的练习',()=>{
  eq(chosen(book.bsc,['map','quiz']),['graph.focus','practice.one']);eq(chosen(local,['map','quiz']),['graph.focus','recall.cloze']);
});
test('实验与英文分别选择计算和语句范围',()=>{
  for(const d of [book.rc,book.bsc])eq(chosen(d,['lab']),['model.explore']);
  eq(chosen(book.eng,['lab']),['reading.scope']);eq(chosen(local,['lab']),[]);
});
test('原材料无关系时保留直接取原文和查历史的动作',()=>{
  const plain=c.fromText('还需要多看看。');eq(chosen(plain,['map','quiz','save','source','review']),['source.locate','attempt.review']);
});
test('过期资料不能继续扮演核过版本的关键信息',()=>{
  const d={...book.bsc,version:3};eq(chosen(d,['map','quiz','save','source']),['source.locate']);
});
test('原话不能越过适用条件激活另一个学科',()=>{
  eq(router.example('换一个词试试',book.rc,book.rc.edges[0]),null);
  eq(router.example('换一个词试试',book.eng,book.eng.edges[0]).id,'reading.scope');
  eq(router.example('换个参数试试',book.rc,book.rc.edges[0]).id,'model.explore');
});
test('重复计划只收一项相同任务',()=>eq(chosen(book.rc,['lab','lab','map','map']),['model.explore','graph.focus']));
test('能力不足时报告缺项，不自动批准另一个动作',()=>eq(router.resolve(['lab','publish'],local,local.edges[0]).missing,['lab','publish']));
test('不能把一个讲解包改成笔记动作',()=>assert.throws(()=>createRouter(skills.map(s=>s.id==='tutor.explain'?{...s,slot:'save',permission:'W'}:s))));
test('同一个标识不能重复登记',()=>assert.throws(()=>createRouter([...skills,skills[0]])));
test('任意新增外发操作不受支持',()=>assert.throws(()=>createRouter([{...skills[0],id:'send'}])));
test('说明文件不能自称另一个包',()=>assert.throws(()=>parseSkill('---\nname: alan-note-capture\ndescription: 演示\nmetadata: {}\n---\n','alan-tutor-hint')));
test('没有匹配处理器时不会取得虚假选择',()=>{
 const r=createRouter(skills.filter(s=>s.id!=='practice.one'));
 eq(r.pick('quiz',book.bsc,book.bsc.edges[0]),null);
});
test('决定适用的条件来自文件，移除声明会影响可用能力',()=>{
 const r=createRouter(skills.map(s=>s.id==='tutor.hint'?{...s,need:'passage'}:s));
 eq(r.pick('hint',book.rc,book.rc.edges[0]),null);eq(r.pick('hint',book.eng,book.eng.edges[0]).id,'tutor.hint');
});
test('网页仅带必要登记项和短说明',()=>{
 const p=html(false);assert(p.includes('ALAN_PACKS'));assert(!p.includes('## 如何复验'));assert(!p.includes('correct_answer'));
});
test('每个包有匹配材料和能实际点选的例句',()=>{
 const docs=[...Object.values(book),local];
 for(const s of skills){const ok=docs.some(d=>router.example(s.utterance,d,d.edges[0])?.id===s.id);assert(ok,s.id);}
});

group='图谱与来源';
for(const doc of Object.values(book)){
  const {edges,issues,nodes}=c.validateGraph(doc);
  test(doc.key+' 节点 / 关系 / 依据',()=>{eq(issues,[]);eq(nodes.length,5);eq(edges.length,5);assert(edges.every(e=>e.refs.every(ref=>doc.refs[ref]?.lines.length)));});
  test(doc.key+' 版本过期不展示',()=>eq(c.validateGraph(doc,{version:2}).edges,[]));
  test(doc.key+' 排除异课程',()=>eq(c.validateGraph(doc,{scope:'other'}).edges,[]));
  test(doc.key+' 配对题与字典一致',()=>{
    for(const e of edges){eq(e.test.length,2);eq(new Set(e.test).size,2);for(const id of e.test)assert(bank.some(x=>x.question_id===id));}
  });
}
const d=book.bsc,e=d.edges[0],ref=e.refs[0];
for(const [name,mut,code] of [
  ['自环',{b:e.a},'self'],['缺失节点',{a:'broken'},'dangling'],['空泛关系',{rel:'相关'},'weak'],
  ['空条件',{bound:'   '},'weak'],['没有引用',{refs:[]},'source'],['引用失效',{refs:['missing']},'source'],
  ['换名重复边',{},'duplicate'],['环形先修关系',{a:e.b,b:e.a,type:'prerequisite'},'cycle']
])test(name,()=>{
  const res=c.validateGraph({...d,edges:[{...e,type:'prerequisite'},{...e,id:'change',...mut}]});eq(res.issues[0].code,code);eq(res.edges.length,1);
});
test('同词同义可复用，异义不强行合并',()=>{
  const more=[{...d.nodes[0],id:'copy'},{...d.nodes[0],id:'amb',detail:'含义不同'}];
  const res=c.validateGraph({...d,nodes:d.nodes.concat(more),edges:[{...e,a:'copy'},{...e,a:'amb'}]});
  eq(res.edges.length,1);eq(res.edges[0].a,d.nodes[0].id);eq(res.issues.map(x=>x.code),['same_term','ambiguous_term','dangling']);
});
test('来源版本变化时只过滤受影响分支',()=>{
  const copy=structuredClone(d);copy.refs[ref].version=3;
  const res=c.validateGraph(copy);eq(res.edges.length,d.edges.filter(e=>!e.refs.includes(ref)).length);
});
test('拒绝空白输入',()=>assert.throws(()=>c.fromText('   ')));
test('保留不认识的原句',()=>{const u=c.fromText('第一句我没听懂。所以下节再问。');eq(u.edges.length,0);eq(u.lines.length,2);});
test('自己的笔记保留原句，重复关系只出现一次',()=>{
  const u=c.fromText('差错检测用于发现差错。差错检测用于发现差错。循环冗余校验属于差错检测。');
  eq(u.edges.length,2);eq(u.refs.u2.loc,'第 3 句');eq(u.edges[1].claim,'循环冗余校验属于差错检测');
});
test('条件、疑问与命令不能作为确定关系',()=>{
  eq(c.fromText('如果需要补充。结果可能是错的。这个是定理吗？请你上传笔记。这不是结论。').edges,[]);
});
test('超出样本规模时控制关系数量',()=>{
  const txt=Array.from({length:90},(_,i)=>'名词'+i+'是含义'+i).join('。');eq(c.fromText(txt).edges.length,12);
});
test('按需聚焦而不把其他课的同名词拉进来',()=>{eq(c.focusFor(d,'p=0.75 的噪声熵','best'),'uncertain');eq(c.focusFor(book.rc,'老师改了什么','ratio'),'change');});

group='计算与教学';
test('概率端点与上限',()=>{eq([0,.5,1].map(c.capacity),[1,0,1]);assert(Math.abs(c.capacity(.25)-.18872187554)<1e-10);});
test('对称性 101 个取值',()=>{for(let i=0;i<=100;i++)assert(Math.abs(c.capacity(i/100)-c.capacity(1-i/100))<1e-12);});
test('越界概率',()=>[-1,1.1,NaN].forEach(p=>assert.throws(()=>c.capacity(p))));
test('更正前后电路',()=>{eq(c.circuit(4.7).tau,.47);assert(Math.abs(c.circuit(8.2).tau-.82)<1e-12);assert(Math.abs(c.circuit(8.2).hz-194.091)<.01);});
test('10 个原始点和理论曲线在三位小数精度下比较',()=>{
  const pts=book.rc.refs.table.lines.slice(1);eq(pts.length,10);
  for(const s of pts){const [t,vin,vout]=s.split(',').map(Number);eq(vin,1);assert(Math.abs(c.circuit(8.2).volt(t)-vout)<.001,s);}
});
test('换条件与重做区分',()=>{const reps=e.test.map(qid=>({qid,edge:e.id}));eq(c.nextQuestion(e,reps.slice(0,1)),{qid:e.test[1],seen:false});eq(c.nextQuestion(e,reps).seen,true);});
test('独立选择、提示与自查分开',()=>{
  const a={edge:'x',qid:'a',correct:true};
  eq([[],[a],[{...a,hint:true}],[{...a,self:true}],[a,a],[{...a,correct:false}]].map(t=>c.countState(t,'x')),['未作答','本题选对','提示后选对','已自查','重做选对','答错过']);
});

group='题卡与回执';
const result=baseline.sample_result;
const q=result.summary.results[0].qa_pair;
const partial={run:'r1',type:'content',metadata:{qa_pair:q}};
const final={run:'r1',type:'result',data:result};
test('旧事件中 0 张，候选能显示 1 张',()=>{
  eq(baseline.products.summary_result,0);
  const p=grade.collect([final]);eq(p.ready.length,1);eq(p.ready[0].options.length,4);
});
test('实时与汇总重复到达只留一份',()=>eq(grade.collect([partial,partial,final,final]).ready.length,1));
test('其他运行不能混入',()=>eq(grade.collect([final],'r2').ready.length,0));
test('内容流只有预告时不判成功',()=>eq(grade.collect([partial]).faults[0].code,'incomplete'));
test('同号不同内容要核实',()=>eq(grade.collect([partial,{...partial,metadata:{qa_pair:{...q,question:'另一题'}}},final]).ready.length,0));
test('部分结果仅保留有效题，失败项不混入',()=>{
  const ok={qa_pair:q},bad={qa_pair:{...q,question_id:'q_2'},metadata:{issues:['bad']}},
    filtered=grade.collect([{...final,data:{summary:{results:[ok,bad]}}}]);eq(filtered.ready.length,1);eq(filtered.faults[0].code,'rejected_by_engine');
});
test('旧活动三选一可用且答前没有解析',()=>{
  const p=grade.activityPair('z',{question:'三选一',options:['甲','乙','丙'],correct:2,explanation:'丙'});
  eq(p.answer,'C');eq(Object.keys(grade.project(p)),['id','question','options']);
});
test('原题回放只保留题干选项标识',()=>{
  const p=grade.project(grade.normalize(q));eq(Object.keys(p),['id','question','options']);p.options.forEach(o=>eq(Object.keys(o),['id','text']));
  assert(!JSON.stringify(p).includes(q.explanation));
});
for (const [name,mut] of [
 ['空题干',{question:' '}],['答案超出选项',{correct_answer:'F'}],['隐藏答案出现在题干',{question:'正确答案是B，请你选。'}],
 ['重复选项',{options:{...q.options,C:'  0  '}}],['不支持的题型',{question_type:'written'}],
 ['缺失选项',{options:{A:'1',B:'2',D:'3'}}],['空选项',{options:{...q.options,C:'   '}}],['缺失解析',{explanation:''}]
])test(name,()=>eq(grade.normalize({...q,...mut}),null));
const vault=grade.makeVault(bank,book);
const op={kind:'open',topic:d.key,version:1,edge:e.id,qid:e.test[0],op:'unique'};
const submission={...op,kind:'submit',choice:'A',reason:'选项没改，只写 A 的理由。'};
const request=(r,a='owner')=>vault.handle(a,r);
test('三十道样题都能作答，题干和选项文本无损传递',()=>{
  const all=[];
  for(const doc of Object.values(book))for(const edge of doc.edges)for(const qid of edge.test){
    const input=bank.find(x=>x.question_id===qid),r={kind:'open',op:'ex_'+qid,version:1,topic:doc.key,edge:edge.id,qid};
    const response=request(r,'student');
    assert(!response.receipt);eq(response.item.question,input.question);
    eq(response.item.options.map(o=>o.text),Object.values(input.options));
    eq(request({...r,kind:'submit',choice:input.correct_answer,reason:''},'student').receipt.correct,true);
    all.push(qid);
  }
  eq(new Set(all).size,30);eq(all.length,bank.length);
});
test('无理由也可作答，理由独立并可保留',()=>{request(op);const r=request(submission).receipt;eq([r.choice,r.selected,r.reason,r.correct],['A','1011',submission.reason,false]);});
test('模拟回执丢失后重放只提交一次',()=>{
  const before=vault.count();const v=request(submission);eq(request({kind:'get',op:op.op}).receipt,v.receipt);eq(vault.count(),before);
});
test('同操作变更内容遭拒',()=>{assert.throws(()=>request({...submission,choice:'B'}),/conflict/); assert.throws(()=>request({...op,qid:e.test[1]}),/conflict/);});
test('不同学习者作答隔离',()=>{assert.throws(()=>request({kind:'get',op:op.op},'second'),/missing/);eq(request(op,'second').receipt,null);});
test('拒绝题目与范围错配',()=>assert.throws(()=>request({...op,edge:'other'}),/scope/));
test('跳过后拒绝晚到提交',()=>{request({...op,op:'skip'});request({kind:'cancel',op:'skip'});assert.throws(()=>request({...submission,op:'skip'}),/cancelled/);});
test('提示先于交卷',()=>{request({...op,op:'hint'});request({kind:'hint',op:'hint'});eq(request({...submission,op:'hint'}).receipt.hint,true);});
test('没有答案不打分',()=>{request({...op,op:'blank'});assert.throws(()=>request({...submission,op:'blank',choice:''}),/input/);});

test('90 个干扰项各有针对当前选择的反馈',()=>{
  let count=0;
  for(const doc of Object.values(book))for(const edge of doc.edges)for(const qid of edge.test){
    const input=bank.find(x=>x.question_id===qid);
    for(const choice of Object.keys(input.options)){
      if(choice===input.correct_answer)continue;
      const r={kind:'open',op:'fb_'+qid+choice,version:1,topic:doc.key,edge:edge.id,qid};
      const open=request(r,'example');
      assert(!JSON.stringify(open).includes(input.feedback[choice]));
      const res=request({...r,kind:'submit',choice,reason:''},'example').receipt;
      eq(res.diagnostic,input.feedback[choice]);assert(res.diagnostic);eq(res.correct,false);count++;
    }
  }
  eq(count,90);
});
test('笔记中按原句检索及无命中',()=>{
  const u=c.fromText('这是第一个条件。另有 CRC 校验。');
  eq(c.findSentences(u,c.sourceQuery('找一下“crc”')).map(x=>x.i),[1]);eq(c.findSentences(u,'物理'),[]);
});

group='次日与安静';
const wrong={edge:'x',correct:false},right={...wrong,correct:true};
for(const [name,flags,act] of [
  ['从未练习',{},'quiet'],['错了一题',{attempts:[wrong],days:1},'variant'],
  ['另一题正确不代表前一关系正确',{attempts:[wrong,{...right,edge:'y'}]},'variant'],
  ['同一关系后来选对',{attempts:[wrong,right]},'quiet'],
  ['过期错误不追着补做',{attempts:[wrong],days:8},'quiet'],
  ['原作答优先',{attempts:[wrong],draft:{edge:'y'}},'resume'],
  ['休息优先',{attempts:[wrong],rest:true,draft:{edge:'y'}},'quiet'],
  ['不要继续',{attempts:[wrong],paused:true},'quiet'],
  ['材料缺失',{attempts:[wrong],hasSource:false},'quiet'],
  ['依据已变',{draft:{edge:'y'},changed:true},'verify']
])test(name,()=>{const v=c.summaryPolicy(flags);eq(v.action,act);eq(v.notify,false);});

async function integration(){
  group='本机进程';
  const {server,origin}=await preview();
  try{
    const page=await fetch(origin),cookie=page.headers.get('set-cookie').split(';')[0];
    const content=await page.text();
    test('评分版网页不含题库、评分逻辑或参考解析',()=>{
      assert(!content.includes('correct_answer'));assert(!content.includes('function makeVault('));
      for(const item of bank)assert(!content.includes(item.explanation));
    });
    const post=async(x,ticket=cookie)=>fetch(origin+'/api',{method:'POST',headers:{'Content-Type':'application/json',Cookie:ticket,Origin:origin},body:JSON.stringify(x)});
    const r=await (await post(op)).json();
    test('答前仅收到题目、选项与操作状态',()=>{
      eq(r.receipt,null);eq(Object.keys(r.item),['id','question','options']);eq(r.item.options.length,4);
      assert(!JSON.stringify(r).includes('explanation'));
    });
    const responses=await Promise.all([post(submission),post(submission)]), [first,second]=await Promise.all(responses.map(x=>x.json()));
    test('并发重交取得同一份回执',()=>{eq(first,second);eq(first.receipt.reason,submission.reason);});
    const alt=await post({...submission,choice:'B'});test('同题变更冲突有明确状态',()=>eq(alt.status,409));
    const other=await fetch(origin),otherCookie=other.headers.get('set-cookie').split(';')[0];
    const rsp=await post({op:op.op,kind:'get'},otherCookie);
    test('两个实验会话互不读写',()=>eq(rsp.status,400));
    const otherOpen=await (await post(op,otherCookie)).json();
    test('同样题号在另一会话未作答',()=>eq(otherOpen.receipt,null));
    test('离线构建与当前源码一致',()=>eq(html(true),fs.readFileSync(path.join(__dirname,'../主对话学习实验室.html'),'utf8')));
  }finally{server.closeAllConnections();server.close();}
  record.total=Object.values(record.groups).reduce((a,g)=>a+g.length,0);
  console.log('通过',record.total,'项检查',Object.entries(record.groups).map(([g,cases])=>g+' '+cases.length).join(' / '));
  if(process.argv.includes('--record'))fs.writeFileSync(path.join(__dirname,'行为检查结果.json'),JSON.stringify(record,null,2)+'\n');
}
integration().catch(err=>{console.error(err);process.exitCode=1;});
