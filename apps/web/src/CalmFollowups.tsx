import {SavedExperiments} from './ExperimentCard';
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
import {StudyNow} from './StudyNow';

export function CalmFollowups({request,onMenu,onAsk,openStudy,settingsOnly=false}:{request:Api;onMenu:()=>void;onAsk:(s:string,conversation?:string,state?:MethodState)=>void;openStudy?:(source:StudySource)=>void;settingsOnly?:boolean}){
 const [line,setLine]=useState(''),[preview,setPreview]=useState<Intent|null>(null),[checking,setChecking]=useState(false)
 const [sentence,setSentence]=useState(false),[scheduleRevision,setScheduleRevision]=useState(0);
 const [practice, setPractice] = useState<Practice | null>(null);
 const [goals,setGoals]=useState<any[]>([]),[inbox,setInbox]=useState<any[]>([]),[error,setError]=useState(''),[selected,setSelected]=useState<any>(null),[form,setForm]=useState(false),[title,setTitle]=useState(''),[at,setAt]=useState(''),[prefs,setPrefs]=useState<any>(null),[busy,setBusy]=useState(false);
 async function load(){try{const [g,i,p]=await Promise.all([request('advice/goals'),request('advice/inbox'),request('advice/settings')]);setGoals(g);setInbox(i);setPrefs(p);setError('')}catch(e){setError((e as Error).message)}}
 useEffect(()=>{void load();const t=setInterval(load,30000);return()=>clearInterval(t)},[]);
 async function action(path:string,data:any,method='PATCH'){setBusy(true);try{await request(path,jsonBody(data,method));await load();setSelected(null);setForm(false);setError('')}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
 const save=()=>action(selected?'advice/goals/'+selected.id:'advice/goals',{title,remind_at:at?Math.floor(new Date(at).getTime()/1000):null},selected?'PATCH':'POST');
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
 if (practice && !settingsOnly) return <FollowPractice key={practice.conversationId} practice={practice} request={request}
   openStudy={openStudy} onAsk={text=>{setPractice(null);onAsk(text);}} close={() => {setPractice(null); void load();}}/>;
 const body=<><header className="calm-head"><h1>{settingsOnly?'提醒设置':'跟进'}</h1>{settingsOnly&&<button className="calm-icon" aria-label="关闭提醒设置" onClick={onMenu}><CalmIcon name="back"/></button>}{!settingsOnly&&<button className="calm-icon" aria-label="更多" onClick={onMenu}><CalmIcon name="more"/></button>}</header><div className="calm-scroll"><div className="calm-content">
 {error&&<p role="alert">{error}<button onClick={load}>重试</button></p>}
 {settingsOnly?prefs&&<form onSubmit={e=>{e.preventDefault();void action('advice/settings',prefs,'PUT')}}><label><input type="checkbox" checked={prefs.android} onChange={e=>setPrefs({...prefs,android:e.target.checked})}/> 手机通知</label><label>免打扰开始<input type="number" min="0" max="23" value={prefs.quiet_from} onChange={e=>setPrefs({...prefs,quiet_from:Number(e.target.value)})}/></label><label>免打扰结束<input type="number" min="0" max="23" value={prefs.quiet_to} onChange={e=>setPrefs({...prefs,quiet_to:Number(e.target.value)})}/></label><label>每日建议上限<input type="number" min="1" max="10" value={prefs.daily_limit} onChange={e=>setPrefs({...prefs,daily_limit:Number(e.target.value)})}/></label><button className="calm-primary" disabled={busy}>保存设置</button><StudyNow placement="settings" open={()=>{}} compose={()=>{}}/></form>:<>
 <form className="alan-sentence" onSubmit={async e=>{
   e.preventDefault();if(!line.trim()||checking)return
   setChecking(true);setError('')
   try{setPreview(await request('advice/schedule-intent/preview',jsonBody({text:line.trim()})));setSentence(true)}
   catch(e){setError((e as Error).message)}finally{setChecking(false)}
 }}><input aria-label="一句话创建任务" placeholder="例如，明晚八点提醒我复习信道容量" maxLength={1000} value={line} disabled={checking} onChange={e=>setLine(e.target.value)}/><button aria-label="查看安排" disabled={!line.trim()||checking}><CalmIcon name={checking?'more':'up'}/></button></form>
 {openStudy&&<StudyNow placement="follow" open={openStudy} compose={onAsk} active={!sentence&&!form&&!selected}/>}
 {openStudy&&<SavedExperiments open={openStudy} onChat={id=>onAsk('',id)}/>}
 <MethodFollowups onAsk={onAsk}/>
 <Recommendations request={request} open={setPractice} onScheduled={() => void load()}/>
 <h2 className="calm-page-title">已安排</h2>
 <AgentTasks onOpen={id=>onAsk('',id)} revision={scheduleRevision}>
 {goals.map(g=><button className="calm-task" key={g.id} onClick={()=>setSelected(g)}><strong><i className={g.paused?'paused':''}/>{g.title}</strong><small>提醒我 · {g.completed?'已完成':g.paused?'已暂停，不再提醒':g.remind_at?(g.android_ack?'手机提醒已发出 · ':'')+new Date(g.remind_at*1000).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}):'已记录 · 未设置提醒时间'}</small></button>)}
 </AgentTasks>

 {!!inbox.filter(i=>i.state!=='ignored').length&&<><p className="calm-section-label">学习建议</p>{inbox.filter(i=>i.state!=='ignored').map(i=><details key={i.id} className="calm-suggestion"><summary>{i.course} · {i.kind==='preview'?'课前回顾':'课后巩固'}</summary><ChatMarkdown text={i.body}/><button className="calm-link" onClick={()=>onAsk('请帮我进一步讲解：'+i.body.slice(0,500))}>聊聊这个</button><button className="calm-link" onClick={()=>action('advice/'+i.id+'/action',{action:'ignore',edition:i.edition},'POST')}>收起</button></details>)}</>}
 <p className="calm-muted calm-footnote">提醒会遵守你的免打扰设置。</p>
 </>}
 </div></div></>;
 return <section className={settingsOnly?'calm-settings-overlay calm-section':'calm-section'}>{body}
 {sentence&&preview&&<ScheduleSentence initial={{text:line,intent:preview}} request={request} close={()=>setSentence(false)} saved={()=>{setLine("");setPreview(null);void load();setScheduleRevision(value=>value+1);}}/>}
 {(selected||form)&&!settingsOnly&&<div className="calm-overlay" onClick={()=>{setSelected(null);setForm(false)}}><section className="calm-sheet" role="dialog" aria-modal="true" aria-label={form?'交代一件事':selected.title} onClick={e=>e.stopPropagation()}><h2>{form?'交代一件事':selected.title}</h2>{form?<form onSubmit={e=>{e.preventDefault();void save()}}><label>要做什么<input autoFocus required value={title} maxLength={160} onChange={e=>setTitle(e.target.value)}/></label><label>什么时候提醒<input type="datetime-local" required value={at} onChange={e=>setAt(e.target.value)}/></label>{error&&<p role="alert">{error}</p>}<button className="calm-primary" disabled={busy||!title.trim()||!at}>保存提醒</button></form>:<>{selected.recommendation_id && !selected.completed && <button type="button" disabled={busy} onClick={openScheduledPractice}>打开练习</button>}{error && <p role="alert">{error}</p>}<button disabled={busy} onClick={()=>action('advice/goals/'+selected.id,{paused:!selected.paused})}>{selected.paused?'继续提醒':'暂停提醒'}</button><button onClick={()=>{setTitle(selected.title);setAt(selected.remind_at?new Date(selected.remind_at*1000-new Date().getTimezoneOffset()*60000).toISOString().slice(0,16):'');setForm(true)}}>修改事项</button><button disabled={busy} onClick={()=>action('advice/goals/'+selected.id,{completed:true})}>完成事项</button><button disabled={busy} onClick={()=>{if(confirm('结束并删除这项跟进？'))void action('advice/goals/'+selected.id,undefined,'DELETE')}}>结束跟进</button></>}<button onClick={()=>{setForm(false);setSelected(null)}}>关闭</button></section></div>}
 </section>
}
