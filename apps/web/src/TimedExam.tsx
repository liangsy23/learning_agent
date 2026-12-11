import {useEffect,useRef,useState} from 'react';
import {jsonBody, type Api} from './CalmApp';
import type {StudySource} from './StudyWorkspace';
import ChatMarkdown from './ChatMarkdown';
import './TimedExam.css';

type Summary = {id:string;topic:string;state:'active'|'expired'|'submitted'|'graded';ends_at:number;minutes:number;server_now?:number};
type Mark = {points:number;max_points:number;feedback:string;criteria:{description:string;points:number;earned:boolean}[]};
type Exam = Summary & {source?:StudySource;revision:number;questions:{prompt:string;points:number}[];answers:string[];
  result?:{total:number;max_points:number;items:Mark[];next_step:string};
  calibration?:{explanation:string;next_step:string;teacher?:{official_result:string}}};

export function TimedExam({request,source,onOpen,onAsk}:{request:Api;source?:StudySource;onOpen?:(value:StudySource)=>void;onAsk?:(value:StudySource,text:string)=>void}) {
  const [recent,setRecent] = useState<Summary[]>([]), [exam,setExam] = useState<Exam|null>(null);
  const [topic,setTopic] = useState(''), [minutes,setMinutes] = useState('30'), [teacher,setTeacher] = useState('');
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
    current.current=value;setExam(value);setTeacher(value.calibration?.teacher?.official_result || '');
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
  const marked=exam?.result&&exam.questions.flatMap((q,i)=>{
    const grade=exam.result!.items[i];
    if(grade.points===grade.max_points)return [];
    return ['第 '+(i+1)+' 题\n'+q.prompt+'\n\n我的作答：'+(exam.answers[i]||'未作答')+'\n\n批改：'+grade.feedback];
  }).join('\n\n');
  async function saveReview(){
    if(!exam?.result||!marked)return;
    const value=await request('workspace/notes',jsonBody({id:crypto.randomUUID(),title:(exam.topic+' · 自测复盘').slice(0,200),
      source:{course_id:exam.source?.course_id},content:marked+'\n\n下一步\n'+exam.result.next_step}));
    onOpen?.({...value.source,note_id:value.id});
  }
  return <section className="timed-exam"><h2>限时自测</h2>
    {error&&<p role="alert">{error}</p>}
    {!exam?<><form onSubmit={e=>{e.preventDefault();if(!validDuration||!topic.trim())return;void action(async()=>{
      const key=JSON.stringify([topic.trim(),duration,source]);
      if(creation.current.key!==key) creation.current={key,id:crypto.randomUUID()};
      const value=await request('workspace/exams',jsonBody({id:creation.current.id,topic:topic.trim(),minutes:duration,source}));
      creation.current={key:'',id:''};collision.current=false;display(value);
    });}}>
      <label>考什么<input value={topic} maxLength={1600} required onChange={e=>setTopic(e.target.value)} placeholder="例如，一阶电路的时间常数"/></label>
      <label>时长（分钟）<input type="number" min="1" max="180" required value={minutes} onChange={e=>setMinutes(e.target.value)}/></label>
      <button className="desktop-primary" disabled={busy||!topic.trim()||!validDuration}>{busy?'正在准备…':'开始自测'}</button>
    </form>{recent.length>0&&<section className="exam-recent" aria-label="最近的自测">
      <h3>最近的自测</h3>
      {recent.map(x=><button key={x.id} disabled={busy} onClick={()=>void action(()=>open(x.id))}>
        <strong>{x.topic}</strong><small>{new Date((x.ends_at-x.minutes*60)*1000).toLocaleString('zh-CN')} · {x.state==='graded'?'查看批改':x.state==='active'?'继续自测':'查看试卷'}</small>
      </button>)}</section>}</>:<>
      <header><h3>{exam.topic}</h3><span>{editing?'剩余 '+Math.floor(remaining/60)+' 分 '+remaining%60+' 秒':exam.result?'已批改':'已封卷'}</span></header>
      {exam.questions.map((q,i)=><section key={i} className="exam-question">
        <small>第 {i+1} 题 · {q.points} 分</small><ChatMarkdown text={q.prompt}/>
        {editing?<textarea aria-label={'第 '+(i+1)+' 题答案'} rows={3} maxLength={12000} value={answers[i]||''}
          disabled={busy} onChange={e=>{const next=draft.current.slice();next[i]=e.target.value;draft.current=next;setAnswers(next);setSaved('草稿待保存');
            sessionStorage.setItem('alan-exam-draft:'+exam.id,JSON.stringify({revision:current.current!.revision,answers:next}));}}/>:
          <p>你的作答 · {exam.answers[i]||'未作答'}</p>}
        {exam.result?.items[i]&&<div><strong>{exam.result.items[i].points} / {exam.result.items[i].max_points} 分</strong>
          <ChatMarkdown text={exam.result.items[i].feedback}/>
          <details><summary>评分点</summary>{exam.result.items[i].criteria.map((v,j)=><p key={j}>{v.earned?'✓':'○'} {v.description}（{v.points} 分）</p>)}</details></div>}
      </section>)}
      {saved&&editing&&<p role="status">{saved}</p>}
      {conflict&&editing&&<button disabled={busy} onClick={()=>void action(async()=>{
        if(!confirm('用服务器草稿替换当前编辑区？'))return;
        const latest=await request('workspace/exams/'+exam.id);collision.current=false;display(latest);
      })}>读取服务器草稿</button>}
      {!exam.result?<button className="desktop-primary" disabled={busy||(conflict&&editing)} onClick={()=>void action(submit)}>{busy?'正在处理…':editing?'交卷并批改':'批改已封存的作答'}</button>:
        <><h3>{exam.result.total} / {exam.result.max_points} 分</h3><ChatMarkdown text={exam.result.next_step}/>
        <div className="desktop-actions">
          {marked&&onOpen&&<button className="desktop-outline" disabled={busy} onClick={()=>void action(saveReview)}>保存错题到笔记</button>}
          {onAsk&&<button className="desktop-link" onClick={()=>onAsk(exam.source||{},('请帮我复盘这次「'+exam.topic+'」自测。\n'+(marked||exam.result!.next_step)).slice(0,8000))}>带着试卷问阿蓝</button>}
        </div>
        <details><summary>对照老师的批改</summary><label>老师的评分或评语<textarea value={teacher} maxLength={8000} onChange={e=>setTeacher(e.target.value)}/></label>
          <button disabled={busy||!teacher.trim()} onClick={()=>void action(async()=>display(await request('workspace/exams/'+exam.id+'/calibrate',jsonBody({official_result:teacher.trim()}))))}>核对差异</button></details>
        {exam.calibration&&<><ChatMarkdown text={exam.calibration.explanation}/><ChatMarkdown text={exam.calibration.next_step}/></>}</>}
      <button disabled={busy} onClick={()=>void action(async()=>{if(editing&&(!window.confirm('返回列表后，倒计时会继续。现在返回吗？')||!await flush()))return;current.current=null;setExam(null);setSaved('');})}>返回自测列表</button>
    </>}
  </section>;
}
