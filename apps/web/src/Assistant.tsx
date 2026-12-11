import {DesktopDialog} from "./DesktopDialog";
import {CalmIcon} from "./CalmIcon";
import ChatMarkdown from "./ChatMarkdown";
import {useEffect,useRef,useState,type DragEvent,type FormEvent,type KeyboardEvent} from "react";
import type {StudySource} from "./StudyWorkspace";
import type {CitationSource} from "./RichContent";
import {agentCall,AgentError,terminal,useAgentConversation,type ChatFile,type Conversation,type MasteryGrade,type TurnOptions} from "./AgentClient";
import {Clarification,MasteryQuestion,ResearchPlan,NativeVisualization,NativeReport} from "./AgentProducts";
import "./Agent.css";
import {SpeechPractice} from './SpeechPractice';
import {AgentKnowledge} from './AgentKnowledge';

export type StepTrace = { name: string; label: string; state?: string };
export type CoEditReceipt = {
  kind: "note" | "annotation";
  note_id?: string;
  asset_id?: string;
  title: string;
  page?: number;
  revision?: number;
  version?: string;
  line_count: number;
  preview: string;
};

type Message = {
  role: string;
  text: string;
  sources: CitationSource[];
  steps?: StepTrace[];
  receipts?: CoEditReceipt[];
};

export type ActiveContext = {
  course?: string;
  course_id?: string;
  asset_id?: string;
  asset_name?: string;
  page?: number;
  note_id?: string;
  note_title?: string;
  recording_id?: string;
  start_ms?: number;
};

export type ProactiveBrief = {
  id: string;
  edition: number;
  kind: string;
  course: string;
  body: string;
  reason: string;
  state: string;
  expires?: number;
  citation: {
    segment: number;
    quote: string;
    start_ms: number;
    recording_id: string;
    material_id: string | null;
    chapter: string;
  };
};

export type LessonBrief = {
  id: string;
  course: string;
  starts: number;
  ends: number;
  cancelled: boolean;
  location?: string;
};

type Props = {
  onMenu?: () => void;
  onRecord?: () => void;
  userName?: string;
  openStudy: (source: StudySource) => void;
  active: boolean;
  compact: boolean;
  studioOpen?: boolean;
  toggleStudio?: () => void;
  adviceCount: number;
  proactiveItems?: ProactiveBrief[];
  upcomingLesson?: LessonBrief | null;
  activeLesson?: LessonBrief | null;
  viewAdvice: () => void;
  onAdviceAction?: (item: ProactiveBrief, action: "seen" | "later" | "ignore") => Promise<void>;
  activeContext?: ActiveContext | null;
  onClearContext?: () => void;
  externalPrompt?: { seq: number; text: string; autoSend?: boolean; conversationId?:string } | null;
  onOpenMemory?: () => void;
  onWorkspaceMutated?: (receipts: CoEditReceipt[]) => void;
  onSaveAnswer?: (text: string) => void;
  onCreateFollowupGoal?: (title: string, course?: string) => Promise<void>;
};

type DraftFile = {id:string; conversation:string; course?:string; file:File; saved?:ChatFile; error?:string};

