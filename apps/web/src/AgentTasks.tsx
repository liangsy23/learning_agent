import {useEffect,useState,useRef,type ReactNode} from 'react';
import {agentCall,type Conversation,type AgentRun} from './AgentClient';
type Job={id:string;title:string;text:string;enabled:boolean;conversation_id?:string;schedule:{run_at?:string;repeat_every_days?:number|null;type?:string};state?:{last_status?:string;next_run_at?:string;last_error?:string}};
const repeatNames:Record<number,string>={1:'每天',7:'每周',14:'每两周'};
const repeatLabel=(days:number)=>repeatNames[days]||('每隔 '+days+' 天');
const post=(data:unknown)=>({method:'POST',body:JSON.stringify(data)});
export function AgentTasks({onOpen,revision,children,hasGoals}:{hasGoals?:boolean;onOpen:(conversation:string,schedule:string)=>void;revision:number;children?:ReactNode}){
  const [jobs,setJobs]=useState<Job[]>([]),[selected,setSelected]=useState<Job|null>(null),[form,setForm]=useState(false),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const [title,setTitle]=useState(''),[text,setText]=useState(''),[at,setAt]=useState('');
  const [unavailable,setUnavailable]=useState(false);
  const [repeat,setRepeat]=useState(0);
  const formId=useRef(crypto.randomUUID()),command=useRef<{key:string;id:string}|null>(null);
  const editing=useRef(form);
  editing.current=form;
  const generation=useRef(0);
  async function load(){
    const request=++generation.current;
    try {
      const next=await agentCall<Job[]>('schedules');
      if(request!==generation.current)return;
      setJobs(next);
      if(!editing.current)setSelected(previous=>previous ? next.find(item=>item.id===previous.id)??null : null);
      setUnavailable(false);
    }catch{if(request===generation.current)setUnavailable(true);}
  }
  useEffect(()=>{void load();const timer=setInterval(load,10000);return()=>clearInterval(timer);},[revision]);
  async function operation(path:string,body:unknown,method='POST'){
    setBusy(true);setError('');
    try{let run=await agentCall<AgentRun>(path,{...post(body),method});
      for(let i=0;i<100&&!['completed','failed','cancelled','interrupted'].includes(run.state);i++){
        await new Promise(resolve=>setTimeout(resolve,200));run=await agentCall<AgentRun>('runs/'+run.id);
      }
      if(run.state!=='completed')throw new Error(run.error||'正在核对设置，请稍后刷新任务列表');
      setSelected(null);setForm(false);await load();
    }catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  async function current(){return await agentCall<Conversation>('current?limit=1',post({}));}
  async function save(){
    try{const c=await current();await operation('schedules'+(selected?'/'+selected.id:''),{id:formId.current,conversation_id:selected?.conversation_id||c.id,title,text,repeat_every_days:repeat||null,run_at:new Date(at).toISOString(),timezone:Intl.DateTimeFormat().resolvedOptions().timeZone||'Asia/Shanghai'},selected?'PUT':'POST');}
    catch(e){setError((e as Error).message);}
  }
  async function act(action:string){if(!selected)return;try{const c=await current(),key=selected.id+':'+action;if(command.current?.key!==key)command.current={key,id:crypto.randomUUID()};await operation('schedules/'+selected.id+'/action',{id:command.current.id,conversation_id:selected.conversation_id||c.id,action});}catch(e){setError((e as Error).message);}}
  function status(job:Job){
    if(job.state?.last_status==='running')return '正在处理';
    if(!job.enabled)return '已暂停';
    if(job.state?.last_status==='error')return '这次运行未成功';
    const days=job.schedule.repeat_every_days;
    if(days){
      const next=job.state?.next_run_at;
      return repeatLabel(days)+(next?' · 下次 '+new Date(next).toLocaleString('zh-CN'):'');
    }
    if(job.state?.last_status==='success')return '已运行，查看结果';
    return job.schedule.run_at?new Date(job.schedule.run_at).toLocaleString('zh-CN'):'已安排';
  }
  function edit(job:Job|null){
    const next=job?.state?.next_run_at||job?.schedule.run_at;
    const date=next?new Date(next):null;
    setError('');formId.current=crypto.randomUUID();setSelected(job);setTitle(job?.title||'');setText(job?.text||'');
    setRepeat(job?.schedule.repeat_every_days||0);
    setAt(date?new Date(date.getTime()-date.getTimezoneOffset()*60000).toISOString().slice(0,16):'');
    setForm(true);
  }
  return <section className="agent-tasks">
    {(jobs.length>0||hasGoals)&&<h2 className="calm-page-title">已安排</h2>}
    {unavailable&&<div className="schedule-offline" role="status">
      <span>{jobs.length?'定时任务未刷新，以下是上次的安排。':'定时任务暂时无法加载。'}</span>
      <button type="button" onClick={()=>void load()}>重试</button>
    </div>}
    {jobs.map(job=><button type="button" className="calm-task" key={job.id} onClick={()=>{setError('');setSelected(job)}}><strong>{job.title}</strong><small>阿蓝执行 · {status(job)}</small></button>)}
    {children}
    {(selected||form)&&<div className="calm-overlay" onClick={()=>{if(!busy){setSelected(null);setForm(false);}}}><section className="calm-sheet" role="dialog" aria-modal="true" aria-label={form?'安排任务':selected!.title} onClick={e=>e.stopPropagation()}><h2>{form?'安排任务':selected!.title}</h2>
      {form?<form onSubmit={e=>{e.preventDefault();void save();}}><label>任务名称<input required maxLength={160} value={title} onChange={e=>setTitle(e.target.value)}/></label><label>让阿蓝做什么<textarea required rows={4} maxLength={8000} value={text} onChange={e=>setText(e.target.value)} placeholder="例如：整理这门课今天的笔记，生成复习提纲"/></label><label>执行时间<input required type="datetime-local" value={at} onChange={e=>setAt(e.target.value)}/></label><label>重复<select value={repeat} onChange={e=>setRepeat(Number(e.target.value))}>
      <option value={0}>仅一次</option>{[...new Set([1,7,14,...(repeat?[repeat]:[])])].map(n=><option key={n} value={n}>{repeatLabel(n)}</option>)}
    </select></label><button className="agent-card-submit" disabled={busy}>保存任务</button></form>:<><p>{selected!.text}</p><p className="calm-muted">{status(selected!)}</p>{selected!.conversation_id&&<button type="button" disabled={busy} onClick={()=>{onOpen(selected!.conversation_id!,selected!.id);setSelected(null);}}>查看对话与结果</button>}<button type="button" disabled={busy||selected!.schedule.type==='cron'} onClick={()=>edit(selected)}>修改任务与时间</button><button type="button" disabled={busy} onClick={()=>void act(selected!.enabled?'pause':'resume')}>{selected!.enabled?'暂停后续执行':'继续任务'}</button><button type="button" disabled={busy} onClick={()=>void act('delete')}>取消后续执行</button></>}
      {error&&<p role="alert">{error}</p>}<button type="button" disabled={busy} onClick={()=>{setSelected(null);setForm(false);}}>关闭</button>
    </section></div>}
  </section>;
}
