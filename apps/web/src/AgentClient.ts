import {useCallback, useEffect, useRef, useState} from 'react';
import type {StudySource} from './StudyWorkspace';
import type {MethodState} from './WorkspaceMethods';
import type {WorkspaceAction,WorkspaceRef} from './workspaceReferences';
import type {Activity} from './desktopData';

export type StudyPage = StudySource & {index?:number; marks?:string[]; role?:'topic'|'scope'|'lesson'};
export type Question = {id:string; prompt:string; header?:string; multi_select?:boolean; options?:{label:string; description?:string}[]};
export type MasteryCard = {question_id:string; prompt:string; question_type?:string; objective?:{name?:string}; options?:{label:string; body:string}[]; questions?:MasteryCard[]};
export type MasteryGrade = {question_id:string; is_correct:boolean|null; final?:boolean; needs_clarification?:boolean; feedback?:string; explanation?:string; correct_label?:string; correct_body?:string; learner_answer?:string};
export type SemesterPlan={state:string;course_id?:string;title?:string;note_id?:string;addition_id?:string;
  labels?:string[];coverage?:string[];gaps?:string[];chapters?:string[];links?:import('./ChatMarkdown').EvidenceLink[]};
export type ResearchProgress={semester?:boolean;title?:string;status?:string;committing?:boolean;scope:'web'|'course';stage:string;effort:string;materials:string[];tools:{name:string;status:string;host?:string}[]};
export type ResearchOutline = {progress?:ResearchProgress;topic:string;sub_topics:{title:string;overview?:string}[];research_config?:Record<string,unknown>};
export type Visualization = {schema_version:string;render_type:string;payload:{format:string;data:unknown};presentation?:{title?:string;description?:string;alt_text?:string}};
export type Product = {mastery_question?:MasteryCard; mastery_grade?:MasteryGrade; mastery_closed?:{question_id:string}; research_outline?:ResearchOutline;visualization?:Visualization;research_report?:{partial?:boolean;failed_block_titles?:string[]}; [key:string]:unknown};
export type ChatFile = {id:string; name:string; size:number; preparation?:string; coverage?:{missing:string;included:string;count:number;first:number}};
export type AgentMessage = {id:string; ordinal?:number; role:string; text:string; run_id?:string; data:{
  semester?:SemesterPlan;
  lesson_change?:import("./LessonChange").Change;
  classroom_clip?:StudySource & {start_ms:number;end_ms:number;lesson_starts:number};
  line_plot?:import("./LineExplorer").LineParameters;
  comparison?:StudySource & {note_id:string;revision:number;title:string;image_id?:string;old_label:string;new_label?:string;old_course:string};
  exam?:import("./ConversationTools").ExamCard;
  research_progress?:ResearchProgress;research_from?:string;research_state?:string;research_origin?:StudySource;research_outline_items?:ResearchOutline['sub_topics'];
  products?:Product[]; kind?:string;schedule_id?:string;title?:string;state?:string;action_text?:string;
  context?:{line_state?:import("./LineExplorer").LineTrial;explicit?:boolean;method?:LearningMethod;method_state?:MethodState;workspace_unavailable?:boolean;workspace_ref?:string;workspace?:WorkspaceRef;quoted_message_id?:string;exam_ref?:{paper:string;question?:string};knowledge_ids?:string[];knowledge_titles?:string[];source?:StudySource;note_id?:string;
    help_level?:'light'|'medium'|'deep';reasoning_effort?:'auto'|'high';research_scope?:'course'|'web'};
  can_restore?:boolean;failure_reason?:string;can_retry?:boolean;preferences?:{help_level:string;reasoning_effort:string;profile:boolean;method?:LearningMethod};
  next_action?:{label:string;activity_id?:string;source?:StudySource;workspace_ref?:string};
  files?:ChatFile[]; mastery_answer?:{question_id:string;text:string}; completed_skip?:{question_id:string}; receipts?:any[];
  study_skill?:string; activities?:Activity[]; study_source?:StudySource; study_receipt?:string;
  study_now?:{id:string;action:string;anchor?:string};
  study_week?:string;
  teaching?:import("./evidence").Teaching;
  opportunity?:import("./experiments").Offer;
  study_pages?:StudyPage[];
  reference_pages?:StudyPage[];
  page_fallback?:boolean;
  page_wait?:string;
  study_guide?:{root:string;anchor:string;step:number;course:string;expires:number;support?:StudySource;intro?:string;
    basis?:'general';status:'active'|'advanced'|'expired'|'closed'};
  guide_options?:{anchor:string;course:string;step:number;goal:string}[];
  guide_retry?:string;
  guide_recall?:{start:string;relation:string;end:string};
  guide_material?:{anchor:string;course_id:string;course:string;status:'empty'|'missing'|'pending'|'unreadable'|'ready';expires:number};
  study_prompt?:{question:string;options:string[]};
  study_issue?:{missing:number;message:string};
  reminders?:ReminderView[];
  study_retry?:string;
  material_prompt?:string;
  study_materials?:(ChatFile & {index:number;course?:string;term?:string;course_id?:string;page?:number})[];
  study_resumed?:string;
}};
export type ReminderView = {goal_id:string; title?:string; remind_at?:number; notify_at?:number; timezone?:string; delivery:string};
export type AgentRun = {may_open?:boolean;workspace_action?:WorkspaceAction;research_progress?:ResearchProgress;id:string; conversation_id:string; engine:string; capability:string; state:string; answer:string; background_research?:boolean;waiting?:{text:string; questions:Question[]}|null; error:string};
export type Conversation = {supports_high?:boolean;id:string; before?:number|null; title:string; updated:number; messages:AgentMessage[]; active_run:AgentRun|null;research_run?:AgentRun|null};
export type LearningMethod='visual'|'research'|'exam'|'socratic'|'feynman';
export type TurnOptions = {line_state?:import("./LineExplorer").LineTrial;view_id?:string;focus_epoch?:number;help_level?:'light'|'medium'|'deep';reasoning_effort?:'auto'|'high';method?:LearningMethod;method_state?:MethodState;workspace_ref?:string;quoted_message_id?:string;exam_ref?:{paper:string;question?:string};attachment_ids?:string[];engine?:string; capability?:string; config?:Record<string,unknown>; source?:Record<string,unknown>; note_id?:string;knowledge_ids?:string[];research_from?:string; mastery_answer?:{question_id:string; text:string; answers?:Record<string,string>}; mastery_skip?:{question_id:string}};
export const terminal = (state:string) => ['completed','failed','cancelled','interrupted'].includes(state);

