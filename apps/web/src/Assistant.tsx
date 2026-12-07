import {Brand} from "./Brand";
import {CalmIcon} from "./CalmIcon";
import ChatMarkdown from "./ChatMarkdown";
import {useEffect,useRef,useState,type DragEvent,type FormEvent,type KeyboardEvent} from "react";
import type {StudySource} from "./StudyWorkspace";
import type {CitationSource} from "./RichContent";
import {agentCall,AgentError,terminal,useAgentConversation,type Conversation,type MasteryGrade,type TurnOptions} from "./AgentClient";
import {Clarification,MasteryQuestion,ResearchPlan,NativeVisualization,NativeReport} from "./AgentProducts";
import "./Agent.css";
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
  onUploadFile?: (file: File) => Promise<void>;
  uploadingFile?: boolean;
  onOpenMemory?: () => void;
  onWorkspaceMutated?: (receipts: CoEditReceipt[]) => void;
  onSaveAnswer?: (text: string) => void;
  onCreateFollowupGoal?: (title: string, course?: string) => Promise<void>;
};

export function Assistant(props: Props) {
  const {active,compact,onMenu,onRecord,onUploadFile,uploadingFile,activeContext,onClearContext,externalPrompt,onSaveAnswer,onWorkspaceMutated}=props;
  const client=useAgentConversation(active);
  const [draft,setDraft]=useState(''),[mode,setMode]=useState('chat');
  const [sheet,setSheet]=useState<''|'add'|'history'|'import'|'knowledge'>('');
  const [knowledgeIds,setKnowledgeIds]=useState<string[]>([]),[knowledgeTitles,setKnowledgeTitles]=useState<string[]>([]);
  const [history,setHistory]=useState<Conversation[]>([]),[archived,setArchived]=useState(false);
  const [nativeEngine,setNativeEngine]=useState('deeptutor'),[nativeRows,setNativeRows]=useState<{id:string;title:string;engine:string}[]>([]);
  const [nativeSources,setNativeSources]=useState<{id:string;title:string}[]>([]),[nativeSource,setNativeSource]=useState('');
  const [importing,setImporting]=useState(false),[nativeOffset,setNativeOffset]=useState(0);
  const [searchOpen,setSearchOpen]=useState(false),[search,setSearch]=useState('');
  const [messageMenu,setMessageMenu]=useState<string|null>(null),[dragging,setDragging]=useState(false),[away,setAway]=useState(false);
  const log=useRef<HTMLDivElement>(null),field=useRef<HTMLTextAreaElement>(null),stick=useRef(true),handled=useRef(0);
  const notified=useRef<Set<string>|null>(null);
  const waiting=client.run?.state==='waiting_input',busy=!!client.run&&!terminal(client.run.state)&&!waiting;
  const loaded=!!client.conversation, disabled=client.submitting||client.retryable;
  const modes:Record<string,string>={chat:'对话',deep_solve:'深入解题',mastery_path:'引导学习',deep_question:'练习',deep_research:'研究',visualize:'可视化'};
  const messages=client.conversation?.messages||[];
  useEffect(()=>{const context=[...(client.conversation?.messages||[])].reverse().find(m=>m.role==='user')?.data.context;setKnowledgeIds(context?.knowledge_ids||[]);setKnowledgeTitles(context?.knowledge_titles||[]);},[client.conversation?.id]);
  const grades=new Map<string,MasteryGrade>(),settled=new Set<string>();
  for(const message of messages){
    for(const product of message.data.products||[])if(product.mastery_grade){grades.set(product.mastery_grade.question_id,product.mastery_grade);if(product.mastery_grade.final!==false)settled.add(product.mastery_grade.question_id);}
    for(const product of message.data.products||[])if(product.mastery_closed)settled.add(product.mastery_closed.question_id);
    if(message.data.completed_skip)settled.add(message.data.completed_skip.question_id);
  }
  const filtered=search.trim()?messages.filter(m=>m.text.toLowerCase().includes(search.trim().toLowerCase())||(m.data.products||[]).some(p=>p.mastery_question?.prompt.includes(search.trim()))):messages;
  const contextLabel=activeContext?.asset_name||activeContext?.note_title||activeContext?.course||'';
  const knownReceipts=onWorkspaceMutated;
  useEffect(()=>{
    if(!client.conversation)return;
    if(!notified.current){notified.current=new Set(messages.map(m=>m.id));return;}
    for(const message of messages)if(!notified.current.has(message.id)){
      notified.current.add(message.id);if(message.data.receipts?.length)knownReceipts?.(message.data.receipts);
    }
  },[client.conversation,knownReceipts]);
  useEffect(()=>{if(active&&stick.current&&log.current)log.current.scrollTop=log.current.scrollHeight;},[active,client.conversation,client.partial,client.run?.waiting,compact]);
  useEffect(()=>{const el=field.current;if(el){el.style.height='auto';el.style.height=Math.min(el.scrollHeight,130)+'px';}},[draft,compact]);
  useEffect(()=>{if(externalPrompt&&loaded&&externalPrompt.seq!==handled.current){handled.current=externalPrompt.seq;setDraft(externalPrompt.text);if(externalPrompt.conversationId)void client.choose(externalPrompt.conversationId);if(externalPrompt.text)field.current?.focus();if(externalPrompt.autoSend&&!busy&&!waiting)void sendText(externalPrompt.text);}},[externalPrompt,loaded]);
  const fail=(e:unknown)=>client.setError(e instanceof Error?e.message:'暂时无法处理');
  function options():TurnOptions{
    const source:Record<string,unknown>={};
    if(activeContext?.asset_id){source.asset_id=activeContext.asset_id;source.page=activeContext.page||1;}
    if(activeContext?.recording_id)source.recording_id=activeContext.recording_id;
    return {engine:mode==='chat'?'qwenpaw':'deeptutor',capability:mode,knowledge_ids:knowledgeIds,...(Object.keys(source).length?{source}:{}),...(activeContext?.note_id?{note_id:activeContext.note_id}:{})};
  }
  async function sendText(raw:string,override?:TurnOptions){
    const text=raw.trim();if(!text||!loaded||disabled||busy)return;
    stick.current=true;setAway(false);setDraft('');
    if(matchMedia('(max-width:760px)').matches)field.current?.blur();
    try{if(waiting&&!override)await client.command('reply',text);else await client.send(text,{...options(),...override});}
    catch(e){if(e instanceof AgentError&&e.status)setDraft(text);}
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
  function drop(e:DragEvent<HTMLElement>){e.preventDefault();setDragging(false);const file=e.dataTransfer.files?.[0];if(file)void onUploadFile?.(file);}
  function key(e:KeyboardEvent<HTMLTextAreaElement>){if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();void sendText(draft);}}
  return <section className={'assistant'+(dragging?' assistant--dragging':'')} aria-label="阿蓝对话" onDragOver={e=>{if(onUploadFile){e.preventDefault();setDragging(true);}}} onDragLeave={()=>setDragging(false)} onDrop={drop}>
    <header className="assistant-head"><h1><Brand/></h1><div className="assistant-tools">
      <button type="button" className="calm-icon" aria-label="对话记录" onClick={()=>void showHistory()}><CalmIcon name="chat"/></button>
      <button type="button" className="calm-icon" aria-label="搜索对话" onClick={()=>setSearchOpen(v=>!v)}><CalmIcon name="search"/></button>
      <button type="button" className="calm-icon" aria-label="更多" onClick={onMenu}><CalmIcon name="more"/></button>
    </div></header>
    {searchOpen&&<div className="chat-search-bar"><input type="search" aria-label="搜索当前对话" placeholder="搜索当前对话…" value={search} onChange={e=>setSearch(e.target.value)}/><button type="button" className="plain" onClick={()=>{setSearch('');setSearchOpen(false);}}>关闭</button></div>}
    <div className="calm-conversation"><div className="chat-log" ref={log} onScroll={()=>{const el=log.current;if(el){stick.current=el.scrollHeight-el.scrollTop-el.clientHeight<80;setAway(!stick.current);}}}>
      <div className="chat-reading">
        {!loaded&&!client.error&&<p className="calm-muted" role="status">正在载入对话…</p>}
        {loaded&&!messages.length&&<div className="calm-welcome">今天想聊点什么？</div>}
        {filtered.map(message=>{
          const mine=message.role==='user',isCurrentQuestion=message.data.kind==='question'&&message.run_id===client.run?.id&&waiting;
          return <article key={message.id} tabIndex={0} className={'chat-message chat-message--'+(mine?'mine':'agent')} onContextMenu={e=>{e.preventDefault();setMessageMenu(message.id);}} onKeyDown={e=>{if(e.key==='F10'&&e.shiftKey){e.preventDefault();setMessageMenu(message.id);}}}>
            {mine?<p className="chat-user-text">{message.text}</p>:isCurrentQuestion?<Clarification key={client.run!.id} questions={client.run!.waiting?.questions||[]} disabled={client.submitting} onReply={(text,answers)=>void client.command('reply',text,answers).catch(fail)}/>:!message.data.products?.some(p=>p.visualization||p.research_report)&&<ChatMarkdown text={message.text}/>}
            {message.data.products?.some(p=>p.research_report)&&client.conversation&&<NativeReport conversation={client.conversation.id} message={message.id}/>}
            {(message.data.products||[]).map((p,index)=>p.mastery_question?<MasteryQuestion key={p.mastery_question.question_id} card={p.mastery_question} grade={grades.get(p.mastery_question.question_id)} disabled={busy||waiting||disabled||!loaded} answered={settled.has(p.mastery_question.question_id)} onAnswer={(text,answers)=>void sendText(text,{engine:'deeptutor',capability:'mastery_path',mastery_answer:{question_id:p.mastery_question!.question_id,text,...(answers?{answers}:{})}})} onSkip={()=>void sendText('跳过这题',{engine:'deeptutor',capability:'mastery_path',mastery_skip:{question_id:p.mastery_question!.question_id}})}/>:null)}
            {(message.data.products||[]).map((p,index)=>p.research_outline?<ResearchPlan key={'research'+index} outline={p.research_outline} disabled={busy||waiting||disabled} onConfirm={items=>void sendText('按这个范围开始研究',{engine:'deeptutor',capability:'deep_research',research_from:message.id,config:{...p.research_outline!.research_config,confirmed_outline:items}})}/>:p.visualization?<NativeVisualization key={'visual'+index} value={p.visualization} conversation={client.conversation!.id} message={message.id} index={(message.data.products||[]).slice(0,index).filter(v=>v.visualization).length}/>:p.research_report?.partial?<p key={'partial'+index} role="status">部分研究未完成：{p.research_report.failed_block_titles?.join('、')||'可补充资料后继续'}</p>:null)}
            {message.data.kind==='scheduled_result'&&<small className="agent-result-label">{message.data.title||'安排的工作'} · {message.data.state==='error'?'运行未成功':message.data.state==='cancelled'?'已停止':'运行结果'}</small>}
            {message.data.files?.map(file=><div className="agent-file" key={file.id}><button type="button" onClick={()=>props.openStudy({asset_id:file.id,name:file.name})}>{file.name}</button><a href={'/api/files/'+file.id} download={file.name}>下载</a></div>)}
            {!mine&&onSaveAnswer&&message.text&&<button type="button" className="desktop-save-answer" onClick={()=>onSaveAnswer(message.text)}>补入笔记</button>}
            {messageMenu===message.id&&<div className="calm-message-tools"><button type="button" onClick={()=>void navigator.clipboard.writeText(message.text).then(()=>setMessageMenu(null)).catch(()=>client.setError('复制失败，可选中文字复制'))}>复制</button><button type="button" onClick={()=>setMessageMenu(null)}>关闭</button></div>}
          </article>;
        })}
        {waiting&&!messages.some(m=>m.data.kind==='question'&&m.run_id===client.run?.id)&&<article className="chat-message chat-message--agent"><Clarification key={client.run!.id} questions={client.run!.waiting?.questions||[]} disabled={client.submitting} onReply={(text,answers)=>void client.command('reply',text,answers).catch(fail)}/></article>}
        {(busy||client.submitting&&!waiting)&&<article className="chat-message chat-message--agent chat-message--streaming">{client.partial?<ChatMarkdown text={client.partial}/>:<p className="reply-pending" role="status">{client.run?.state==='recovering'?'正在接续…':'正在思考…'}</p>}</article>}
      </div>
    </div>{away&&!search&&<button type="button" className="calm-jump" aria-label="回到最新消息" onClick={()=>{stick.current=true;setAway(false);log.current?.scrollTo({top:log.current.scrollHeight,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});}}><CalmIcon name="down"/></button>}</div>
    <footer className="chat-footer">
      {client.error&&<p role="alert" className="chat-status-line">{client.error} <button type="button" className="plain" disabled={client.submitting} onClick={()=>void client.retry().catch(fail)}>{client.retryable?'核对并重试':'重新加载'}</button></p>}
      {client.connecting&&<p role="status" className="chat-status-line">正在重新连接，任务记录会保留。</p>}
      <form className="composer-card" onSubmit={(e:FormEvent)=>{e.preventDefault();void sendText(draft);}}>
        {knowledgeIds.length>0&&<div className="composer-context-bar"><button type="button" className="context-chip" onClick={()=>setSheet('knowledge')}>{knowledgeTitles[0]||'学习资料'}{knowledgeIds.length>1?' 等 '+knowledgeIds.length+' 组':''}</button><button type="button" aria-label="移除学习资料" onClick={()=>{setKnowledgeIds([]);setKnowledgeTitles([]);}}>×</button></div>}
        {(contextLabel||mode!=='chat')&&<div className="composer-context-bar">{contextLabel&&<span className="context-chip">{contextLabel}<button type="button" className="context-chip__close" aria-label="移除当前关联" onClick={onClearContext}>×</button></span>}{mode!=='chat'&&<span className="context-chip">{modes[mode]}<button type="button" className="context-chip__close" aria-label="返回普通对话" onClick={()=>setMode('chat')}>×</button></span>}</div>}
        <div className="composer"><textarea ref={field} rows={1} maxLength={16000} aria-label="向阿蓝提问" placeholder={waiting?'回复阿蓝…':'发消息…'} value={draft} onChange={e=>setDraft(e.target.value)} onKeyDown={key}/><div className="composer-actions">
          {busy?<button type="button" className="composer-send-btn composer-stop-btn" aria-label="停止生成" disabled={client.submitting||client.run?.state==='cancelling'} onClick={()=>void client.command('cancel').catch(fail)}><CalmIcon name="stop"/></button>:!draft.trim()?<button type="button" className="composer-send-btn composer-add-btn" aria-label="添加" aria-expanded={sheet==='add'} onClick={()=>{field.current?.blur();setSheet('add');}}><CalmIcon name="plus"/></button>:<button type="submit" className="composer-send-btn" aria-label="发送" disabled={!loaded||disabled}><CalmIcon name="up"/></button>}
        </div></div>
      </form>
    </footer>
    {sheet&&<div className="calm-overlay" onClick={()=>setSheet('')}><section className="calm-sheet agent-sheet" role="dialog" aria-modal="true" aria-label={sheet==='add'?'添加':sheet==='knowledge'?'学习资料':sheet==='history'?'对话记录':'导入原程序对话'} onClick={e=>e.stopPropagation()}>
      <div className="agent-sheet-head"><h2>{sheet==='add'?'添加':sheet==='knowledge'?'学习资料':sheet==='history'?'对话记录':'导入原程序对话'}</h2><button type="button" className="plain" onClick={()=>setSheet('')}>关闭</button></div>
      {sheet==='add'&&<button type="button" onClick={()=>setSheet('knowledge')}>选择学习资料</button>}
      {sheet==='knowledge'&&<AgentKnowledge selected={knowledgeIds} onChange={(ids,titles)=>{setKnowledgeIds(ids);setKnowledgeTitles(titles);}}/>}
      {sheet==='add'&&<><button type="button" onClick={()=>{setSheet('');onRecord?.();}}>课堂录音</button><label className="calm-link">上传学习资料<input type="file" disabled={uploadingFile} onChange={e=>{const f=e.target.files?.[0];e.target.value='';setSheet('');if(f)void onUploadFile?.(f);}}/></label><div className="agent-mode-grid">{Object.entries(modes).map(([id,label])=><button type="button" key={id} aria-pressed={mode===id} onClick={()=>{setMode(id);setSheet('');field.current?.focus();}}>{label}</button>)}</div>{waiting&&<button type="button" onClick={()=>{setSheet('');void client.command('cancel').catch(fail);}}>结束本次学习</button>}</>}
      {sheet==='history'&&<><button type="button" disabled={disabled} onClick={()=>void client.choose().then(()=>{setSheet('');setSearch('');setMode('chat');})}>新建对话</button><div className="agent-list-tabs"><button type="button" aria-pressed={!archived} onClick={()=>void showHistory(false)}>最近</button><button type="button" aria-pressed={archived} onClick={()=>void showHistory(true)}>已归档</button><button type="button" onClick={()=>void showNative()}>导入原程序对话</button></div><div className="agent-history-list">{history.map(item=><div className="agent-history-row" key={item.id}><button type="button" aria-current={item.id===client.conversation?.id?'page':undefined} disabled={archived||disabled} onClick={()=>void client.choose(item.id).then(()=>{setSheet('');setSearch('');})}>{item.title}<small>{new Date(item.updated).toLocaleString('zh-CN')}</small></button><button type="button" className="plain" onClick={()=>void archiveConversation(item)}>{archived?'恢复':'归档'}</button></div>)}{!history.length&&<p className="calm-muted">这里还没有对话。</p>}</div></>}
      {sheet==='import'&&<><div className="agent-list-tabs">{[['deeptutor','DeepTutor'],['qwenpaw','QwenPaw']].map(([id,label])=><button type="button" key={id} aria-pressed={nativeEngine===id} disabled={importing} onClick={()=>void showNative(id)}>{label}</button>)}</div>{nativeSources.length>1&&<select aria-label="原程序来源" value={nativeSource} disabled={importing} onChange={e=>void showNative(nativeEngine,0,e.target.value)}>{nativeSources.map(source=><option key={source.id} value={source.id}>{source.title}</option>)}</select>}<p className="calm-muted">读取已授权的原程序记录，保留原会话并继续。</p><div className="agent-history-list">{nativeRows.map(item=><button type="button" key={item.id} disabled={importing} onClick={()=>void importNative(item.id)}>{item.title}</button>)}{!importing&&!nativeRows.length&&<p className="calm-muted">没有可导入的记录。</p>}{nativeEngine==='deeptutor'&&nativeRows.length>=nativeOffset+100&&<button type="button" disabled={importing} onClick={()=>void showNative(nativeEngine,nativeOffset+100,nativeSource)}>更多记录</button>}</div>{importing&&<p role="status">正在读取…</p>}</>}
    </section></div>}
  </section>;
}
