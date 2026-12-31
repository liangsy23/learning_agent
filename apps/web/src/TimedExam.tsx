import {ExamInk,type ExamQuestionData} from './ExamInk';
import {WaveBench,waveTerms} from './WorkspaceMethods';
import {useEffect,useRef,useState} from 'react';
import {jsonBody, type Api} from './CalmApp';
import type {ActiveContext} from './Assistant';
import type {StudySource} from './StudyWorkspace';
import {ExamMarkdown} from './ExamMarkdown';
import './TimedExam.css';

type Summary = {id:string;topic:string;title?:string;mode?:'independent'|'legacy'|'practice';parent?:{id:string;index:number};question_count?:number;state:'practice'|'ready'|'active'|'expired'|'submitted'|'graded';ends_at:number;minutes:number;server_now?:number};
type Mark = {correct_answer?:string;assisted?:boolean;pending?:boolean;explanation?:string;points:number;max_points:number;feedback:string;criteria:{description:string;points:number;earned:boolean}[]};
type Exam = Summary & {timed_out?:boolean|null;question_data?:ExamQuestionData[];source?:StudySource;revision:number;questions:{prompt:string;points:number}[];answers:string[];
  result?:{total:number;max_points:number;items:Mark[];next_step:string};
  calibration?:{explanation:string;next_step:string;teacher?:{official_result:string}}};

