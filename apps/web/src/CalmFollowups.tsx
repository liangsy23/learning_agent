import {agentCall,type Conversation} from './AgentClient';
import {DesktopDialog} from './DesktopDialog';
import {MethodFollowups,type MethodState} from './WorkspaceMethods';
import {useEffect,useState} from 'react';
import {type Api,jsonBody} from './CalmApp';
import type {StudySource} from './StudyWorkspace';
import {CalmIcon} from './CalmIcon';
import ChatMarkdown from './ChatMarkdown';
import {ScheduleSentence,type Intent} from './ScheduleSentence';
import {AgentTasks} from './AgentTasks';
import {FollowPractice, Recommendations, type Practice} from './FollowPractice';
import './FollowPractice.css';
import {FollowQueue,type OriginFor} from './FollowQueue';
import {ReminderStatus} from './ReminderReceipt';
import {StudyNow} from './StudyNow';

function localTime(seconds?:number){
 if(!seconds)return ''
 const when=new Date(seconds*1000)
 return new Date(when.getTime()-when.getTimezoneOffset()*60000).toISOString().slice(0,16)
}

export function CalmFollowups({lessonActions,historyMode,askAt,originFor,requestedGoal,onGoalOpened,request,onMenu,onAsk,openStudy,settingsOnly=false,adding=false,added,goBook,goExam,showReport}:{lessonActions?:import("./LessonChange").LessonActions;historyMode?:boolean;askAt?:(s:StudySource)=>void;originFor?:OriginFor;showReport?:(id:string,conversation:string)=>void;requestedGoal?:string;onGoalOpened?:()=>void;goBook?:(id:string,pageId?:string)=>void;goExam?:(id:string)=>void;adding?:boolean;added?:()=>void;request:Api;onMenu:()=>void;onAsk:(s:string,conversation?:string,state?:MethodState)=>void;openStudy?:(source:StudySource)=>void;settingsOnly?:boolean}){
 const [questionRecordings,updateRecordings]=useState<string[]>([])
 const [confirmDelete,setConfirmDelete]=useState(false)
 const [fromClass,showFromClass]=useState(false)
 const [loaded,setLoaded]=useState(false)
 const [receiptError,setReceiptError]=useState('')
 const [result,setResult]=useState<{id:string;schedule:string}|null>(null);
 const [line,setLine]=useState(''),[preview,setPreview]=useState<Intent|null>(null),[checking,setChecking]=useState(false)
 const [sentence,setSentence]=useState(false),[scheduleRevision,setScheduleRevision]=useState(0);
 const [practice, setPractice] = useState<Practice | null>(null);
 const [goals,setGoals]=useState<any[]>([]),[inbox,setInbox]=useState<any[]>([]),[error,setError]=useState(''),[selected,setSelected]=useState<any>(null),[form,setForm]=useState(false),[title,setTitle]=useState(''),[at,setAt]=useState(''),[prefs,setPrefs]=useState<any>(null),[busy,setBusy]=useState(false);
 async function load(){try{const [g,i,p]=await Promise.all([request('advice/goals?for_android=true'),request('advice/inbox'),request('advice/settings')]);setGoals(g);setSelected((prev:any)=>prev && (g.find((row:any)=>row.id===prev.id)??null));setInbox(i);setPrefs(p);setLoaded(true);setError('')}catch(e){setError((e as Error).message)}}
 useEffect(()=>{
   void load()
   const refresh=()=>{if(!document.hidden)void load()}
   const t=setInterval(refresh,30000)
   document.addEventListener('visibilitychange',refresh)
   return ()=>{clearInterval(t);document.removeEventListener('visibilitychange',refresh)}
 },[])
 useEffect(()=>{if(!form)showFromClass(false)},[form])
 useEffect(()=>setConfirmDelete(false),[selected?.id,form])
 const statusFor=(g:any)=>({...g,timezone:prefs?.timezone,delivery:g.completed?'completed':g.paused?'paused':g.delivery||(g.android_ack?'posted':'waiting')})
 const receipt=(g:any)=>g.remind_at||g.delivery==='invalid'
   ? <ReminderStatus goal={statusFor(g)}/>
   : g.completed?'已完成':g.paused?'已暂停，不再提醒':'已记录 · 未设置提醒时间'
 // Classroom reminders use the same title match for the status and for editing.
 const goalFor=(name:string)=>goals.find(g=>g.title===name&&!g.completed)
 const classReminders={
   ready:loaded,
   find(name:string){
     const g=goalFor(name)
     return g&&(g.remind_at||g.delivery==='invalid'||g.paused)?statusFor(g):undefined
   },
   open(name:string){
     const g=goalFor(name)
     setTitle(name);setSelected(g||null);setAt(localTime(g?.remind_at));showFromClass(true);setForm(true)
   }
 }
 useEffect(()=>{
   if (!loaded || !requestedGoal || settingsOnly) return
   const goal=goals.find(g=>g.id===requestedGoal)
   setForm(false)
   setSelected(goal??null)
   setReceiptError(goal?'':'原事项已移除或不再可用。')
   onGoalOpened?.()
 },[loaded,requestedGoal,settingsOnly,goals,onGoalOpened])
 async function action(path:string,data:any,method='PATCH'){setBusy(true);try{await request(path,jsonBody(data,method));await load();setSelected(null);setForm(false);setError('')}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 const save=()=>action(selected?'advice/goals/'+selected.id:'advice/goals',{...(!fromClass||!selected?{title}:{}),remind_at:at?Math.floor(new Date(at).getTime()/1000):null},selected?'PATCH':'POST');
 const closeGoal=()=>{setForm(false);setSelected(null)}
 const togglePause=()=>action('advice/goals/'+selected.id,{paused:!selected.paused})
 const goalHeading=form?(fromClass?selected?.title||'设置个人提醒':'交代一件事'):selected?.title
 async function openScheduledPractice(){
   if (!selected?.recommendation_id || busy) return;
   setBusy(true);
   try {
     const id = selected.recommendation_id;
     const result = await request('advice/recommendations/' + id + '/start', jsonBody({}));
     setPractice({id, title: selected.title, conversationId: result.conversation_id});
     setSelected(null);
     setError('');
   } catch(e) { setError((e as Error).message); }
   finally { setBusy(false); }
 }
 useEffect(()=>{
   if(!settingsOnly&&!adding)return;
   const dismiss=(e:KeyboardEvent)=>{
     if(e.key!=='Escape'||e.defaultPrevented||sentence)return;
     e.preventDefault();
     if(settingsOnly)onMenu();else added?.()
   };
   document.addEventListener('keydown',dismiss);
   return()=>document.removeEventListener('keydown',dismiss)
 },[settingsOnly,adding,added,sentence,onMenu]);
 if (practice && !settingsOnly) return <FollowPractice key={practice.conversationId} practice={practice} request={request}
   openStudy={openStudy} onAsk={text=>{setPractice(null);onAsk(text);}} close={() => {setPractice(null); void load();}}/>;
 const body=<>{settingsOnly&&<header className="calm-head"><h1>提醒设置</h1><button className="calm-icon" aria-label="关闭提醒设置" onClick={onMenu}><CalmIcon name="close"/></button></header>}<div className="calm-scroll"><div className="calm-content">
 {receiptError&&<p role="status">{receiptError}<button onClick={()=>setReceiptError('')}>知道了</button></p>}
 {error&&<p role="alert">{error}<button onClick={load}>重试</button></p>}
 {settingsOnly?prefs&&<form onSubmit={e=>{e.preventDefault();void action('advice/settings',prefs,'PUT')}}><label><input type="checkbox" checked={prefs.android} onChange={e=>setPrefs({...prefs,android:e.target.checked})}/> 手机通知</label>{(['quiet_from','quiet_to'] as const).map(field=><label key={field}>{field==='quiet_from'?'免打扰开始':'免打扰结束'}
   <select value={prefs[field]} onChange={e=>setPrefs({...prefs,[field]:Number(e.target.value)})}>
     {Array.from({length:24},(_,i)=><option key={i} value={i}>{String(i).padStart(2,'0')}:00</option>)}
   </select>
 </label>)}<label>每日建议上限（条）<input type="number" min="1" max="10" value={prefs.daily_limit} onChange={e=>setPrefs({...prefs,daily_limit:Number(e.target.value)})}/></label><button className="calm-primary" disabled={busy}>保存设置</button><StudyNow placement="settings" open={()=>{}} compose={()=>{}}/></form>:<>
 {!historyMode&&<div className="follow-date-today">{new Intl.DateTimeFormat('zh-CN',{timeZone:prefs?.timezone||'Asia/Shanghai',month:'long',day:'numeric'}).format(new Date())+'　'+new Intl.DateTimeFormat('zh-CN',{timeZone:prefs?.timezone||'Asia/Shanghai',weekday:'long'}).format(new Date())}</div>}
 {adding&&<form className="alan-sentence" onSubmit={async e=>{
   e.preventDefault();if(!line.trim()||checking)return
   setChecking(true);setError('')
   try{setPreview(await request('advice/schedule-intent/preview',jsonBody({text:line.trim()})));setSentence(true)}
   catch(e){setError((e as Error).message)}finally{setChecking(false)}
 }}><input autoFocus aria-label="一句话创建任务" placeholder="例如，明晚八点提醒我复习信道容量" maxLength={1000} value={line} disabled={checking} onChange={e=>setLine(e.target.value)}/><button aria-label="查看安排" disabled={!line.trim()||checking}><CalmIcon name={checking?'more':'up'}/></button></form>}
 {openStudy&&goBook&&goExam&&<FollowQueue lessonActions={lessonActions} history={historyMode} ask={askAt} reminders={classReminders} onQuestionRecordings={updateRecordings} originFor={originFor} showReport={showReport} request={request} open={openStudy} goBook={goBook} goExam={goExam}/>}
 {!historyMode&&<>
 {openStudy&&<StudyNow placement="follow" questionRecordings={questionRecordings} open={openStudy} compose={onAsk} active={!sentence&&!form&&!selected}/>}
 <MethodFollowups onAsk={onAsk}/>
 <Recommendations openStudy={openStudy} request={request} open={setPractice} onScheduled={() => void load()}/>
 <AgentTasks hasGoals={!!goals.length} onOpen={(id,schedule)=>setResult({id,schedule})} revision={scheduleRevision}>
 {goals.map(g=><button className="calm-task" key={g.id} onClick={()=>setSelected(g)}><strong><i className={g.paused?'paused':''}/>{g.title}</strong><small className="follow-receipt">{receipt(g)}</small></button>)}
 </AgentTasks>

 {!!inbox.filter(i=>i.state!=='ignored').length&&<><p className="calm-section-label">学习建议</p>{inbox.filter(i=>i.state!=='ignored').map(i=><details key={i.id} className="calm-suggestion"><summary>{i.course} · {i.kind==='preview'?'课前回顾':'课后巩固'}</summary><ChatMarkdown text={i.body}/><button className="calm-link" onClick={()=>onAsk('请帮我进一步讲解：'+i.body.slice(0,500))}>聊聊这个</button><button className="calm-link" onClick={()=>action('advice/'+i.id+'/action',{action:'ignore',edition:i.edition},'POST')}>收起</button></details>)}</>}

 </>}
 </>}
 </div></div></>;
 return <section className={settingsOnly?'calm-settings-overlay calm-section':'calm-section follow-page'}>{body}
 {result&&<DelegatedResult {...result} close={()=>setResult(null)}/>}
 {sentence&&preview&&<ScheduleSentence initial={{text:line,intent:preview}} request={request} close={()=>setSentence(false)} saved={()=>{added?.();setLine("");setPreview(null);void load();setScheduleRevision(value=>value+1);}}/>}
 {(selected||form)&&!settingsOnly&&<div className="calm-overlay" onClick={closeGoal}>
  <section className="calm-sheet" role="dialog" aria-modal="true" aria-label={goalHeading} onClick={e=>e.stopPropagation()}>
   <h2>{goalHeading}</h2>
   {form?<form className={fromClass?'class-reminder-form':undefined} onSubmit={e=>{e.preventDefault();void save()}}>
     {fromClass&&selected?<p className="follow-receipt">{receipt(selected)}</p>:
       <>{fromClass&&<p>提醒时间由你选择，课堂原话会保留。</p>}
         <label>要做什么<input autoFocus required value={title} maxLength={160} onChange={e=>setTitle(e.target.value)}/></label></>}
     <label>什么时候提醒{fromClass&&prefs?.timezone&&prefs.timezone!==Intl.DateTimeFormat().resolvedOptions().timeZone?'（本机时间）':''}
       <input type="datetime-local" required value={at} onChange={e=>setAt(e.target.value)}/>
     </label>
     {error&&<p role="alert">{error}</p>}
     {fromClass&&selected?.paused&&<p>修改时间后仍会保持暂停。</p>}
     <button className="calm-primary" disabled={busy||!title.trim()||!at}>{fromClass&&selected?'保存时间':'保存提醒'}</button>
     {fromClass&&selected&&<>
       <button type="button" disabled={busy} onClick={togglePause}>{selected.paused?'继续提醒':'暂停提醒'}</button>
       <button type="button" disabled={busy} onClick={()=>setForm(false)}>更多操作</button>
     </>}
   </form>:<>
     <p className="follow-receipt" aria-live="polite">{receipt(selected)}</p>
     {selected.recommendation_id && !selected.completed && <button type="button" disabled={busy} onClick={openScheduledPractice}>打开练习</button>}
     {error && <p role="alert">{error}</p>}
     <button disabled={busy} onClick={togglePause}>{selected.paused?'继续提醒':'暂停提醒'}</button>
     <button onClick={()=>{setTitle(selected.title);setAt(localTime(selected.remind_at));setForm(true)}}>修改事项</button>
     <button disabled={busy} onClick={()=>action('advice/goals/'+selected.id,{completed:!selected.completed})}>{selected.completed?'撤销完成':'完成事项'}</button>
     <button disabled={busy} onClick={()=>setConfirmDelete(true)}>结束跟进</button>
 {confirmDelete&&<div role="group" aria-label="确认移除事项">
    <p>删除这项跟进后，将不再收到提醒。</p>
    <button disabled={busy} onClick={()=>setConfirmDelete(false)}>取消</button>
    <button disabled={busy} onClick={()=>void action('advice/goals/'+selected.id,undefined,'DELETE')}>确认删除</button>
 </div>}</>}<button onClick={closeGoal}>关闭</button></section></div>}
 </section>
}

// Read a scheduled result without selecting its conversation or touching the composer.
function DelegatedResult({id,schedule,close}:{id:string;schedule:string;close:()=>void}) {
 const [log,setLog]=useState<Conversation>(),[error,setError]=useState(''),[revision,retry]=useState(0);
 useEffect(()=>{
   const controller=new AbortController();
   const signal=controller.signal;
   setError('');setLog(undefined);
   async function readResult(){
     let before:number|null|undefined;
     let first:Conversation|undefined;
     let tagged=false;
     while(!signal.aborted){
       const path='conversations/'+encodeURIComponent(id)+'?limit=60'+(before?'&before='+before:'');
       const page:Conversation=await agentCall<Conversation>(path,{},signal);
       if(signal.aborted)return;
       first??=page;
       const matches=page.messages.filter(m=>m.data?.schedule_id===schedule);
       if(matches.length){setLog({...page,messages:matches.reverse()});return;}
       tagged ||= page.messages.some(m=>!!m.data?.schedule_id || m.data?.kind==='scheduled_result');
       if(!page.before || (before!=null && page.before>=before)){
         // Only legacy, untagged conversations may be shown as context.
         setLog({...first,messages:tagged?[]:first.messages});return;
       }
       before=page.before;
     }
   }
   void readResult().catch(()=>{if(!signal.aborted)setError('无法读取这次结果，请检查网络或任务权限。')});
   return()=>controller.abort();
 },[id,schedule,revision]);
 return <DesktopDialog title={log?.title||'委托结果'} close={close}>
  {error?<p role="alert">{error}<button onClick={()=>retry(n=>n+1)}>重试</button></p>:!log?<p>正在读取…</p>:<>
  {log.messages.length===0&&<p>尚无执行结果</p>}
  {log.messages.length>0&&!log.messages[0].data?.schedule_id&&<p>暂未找到该任务的执行结果，以下为关联对话。</p>}
  {log.messages.map(m=><article key={m.id}><small>{m.role==='user'?'任务':'阿蓝'}</small><ChatMarkdown text={m.text||''}/></article>)}
  </>}
  <button type="button" onClick={close}>返回跟进</button>
 </DesktopDialog>
}
