/* 主对话学习实验室的本地能力选择。判定依据为可信的当前材料，不运行技能中的代码。 */
(function(g){
'use strict';
// 应用明确允许哪种操作。换一个说明文件无法将读取提升为写入或添加执行器。
const allowed={
  'source.locate':['source','R','source_set'], 'note.capture':['save','W','note_patch'],
  'graph.focus':['map','R','concept_map'], 'tutor.hint':['hint','R','hint'],
  'tutor.explain':['explain','R','explanation'], 'model.explore':['lab','R','simulation'],
  'practice.one':['quiz','A','question_set'], 'attempt.review':['review','R','attempt_evidence'],
  'reading.scope':['lab','R','claim_alignment'],'recall.cloze':['quiz','A','recall_set']
};
function material(doc,edge){
  const need=new Set();
  if(doc&&doc.refs&&(Object.keys(doc.refs).length||doc.custom&&doc.text))need.add('text');
  if(edge&&doc?.edges?.includes(edge)&&edge.refs?.length&&edge.refs.every(k=>
     doc.refs[k]?.scope===doc.key&&doc.refs[k]?.version===doc.version&&doc.refs[k]?.lines?.length)){
    need.add('focus');
    if(doc.custom&&edge.type==='quoted')need.add('verbatim');
    if(!doc.custom&&edge.test?.length&&['bsc','rc','eng'].includes(doc.key))need.add('graded');
    if(!doc.custom&&['bsc','rc'].includes(doc.key))need.add('formula');
    if(!doc.custom&&doc.key==='eng')need.add('passage');
  }
  return need;
}
function createRouter(rows){
  const unique=new Set();
  const index=rows.map(row=>{
    const spec=Object.hasOwn(allowed,row.id)&&allowed[row.id];
    if(!spec||row.version!==1||spec.join('|')!==[row.slot,row.permission,row.result].join('|')
        || !['text','focus','verbatim','graded','formula','passage'].includes(row.need))throw Error('unsupported skill');
    for(const key of [row.id,row.slot+':'+row.need,'phrase:'+row.utterance]){
      if(unique.has(key))throw Error('duplicate skill');unique.add(key);
    }
    return Object.freeze({...row});
  });
  // 单选只能使用可信题。原句材料能做的是自查。更窄的匹配不允许因说明被改动而误选。
  const fits=(r,n)=>n.has(r.need)&&(
    r.id==='practice.one'?n.has('graded'):r.id==='recall.cloze'?n.has('verbatim'):
    r.id==='model.explore'?n.has('formula'):r.id==='reading.scope'?n.has('passage'):
    ['source.locate','attempt.review'].includes(r.id)?n.has('text'):n.has('focus'));
  const available=(doc,edge)=>{const n=material(doc,edge);return index.filter(r=>fits(r,n));};
  function pick(slot,doc,edge){
    return available(doc,edge).find(r=>r.slot===(slot==='read'?'quiz':slot))||null;
  }
  function resolve(slots,doc,edge){
    const selections=[],missing=[];
    for(const name of Array.from(new Set(slots))){
      const s=pick(name,doc,edge);
      if(s)selections.push(s);
      else missing.push(name);
    }
    return {selections,missing};
  }
  const example=(raw,doc,edge)=>available(doc,edge).find(s=>s.utterance===raw.trim().replace(/[。！!]$/,''))||null;
  return Object.freeze({available,pick,resolve,example});
}
g.AlanSkills={createRouter,material};
if(typeof module==='object')module.exports=g.AlanSkills;
})(globalThis);