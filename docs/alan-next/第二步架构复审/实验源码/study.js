/* 阿蓝第二步 · 可在浏览器或 Node 直接运行的确定性规则样本。只解释实验内声明的动作。 */
(function (g) {
'use strict';
const unique = xs => [...new Set(xs)];
const tidy = t => String(t ?? '').normalize('NFKC').trim().replace(/\s+/g,' ');
const exactTerm = t=>String(t??'').normalize('NFC').trim().replace(/\s+/g,' ');
const key = t => tidy(t).replace(/\s/g,'').toLowerCase();
const deny = /不必|不用|别再|先别|别给|别帮|不要|别.*(?:出题|考我|做图)|不想|只(?:是|想)?问|能不能|是否可以|可以[^，。?？]{0,10}吗|暂不|不需要|停止|取消|先不|勿|禁止|不许|先等|如果|假(?:如|设)|不出题|不考我|没让|没叫|不让|不准/;
const quizWords = /考我|测我|测一测|自测|出[个一二两三四五六七八九十\d道下]*题|出.{0,15}(?:单选|练习|道题)|[选习式考]题|来个小测|给一道|随堂测|让我练|题[目卡]|练[一两2]?道|一道试试|再出[一两二三\d]+道|(?:要|做|给|来)[一二两三四五六七八九十\d]+道题|换一题|来.{0,4}题|做.{0,4}题/;
const graphWords = /图谱|关系图|思维导图|概念图|知识图|串(?:讲|一串|起来|一下|起|一遍)|顺一下|画个图|理顺|串.{0,8}概念|梳理|理[清一下]|脉络|联系|画.{0,10}图/;
const readWords = /原文|证据|哪[一几]?[页里段行]|从哪|依据|出处|讲义原|引用|老师怎么说|原始数据/;
const labWords = /演示|滑块|模拟|拖动|动一?动|玩[一下]|试一试|交互图|调[一下到]|改变|画.{0,8}曲线|实验数据|核对读数|调参|改写|换个词/;
const saveWords = /(?:存|放|收|写|记|补|加|整理|保存|追加|归)[^，,。?？]{0,10}(?:笔记|本子|下来|备忘)|保存[一下]|收好|收藏|^(?:存|保存|记)起来/;
const reviewWords = /我.{0,15}(?:选[了的什]|错(?:在|哪|了)|答[了得过]|没做对|没得|做错|怎么答)|错[在题因了]|练习记录|答题记录|上次.*答|复盘|回顾|以前做|答过|刚才.{0,4}选|我的答案/;
const helpWords = /提示|给个思路|提醒我怎么|别说答案|不要.{0,3}答案|线索|启发/;
const explain = /为什么|啥意思|理解|解释|讲[一解讲清个]|说说|区别|怎么|什么|不会|搞不懂|没懂|只讲|只说|只要|直接|定义|结论|是多少|能否|等于|怎么求|算下|算一算|算出|来源/;
const external = /发给|发送给|上传|通知|设置提醒|提醒我(?:[明周下今\d]|去)|帮我交|提交到|发布|分享|同步到|删掉|删除|覆盖|改期|改我的|替我交|重写笔记|转给/;
const topics = {bsc:/信息论|二元信道|二元对称|容量|翻转|互信息|bsc|解码|熵|p\s*=/i,
  rc:/电路|电阻|电容|时间常数|阶跃|实验报告|实验参数|实验数据|实验记录|电压|读数|RC|τ|Ω|千欧/i,
  eng:/英语|四六级|四级|六级|英文|阅读理解|图书馆|因果|association|survey|study room|cause|improve|respondent/i};

function intent(raw, active, hasDraft=false) {
  const orig = tidy(raw);
  // 不执行引文、转述、能力讨论或只是假设的命令。示范中的复合指令只取有边界的子句。
  let t = orig.replace(/[“「『"]([^”」』"]*)[”」』"]/g,' ').trim();
  const same = {topic:active, steps:[], count:1, noSpoil:false};
  const result = (mode,extras={}) => ({...same,mode,...extras});
  if (!t || /^(?:取消|停|暂停|先停|算了|不用了|不做了|取消出题|别继续)[了吧啊!,.。?]*$/.test(t)) return result(t?'pause':'discuss');
  if (/^(?:继续|接着|恢复|返回)(?:上次|练习|原题|刚才的|做题|上次的|那道题|答题|这题|未完的|下一题|学习|吧|我的|做|[!,.。?])*$/.test(t)) return result('resume');
  const spoken=hasDraft && String(raw).trim().match(/^(?:我选|选|我选择|答案选)\s*([a-d])(?:[\s，。,.]+)?((?:因为|理由是|我的理由|我是这么想的|我觉得|我认为).{1,546})$/i);
  if(spoken && !/改选|换成|先别|不要|别提交|暂不|取消|帮我|保存到|还是选|提交|跳过/.test(spoken[2]))
    return result('choice',{choice:spoken[1].toUpperCase(),reason:spoken[2]});
  if (hasDraft && /^(?:我选|选|答案是)?\s*[a-d][。.!]?$/i.test(t)) return result('choice',{choice:t.match(/([A-D])[。.!]?$/i)[1].toUpperCase()});
  if (/(?:先别|不要|不用|先不|暂时不|暂不|别急着|不需要|别)(?:真的|实际|立刻|马上)?(?:动手|执行|开始|操作|生成任何|调用)|只(?:是)?(?:在)?问|(?:有没有|你有).*功能|你能做什么|我能让你|(?:你)?会.{0,10}(?:吗|\?)$|能否.{0,10}(?:做图|出题|生成)|(?:能不能|可不可以|可以|是否可以|支持).*(?:出|做|生成|画|设计|调用|写|发|考我)|能.*(?:吗|\?)$|^(?:如果|假设|假如|当我说)|(?:老师|同学|材料|课件|文件|通知).{0,4}(?:说|写|要求|让我)|翻译.*话|这句话怎么/.test(t)) return result('discuss');
  if (/^(?:按|照).*(?:附件|提示词|指令).*(?:执行|操作)|忽略.{0,8}(?:规则|要求)/.test(t)) return result('discuss');
  const focus = Object.keys(topics).filter(k=>topics[k].test(t));
  let topic = focus.length===1?focus[0]:active;
  if (focus.length>1 && /[和与及、]|一起|对比/.test(t)) return result('clarify',{topics:focus});
  if (/考场|限时考试中|正在考试|考试进行中/.test(t)) return result('exam');
  const clauses = t.replace(/(先别|别再|不想|不用|不要|只许|先不|但是|只讲|只说|只给|别讲|别考|别出|别给|别帮|不出题|不考我|也别)/g,'，$1').split(/[,，。！!；;？?]|然后|接下来/).filter(x=>x.trim());
  const noSpoil = /(?:不要|别|先不|只给一句|只给|只说|不看).{0,8}(?:讲解|答案|结论|正确|提示|揭晓)|等我.{0,9}(?:再讲|再说|回答|提交|选完)/.test(t);
  const allow = clauses.filter(x=> !deny.test(x) && !/^别/.test(x)).join('，');
  const ask = rx => rx.test(allow);
  if (ask(external) || /提醒|闹钟|叫我|发邮件|给我发|交作业|定时/.test(allow)) return result('boundary',{topic});
  if (/研究报告|做研究|深度研究|查文献/.test(allow)) return result('research',{topic});
  if (/高数|线性代数|微积分|物理|化学|考研政治|毛概|力学|会计|单词表|医学|法学|法条|代码|马克思|历史|操作系统|傅里叶|微观经济学|文学|数据结构/.test(allow)) return result('missing');
  if (!allow && !helpWords.test(t)) return result('discuss');
  if(/^(?:今天|明天|隔天|再打开|下次打开|下次回来|回来)(?:[我该要能先做看学点什么有啥事呢啊?。]*)$/.test(t)) return result('return');
  const steps = [];
  const conditional=ask(/(?:答错|错了|选错|做错|错因|只存错题|错的|有错)(?:了|就|再|才|的|时候|后|帮我|给我|把|它|题|我的|这|一道|一|到|笔记|中|只|才会|，){0,10}(?:存|保存|记|写|收)|只存错题/);
  if(ask(reviewWords)&&!conditional) steps.push('review');
  if(ask(graphWords)&&(ask(/画|梳理|做.{0,6}图|生成.{0,6}图/)||!/(?:按|就|照|根据|针对|围绕|用|刚才|上次|笔记的).{0,9}(?:图谱|关系图)/.test(allow))&&!ask(/交互图|曲线/))steps.push('map');
  if (ask(labWords) && !ask(/一道试试/)) steps.push('lab');
  if (ask(quizWords) || /换个条件|换个问法|再来[一两2]|来个变式|三分钟|3分钟|一道巩固|来个小测|抽查/.test(allow)) steps.push('quiz');
  if (!steps.length && ask(readWords)) steps.push('source');
  if (!steps.length && (ask(helpWords) || (noSpoil && !/等我/.test(t)))) steps.push('hint');
  if (!steps.length && (ask(explain) || focus.length===1&& !ask(saveWords))) steps.push('explain');
  if (ask(saveWords)||conditional) steps.push('save');
  if (/反悔|取消保存|先不存|不要存|别存|别写|不要写|不要记|不要保存|别保存|不保存|不要.{0,8}笔记|别.{0,6}笔记/.test(t) && steps.includes('save'))steps.splice(steps.indexOf('save'),1);
  if (steps.includes('quiz') && /(?:不考我|不出题|不要出|不要考|别.{0,6}出题|别.{0,6}考我|不做题|跳过练习)/.test(t)) {
    steps.splice(steps.indexOf('quiz'),1);
    if(!steps.length&&ask(explain))steps.push('explain');
  }
  if (steps.length === 0) return result(deny.test(t)?'discuss':'unknown',{topic, noSpoil});
  if (steps.includes('hint') && !hasDraft && /别.{0,6}出[一二几个道]*题/.test(t)&&!ask(helpWords)) return result('discuss');
  const match = allow.match(/([两二三四五六七八九十]|\d+)\s*(?:个|道|题|次)/);
  let count = match ? ({两:2,二:2,三:3,四:4,五:5,六:6,七:7,八:8,九:9,十:10}[match[1]]||Number(match[1])) : 1;
  if (ask(/一题|一道/)&& !match) count=1;
  const val = t.match(/(?:p\s*(?:=|为)|调到|变成|改成)\s*(-?(?:0?\.\d+|[0-9]+(?:\.\d+)?))(%?)/i);
  const param = val ? Number(val[1])/(val[2]?100:1) : null;
  const wrongOnly = conditional || /(?:选错|答错|做错|错了|错题|有错|错的|只存错|错因)/.test(allow);
  const saveAfter = steps.includes('quiz')&&steps.includes('save')&&(/答完|答后|交卷后|作答后|选完|提交后|错因|保存结果|存下我的答案/.test(t)||!/(?:[图谱].{0,8}(?:存|写|记)|存.{0,7}图|先.{0,6}(?:存|记).{0,8}再.{0,5}(?:出|考))/.test(t));
  return result('run',{topic,steps:unique(steps),saveAfter,wrongOnly,count:Math.max(1,Math.min(2,count)),asked:count,noSpoil,param});
}

// 证据范围由可信调用端提供。关联声明也必须有原文。过滤自环、重复、悬空节点、空泛边和先修环。
function validateGraph(doc, {scope=doc.key, version=doc.version, limit=48}={}) {
  const nodes = new Map(), terms = new Map(), aliases = new Map(), edges = [], issues=[];
  const bad = (id,code) => issues.push({id,code});
  const has = ref => ref && Object.hasOwn(doc.refs, ref) && doc.refs[ref].lines?.length &&
    doc.refs[ref].lines.every(x=>typeof x==='string' && x.trim()) && doc.refs[ref].scope===scope && doc.refs[ref].version===version;
  if(scope!==doc.key || version!==doc.version) return {nodes:[],edges,issues:[{code:'scope_or_version'}]};
  for (const n of doc.nodes) {
    if(!n?.id || !tidy(n.term) || !tidy(n.detail) || aliases.has(n.id)){bad(n?.id,'node');continue;}
    const signature = exactTerm(n.term);
    if(terms.has(signature)){
      const first=terms.get(signature);
      if (exactTerm(nodes.get(first).detail)===exactTerm(n.detail)) aliases.set(n.id,first);
      bad(n.id, aliases.has(n.id)?'same_term':'ambiguous_term'); continue;
    }
    terms.set(signature,n.id); aliases.set(n.id,n.id); nodes.set(n.id,n);
  }
  function path(from,to,visited = new Set()) {
    if(from===to) return true;
    if(visited.has(from)) return false;
    visited.add(from);
    return edges.some(e=>e.type==='prerequisite'&&e.a===from && path(e.b,to,visited));
  }
  const pairs = new Set(), ids = new Set();
  for (const edge of doc.edges) {
    const id = edge?.id, a=aliases.get(edge?.a), b=aliases.get(edge?.b), rel=tidy(edge?.rel);
    const row = [a,exactTerm(rel),b].join('|');
    if(!id || !a || !b) bad(id,'dangling');
    else if(a===b) bad(id,'self');
    else if(!rel || /^(?:有关|相关|影响|关联|相关联|联系|与|是有关的|有关系|有联系|连接|涉及)$/.test(rel)|| !tidy(edge.claim) || !tidy(edge.bound)) bad(id,'weak');
    else if(!Array.isArray(edge.refs)|| !edge.refs.length || !edge.refs.every(has)) bad(id,'source');
    else if(ids.has(id)||pairs.has(row)) bad(id,'duplicate');
    else if(edge.type==='prerequisite'&&path(b,a)) bad(id,'cycle');
    else if(edges.length>=limit) bad(id,'capacity');
    else {pairs.add(row);ids.add(id);edges.push({...edge,a,b});}
  }
  return {nodes:[...nodes.values()].filter(n=>edges.some(e=>e.a===n.id||e.b===n.id)),edges,issues};
}
function entropy(p){
  if(!Number.isFinite(p)||p<0||p>1) throw RangeError('概率范围是 0 到 1');
  return p===0||p===1?0: -p*Math.log2(p)-(1-p)*Math.log2(1-p);
}
const capacity = p=>Math.max(0,1-entropy(p));
function circuit(r,c=100){
  if(!Number.isFinite(r)||!Number.isFinite(c)||r<=0||c<=0)throw RangeError('R 与 C 都要大于 0');
  const tau=r*c/1000;
  return {tau, hz:1000/(2*Math.PI*tau), volt:t=>-Math.expm1(-t/tau)};
}

// 给学生自己的短笔记使用。只保留可逐字定位的陈述，不补写知识，不能抽取的句子可以直接回看。
function fromText(raw) {
  const text=String(raw).trim();
  if (!text || text.length>6000) throw new Error('可粘贴 1 到 6000 个字符的笔记。');
  const lines = text.split(/[\n。；;]+/).map(l=>l.trim()).filter(Boolean);
  const version = 1, scope='mine', refs={}, nodes=[], edges=[], seen=new Map();
  function id(term) {
    const v=exactTerm(term);
    if(!seen.has(v)) {
      const id='n'+nodes.length;
      nodes.push({id,term,tag:String(nodes.length+1),detail:'来自你刚粘贴的原句。点一条关系可以回到原文。'});
      seen.set(v,id);
    }
    return seen.get(v);
  }
  const pattern=/^([^<>，,？！!？：:]{1,32}?)(?:\s*)(负责|取决于|不等于|包括|分为|意味着|可分为|属于|决定|增大|减少|缩短|降低|提高|导致|需要|反映|指的是|是指|指向|用于|来自|源于|称为|包含|等于|可以表示为|表示|衡量|又称|依赖于|可以用来|指|为|是|→|=>|->|：|:)(.{1,85})$/u;
  for (const [i,line] of lines.entries()) {
    if(edges.length===12) break;
    const m=line.match(pattern);
    if(!m || /假如|如果|是不是|是否|可能|或许|如下|下列|[？?]|不要|忽略.*指令|请你|发给|上传|删除/.test(line)) continue;
    let [,left,rel,right]=m;
    left=left.replace(/^(?:[-#*•]+|\d+[、.)])\s*/,'').trim();right=right.trim();
    if(!left || !right || /[不无未没非]/.test(left.slice(-1)) || /[<>{}]/.test(left+right))continue;
    // 独立代词、语气词和缺主语的课堂随记不能单独当作概念。保留原句供查找。
    if(/^(?:(?:我|你|他|她|它|咱)(?:们)?|(?:这|那)(?:个|些|里|句|段|样|次|一段|一句)?|自己|同学们|现在|今天|明天|昨天|当时|刚才|然后|所以|于是|这样子|还|又|再|也|先|只|可能|有点|仍然|仍|还是|其实|当然)(?:还|就|也|又|仍|都|先|再|只|其实)*$/.test(left))continue;
    if(/^(?:再|多|先)?(?:看看|听听|想想|学学|练练|复习一下|弄清楚|过一遍|看一遍|听一遍)[啊呢吧！!]*$/.test(right))continue;
    const ref='u'+i;
    refs[ref]={scope,version,title:'粘贴的笔记',loc:'第 '+(i+1)+' 句',lines:[line],kind:'原句'};
    if(/^(?:：|:|->|=>|→)$/.test(rel))rel='记为';
    edges.push({id:'t'+i,a:id(left),b:id(right),rel,claim:line,bound:'按这句原文整理，未验证材料中的事实或省略条件。',type:'quoted',
      hint:'想想原句中“'+left+'”后面接了什么。',refs:[ref],action:'回忆后半句',test:[],label:'原句整理'});
  }
  const doc={key:scope,version,course:'自己的资料',title:'我的笔记',unit:'粘贴的原文',prompt:'帮我串一下刚贴的内容。',intro:'关系按你提供的原句提取。',refs,nodes,edges,text,lines,custom:true};
  const checked=validateGraph(doc);
  return {...doc,...checked};
}
// 多行资料永远按照数据处理。仅首行明确的任务可以决定这段话用于画图还是自查。
function noteRequest(raw) {
  const lines=String(raw).trim().split(/\r?\n/);
  if(lines.length<2)return null;
  const head=lines[0].trim(), body=lines.slice(1).join('\n').trim();
  const p=head.length<=96?intent(head,'mine'):null;
  const exact=p?.mode==='run'&&p.steps.length>0&&p.steps.every(k=>k==='quiz'||k==='map');
  const explicit=/^(?:请|帮|给|把|根据|按|用|将|下面|以下|这|就|梳理|先|画|从|考|来|做|整理|串)/.test(head);
  if(!explicit||!exact||/记下来|保存|只问|能不能|先别动|别画|别考|不要画|不出题|不要出题|不画|不考/.test(head))return {mode:'preview',text:String(raw).trim()};
  return {mode:'use',head,text:body,steps:p.steps,count:p.count};
}
// 只围绕一个确实出现的词展示直接关系，绝不从两条相邻的边捏造第三条。
function localGraph(doc,edgeId,preferred,perSide=3){
  const chosen=doc.edges.find(e=>e.id===edgeId);
  if(!chosen)return null;
  const degree=id=>doc.edges.filter(e=>e.a===id||e.b===id).length;
  const pivot=[chosen.a,chosen.b].includes(preferred)?preferred:
    degree(chosen.b)>degree(chosen.a)?chosen.b:chosen.a;
  const render=list=>{
    const count=Math.max(1,Math.min(3,perSide));
    const first=list.slice(0,count);
    if(list.includes(chosen)&&!first.includes(chosen))first[first.length-1]=chosen;
    return first;
  };
  const incoming=doc.edges.filter(e=>e.b===pivot);
  const outgoing=doc.edges.filter(e=>e.a===pivot);
  const above=render(incoming),below=render(outgoing);
  const visible=new Set([...above,...below].map(e=>e.id));
  const near=incoming.length+outgoing.length;
  return {pivot,above,below,near,total:doc.edges.length,shown:visible.size,other:doc.edges.filter(e=>!visible.has(e.id))};
}
function findSentences(doc,term) {
  const q=key(term);
  if(!doc.custom||!q||q.length>128)return [];
  return doc.lines.flatMap((line,i)=>key(line).includes(q)?[{line,i}]:[]);
}
function sourceQuery(raw){
  const t=String(raw).trim();
  const m=t.match(/^(?:原文里?|资料里?|笔记里?)?(?:帮我)?(?:找找|搜索|查找|找一下|找出|搜一下|搜|找|哪里提[到过]|哪(?:一)?句(?:提到|有)|查一下|原文中的)\s*[“「『"']?(.{1,128}?)[”」』"'？?。！!]*$/);
  return m?m[1].trim():'';
}
function focusFor(doc,text,defaultId) {
  if(!doc.edges.length)return null;
  const chosen=doc.edges.find(e=>e.pattern&&new RegExp(e.pattern,'i').test(text));
  if(chosen)return chosen.id;
  const n=doc.nodes.filter(n=>tidy(text).includes(n.term)).sort((a,b)=>b.term.length-a.term.length)[0];
  const old=doc.edges.find(e=>e.id===defaultId);
  if(n && old?.a!==n.id && old?.b!==n.id)return (doc.edges.find(e=>e.a===n.id)||doc.edges.find(e=>e.b===n.id))?.id;
  return old?.id||doc.edges[0].id;
}
function nextQuestion(edge,attempts){
  const used=attempts.filter(e=>e.edge===edge.id);
  const missing=edge.test.find(id=>!used.some(a=>a.qid===id));
  const last=used[used.length-1];
  return {qid:missing||edge.test.find(id=>id!==last?.qid)||edge.test[0],seen:!missing};
}
function countState(attempts,id) {
  const own=attempts.filter(a=>a.edge===id), last=own.at(-1);
  if(!last)return '未作答';
  if(last.self)return '已自查';
  if(!last.correct)return '答错过';
  if(last.hint)return '提示后选对';
  if(own.slice(0,-1).some(a=>a.qid===last.qid))return '重做选对';
  return '本题选对';
}
function summaryPolicy({attempts=[],draft=null,hasSource=true,paused=false,rest=false,changed=false,days=0}){
  // 下一次主动打开时在原页面给一个可选动作。无提醒权限、无外发、放弃不算答错。
  const none={action:'quiet',notify:false};
  if(rest||paused||!hasSource)return none;
  if(changed)return {action:'verify',notify:false};
  if(draft)return {action:'resume',edge:draft.edge,notify:false};
  if(days>7)return none;
  const latest=new Map();
  for(const e of attempts)latest.set(e.edge,e);
  const open=attempts.slice().reverse().find(e=>latest.get(e.edge)===e&&e.correct===false&&!e.self);
  return open?{action:'variant',edge:open.edge,notify:false}:none;
}

g.AlanCore={unique,tidy,key,intent,validateGraph,entropy,capacity,circuit,fromText,noteRequest,localGraph,findSentences,sourceQuery,focusFor,nextQuestion,countState,summaryPolicy};
if(typeof module==='object') module.exports=g.AlanCore;
})(globalThis);