export function Assistant(props: Props) {
  const {active,compact,onMenu,onRecord,activeContext,onClearContext,externalPrompt,onSaveAnswer,onWorkspaceMutated}=props;
  const client=useAgentConversation(active);
  const [anchored,setAnchored]=useState<ActiveContext|null>(null);
  const [draft,setDraft]=useState(''),[mode,setMode]=useState('chat');
  const [draftFiles,setDraftFiles]=useState<DraftFile[]>([]);
  const filePicker=useRef<HTMLInputElement>(null);
  const [sheet,setSheet]=useState<''|'add'|'history'|'import'|'knowledge'|'speech'>('');
  const [knowledgeIds,setKnowledgeIds]=useState<string[]>([]),[knowledgeTitles,setKnowledgeTitles]=useState<string[]>([]);
  const [history,setHistory]=useState<Conversation[]>([]),[archived,setArchived]=useState(false);
  const [nativeEngine,setNativeEngine]=useState('deeptutor'),[nativeRows,setNativeRows]=useState<{id:string;title:string;engine:string}[]>([]);
  const [nativeSources,setNativeSources]=useState<{id:string;title:string}[]>([]),[nativeSource,setNativeSource]=useState('');
  const [importing,setImporting]=useState(false),[nativeOffset,setNativeOffset]=useState(0);
  const [searchOpen,setSearchOpen]=useState(false),[search,setSearch]=useState('');
  const [matches,setMatches]=useState<{id:string;text:string}[]>([]);
  const [focused,setFocused]=useState('');
  const [historical,setHistorical]=useState<Conversation|null>(null);
  const [olderBusy,setOlderBusy]=useState(false);
  const articles=useRef(new Map<string,HTMLElement>());
  const [assessment,setAssessment]=useState<{id:string;ends_at:number|null}|null>(null);
  const [assessmentOpen,setAssessmentOpen]=useState(false),[assessmentEnd,setAssessmentEnd]=useState('');
  const [assessmentBusy,setAssessmentBusy]=useState(false);
  const [chatMenu,setChatMenu]=useState(false);
  const [messageMenu,setMessageMenu]=useState<string|null>(null),[dragging,setDragging]=useState(false),[away,setAway]=useState(false);
  const log=useRef<HTMLDivElement>(null),field=useRef<HTMLTextAreaElement>(null),stick=useRef(true),handled=useRef(0);
  const notified=useRef<Set<string>|null>(null);
  const waiting=client.run?.state==='waiting_input',busy=!!client.run&&!terminal(client.run.state)&&!waiting;
  const loaded=!!client.conversation, disabled=client.submitting||client.retryable;
  const attachments=draftFiles.filter(item=>item.conversation===client.conversation?.id);
  const attachmentsPending=!waiting&&attachments.some(item=>!item.saved);
  const canAttach=loaded&&!busy&&!waiting&&!disabled&&attachments.length<5;
  useEffect(()=>{
    if(!active)return;
    let cancelled=false;
    const update=()=>void agentCall<typeof assessment>('assessment').then(value=>{if(!cancelled)setAssessment(value);}).catch(()=>{});
    update();const timer=setInterval(update,15000);
    return()=>{cancelled=true;clearInterval(timer);};
  },[active,client.run?.state]);
  const modes:Record<string,string>={chat:'对话',deep_solve:'深入解题',mastery_path:'引导学习',deep_question:'练习',deep_research:'研究',visualize:'可视化'};
  const messages=(historical||client.conversation)?.messages||[];
  useEffect(()=>{setHistorical(null);setFocused('');},[client.conversation?.id]);
  useEffect(()=>{
    if(!searchOpen||!search.trim()||!client.conversation?.id){setMatches([]);return;}
    const control=new AbortController();
    const timer=setTimeout(()=>void agentCall<typeof matches>('conversations/'+client.conversation!.id+'/search?q='+encodeURIComponent(search.trim()),{},control.signal)
      .then(setMatches).catch(()=>{}),180);
    return()=>{clearTimeout(timer);control.abort();};
  },[searchOpen,search,client.conversation?.id]);
  useEffect(()=>{const context=[...(client.conversation?.messages||[])].reverse().find(m=>m.role==='user')?.data.context;setKnowledgeIds(context?.knowledge_ids||[]);setKnowledgeTitles(context?.knowledge_titles||[]);},[client.conversation?.id]);
  const grades=new Map<string,MasteryGrade>(),settled=new Set<string>();
  for(const message of messages){
    for(const product of message.data.products||[])if(product.mastery_grade){grades.set(product.mastery_grade.question_id,product.mastery_grade);if(product.mastery_grade.final!==false)settled.add(product.mastery_grade.question_id);}
    for(const product of message.data.products||[])if(product.mastery_closed)settled.add(product.mastery_closed.question_id);
    if(message.data.completed_skip)settled.add(message.data.completed_skip.question_id);
  }
  useEffect(()=>{if(focused)articles.current.get(focused)?.scrollIntoView({block:'center'});},[focused,historical]);
  const context=anchored||activeContext;
  const contextLabel=context?.asset_name ? context.asset_name+(context.page?' · 第 '+context.page+' 页':'') : context?.note_title||context?.course||'';
  const knownReceipts=onWorkspaceMutated;
  useEffect(()=>{
    if(!client.conversation)return;
    if(!notified.current){notified.current=new Set(messages.map(m=>m.id));return;}
    for(const message of messages)if(!notified.current.has(message.id)){
      notified.current.add(message.id);if(message.data.receipts?.length)knownReceipts?.(message.data.receipts);
    }
  },[client.conversation,knownReceipts]);
  useEffect(()=>{if(active&&!historical&&stick.current&&log.current)log.current.scrollTop=log.current.scrollHeight;},[active,client.conversation,client.partial,client.run?.waiting,compact]);
  useEffect(()=>{const el=field.current;if(el){el.style.height='auto';el.style.height=Math.min(el.scrollHeight,130)+'px';}},[draft,compact]);
  useEffect(()=>{if(externalPrompt&&loaded&&externalPrompt.seq!==handled.current){handled.current=externalPrompt.seq;setAnchored(!externalPrompt.conversationId&&activeContext&&(activeContext.asset_id||activeContext.note_id||activeContext.recording_id)?activeContext:null);setDraft(externalPrompt.text);if(externalPrompt.conversationId)void client.choose(externalPrompt.conversationId);if(externalPrompt.text)field.current?.focus();if(externalPrompt.autoSend&&!busy&&!waiting)void sendText(externalPrompt.text,{});}},[externalPrompt,loaded]);
  const fail=(e:unknown)=>client.setError(e instanceof Error?e.message:'暂时无法处理');
  async function older(){
    if(olderBusy||historical||!client.conversation?.before)return;
    const el=log.current;if(!el)return;
    setOlderBusy(true);
    const offset=el.scrollTop, height=el.scrollHeight;
    try{await client.loadOlder();requestAnimationFrame(()=>{el.scrollTop=offset+el.scrollHeight-height;});}
    catch(e){fail(e);}finally{setOlderBusy(false);}
  }
  async function locate(id:string){
    try{
      stick.current=false;setAway(true);
      if(!articles.current.has(id)){
        const value=await agentCall<Conversation>('conversations/'+client.conversation!.id+'/messages/'+id+'/context');
        setHistorical(value);
      }
      setFocused(id);setSearchOpen(false);
      requestAnimationFrame(()=>articles.current.get(id)?.scrollIntoView({block:'center'}));
    }catch(e){fail(e);}
  }
  function latest(){
    setHistorical(null);setFocused('');stick.current=true;setAway(false);
    requestAnimationFrame(()=>{if(log.current)log.current.scrollTop=log.current.scrollHeight;});
  }
  function options():TurnOptions{
    const source:Record<string,unknown>={};
    if(context?.course_id)source.course_id=context.course_id;
    if(context?.asset_id){source.asset_id=context.asset_id;source.page=context.page||1;}
    if(context?.recording_id)source.recording_id=context.recording_id;
    return {engine:mode==='chat'?'qwenpaw':'deeptutor',capability:mode,...(mode==='chat'?{config:{auto_route:true}}:{}),knowledge_ids:knowledgeIds,...(Object.keys(source).length?{source}:{}),...(context?.note_id?{note_id:context.note_id}:{})};
  }
  async function uploadAttachment(item:DraftFile){
    setDraftFiles(old=>old.map(file=>file.id===item.id?{...file,error:undefined}:file));
    try{
      if(item.file.size>64*1024*1024)throw new Error('文件上限为 64 MiB');
      const params=new URLSearchParams({name:item.file.name,upload_id:item.id});
      if(item.course)params.set('course_id',item.course);
      else params.set('suggest_course','true');
      const response=await fetch('/api/files?'+params,{
        method:'POST',body:item.file,headers:{'X-Learning-Client':'1'},
      });
      if(!response.ok){
        const data=await response.json().catch(()=>({}));
        throw new Error(typeof data.detail==='string'?data.detail:'上传失败，请重试');
      }
      const {id,name,size}=await response.json() as ChatFile;
      setDraftFiles(old=>old.map(file=>file.id===item.id?{...file,saved:{id,name,size}}:file));
      onWorkspaceMutated?.([]);
    }catch(e){
      const error=e instanceof Error?e.message:'上传失败，请重试';
      setDraftFiles(old=>old.map(file=>file.id===item.id?{...file,error}:file));
    }
  }
  function attach(files:File[]){
    const conversation=client.conversation?.id;
    if(!canAttach||!conversation||!files.length)return;
    const items=files.slice(0,5-attachments.length).map(file=>({
      id:crypto.randomUUID(),conversation,course:context?.course_id,file,
    }));
    if(items.length<files.length)fail(new Error('一条消息最多添加 5 个附件'));
    setDraftFiles(old=>[...old,...items]);
    for(const item of items)void uploadAttachment(item);
  }
  async function sendText(raw:string,override?:TurnOptions){
    const files=waiting||override?[]:attachments.flatMap(item=>item.saved?[item.saved]:[]);
    const text=raw.trim()||(files.length?'请帮我看一下这些附件。':'');
    if(!text||!loaded||disabled||busy||(!override&&attachmentsPending))return;
    stick.current=true;setAway(false);setDraft('');setHistorical(null);setFocused('');
    if(matchMedia('(max-width:760px)').matches)field.current?.blur();
    try{
      if(waiting&&!override)await client.command('reply',text);
      else if(!await client.send(text,{...options(),...override,...(files.length?{attachment_ids:files.map(file=>file.id)}:{})},files)){
        setDraft(raw);
        return;
      }
    }catch(e){if(e instanceof AgentError&&e.status){setDraft(raw);return;}}
    setDraftFiles(old=>old.filter(item=>!files.some(file=>file.id===item.id)));
    setAnchored(null);
  }
  async function collect(messageId:string,index?:number){
    if(!client.conversation)return;
    try{
      const note=await agentCall<{source:StudySource;id:string}>('conversations/'+client.conversation.id+'/messages/'+messageId+'/collect',
        {method:'POST',body:JSON.stringify({course_id:context?.course_id,visualization:index})});
      props.openStudy({...note.source,note_id:note.id});
    }catch(e){fail(e);}
  }
  async function showHistory(showArchived=archived){
    setSheet('history');setArchived(showArchived);
    try{setHistory(await agentCall<Conversation[]>('conversations?archived='+showArchived));}catch(e){fail(e);}
  }
  async function showNative(engine=nativeEngine,offset=0,source=''){
    setSheet('import');setNativeEngine(engine);setImporting(true);setNativeOffset(offset);
    try{const sources=await agentCall<typeof nativeSources>('native/sources?engine='+engine);setNativeSources(sources);const selected=source||sources[0]?.id||'';setNativeSource(selected);const rows=await agentCall<typeof nativeRows>(`native/sessions?engine=${engine}&offset=${offset}${selected?'&source_id='+selected:''}`);setNativeRows(old=>offset?[...old,...rows]:rows);}catch(e){fail(e);}finally{setImporting(false);}
  }
  async function importNative(id:string){
    setImporting(true);
    try{const result=await agentCall<Conversation>('native/import',{method:'POST',body:JSON.stringify({engine:nativeEngine,source_id:nativeSource||undefined,native_id:id,id:crypto.randomUUID()})});await client.choose(result.id);setSheet('');}
    catch(e){fail(e);}finally{setImporting(false);}
  }
  async function archiveConversation(item:Conversation){
    try{await agentCall('conversations/'+item.id,{method:'PATCH',body:JSON.stringify({archived:!archived})});await showHistory();if(item.id===client.conversation?.id)await client.choose((await agentCall<Conversation>('current',{method:'POST',body:'{}'})).id);}
    catch(e){fail(e);}
  }
  function drop(e:DragEvent<HTMLElement>){if(!e.dataTransfer.files.length)return;e.preventDefault();setDragging(false);attach(Array.from(e.dataTransfer.files));}
  function key(e:KeyboardEvent<HTMLTextAreaElement>){if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();void sendText(draft);}}
  return <section className={'assistant'+(dragging?' assistant--dragging':'')} aria-label="阿蓝对话" onDragOver={e=>{if(e.dataTransfer.types.includes('Files')){e.preventDefault();setDragging(canAttach);}}} onDragLeave={()=>setDragging(false)} onDrop={drop}>
    <header className="assistant-head"><h1>{compact?'阿蓝伴读':client.conversation?.title||'与阿蓝的对话'}</h1><div className="assistant-tools">
      <button type="button" className="calm-icon" aria-label="对话记录" onClick={()=>void showHistory()}><CalmIcon name="chat"/></button>
      <button type="button" className="calm-icon" aria-label="搜索对话" onClick={()=>setSearchOpen(v=>!v)}><CalmIcon name="search"/></button>
      <button type="button" className="calm-icon" aria-label="对话选项" onClick={()=>setChatMenu(true)}><CalmIcon name="more"/></button>
    </div></header>
    {chatMenu&&<DesktopDialog title="对话选项" close={()=>setChatMenu(false)}>
      <button type="button" className="calm-link" disabled={!client.conversation} onClick={async()=>{
        if(!client.conversation)return;
        const title=window.prompt('对话名称',client.conversation.title)?.trim();
        if(!title)return;
        try{await agentCall('conversations/'+client.conversation.id,{method:'PATCH',body:JSON.stringify({title:title.slice(0,200)})});setChatMenu(false);await client.reload();}catch(e){fail(e);}
      }}>重命名</button>
      <button type="button" className="calm-link" onClick={()=>{setChatMenu(false);void showHistory();}}>对话记录与归档</button>
      <button type="button" className="calm-link" onClick={()=>{setChatMenu(false);props.onOpenMemory?.();}}>关于你</button>
      {onMenu&&<button type="button" className="calm-link" onClick={()=>{setChatMenu(false);onMenu();}}>账号设置</button>}
    </DesktopDialog>}
    {assessment&&<div className="assessment-banner">
      <span>考核独立作答{assessment.ends_at?' · '+new Date(assessment.ends_at*1000).toLocaleString('zh-CN')+' 结束':''}</span>
      <button className="calm-link" onClick={()=>{setAssessmentEnd('');setAssessmentOpen(true);}}>管理</button>
    </div>}
    {assessmentOpen&&assessment&&<DesktopDialog title="考核独立作答" close={()=>setAssessmentOpen(false)}>
      <p>已交卷可以恢复讲解，也可以设定本场考核的结束时间。</p>
      <label>结束时间<input type="datetime-local" value={assessmentEnd} onChange={e=>setAssessmentEnd(e.target.value)}/></label>
      <button className="calm-primary" disabled={assessmentBusy||!(new Date(assessmentEnd).getTime()>Date.now())} onClick={async()=>{
        setAssessmentBusy(true);
        try{setAssessment(await agentCall<typeof assessment>('assessment/'+assessment.id,{method:'PATCH',body:JSON.stringify({ends_at:Math.floor(new Date(assessmentEnd).getTime()/1000)})}));setAssessmentOpen(false);}catch(e){fail(e);}finally{setAssessmentBusy(false);}
      }}>保存结束时间</button>
      <button className="calm-link" disabled={assessmentBusy} onClick={async()=>{
        if(!window.confirm('确认这场考核已交卷？'))return;
        setAssessmentBusy(true);
        try{await agentCall('assessment/'+assessment.id,{method:'DELETE'});setAssessment(null);setAssessmentOpen(false);}catch(e){fail(e);}finally{setAssessmentBusy(false);}
      }}>我已交卷</button>
    </DesktopDialog>}
    {searchOpen&&<div className="chat-search-bar"><input type="search" aria-label="搜索当前对话" placeholder="搜索当前对话…" value={search} onChange={e=>setSearch(e.target.value)}/><button type="button" className="plain" onClick={()=>{setSearch('');setSearchOpen(false);}}>关闭</button></div>}
    {searchOpen&&search.trim()&&<div className="chat-search-results" aria-label="对话搜索结果">
      {matches.map(item=><button type="button" key={item.id} onClick={()=>void locate(item.id)}>{item.text.slice(0,140)}</button>)}
      {!matches.length&&<small>暂无匹配消息</small>}
    </div>}
    {historical&&<button type="button" className="calm-link" onClick={latest}>回到最新消息</button>}
    <div className="calm-conversation"><div className="chat-log" ref={log} onScroll={()=>{const el=log.current;if(el){stick.current=el.scrollHeight-el.scrollTop-el.clientHeight<80;setAway(!stick.current);}}}>
      <div className="chat-reading">
        {!historical&&client.conversation?.before&&<button type="button" className="calm-link" disabled={olderBusy} onClick={()=>void older()}>{olderBusy?'正在读取…':'查看更早消息'}</button>}
        {!loaded&&!client.error&&<p className="calm-muted" role="status">正在载入对话…</p>}
        {loaded&&!messages.length&&<div className="calm-welcome">今天想聊点什么？</div>}
        {messages.map(message=>{
          const mine=message.role==='user',isCurrentQuestion=message.data.kind==='question'&&message.run_id===client.run?.id&&waiting;
          return <article key={message.id} ref={element=>{if(element)articles.current.set(message.id,element);else articles.current.delete(message.id);}} tabIndex={0} className={'chat-message chat-message--'+(mine?'mine':'agent')+(focused===message.id?' chat-search-match':'')} onContextMenu={e=>{e.preventDefault();setMessageMenu(message.id);}} onKeyDown={e=>{if(e.key==='F10'&&e.shiftKey){e.preventDefault();setMessageMenu(message.id);}}}>
            {mine?<p className="chat-user-text">{message.text}</p>:isCurrentQuestion?<Clarification key={client.run!.id} questions={client.run!.waiting?.questions||[]} disabled={client.submitting} onReply={(text,answers)=>void client.command('reply',text,answers).catch(fail)}/>:!message.data.products?.some(p=>p.visualization||p.research_report)&&(message.data.kind==='scheduled_result'?
              <details><summary>{message.data.title||'安排的工作'} · {message.data.state==='error'?'运行未成功':'查看运行结果'}</summary><ChatMarkdown text={message.text}/></details>
              :<ChatMarkdown text={message.text}/>)}
            {message.data.products?.some(p=>p.research_report)&&client.conversation&&<NativeReport conversation={client.conversation.id} message={message.id} collect={()=>void collect(message.id)}/>}
            {(message.data.products||[]).map((p,index)=>p.mastery_question?<MasteryQuestion key={p.mastery_question.question_id} card={p.mastery_question} grade={grades.get(p.mastery_question.question_id)} disabled={busy||waiting||disabled||!loaded} answered={settled.has(p.mastery_question.question_id)} onAnswer={(text,answers)=>void sendText(text,{engine:'deeptutor',capability:'mastery_path',mastery_answer:{question_id:p.mastery_question!.question_id,text,...(answers?{answers}:{})}})} onSkip={()=>void sendText('跳过这题',{engine:'deeptutor',capability:'mastery_path',mastery_skip:{question_id:p.mastery_question!.question_id}})}/>:null)}
            {(message.data.products||[]).map((p,index)=>p.research_outline?<ResearchPlan key={'research'+index} outline={p.research_outline} disabled={busy||waiting||disabled} onConfirm={items=>void sendText('按这个范围开始研究',{engine:'deeptutor',capability:'deep_research',research_from:message.id,config:{...p.research_outline!.research_config,confirmed_outline:items}})}/>:p.visualization?<NativeVisualization key={'visual'+index} value={p.visualization} conversation={client.conversation!.id} message={message.id} index={(message.data.products||[]).slice(0,index).filter(v=>v.visualization).length} collect={()=>void collect(message.id,(message.data.products||[]).slice(0,index).filter(v=>v.visualization).length)}/>:p.research_report?.partial?<p key={'partial'+index} role="status">部分研究未完成：{p.research_report.failed_block_titles?.join('、')||'可补充资料后继续'}</p>:null)}
            {message.data.files?.map(file=><div className="agent-file" key={file.id}><button type="button" onClick={()=>props.openStudy({asset_id:file.id,name:file.name})}>
              {mine&&/\.(png|jpe?g|webp)$/i.test(file.name)&&<img src={'/api/files/'+file.id+'/image'} alt="" loading="lazy" onError={e=>{e.currentTarget.hidden=true;}}/>}
              <span>{file.name}</span></button><a href={'/api/files/'+file.id} download={file.name}>下载</a></div>)}
            {!mine&&message.text&&message.data.kind!=='scheduled_result'&&!message.data.products?.some(p=>p.visualization||p.research_report)&&<div className="chat-inline-actions">
              <button type="button" className="desktop-save-answer" onClick={()=>void navigator.clipboard.writeText(message.text).catch(()=>client.setError('复制失败，可选中文字复制'))}>复制</button>
              {onSaveAnswer&&<button type="button" className="desktop-save-answer" onClick={()=>onSaveAnswer(message.text)}>补入笔记</button>}
            </div>}
            {messageMenu===message.id&&<div className="calm-message-tools"><button type="button" onClick={()=>void navigator.clipboard.writeText(message.text).then(()=>setMessageMenu(null)).catch(()=>client.setError('复制失败，可选中文字复制'))}>复制</button><button type="button" onClick={()=>setMessageMenu(null)}>关闭</button></div>}
          </article>;
        })}
        {waiting&&!messages.some(m=>m.data.kind==='question'&&m.run_id===client.run?.id)&&<article className="chat-message chat-message--agent"><Clarification key={client.run!.id} questions={client.run!.waiting?.questions||[]} disabled={client.submitting} onReply={(text,answers)=>void client.command('reply',text,answers).catch(fail)}/></article>}
        {(busy||client.submitting&&!waiting)&&<article className="chat-message chat-message--agent chat-message--streaming">{client.partial?<ChatMarkdown text={client.partial}/>:<p className="reply-pending" role="status">{client.phase==='checking_explanation'?'正在核对推导…':client.run?.state==='recovering'?'正在接续…':'正在思考…'}</p>}</article>}
      </div>
    </div>{away&&!search&&<button type="button" className="calm-jump" aria-label="回到最新消息" onClick={()=>{stick.current=true;setAway(false);log.current?.scrollTo({top:log.current.scrollHeight,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});}}><CalmIcon name="down"/></button>}</div>
    <footer className="chat-footer">
      {client.error&&<p role="alert" className="chat-status-line">{client.error} <button type="button" className="plain" disabled={client.submitting} onClick={()=>void client.retry().catch(fail)}>{client.retryable?'核对并重试':'重新加载'}</button></p>}
      {client.connecting&&<p role="status" className="chat-status-line">正在重新连接，任务记录会保留。</p>}
      <form className="composer-card" onSubmit={(e:FormEvent)=>{e.preventDefault();void sendText(draft);}}>
        {knowledgeIds.length>0&&<div className="composer-context-bar"><button type="button" className="context-chip" onClick={()=>setSheet('knowledge')}>{knowledgeTitles[0]||'学习资料'}{knowledgeIds.length>1?' 等 '+knowledgeIds.length+' 组':''}</button><button type="button" aria-label="移除学习资料" onClick={()=>{setKnowledgeIds([]);setKnowledgeTitles([]);}}>×</button></div>}
        {(contextLabel||mode!=='chat')&&<div className="composer-context-bar">{contextLabel&&<span className="context-chip">{contextLabel}<button type="button" className="context-chip__close" aria-label="移除当前关联" onClick={()=>{setAnchored(null);onClearContext?.()}}>×</button></span>}{mode!=='chat'&&<span className="context-chip">{modes[mode]}<button type="button" className="context-chip__close" aria-label="返回普通对话" onClick={()=>setMode('chat')}>×</button></span>}</div>}
        <input ref={filePicker} type="file" hidden multiple onChange={e=>{const files=Array.from(e.currentTarget.files||[]);e.currentTarget.value='';attach(files);}}/>
        {attachments.length>0&&<div className="agent-attachment-list" aria-label="本条消息的附件">
          {attachments.map(item=><div className="agent-attachment" key={item.id}>
            <span title={item.file.name}>{item.file.name}</span>
            {!item.saved&&<small role="status">{item.error||'正在上传…'}</small>}
            {item.error&&<button type="button" onClick={()=>void uploadAttachment(item)}>重试</button>}
            {(item.saved||item.error)&&<button type="button" aria-label={'从消息移除 '+item.file.name} onClick={()=>setDraftFiles(old=>old.filter(file=>file.id!==item.id))}>×</button>}
          </div>)}
        </div>}
        <div className="composer">
          {canAttach&&(draft.trim()||attachments.length>0)&&<button type="button" className="agent-attach-button" aria-label="添加附件" onClick={()=>filePicker.current?.click()}><CalmIcon name="plus"/></button>}
          <textarea ref={field} onPaste={e=>{if(canAttach&&e.clipboardData.files.length){e.preventDefault();attach(Array.from(e.clipboardData.files));}}} rows={1} maxLength={16000} aria-label="向阿蓝提问" placeholder={waiting?'回复阿蓝…':'发消息…'} value={draft} onChange={e=>{setDraft(e.target.value);if(!e.target.value)setAnchored(null)}} onKeyDown={key}/><div className="composer-actions">
          {busy?<button type="button" className="composer-send-btn composer-stop-btn" aria-label="停止生成" disabled={client.submitting||client.run?.state==='cancelling'} onClick={()=>void client.command('cancel').catch(fail)}><CalmIcon name="stop"/></button>:!draft.trim()&&!attachments.length?<button type="button" className="composer-send-btn composer-add-btn" aria-label="添加" aria-expanded={sheet==='add'} onClick={()=>{field.current?.blur();setSheet('add');}}><CalmIcon name="plus"/></button>:<button type="submit" className="composer-send-btn" aria-label="发送" disabled={!loaded||disabled||attachmentsPending||(waiting&&!draft.trim())}><CalmIcon name="up"/></button>}
        </div></div>
      </form>
    </footer>
    {sheet&&<div className="calm-overlay" onClick={()=>setSheet('')}><section className="calm-sheet agent-sheet" role="dialog" aria-modal="true" aria-label={sheet==='add'?'添加':sheet==='speech'?'英语口语':sheet==='knowledge'?'学习资料':sheet==='history'?'对话记录':'导入原程序对话'} onClick={e=>e.stopPropagation()}>
      <div className="agent-sheet-head"><h2>{sheet==='add'?'添加':sheet==='speech'?'英语口语':sheet==='knowledge'?'学习资料':sheet==='history'?'对话记录':'导入原程序对话'}</h2>
        {['import','knowledge','speech'].includes(sheet)?<button type="button" className="plain" onClick={()=>setSheet(sheet==='import'?'history':'add')}>返回</button>:<button type="button" className="plain" onClick={()=>setSheet('')}>关闭</button>}</div>
      {sheet==='speech'&&<SpeechPractice onClose={()=>setSheet('')} onSend={text=>{setSheet('');void sendText(text,{engine:'qwenpaw',capability:'chat',config:{speaking_practice:true}});}}/>}
      {sheet==='add'&&<button type="button" disabled={busy||waiting||!loaded} onClick={()=>setSheet('speech')}>英语口语</button>}
      {sheet==='add'&&<button type="button" onClick={()=>setSheet('knowledge')}>选择学习资料</button>}
      {sheet==='knowledge'&&<AgentKnowledge selected={knowledgeIds} onChange={(ids,titles)=>{setKnowledgeIds(ids);setKnowledgeTitles(titles);}}/>}
      {sheet==='add'&&<><button type="button" onClick={()=>{setSheet('');onRecord?.();}}>课堂录音</button><button type="button" disabled={!canAttach} onClick={()=>{setSheet('');filePicker.current?.click();}}>添加图片或文件</button><div className="agent-mode-grid">{Object.entries(modes).map(([id,label])=><button type="button" key={id} aria-pressed={mode===id} onClick={()=>{setMode(id);setSheet('');field.current?.focus();}}>{label}</button>)}</div>{waiting&&<button type="button" onClick={()=>{setSheet('');void client.command('cancel').catch(fail);}}>结束本次学习</button>}</>}
      {sheet==='history'&&<><button type="button" disabled={disabled} onClick={()=>void client.choose().then(()=>{setSheet('');setSearch('');setMode('chat');})}>新建对话</button><div className="agent-list-tabs"><button type="button" aria-pressed={!archived} onClick={()=>void showHistory(false)}>最近</button><button type="button" aria-pressed={archived} onClick={()=>void showHistory(true)}>已归档</button><button type="button" onClick={()=>void showNative()}>导入原程序对话</button></div><div className="agent-history-list">{history.map(item=><div className="agent-history-row" key={item.id}><button type="button" aria-current={item.id===client.conversation?.id?'page':undefined} disabled={archived||disabled} onClick={()=>void client.choose(item.id).then(()=>{setSheet('');setSearch('');})}>{item.title}<small>{new Date(item.updated).toLocaleString('zh-CN')}</small></button><button type="button" className="plain" onClick={()=>void archiveConversation(item)}>{archived?'恢复':'归档'}</button></div>)}{!history.length&&<p className="calm-muted">这里还没有对话。</p>}</div></>}
      {sheet==='import'&&<><div className="agent-list-tabs">{[['deeptutor','DeepTutor'],['qwenpaw','QwenPaw']].map(([id,label])=><button type="button" key={id} aria-pressed={nativeEngine===id} disabled={importing} onClick={()=>void showNative(id)}>{label}</button>)}</div>{nativeSources.length>1&&<select aria-label="原程序来源" value={nativeSource} disabled={importing} onChange={e=>void showNative(nativeEngine,0,e.target.value)}>{nativeSources.map(source=><option key={source.id} value={source.id}>{source.title}</option>)}</select>}<p className="calm-muted">读取已授权的原程序记录，保留原会话并继续。</p><div className="agent-history-list">{nativeRows.map(item=><button type="button" key={item.id} disabled={importing} onClick={()=>void importNative(item.id)}>{item.title}</button>)}{!importing&&!nativeRows.length&&<p className="calm-muted">没有可导入的记录。</p>}{nativeEngine==='deeptutor'&&nativeRows.length>=nativeOffset+100&&<button type="button" disabled={importing} onClick={()=>void showNative(nativeEngine,nativeOffset+100,nativeSource)}>更多记录</button>}</div>{importing&&<p role="status">正在读取…</p>}</>}
    </section></div>}
  </section>;
}
