import {ExamInk,type ExamQuestionData} from './ExamInk';
import {WaveBench,waveTerms} from './WorkspaceMethods';
import {useEffect,useRef,useState} from 'react';
import {jsonBody, type Api} from './CalmApp';
import type {StudySource} from './StudyWorkspace';
import ChatMarkdown from './ChatMarkdown';
import './TimedExam.css';

type Summary = {id:string;topic:string;state:'active'|'expired'|'submitted'|'graded';ends_at:number;minutes:number;server_now?:number};
type Mark = {assisted?:boolean;pending?:boolean;explanation?:string;points:number;max_points:number;feedback:string;criteria:{description:string;points:number;earned:boolean}[]};
type Exam = Summary & {question_data?:ExamQuestionData[];source?:StudySource;revision:number;questions:{prompt:string;points:number}[];answers:string[];
  result?:{total:number;max_points:number;items:Mark[];next_step:string};
  calibration?:{explanation:string;next_step:string;teacher?:{official_result:string}}};

// Offer the calculator only when the question itself states all three values.
// Never borrow constants from a different exercise or substitute sample data.
function waveOf(raw:string){
  const {z0,zl,voltage}=waveTerms(raw);
  if(z0!==undefined&&zl!==undefined&&voltage!==undefined&&z0>=1&&z0<=1000&&zl>=0&&zl<=1000&&Math.abs(voltage)<=50)
    return {kind:'wave' as const,z0,zl,voltage,phase:.74};
}
function plan(topic:string){
  const digits:Record<string,number>={一:1,二:2,两:2,三:3,四:4,五:5,六:6,七:7,八:8,九:9,十:10,十一:11,十二:12};
  const amount=/(\d+|十[一二]?|[一二两三四五六七八九])\s*(?:道|题)/.source;
  const type='(多选|单选|选择|判断|填空|计算|论述|简答|证明)';
  const subject=topic.replace(new RegExp('第\\s*'+amount,'g'),' ');
  const types=[...new Set(subject.match(new RegExp(type,'g'))||[])];
  const parts=[...subject.matchAll(new RegExp(amount+'\\s*'+type+'|'+type+'题?\\s*'+amount,'g'))].map(m=>{
    const n=m[1]||m[4];
    return {name:m[2]||m[3],n:digits[n]||Number(n)}
  });
  const mixed=parts.length>1&&types.every(kind=>parts.some(p=>p.name===kind));
  const count=subject.match(new RegExp(amount))?.[1]||'';
  return {minutes:topic.match(/(\d+)\s*(?:分钟|min)/i)?.[1],
    count:mixed?parts.reduce((sum,p)=>sum+p.n,0):digits[count]||Number(count)||0,
    types:mixed?parts.map(p=>p.name+' '+p.n+' 题'):types}
}
export function TimedExam({request,source,onOpen,onAsk,initialTopic,initialId}:{request:Api;initialId?:string;initialTopic?:string;source?:StudySource;onOpen?:(value:StudySource)=>void;onAsk?:(value:StudySource,text:string)=>void}) {
  const [recent,setRecent] = useState<Summary[]>([]), [exam,setExam] = useState<Exam|null>(null);
  const [warnMissing,setWarnMissing]=useState(false);
  const [inkDrafts,setInkDrafts]=useState<string[]>([]);
  const savingInk=inkDrafts.some(id=>exam?.question_data?.some(data=>data.id===id));
  const [topic,setTopic] = useState(initialTopic?.slice(0,1600)||''), [minutes,setMinutes] = useState(plan(initialTopic||'').minutes||'30'), [teacher,setTeacher] = useState('');
  useEffect(()=>{if(!exam&&initialTopic){setTopic(initialTopic.slice(0,1600));setMinutes(plan(initialTopic).minutes||'30')}},[initialTopic]);
  const [answers,setAnswers] = useState<string[]>([]), [busy,setBusy] = useState(false);
  const [error,setError] = useState(''), [saved,setSaved] = useState(''), [conflict,setConflict] = useState(false);
  const [now,setNow] = useState(()=>Date.now()/1000);
  const clock = useRef({server:Date.now()/1000,origin:performance.now()});
  const current = useRef<Exam|null>(null), draft = useRef<string[]>([]);
  const queue = useRef<Promise<boolean>>(Promise.resolve(true));
  const collision = useRef(false), creation = useRef({key:'',id:''});
  useEffect(()=>{let active=true;request('workspace/exams').then((items:Summary[])=>{if(active)setRecent(items);})
    .catch((e:Error)=>{if(active)setError(e.message);});return()=>{active=false;};},[request,exam?.id,exam?.state]);
  function syncClock(value:Exam) {
    clock.current={server:value.server_now??Date.now()/1000,origin:performance.now()};
    setNow(clock.current.server);
  }
  useEffect(()=>{if(exam?.state!=='active')return;const timer=setInterval(()=>setNow(clock.current.server+(performance.now()-clock.current.origin)/1000),300);return()=>clearInterval(timer);},[exam?.id,exam?.state]);
  function display(value:Exam, restore=false) {
    setWarnMissing(false);current.current=value;setExam(value);setTeacher(value.calibration?.teacher?.official_result || '');
    let local = value.answers;
    const key = 'alan-exam-draft:'+value.id;
    if (restore && value.state==='active') {
      try {
        const copy=JSON.parse(sessionStorage.getItem(key)||'null');
        if(Array.isArray(copy?.answers) && copy.answers.length===value.answers.length) {
          local=copy.answers;
          if(copy.revision!==value.revision && JSON.stringify(local)!==JSON.stringify(value.answers)) {
            collision.current=true;
          }
        }
      } catch { /* A damaged local draft can be recovered from the server. */ }
    } else sessionStorage.removeItem(key);
    setConflict(collision.current);setAnswers(local);draft.current=local;syncClock(value);
    setSaved(local===value.answers?'':'保留了本机草稿');
  }
  function flush() {
    const send=async()=>{
      const original=current.current, values=draft.current;
      if(!original || original.state!=='active')return true;
      if(collision.current)return false;
      if(JSON.stringify(original.answers)===JSON.stringify(values))return true;
      try {
        const next:Exam=await request('workspace/exams/'+original.id+'/draft',jsonBody({answers:values,revision:original.revision},'PUT'));
        if(current.current?.id!==original.id)return true;
        current.current=next;setExam(next);syncClock(next);
        if(draft.current===values) {
          sessionStorage.removeItem('alan-exam-draft:'+original.id);setSaved('草稿已保存');
        } else sessionStorage.setItem('alan-exam-draft:'+next.id,JSON.stringify({answers:draft.current,revision:next.revision}));
        setError('');return true;
      } catch(e) {
        setError((e as Error).message);
        if((e as {status?:number}).status===409){collision.current=true;setConflict(true);}
        return false;
      }
    };
    queue.current=queue.current.then(send,send);return queue.current;
  }
  useEffect(()=>{
    if(!exam || exam.state!=='active' || collision.current || JSON.stringify(answers)===JSON.stringify(exam.answers))return;
    const timer=setTimeout(()=>void flush(),450);return()=>clearTimeout(timer);
  },[answers,exam]);
  async function action(operation:()=>Promise<void>){
    if(busy)return;setBusy(true);setError('');
    try{await operation();}catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  async function open(id:string){
    const value=await request('workspace/exams/'+id);collision.current=false;display(value,true);
  }
  useEffect(()=>{if(initialId)void action(()=>open(initialId));},[initialId]);
  const duration=Number(minutes);
  const validDuration=Number.isInteger(duration)&&duration>=1&&duration<=180;
  const remaining=exam?Math.max(0,Math.ceil(exam.ends_at-now)):0;
  const editing=exam?.state==='active'&&remaining>0;
  async function submit(){
    if(!exam)return;
    if(editing && !await flush())return;
    await queue.current;
    const value=await request('workspace/exams/'+exam.id+'/submit',jsonBody({}));
    collision.current=false;display(value);
  }
  const sealed=useRef('');
  useEffect(()=>{
    if(!exam||!['active','expired'].includes(exam.state)||remaining>0||busy||sealed.current===exam.id)return;
    sealed.current=exam.id;void action(submit)
  },[exam?.id,exam?.state,remaining,busy]);
  const missing=exam?.questions.flatMap((_,i)=>answers[i]?.trim()||exam.question_data?.[i]?.strokes.length?[]:[i+1])||[];
  function answer(i:number,text:string){
    const next=draft.current.slice();next[i]=text;draft.current=next;setAnswers(next);setSaved('草稿待保存');
    sessionStorage.setItem('alan-exam-draft:'+exam!.id,JSON.stringify({revision:current.current!.revision,answers:next}));
  }
  const [format,setFormat]=useState(''),[count,setCount]=useState('')
  const autoPlan=plan(topic)
  const canPickType=!autoPlan.types.length,canPickCount=!autoPlan.count
  const extras=[canPickCount&&count?count+' 道':'',canPickType&&format?format+'题':''].join('')
  const examTopic=topic.trim()+(extras?'，'+extras:'')
  const planned=plan(examTopic)
  const validRequest=validDuration&&!!topic.trim()&&examTopic.length<=1600&&planned.count<=12
  function reviewAnswer(paper:Exam,index:number){
    const text=paper.answers[index];
    if(text?.trim())return text;
    return paper.question_data?.[index]?.strokes?.length?'见原卷手写步骤，待复核':'未作答';
  }
  const marked=exam?.result&&exam.questions.flatMap((q,i)=>{
    const grade=exam.result!.items[i];
    if(grade.points===grade.max_points)return [];
    return ['第 '+(i+1)+' 题\n'+q.prompt+'\n\n我的作答：'+reviewAnswer(exam,i)+'\n\n批改：'+grade.feedback];
  }).join('\n\n');
  async function saveReview(){
    if(!exam?.result||!marked)return;
    const value=await request('workspace/notes',jsonBody({id:crypto.randomUUID(),title:(exam.topic+' · 自测复盘').slice(0,200),
      source:{course_id:exam.source?.course_id},content:marked+'\n\n下一步\n'+exam.result.next_step}));
    onOpen?.({...value.source,note_id:value.id});
  }
  return <section className="timed-exam"> {!exam&&<h2>组卷设置</h2>}
    {error&&<p role="alert">{error}</p>}
    {!exam?<><form onSubmit={e=>{e.preventDefault();if(!validRequest)return;void action(async()=>{
      const key=JSON.stringify([examTopic,duration,source]);
      if(creation.current.key!==key) creation.current={key,id:crypto.randomUUID()};
      const value=await request('workspace/exams',jsonBody({id:creation.current.id,topic:examTopic,minutes:duration,source}));
      creation.current={key:'',id:''};collision.current=false;display(value);
    });}}>
      <label>考什么<input value={topic} maxLength={1600} required onChange={e=>setTopic(e.target.value)} placeholder="例如，一阶电路的时间常数"/></label>
      {source?.asset_id&&<small>默认按第 {source.page||1} 页组卷。可在考查内容写“第 2、6 页”，最多选六页。</small>}
      <div className="exam-options">
       <label>题型{canPickType?<select value={format} onChange={e=>setFormat(e.target.value)}>
        <option value="">自动选择</option>{['单选','多选','填空','判断','计算','简答','证明','论述'].map(name=><option key={name} value={name}>{name}题</option>)}
       </select>:<output>{autoPlan.types.join('、')}</output>}</label>
       <label>题量{canPickCount?<select value={count} onChange={e=>setCount(e.target.value)}>
        <option value="">按时长</option>{Array.from({length:12},(_,i)=><option key={i} value={i+1}>{i+1} 题</option>)}
       </select>:<output>{autoPlan.count} 题</output>}</label>
       <label>时长（分钟）<input type="number" min="1" max="180" required value={minutes} onChange={e=>setMinutes(e.target.value)}/></label>
      </div>
      {examTopic.length>1600&&<p role="alert">请缩短考查内容。</p>}
      {planned.count>12&&<p role="alert">每次最多出 12 题，请调整题量。</p>}
      <p>题量计划 · {planned.count?planned.count+' 题':'按时长组卷'} · {planned.types.join('、')||'按考查内容选型'} · {minutes} 分钟</p>
      <button className="desktop-primary" disabled={busy||!validRequest}>{busy?'正在准备…':'开始考试'}</button>
    </form>{recent.length>0&&<section className="exam-recent" aria-label="最近的考试">
      <h3>最近的考试</h3>
      {recent.map(x=><button key={x.id} disabled={busy} onClick={()=>void action(()=>open(x.id))}>
        <strong>{x.topic}</strong><small>{new Date((x.ends_at-x.minutes*60)*1000).toLocaleString('zh-CN')} · {x.state==='graded'?'查看批改':x.state==='active'?'继续考试':'查看试卷'}</small>
      </button>)}</section>}</>:<>
      <header><h3>{exam.topic}</h3><span>{editing?'剩余 '+Math.floor(remaining/60)+' 分 '+remaining%60+' 秒':exam.result?'已批改':'已封卷'}</span></header>
      <div className="exam-index">{exam.questions.map((_,i)=><button key={i} onClick={()=>document.getElementById('exam-q-'+i)?.scrollIntoView({block:'start'})}>
        {i+1}{missing.includes(i+1)?' 未答':' 已答'}</button>)}</div>
      {exam.questions.map((q,i)=>{
        const data=exam.question_data?.[i],source=data?.source||exam.source,grade=exam.result?.items[i];
        const selected=answers[i]?.split('、')||[];
        return <section key={data?.id||exam.id+'-'+i} id={'exam-q-'+i} className="exam-question">
        <small>第 {i+1} 题 · {q.points} 分</small><ChatMarkdown text={q.prompt}/>
        {data?.options.map((option,j)=>{
          const letter=String.fromCharCode(65+j);
          return <label className="exam-opt" key={letter}>
            <input type={data.multiple?'checkbox':'radio'} checked={selected.includes(letter)} disabled={!editing||busy}
              onChange={e=>answer(i,data.multiple?(e.target.checked?[...selected.filter(Boolean),letter].sort():selected.filter(x=>x!==letter)).join('、'):letter)}/>
            {letter} · {option}</label>
        })}
        {editing?<textarea aria-label={'第 '+(i+1)+' 题答案'} rows={3} maxLength={12000} value={answers[i]||''}
          disabled={busy} onChange={e=>answer(i,e.target.value)}/>:
          <p>你的作答 · {exam.answers[i]||(data?.strokes.length?'见本题手写步骤':'未作答')}</p>}
        {data&&<ExamInk request={request} id={exam.id} data={data} editing={editing}
          pending={(key,dirty)=>setInkDrafts(old=>dirty===old.includes(key)?old:dirty?[...old,key]:old.filter(k=>k!==key))}
          update={next=>{
          setExam(old=>old?.id===exam.id?{...old,question_data:old.question_data?.map(v=>v.id===next.id?next:v)}:old)
        }}/>}
        {grade&&<div><p>{grade.assisted?'受助完成':'独立作答'}{grade.pending?' · 待复核，分数暂定':''}</p>
          {grade.explanation&&<ChatMarkdown text={grade.explanation}/>}
          {source&&onOpen&&<button onClick={()=>onOpen(source)}>回看本题原页</button>}
          {onAsk&&<button onClick={()=>onAsk(source||{},['只讲第 '+(i+1)+' 题',q.prompt,...(data?.options||[]).map((o,j)=>String.fromCharCode(65+j)+' '+o),
            '我的作答：'+reviewAnswer(exam,i),'批改：'+grade.feedback,grade.explanation].filter(Boolean).join('\n'))}>只问这一题</button>}
        </div>}
        {exam.result?.items[i]&&<div><strong>{exam.result.items[i].points} / {exam.result.items[i].max_points} 分</strong>
          <ChatMarkdown text={exam.result.items[i].feedback}/>
          {waveOf(q.prompt)&&<details><summary>用本题的波形验证</summary><WaveBench initialWave={waveOf(q.prompt)!} storageKey={'exam.wave:'+exam.id+':'+(data?.id||i)}/>
            <button onClick={e=>{e.currentTarget.closest('details')!.open=false;document.getElementById('exam-q-'+i)?.scrollIntoView({block:'nearest'})}}>返回第 {i+1} 题</button></details>}
          <details><summary>评分点</summary>{exam.result.items[i].criteria.map((v,j)=><p key={j}>{v.earned?'✓':'○'} {v.description}（{v.points} 分）</p>)}</details></div>}
      </section>})}
      {saved&&editing&&<p role="status">{saved}</p>}
      {savingInk&&editing&&<p role="status">手写步骤待同步</p>}
      {conflict&&editing&&<button disabled={busy} onClick={()=>void action(async()=>{
        if(!confirm('用服务器草稿替换当前编辑区？'))return;
        const latest=await request('workspace/exams/'+exam.id);collision.current=false;display(latest);
      })}>读取服务器草稿</button>}
      {editing&&warnMissing&&missing.length>0&&<div role="status" className="desktop-notice">
        第 {missing.join('、')} 题还没作答。
        <button type="button" onClick={()=>{setWarnMissing(false);document.querySelector<HTMLElement>('.timed-exam [aria-label="第 '+missing[0]+' 题答案"]')?.focus()}}>去补答</button>
        <button type="button" disabled={busy||conflict||savingInk} onClick={()=>void action(submit)}>仍然交卷</button>
      </div>}
      {!exam.result?<button className="desktop-primary" disabled={busy||((conflict||savingInk)&&editing)} onClick={()=>editing&&missing.length?setWarnMissing(true):void action(submit)}>{busy?'正在处理…':editing?'交卷并批改':'批改已封存的作答'}</button>:
        <><h3>{exam.result.total} / {exam.result.max_points} 分</h3><ChatMarkdown text={exam.result.next_step}/>
        <div className="desktop-actions">
          {marked&&onOpen&&<button className="desktop-outline" disabled={busy} onClick={()=>void action(saveReview)}>保存错题到笔记</button>}
          {onAsk&&<button className="desktop-link" onClick={()=>onAsk(exam.source||{},('请帮我复盘这次「'+exam.topic+'」自测。\n'+(marked||exam.result!.next_step)).slice(0,8000))}>带着试卷问阿蓝</button>}
        </div>
        <details><summary>对照老师的批改</summary><label>老师的评分或评语<textarea value={teacher} maxLength={8000} onChange={e=>setTeacher(e.target.value)}/></label>
          <button disabled={busy||!teacher.trim()} onClick={()=>void action(async()=>display(await request('workspace/exams/'+exam.id+'/calibrate',jsonBody({official_result:teacher.trim()}))))}>核对差异</button></details>
        {exam.calibration&&<><ChatMarkdown text={exam.calibration.explanation}/><ChatMarkdown text={exam.calibration.next_step}/></>}</>}
      <button disabled={busy||(editing&&savingInk)} onClick={()=>void action(async()=>{if(editing&&!await flush())return;current.current=null;setExam(null);setSaved('');})}>返回自测列表</button>
    </>}
  </section>;
}