// Offer the calculator only when the question itself states all three values.
// Never borrow constants from a different exercise or substitute sample data.
function waveOf(raw:string){
  const {z0,zl,voltage}=waveTerms(raw);
  if(z0!==undefined&&zl!==undefined&&voltage!==undefined&&z0>=1&&z0<=1000&&zl>=0&&zl<=1000&&Math.abs(voltage)<=50)
    return {kind:'wave' as const,z0,zl,voltage,phase:.74};
}
export function TimedExam({request,source,onOpen,onAsk,initialTopic,initialId,onPlan}:{onPlan?:(source?:StudySource,topic?:string)=>void;request:Api;initialId?:string;initialTopic?:string;source?:StudySource;onOpen?:(value:StudySource)=>void;onAsk?:(value:NonNullable<ActiveContext["review"]>)=>void}) {
  const [recent,setRecent] = useState<Summary[]>([]), [exam,setExam] = useState<Exam|null>(null);
  const [confirming,confirmSubmit]=useState(false), [discard,confirmDiscard]=useState(false);
  const [position,selectQuestion]=useState(0);
  useEffect(()=>{
    if(exam)sessionStorage.setItem('alan-exam-position:'+exam.id,String(position));
  },[position,exam?.id]);
  const retryId=useRef(new Map<string,string>());
  const [making,preparing]=useState(false);
  const heading=useRef<HTMLDivElement>(null);
  function jump(index:number){
    selectQuestion(index);confirmSubmit(false);
    requestAnimationFrame(()=>{
      const host=heading.current?.closest('.desktop-surface');
      if(host)host.scrollTop=0;
      heading.current?.querySelector<HTMLElement>('[aria-current="step"]')?.scrollIntoView({block:'nearest',inline:'nearest'});
    })
  }
  const isWriting=(value:Summary)=>value.state==='active'||value.state==='practice';

  const [inkDrafts,setInkDrafts]=useState<string[]>([]);
  const savingInk=inkDrafts.some(id=>exam?.question_data?.some(data=>data.id===id));
  const [teacher,setTeacher]=useState('');
  const [pending,setPending]=useState<Summary>();
  const [answers,setAnswers] = useState<string[]>([]), [busy,setBusy] = useState(false);
  const [error,setError] = useState(''), [saved,setSaved] = useState(''), [conflict,setConflict] = useState(false);
  const [now,setNow] = useState(()=>Date.now()/1000);
  const clock = useRef({server:Date.now()/1000,origin:performance.now()});
  const current = useRef<Exam|null>(null), draft = useRef<string[]>([]);
  const queue = useRef<Promise<boolean>>(Promise.resolve(true));
  const collision = useRef(false);
  useEffect(()=>{let active=true;request('workspace/exams').then((items:Summary[])=>{if(active)setRecent(items);})
    .catch((e:Error)=>{if(active)setError(e.message);});return()=>{active=false;};},[request,exam?.id,exam?.state]);
  function syncClock(value:Exam) {
    clock.current={server:value.server_now??Date.now()/1000,origin:performance.now()};
    setNow(clock.current.server);
  }
  useEffect(()=>{if(exam?.state!=='active')return;const timer=setInterval(()=>setNow(clock.current.server+(performance.now()-clock.current.origin)/1000),300);return()=>clearInterval(timer);},[exam?.id,exam?.state]);
  function display(value:Exam, restore=false) {
    if(current.current?.id!==value.id){
      const saved=Number(sessionStorage.getItem('alan-exam-position:'+value.id));
      jump(Number.isInteger(saved)&&saved>=0&&saved<value.questions.length?saved:0);
    } else if(!current.current?.result&&value.result){
      const first=value.result.items.findIndex(mark=>mark.pending||mark.points<mark.max_points);
      jump(Math.max(0,first));
    }
    confirmSubmit(false);confirmDiscard(false);current.current=value;setExam(value);setTeacher(value.calibration?.teacher?.official_result || '');
    let local = value.answers;
    const key = 'alan-exam-draft:'+value.id;
    if (restore && isWriting(value)) {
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
      if(!original || !isWriting(original))return true;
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
    if(!exam || !isWriting(exam) || collision.current || JSON.stringify(answers)===JSON.stringify(exam.answers))return;
    const timer=setTimeout(()=>void flush(),450);return()=>clearTimeout(timer);
  },[answers,exam]);
  async function action(operation:()=>Promise<void>){
    if(busy)return;setBusy(true);setError('');
    try{await operation();}catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  async function open(id:string){
    const value=await request('workspace/exams/'+id);
    if(value.state==='ready'){setPending(value);return}
    setPending(undefined);collision.current=false;display(value,true);
  }
  useEffect(()=>{if(initialId)void action(()=>open(initialId));},[initialId]);
  const remaining=exam?Math.max(0,Math.ceil(exam.ends_at-now)):0;
  const editing=exam?.state==='practice'||(exam?.state==='active'&&remaining>0);
  const practice=exam?.mode==='practice';
  async function retryQuestion(qid:string) {
    if(!exam?.result)return;
    const path='workspace/exams/'+exam.id+'/questions/'+qid+'/practice';
    const id=retryId.current.get(path)||crypto.randomUUID();
    retryId.current.set(path,id);preparing(true);
    try {
      const exercise=await request(path,jsonBody({id}));
      retryId.current.delete(path);
      collision.current=false;display(exercise,true);
    } finally {preparing(false)}
  }
  async function parentQuestion(){
    if(!exam?.parent)return;
    const parent=exam.parent;
    if(editing&&!await flush())return;
    await open(parent.id);
    jump(parent.index);
  }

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
  const missing=exam?.questions.flatMap((_,i)=>answers[i]?.trim()||exam.question_data?.[i]?.strokes?.length?[]:[i+1])||[];
  function answer(i:number,text:string){
    const next=draft.current.slice();next[i]=text;draft.current=next;setAnswers(next);setSaved('草稿待保存');
    sessionStorage.setItem('alan-exam-draft:'+exam!.id,JSON.stringify({revision:current.current!.revision,answers:next}));
  }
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
    const value=await request('workspace/notes',jsonBody({id:crypto.randomUUID(),title:((exam.title||exam.topic)+' · 自测复盘').slice(0,200),
      source:{course_id:exam.source?.course_id},content:marked+'\n\n下一步\n'+exam.result.next_step}));
    onOpen?.({...value.source,note_id:value.id});
  }
  const provisional=exam?.result?.items.some(g=>g.pending);
  const total=exam?.questions.length||0;
  const assisted=exam?.result?.items.filter(mark=>mark.assisted).length||0;
  const atEnd=position===total-1;
  const result=exam?.result;
  // The deadline being in the past does not prove the student timed out.
  const timedOut=exam?.timed_out===true;
  function status(i:number){
    const grade=result?.items[i];
    if(grade?.pending)return '待复核';
    if(missing.includes(i+1))return !grade?'未答':timedOut?'超时未作答':'未作答';
    if(!grade)return '已答';
    return grade.points===grade.max_points?'正确':grade.points?'部分得分':'已作答，未得分';
  }
  const assessment=exam?.mode==='independent';
  const goList=()=>void action(async()=>{
    if(editing&&!await flush())return;
    current.current=null;setExam(null);setSaved('');confirmSubmit(false);
  });
  return <section className="timed-exam">
    {error&&<p role="alert">{error}</p>}
    {pending?<div className="exam-recent">
      <h3>{pending.title||pending.topic}</h3><p>{pending.question_count} 题 · {pending.minutes} 分钟，开始后计时。</p>
      <button className="desktop-primary" disabled={busy} onClick={()=>void action(async()=>{
        const paper=await request('workspace/exams/'+pending.id+'/start',jsonBody({}))
        setPending(undefined);display(paper,true)
      })}>开始考试</button>
      <button disabled={busy} onClick={()=>setPending(undefined)}>返回试卷列表</button>
    </div>:!exam?<section className="exam-recent" aria-label="最近的考试">
      {onPlan&&<button className="desktop-primary" onClick={()=>onPlan(source,initialTopic)}>请阿蓝组卷</button>}
      {!recent.length&&busy&&<p>正在读取试卷…</p>}
      {recent.map(x=><button key={x.id} disabled={busy} onClick={()=>void action(()=>open(x.id))}>
        <strong>{x.title||x.topic}</strong><small>{x.mode==='practice'?'不限时':x.minutes+' 分钟'} · {x.state==='ready'?'待开始':x.state==='graded'?'查看批改':x.state==='practice'?'继续练习':x.state==='active'?'继续考试':'查看试卷'}</small>
      </button>)}</section>:<>
      <div className="exam-title">
        <h2>{exam.title||exam.topic}</h2>
        {(!result||total>1)&&<div className="exam-meta">{practice?'错题复练 · 不限时':assisted?assisted+' 题用过帮助':assessment?'独立作答':'自测'}
          {provisional?' · 有题目待复核':''}{editing&&assessment?' · 离开后继续计时':''}</div>}
      </div>
      <div className={'exam-index'+(total===1?' is-single':'')} ref={heading}>
        <div>
          <strong>{result?(provisional?'暂定 ':'得分 ')+result.total+' / '+result.max_points:
            !editing?'已封卷':practice?'练习中':'剩余 '+Math.floor(remaining/60)+':'+String(remaining%60).padStart(2,'0')}</strong>
          {result?<small className="exam-outcome" data-blank={missing.includes(position+1)}>
            {total>1?'第 '+(position+1)+' 题 · ':''}{status(position)}
          </small>:<small>{savingInk?'手写同步中':saved||'已答 '+(total-missing.length)+' / '+total}</small>}
        </div>
        {total>1&&<nav aria-label="跳到题目">{exam.questions.map((_,i)=>{
          const state=status(i);
          return <button key={i} type="button" aria-label={i+1+' '+state} title={'第 '+(i+1)+' 题 · '+state}
              aria-current={position===i?'step':undefined} data-status={state} onClick={()=>jump(i)}>{i+1}</button>
        })}</nav>}
      </div>
      {exam.questions.map((q,i)=>{
        const data=exam.question_data?.[i],origin=data?.source||exam.source,grade=result?.items[i];
        const selected=answers[i]?.split('、')||[];
        return <section key={data?.id||exam.id+'-'+i} id={'exam-q-'+i} className="exam-question" hidden={position!==i}>
          {(!grade||total>1)&&<small>第 {i+1} 题 · {data?.options.length?(data.multiple?'多选 · ':'单选 · '):''}{grade?grade.points+' / ':''}{q.points} 分</small>}
          <div className="exam-prompt"><ExamMarkdown text={q.prompt}/></div>
          {data?.options.map((option,j)=>{
            const letter=String.fromCharCode(65+j);
            return <label className="exam-opt" key={letter}>
              <input type={data.multiple?'checkbox':'radio'} name={data.id} checked={selected.includes(letter)} disabled={!editing||busy}
                onChange={e=>answer(i,data.multiple?(e.target.checked?[...selected.filter(Boolean),letter].sort():selected.filter(x=>x!==letter)).join('、'):letter)}/>
              <span>{letter}</span><ExamMarkdown text={option}/></label>
          })}
          {editing&&!data?.options.length&&<textarea aria-label={'第 '+(i+1)+' 题答案'} placeholder="填写你的答案" rows={3} maxLength={12000}
            value={answers[i]||''} disabled={busy} onChange={e=>answer(i,e.target.value)}/>}
          {!editing&&<div className="exam-comparison">
            <div><small>你的作答{grade?.assisted?' · 用过帮助':grade&&!missing.includes(i+1)?' · 独立作答':''}</small><ExamMarkdown text={reviewAnswer(exam,i)}/></div>
            {grade?.correct_answer&&<div><small>参考答案</small><ExamMarkdown text={grade.correct_answer}/></div>}
          </div>}
          {data&&<ExamInk request={request} id={exam.id} data={data} editing={editing} allowHelp={!assessment}
            pending={(key,dirty)=>setInkDrafts(old=>dirty===old.includes(key)?old:dirty?[...old,key]:old.filter(k=>k!==key))}
            update={next=>{
              const old=current.current;
              if(old?.id!==exam.id)return;
              const latest={...old,question_data:old.question_data?.map(v=>v.id===next.id?next:v)};
              current.current=latest;setExam(latest)
            }}/>}
          {grade&&<section className="exam-feedback">
            {grade.pending&&<p>这道题需要复核，分数暂定。</p>}
            {!(missing.includes(i+1)&&/^未作答[。.]?$/.test(grade.feedback.trim()))&&<ExamMarkdown text={grade.feedback}/>}
            <div className="exam-review-actions">
              {origin&&onOpen&&<button onClick={()=>onOpen(origin)}>{origin.asset_id&&origin.page?'回看课件第 '+origin.page+' 页':'回看本题原页'}</button>}
              {onAsk&&data&&<button onClick={()=>onAsk({ref:{paper:exam.id,question:data.id},
                label:(practice?'复练':'试卷')+' · 第 '+(i+1)+' 题',preview:q.prompt})}>只问这一题</button>}
              {data&&<button disabled={busy} onClick={()=>void action(()=>retryQuestion(data.id))}>{making?'正在出题…':'再练一道'}</button>}
            </div>
            {grade.explanation&&<details><summary>完整解析</summary><ExamMarkdown text={grade.explanation}/></details>}
            {waveOf(q.prompt)&&<details><summary>用本题的波形验证</summary><WaveBench initialWave={waveOf(q.prompt)!} storageKey={'exam.wave:'+exam.id+':'+(data?.id||i)}/>
              <button onClick={e=>{e.currentTarget.closest('details')!.open=false;jump(i)}}>返回第 {i+1} 题</button></details>}
            <details><summary>评分点</summary>{grade.criteria.map((v,j)=><ExamMarkdown key={j} text={(v.earned?'✓ ':'○ ')+v.description+'（'+v.points+' 分）'}/>)}</details>
          </section>}
        </section>})}
      {conflict&&editing&&<aside className="exam-conflict">
        <span>{discard?'读取将替换本机文字答案，手写稿不变。':'另一台设备上有更新的答案。'}</span>
        <button disabled={busy} onClick={()=>void action(async()=>{
          if(!discard){confirmDiscard(true);return}
          const latest=await request('workspace/exams/'+exam.id);collision.current=false;display(latest);
        })}>{discard?'确认替换':'读取服务器草稿'}</button>
        {discard&&<button onClick={()=>confirmDiscard(false)}>保留本机草稿</button>}
      </aside>}
      {result&&!practice&&<details className="exam-overall">
        <summary>{provisional?'按当前批改给出的建议':total>1?'整卷复盘':'复盘与订正'}</summary>
        <ExamMarkdown text={result.next_step}/>
        <div className="desktop-actions">
          {marked&&onOpen&&<button className="desktop-outline" disabled={busy} onClick={()=>void action(saveReview)}>保存错题到笔记</button>}
          {onAsk&&total>1&&<button onClick={()=>onAsk({ref:{paper:exam.id},label:'整卷复盘',preview:exam.title||exam.topic})}>带着试卷问阿蓝</button>}
        </div>
        <details><summary>对照老师的批改</summary><label>老师的评分或评语<textarea value={teacher} maxLength={8000} onChange={e=>setTeacher(e.target.value)}/></label>
          <button disabled={busy||!teacher.trim()} onClick={()=>void action(async()=>display(await request('workspace/exams/'+exam.id+'/calibrate',jsonBody({official_result:teacher.trim()}))))}>核对差异</button></details>
        {exam.calibration&&<><ExamMarkdown text={exam.calibration.explanation}/><ExamMarkdown text={exam.calibration.next_step}/></>}
      </details>}
      <footer className={result&&total===1?"exam-controls is-summary":"exam-controls"}>
        {confirming&&editing?<><span>{missing.length?'第 '+missing.join('、')+' 题还没作答。':'交卷后不能修改答案。'}</span>
          <button onClick={()=>jump(missing.length?missing[0]-1:position)}>{missing.length?'去补答':'继续作答'}</button>
          <button className="exam-primary" disabled={busy||conflict||savingInk} onClick={()=>void action(submit)}>{busy?'正在批改…':missing.length?'仍然交卷':'确认交卷'}</button>
        </>:<>
          {position>0&&<button onClick={()=>jump(position-1)}>上一题</button>}
          {exam.parent?<button disabled={busy||savingInk} onClick={()=>void action(parentQuestion)}>回到原题</button>:
            <button disabled={busy||(editing&&savingInk)} onClick={goList}>自测记录</button>}
          <span className="exam-space"/>
          {!result&&<button className={atEnd?'exam-primary':''} disabled={busy||((conflict||savingInk)&&editing)}
            onClick={()=>editing&&!practice?confirmSubmit(true):void action(submit)}>
            {busy?'正在批改…':!editing?'批改已封存的作答':practice?'核对答案':atEnd?'交卷并批改':'交卷'}</button>}
          {!atEnd&&<button className="exam-primary" onClick={()=>jump(position+1)}>下一题</button>}
        </>}
      </footer>
    </>}
  </section>;
}
