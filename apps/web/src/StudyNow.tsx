import {useCallback, useEffect, useRef, useState} from 'react';
import {agentCall, AgentError} from './AgentClient';
import {DesktopDialog} from './DesktopDialog';
import type {Activity} from './desktopData';
import type {StudySource} from './StudyWorkspace';
import type {StudyActions} from './PracticeCard';
import {StudySheet} from './StudySheet';
import {StudyWeek} from './StudyWeek';
import './StudyNow.css';

type Pack={prompt?:string;answer?:string;quote:string};
type Step={id:string;kind:string;title:string;reason:string;minutes:number;action:string;expires:number;
  course_id?:string;course?:string;term?:string;location?:string;source?:StudySource;pack?:Pack};
type Plan={item?:Step|null;restricted:boolean;muted:{id:string;course:string;term:string}[]};
type Decision='seen'|'open'|'later'|'dismiss'|'mute'|'undo_later'|'undo_dismiss';
type Result={activity?:Activity;source?:StudySource;prompt?:string;restored?:Step|null};
type Props=StudyActions&{
  placement:'welcome'|'strip'|'follow'|'manual'|'link'|'settings';
  active?:boolean;
  matchCourse?:string;
  questionRecordings?:string[];
  link?:{id:string;action:string;anchor?:string};
  compose:(text:string)=>void;
  close?:()=>void;
};

const post=(body:unknown)=>({method:'POST',body:JSON.stringify(body)});
const choose=(id:string,action:Decision,anchor?:string)=>agentCall<Result>('study-now/'+id,post({action,anchor}),AbortSignal.timeout(12000));
const trouble=(error:unknown)=>error instanceof AgentError?error.message:'连接暂时中断，已保留原来的进度。';
const icon=<svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor"
  strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
  <path d="M6 3.5h12a1 1 0 0 1 1 1v16l-7-4.2-7 4.2v-16a1 1 0 0 1 1-1Z"/>
  <path d="M9 8h6m-6 3.5h3"/>
</svg>;

/** Only an expanded suggestion in the foreground counts. Reading the list or
 * displaying a compact shortcut does not consume the next day's budget. */
function useSeen(id:string|undefined, onStale:()=>void) {
  const box=useRef<HTMLElement>(null), counted=useRef(''), stale=useRef(onStale);
  stale.current=onStale;
  useEffect(()=>{
    const target=box.current;
    if(!target||!id||counted.current===id)return;
    let visible=false, timer=0, alive=true;
    const refresh=()=>{
      clearTimeout(timer);
      if(!visible||document.hidden||!document.hasFocus()||counted.current===id)return;
      timer=window.setTimeout(()=>{
        if(document.hidden||!document.hasFocus()||!visible)return;
        counted.current=id;
        void choose(id,'seen').catch(e=>{
          if(alive&&e instanceof AgentError&&e.status===409)stale.current();
          else if(alive)counted.current='';
        });
      },4000);
    };
    const watch=new IntersectionObserver(([entry])=>{visible=entry.intersectionRatio>=.55;refresh();},{threshold:[.55]});
    watch.observe(target);
    document.addEventListener('visibilitychange',refresh);
    window.addEventListener('focus',refresh);window.addEventListener('blur',refresh);
    return()=>{alive=false;watch.disconnect();clearTimeout(timer);
      document.removeEventListener('visibilitychange',refresh);
      window.removeEventListener('focus',refresh);window.removeEventListener('blur',refresh);};
  },[id]);
  return box;
}

function ReadAhead({pack}:{pack:Pack}){
  const [show,setShow]=useState(false);
  return <div className="next-page">
    <span>{pack.prompt?'想一想，空格里是什么？':'原文片段'}</span>
    <div>{pack.prompt&&!show?pack.prompt.replace('____','＿＿＿'):pack.quote}</div>
    {pack.prompt&&<button type="button" aria-expanded={show} onClick={()=>setShow(v=>!v)}>
      {show?'再想一次':'对照原文'}</button>}
  </div>;
}

