import {useEffect,useState,useRef} from 'react';
import {agentCall,type Conversation,type AgentRun} from './AgentClient';
type Job={id:string;title:string;text:string;enabled:boolean;conversation_id?:string;schedule:{run_at?:string};state?:{last_status?:string;next_run_at?:string;last_error?:string}};
const post=(data:unknown)=>({method:'POST',body:JSON.stringify(data)});
export function AgentTasks({onOpen}:{onOpen:(conversation:string)=>void}){
  const [jobs,setJobs]=useState<Job[]>([]),[selected,setSelected]=useState<Job|null>(null),[form,setForm]=useState(false),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const [title,setTitle]=useState(''),[text,setText]=useState(''),[at,setAt]=useState('');
  const formId=useRef(crypto.randomUUID()),command=useRef<{key:string;id:string}|null>(null);
  async function load(){try{setJobs(await agentCall<Job[]>('schedules'));setError('');}catch(e){setError((e as Error).message);}}
  useEffect(()=>{void load();const timer=setInterval(load,10000);return()=>clearInterval(timer);},[]);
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
  async function current(){return await agentCall<Conversation>('current',post({}));}
  async function save(){
    try{const c=await current();await operation('schedules'+(selected?'/'+selected.id:''),{id:formId.current,conversation_id:selected?.conversation_id||c.id,title,text,run_at:new Date(at).toISOString(),timezone:Intl.DateTimeFormat().resolvedOptions().timeZone||'Asia/Shanghai'},selected?'PUT':'POST');}
    catch(e){setError((e as Error).message);}
  }
  async function act(action:string){if(!selected)return;try{const c=await current(),key=selected.id+':'+action;if(command.current?.key!==key)command.current={key,id:crypto.randomUUID()};await operation('schedules/'+selected.id+'/action',{id:command.current.id,conversation_id:selected.conversation_id||c.id,action});}catch(e){setError((e as Error).message);}}
  const status=(job:Job)=>job.state?.last_status==='running'?'正在处理':job.state?.last_status==='error'?'这次运行未成功':!job.enabled?'已暂停':job.state?.last_status==='success'?'已运行，查看结果':job.schedule.run_at?new Date(job.schedule.run_at).toLocaleString('zh-CN'):'已安排';
  return <section className="agent-tasks"><div className="calm-section-label">安排阿蓝做的事<button type="button" onClick={()=>{formId.current=crypto.randomUUID();setSelected(null);setTitle('');setText('');setAt('');setForm(true);}}>安排任务</button></div>
    {error&&<p role="alert">{error}</p>}{jobs.map(job=><button type="button" className="calm-task" key={job.id} onClick={()=>setSelected(job)}><strong>{job.title}</strong><small>{status(job)}</small></button>)}
    {!jobs.length&&<p className="calm-muted">把需要在指定时间处理的事交给阿蓝。</p>}
    {(selected||form)&&<div className="calm-overlay" onClick={()=>{if(!busy){setSelected(null);setForm(false);}}}><section className="calm-sheet" role="dialog" aria-modal="true" aria-label={form?'安排任务':selected!.title} onClick={e=>e.stopPropagation()}><h2>{form?'安排任务':selected!.title}</h2>
      {form?<form onSubmit={e=>{e.preventDefault();void save();}}><label>任务名称<input required maxLength={160} value={title} onChange={e=>setTitle(e.target.value)}/></label><label>让阿蓝做什么<textarea required rows={4} maxLength={8000} value={text} onChange={e=>setText(e.target.value)} placeholder="例如：整理这门课今天的笔记，生成复习提纲"/></label><label>执行时间<input required type="datetime-local" value={at} onChange={e=>setAt(e.target.value)}/></label><button className="agent-card-submit" disabled={busy}>保存任务</button></form>:<><p>{selected!.text}</p><p className="calm-muted">{status(selected!)}</p>{selected!.conversation_id&&<button type="button" disabled={busy} onClick={()=>{onOpen(selected!.conversation_id!);setSelected(null);}}>查看对话与结果</button>}<button type="button" disabled={busy} onClick={()=>{formId.current=crypto.randomUUID();setTitle(selected!.title);setText(selected!.text);setAt(selected!.schedule.run_at?new Date(new Date(selected!.schedule.run_at).getTime()-new Date().getTimezoneOffset()*60000).toISOString().slice(0,16):'');setForm(true);}}>修改任务与时间</button><button type="button" disabled={busy} onClick={()=>void act(selected!.enabled?'pause':'resume')}>{selected!.enabled?'暂停后续执行':'继续任务'}</button><button type="button" disabled={busy} onClick={()=>void act('delete')}>取消后续执行</button></>}
      {error&&<p role="alert">{error}</p>}<button type="button" disabled={busy} onClick={()=>{setSelected(null);setForm(false);}}>关闭</button>
    </section></div>}
  </section>;
}