export class AgentError extends Error { constructor(message:string, readonly status=0) {super(message);} }
export async function agentCall<T>(path:string, init:RequestInit={}, signal?:AbortSignal):Promise<T> {
  const response=await fetch('/api/agent/'+path,{...init,signal,headers:{'Content-Type':'application/json','X-Learning-Client':'1',...init.headers}});
  if(!response.ok){const data=await response.json().catch(()=>({}));throw new AgentError(typeof data.detail==='string'?data.detail:'暂时无法处理，请稍后重试',response.status);}
  return response.status===204 ? undefined as T : response.json();
}
const post=(body:unknown)=>({method:'POST',body:JSON.stringify(body)});
const errorText=(error:unknown)=>error instanceof AgentError?error.message:'连接中断，执行记录会保留';

/** The reader can detach; only the explicit cancel command stops native work. */
export function useAgentConversation(active:boolean, initialConversationId?:string, onAction?:(value:WorkspaceAction)=>void) {
  const actionHandler=useRef(onAction);
  actionHandler.current=onAction;
  const [conversation,setConversation]=useState<Conversation|null>(null);
  const [run,setRun]=useState<AgentRun|null>(null);
  const [partial,setPartial]=useState('');
  const [error,setError]=useState('');
  const [connecting,setConnecting]=useState(false);
  const [submitting,setSubmitting]=useState(false);
  const [retryable,setRetryable]=useState(false);
  const [progress,setProgress]=useState<{key:string;phase:string}>({key:'',phase:''});
  const [reading,setReading]=useState<{key:string;pages:StudyPage[]}>({key:'',pages:[]});
  const phase=progress.key===run?.id?progress.phase:'';
  const readingPages=reading.key===run?.id&&run&&!terminal(run.state)?reading.pages:[];
  // Keep the stream position when the same conversation moves between the
  // side panel and full-screen chat. Derived snapshots have no event ID.
  const cursors=useRef(new Map<string,number>());
  const selected=useRef<string|null>(initialConversationId ?? null), alive=useRef(true), epoch=useRef(0),running=useRef<AgentRun|null>(null);
  running.current=run;
  type PendingTurn={conversation:string;retryRun?:string; body:Record<string,unknown>;accepted?:()=>void;rejected?:()=>void};
  const pending=useRef<PendingTurn|null>(null);
  const lastCommand=useRef<{run:string; kind:string; body:Record<string,unknown>}|null>(null);

  const apply=useCallback((value:Conversation,replace=false)=>{
    setConversation(previous=>{
      if(replace||previous?.id!==value.id||!value.messages.length)return value;
      const first=value.messages[0].ordinal;
      const older=previous.messages.filter(m=>first!==undefined&&m.ordinal!==undefined&&m.ordinal<first);
      const before=older.length?previous.before:value.before;
      return {...value,before,messages:[...older,...value.messages]};
    });setRun(value.active_run);setPartial(old=>value.active_run?.id===running.current?.id&&old?old:value.active_run?.answer||'');},[]);
  // Only the newest read of this conversation can reconcile the local turn.
  const readVersion=useRef(0);
  const reload=useCallback(async()=>{
    if(pending.current)return;
    const token=epoch.current,version=++readVersion.current;
    try{
      const value=selected.current?await agentCall<Conversation>('conversations/'+selected.current+'?limit=60'):await agentCall<Conversation>('current?limit=60',post({}));
      if(!alive.current||token!==epoch.current||version!==readVersion.current)return;
      selected.current=value.id; apply(value);setConnecting(false);
      return value;
    }catch(e){if(alive.current&&token===epoch.current&&version===readVersion.current){setError(errorText(e));setConnecting(false);}}
  },[apply]);
  useEffect(()=>{alive.current=true;return()=>{alive.current=false;epoch.current++;};},[]);
  // A confirmed report has its own run and native session. Poll its durable
  // state without consuming the foreground stream or replacing a local draft.
  const research=conversation?.research_run;
  useEffect(()=>{
    if(!active||!research)return;
    const abort=new AbortController();
    let polling=false;
    const timer=window.setInterval(async()=>{
      if(polling||document.hidden||pending.current)return;
      polling=true;
      try{
        const next=await agentCall<AgentRun>('runs/'+research.id,{},abort.signal);
        if(abort.signal.aborted||pending.current)return;
        if(terminal(next.state)){await reload();return;}
        setConversation(old=>old?.research_run?.id===next.id?{...old,research_run:next}:old);
      }catch{ /* A transient network error must not cancel either run. */ }
      finally{polling=false}
    },2500);
    return()=>{abort.abort();window.clearInterval(timer)};
  },[active,research?.id,reload]);
  useEffect(()=>{
    if(!active)return;
    void reload();
    const timer=window.setInterval(()=>{if(document.visibilityState==='visible'&&!running.current)void reload();},10000);
    const refresh=()=>{if(document.visibilityState==='visible')void reload();};
    document.addEventListener('visibilitychange',refresh);
    return()=>{clearInterval(timer);document.removeEventListener('visibilitychange',refresh);};
  },[active,reload]);

  useEffect(()=>{
    if(!active||!run||terminal(run.state))return;
    const controller=new AbortController(), key=run.id;
    let cursor=cursors.current.get(key)||0, failures=0;
    const watch=async()=>{
      while(!controller.signal.aborted){
        let reader:ReadableStreamDefaultReader<string>|undefined;
        try{
          const response=await fetch(`/api/agent/runs/${key}/events?follow=true&after=${cursor}`,{signal:controller.signal,headers:{'X-Learning-Client':'1'}});
          if(!response.ok)throw new AgentError('无法读取任务进度',response.status);
          reader=response.body?.pipeThrough(new TextDecoderStream()).getReader();
          if(!reader)throw new Error('浏览器无法读取回复流');
          let buffer='',ended=false,runError='';
          while(!controller.signal.aborted){
            const chunk=await reader.read();if(chunk.done)break;buffer+=chunk.value;
            let newline;
            while((newline=buffer.indexOf('\n'))>=0){
              const line=buffer.slice(0,newline);buffer=buffer.slice(newline+1);if(!line.trim())continue;
              const event=JSON.parse(line), data=event.data||{};
              if(controller.signal.aborted)return;
              if(Number.isSafeInteger(event.id)&&event.id>0){
                if(event.id<=cursor)continue;
                cursor=event.id;
                cursors.current.set(key,cursor);
              }
              failures=0;setConnecting(false);
              if(event.event==='workspace_action'&&data.run_id===key)actionHandler.current?.(data);
              if(event.event==='answer')setPartial(data.text||'');
              if(event.event==='status')setProgress({key,phase:data.phase||''});
              if(event.event==='study_start')setReading({key,pages:data.pages||[]});
              if(event.event==='waiting'){
                setRun(previous=>previous?.id===key?{...previous,state:'waiting_input',waiting:data}:previous);
                setPartial('');void reload();
              }
              if(event.event==='command_ack'&&data.accepted&&data.kind==='reply')setRun(previous=>previous?.id===key?{...previous,state:'running',waiting:null}:previous);
              if(event.event==='snapshot'){
                setRun(data);
                if(terminal(data.state)){if(data.error)runError=data.error;ended=true;}
              }
              if(event.event==='terminal'){if(data.error)runError=data.error;ended=true;}
            }
          }
          if(ended){
            const fresh=await reload();
            if(runError&&fresh&&!fresh.messages.some(m=>m.run_id===key&&m.data.failure_reason))setError(runError);
            cursors.current.delete(key);return;
          }
          throw new Error('回复流中断');
        }catch(e){
          if(controller.signal.aborted)return;
          if(e instanceof AgentError&&[401,403,404].includes(e.status)){setError(errorText(e));return;}
          setConnecting(true);failures++;
          // Re-read a durable snapshot before attaching to the cursor again.
          try{const current=await agentCall<AgentRun>('runs/'+key,{},controller.signal);setRun(current);
            if(current.workspace_action&&current.workspace_action.run_id===key)actionHandler.current?.(current.workspace_action);
            if(terminal(current.state)){cursors.current.delete(key);const fresh=await reload();if(current.error&&fresh&&!fresh.messages.some(m=>m.run_id===key&&m.data.failure_reason))setError(current.error);return;}
          }catch{ /* The existing task stays intact while the connection recovers. */ }
          await new Promise<void>(resolve=>{const timer=window.setTimeout(resolve,Math.min(3000,failures*500));controller.signal.addEventListener('abort',()=>{clearTimeout(timer);resolve();},{once:true});});
        }finally{await reader?.cancel().catch(()=>{});reader?.releaseLock();}
      }
    };
    void watch();return()=>controller.abort();
  },[active,run?.id,reload]);

  const submit=async(request:PendingTurn)=>{
    ++readVersion.current;
    setSubmitting(true);setRetryable(false);setError('');lastCommand.current=null;
    try{
      const value=await agentCall<AgentRun>(request.retryRun?'runs/'+request.retryRun+'/retry':`conversations/${request.conversation}/turns`,post(request.body));
      if(!alive.current||selected.current!==request.conversation)return;
      pending.current=null;
      if(value.background_research)setConversation(old=>old?{...old,research_run:value}:old);
      else{setRun(value);setPartial(value.answer)}
      request.accepted?.();
      const fresh=await reload();
      // A local action may finish before React subscribes to its stream.
      // Fetch its still-pending action only for the originating submission.
      if(value.may_open && fresh && !fresh.active_run && selected.current===request.conversation) {
        const finished=value.workspace_action?value:await agentCall<AgentRun>('runs/'+value.id).catch(()=>null);
        const action=finished?.workspace_action;
        if(action && action.run_id===value.id && alive.current && selected.current===request.conversation)
          actionHandler.current?.(action);
      }
    }catch(e){
      if(!alive.current)return;
      // A gateway timeout can occur after the backend accepted this UUID.
      if(e instanceof AgentError&&e.status&&![502,504].includes(e.status)){
        pending.current=null;setRetryable(false);request.rejected?.();await reload();
      }
      else setRetryable(true);
      setError(errorText(e));throw e;
    }finally{if(alive.current)setSubmitting(false);}
  };
  const send=async(text:string,options:TurnOptions={},files:ChatFile[]=[],accepted?:()=>void,rejected?:()=>void)=>{
    if(!conversation||submitting||pending.current||run&&!terminal(run.state))return false;
    const id=crypto.randomUUID();
    const request={conversation:conversation.id,accepted,rejected,body:{id,text,engine:'qwenpaw',capability:'chat',...options}};
    pending.current=request;
    setConversation(value=>value?{...value,messages:[...value.messages,{id,role:'user',text,data:{files}}]}:value);
    await submit(request);return true;
  };
  const retryQuestion=async(id:string)=>{
    if(!conversation||submitting||pending.current||run&&!terminal(run.state)||conversation.messages.at(-1)?.run_id!==id)return;
    const request={conversation:conversation.id,body:{},retryRun:id};
    pending.current=request;
    await submit(request);
  };
  const command=async(kind:'reply'|'cancel',text='',answers:{questionId:string;text:string}[]=[])=>{
    if(!run)return;
    const data={text,answers};
    const old=lastCommand.current;
    const body=old?.run===run.id&&old.kind===kind&&old.body.text===text&&JSON.stringify(old.body.answers)===JSON.stringify(answers)?old.body:{id:crypto.randomUUID(),...data};
    ++readVersion.current;
    lastCommand.current={run:run.id,kind,body};
    setError('');setSubmitting(true);
    try{await agentCall('runs/'+run.id+'/'+kind,post(body));lastCommand.current=null;await reload();}
    catch(e){setError(errorText(e));throw e;}
    finally{setSubmitting(false);}
  };
  const choose=async(id?:string)=>{
    if(submitting||pending.current)return;
    const token=++epoch.current;setError('');
    try{
      if(!id){const value=await agentCall<Conversation>('conversations',post({id:crypto.randomUUID()}));id=value.id;}
      const value=await agentCall<Conversation>('current?limit=60',post({id}));
      if(alive.current&&token===epoch.current){selected.current=value.id;apply(value,true);}
    }catch(e){if(alive.current)setError(errorText(e));}
  };
  async function loadOlder(){
    if(!conversation?.before)return;
    const {id,before}=conversation;
    const page=await agentCall<Conversation>('conversations/'+id+'?limit=60&before='+before);
    setConversation(value=>value?.id===id&&value.before===before?{
      ...value,before:page.before,messages:[...page.messages,...value.messages],
    }:value);
  }
  return {conversation,run,partial,loadOlder,error,setError,connecting,submitting,retryable,phase,readingPages,reload,send,retryQuestion,command,choose,
    retry:async()=>{if(pending.current)await submit(pending.current);else await reload();}};
}