export function StudyNow({placement,active=true,link,compose,close,open,ask,save,disabled,changed,matchCourse,questionRecordings}:Props) {
  const manual=placement==='manual'||placement==='settings';
  const [plan,setPlan]=useState<Plan|null>(null), [card,setCard]=useState<Activity|null>(null);
  const [loading,setLoading]=useState(false),[busy,setBusy]=useState(false);
  const [error,setError]=useState(''),[note,setNote]=useState(''),[expanded,setExpanded]=useState(false);
  const [minutes,setMinutes]=useState(5),[question,setQuestion]=useState('');
  const [hidden,setHidden]=useState(false);
  const [undo,setUndo]=useState<Decision|null>(null);
  const [restored,setRestored]=useState(false);
  const [week,setWeek]=useState(false);
  const [requested,setRequested]=useState(false);
  const epoch=useRef(0), alive=useRef(true);
  const strip=placement==='strip';
  const suggestion=plan?.item;
  const item=suggestion?.kind==='doubt'&&suggestion.source?.recording_id&&
    questionRecordings?.includes(suggestion.source.recording_id)?null:suggestion;
  const reload=useCallback(async()=>{
    const token=++epoch.current;
    setLoading(true);setError('');
    try{
      const data=await agentCall<Plan>('study-now?manual='+manual+'&minutes='+minutes,{},AbortSignal.timeout(9000));
      if(token===epoch.current)setPlan(data);
    }catch(e){if(token===epoch.current&&manual)setError(trouble(e));}
    finally{if(token===epoch.current)setLoading(false);}
  },[manual,minutes]);
  useEffect(()=>{
    alive.current=true;
    return()=>{alive.current=false;epoch.current++;};
  },[]);
  useEffect(()=>{
    if(!active||link||hidden||card||restored)return;
    const sync=()=>{if(!document.hidden)void reload();};
    sync();
    window.addEventListener('online',sync);
    document.addEventListener('visibilitychange',sync);
    return()=>{epoch.current++;window.removeEventListener('online',sync);document.removeEventListener('visibilitychange',sync);};
  },[active,link?.id,hidden,!!card,reload,restored]);
  useEffect(()=>{
    if(!active||!item||card)return;
    const timer=window.setTimeout(()=>{setPlan(null);if(!hidden)void reload();},
      Math.max(0,item.expires*1000-Date.now())+1000);
    return()=>clearTimeout(timer);
  },[item,card,reload,active,hidden]);
  const remove=()=>setPlan(old=>old?{...old,item:null}:null);
  const ref=useSeen(active&&!manual&&!link&&!hidden&&!card&&!busy&&!restored&&(!strip||expanded)?item?.id:undefined,remove);

  function exit(){
    setCard(null);setExpanded(false);setQuestion('');setError('');close?.();
  }
  async function resume(courseId:string){
    if(busy)return;
    setBusy(true);setError('');
    try{
      await agentCall('study-now/courses/'+courseId+'/resume',post({}));
      setNote('这门课的接续建议已恢复。');setHidden(false);await reload();
    }catch(e){setError(trouble(e));}finally{setBusy(false);}
  }
  async function act(action:Decision){
    const id=link?.id||item?.id;
    if(!id||busy)return;
    setBusy(true);setError('');
    try{
      const response=await choose(id,action,link?.anchor);
      if(!alive.current)return;
      setUndo(null);setNote('');
      if(action.startsWith('undo_')){
        setPlan(old=>old?{...old,item:response.restored}:old);
        setRestored(!!response.restored);setHidden(false);
        if(!response.restored)setNote('已撤销，原来的进度有变化。');
        return;
      }
      if(action==='open'){
        setHidden(true);
        if(response.activity){setCard(response.activity);return;}
        if(response.source){exit();open(response.source);return;}
        if(response.prompt){setQuestion(response.prompt);return;}
      }else{
        setHidden(true);setExpanded(false);
        setRestored(false);
        if(action==='later'||action==='dismiss')setUndo(action==='later'?'undo_later':'undo_dismiss');
        if(action==='mute'&&item?.course_id){
          const course={id:item.course_id,course:item.course||'该课程',term:item.term||''};
          setPlan(old=>old?{...old,muted:[...old.muted,course]}:old);
        }
        setNote(action==='later'?'3 小时内不再出现。':action==='mute'?'已暂停这门课的接续建议，原定提醒不变。':'这条建议已收起。');
      }
    }catch(e){
      if(e instanceof AgentError&&e.status===409)remove();
      setError(trouble(e));
    }finally{if(alive.current)setBusy(false);}
  }

  const muted=!!plan?.muted.length&&<section className="next-muted" aria-label="暂停的课程">
    <strong>已暂停接续建议</strong>
    {plan.muted.map(c=><div key={c.id}><span>{c.course} · {c.term}</span>
      <button type="button" disabled={busy} onClick={()=>void resume(c.id)}>恢复</button></div>)}
  </section>;
  const status=<>{note&&<div className="next-note" role="status">{note}
    {undo&&item&&<button type="button" onClick={()=>void act(undo)} disabled={busy}>撤销</button>}
    {hidden&&item?.course_id&&plan?.muted.some(c=>c.id===item.course_id)&&!manual&&
      <button type="button" onClick={()=>void resume(item.course_id!)} disabled={busy}>撤销</button>}
    <button type="button" aria-label="关闭提示" onClick={()=>setNote('')}>×</button>
  </div>}
  {error&&<div className="next-note" role="alert">{error}
    {!link&&<button type="button" onClick={()=>{setHidden(false);void reload();}}>重新查看</button>}
  </div>}</>;

  if(week)return <StudyWeek back={()=>{setWeek(false);void reload();}} open={s=>{exit();open(s);}}
    save={save?(text,s)=>{exit();save(text,s);}:undefined}
    ask={ask?(text,hint)=>{exit();ask(text,hint);}:undefined} changed={changed} disabled={disabled}/>;
  if(requested)return <StudyNow placement="manual" open={open} save={save} ask={ask} compose={compose}
    disabled={disabled} changed={changed} close={()=>{setRequested(false);void reload();}}/>;
  if(card||question)return <div className="next-dialog"><DesktopDialog title={question?'上次的问题':card?.kind==='quiz'?(card.answer?'回看作答':'继续练习'):'复习记忆卡'} close={exit}>
    {card?<StudySheet key={card.id} item={card} disabled={disabled} open={s=>{exit();open(s);}}
      save={save?(text,s)=>{exit();save(text,s);}:undefined}
      ask={ask?(text,hint)=>{exit();ask(text,hint);}:undefined}
      changed={value=>{setCard(value);changed?.(value);}}/>:
      <div className="next-question"><p>{question.replace(/^我想复习这个问题，请先给我一个思路。/,'')}</p>
        <button type="button" onClick={()=>{exit();compose(question);}}>放进输入框</button></div>}
  </DesktopDialog></div>;
  if(!active||(strip&&matchCourse&&item&&item.course_id!==matchCourse))return null;
  if(link)return <div className="next-link">
    <button type="button" disabled={busy||disabled} onClick={()=>void act('open')}>{busy?'正在核对…':link.action} →</button>
    {status}</div>;
  if(placement==='settings')return <>{muted}{status}</>;
  const body=item&&!hidden?<section className="next-step" ref={ref} aria-label="接着学">
    <div className="next-kicker">{icon}
      <span>{item.course||'接着学'}</span><small>预计用时 {item.minutes} 分钟</small>
    </div>
    <h3>{item.title}</h3>
    {item.location&&<div className="next-origin">{item.location}</div>}
    <p>{item.reason.replace(/(?<![\d:])(\d{2,}):(\d{2})(?!:)/g,(t,m,s)=>Number(m)>=60?Math.floor(Number(m)/60)+':'+String(Number(m)%60).padStart(2,'0')+':'+s:t)}</p>
    {item.pack&&<ReadAhead key={item.id} pack={item.pack}/>}
    <div className="next-actions">
      <button type="button" className="next-start" disabled={busy||disabled} onClick={()=>void act('open')}>
        {busy?'正在核对…':placement==='follow'&&item.action==='回到录音'?'回听原声':item.action}<span aria-hidden="true">→</span>
      </button>
      <button type="button" disabled={busy} onClick={()=>void act('later')}>晚点再说</button>
      <details className="next-options" key={item.id}><summary aria-label="管理这条建议">•••</summary>
        <div><button type="button" disabled={busy} onClick={()=>void act('dismiss')}>收起这条建议</button>
        {item.course_id&&<button type="button" disabled={busy} onClick={()=>void act('mute')}>暂停这门课的接续建议</button>}</div>
      </details>
    </div>
  </section>:null;

  if(manual||(strip&&expanded&&body))return <div className="next-dialog"><DesktopDialog title="接着学" close={exit}>
    {manual&&<div className="next-budget" role="group" aria-label="可用时间">
      <span>我有</span>{[1,5].map(n=><button type="button" key={n} aria-pressed={minutes===n}
        disabled={busy} onClick={()=>{setHidden(false);setPlan(null);setNote('');setUndo(null);setRestored(false);setMinutes(n);if(minutes===n)void reload();}}>
        {n} 分钟</button>)}</div>}
    {body}
    {!body&&!note&&!error&&<p className="next-empty">{loading?'在核对进度…':plan?.restricted?'考试期间先专心作答。':
      minutes===1?'现在没有一分钟内适合接着做的事。':'暂时没有需要接着做的事，可以先歇一会儿。'}</p>}
    {status}{muted}
    {manual&&!plan?.restricted&&<div className="next-link"><button type="button" onClick={()=>setWeek(true)}>查看近 7 天的练习 →</button></div>}
  </DesktopDialog></div>;
  if(strip)return <>{body&&<button type="button" className="next-strip" onClick={()=>setExpanded(true)}>
    {icon}<span>{item?.course?item.course+' · ':''}{item?.title}</span><small>{item?.minutes} 分钟 ›</small>
  </button>}{status}</>;
  if(placement==='welcome')return body||note||error?<div className="next-welcome">{body}{status}</div>:
    <div className="calm-welcome">今天想聊点什么？
      {!plan?.restricted&&(plan||!loading)&&<div className="next-link next-invite">
        <button type="button" disabled={disabled} onClick={()=>setRequested(true)}>{icon}接着学</button>
      </div>}</div>;
  return <div className="next-follow">{body}{status}{muted}</div>;
}
