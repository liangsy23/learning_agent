import {LineExplorer, type LineTrial, lineLabel} from './LineExplorer';
import {ChangeReceipt,type LessonActions} from './LessonChange';
import {ConversationTools, ExamMessage} from './ConversationTools';
import {HelpSelect,advice,type Level} from './StudyControls';
import {createPortal} from 'react-dom';
import {StudySearch,type SearchScope} from './StudySearch';
import {InteractiveFile} from './InteractiveFile';
import {DesktopDialog} from "./DesktopDialog";
import {StudyNow} from './StudyNow';
import {StudyWeek} from './StudyWeek';
import {CalmIcon} from "./CalmIcon";
import ChatMarkdown from "./ChatMarkdown";
import {ComparisonSources} from "./SourcePeek";
import {StudyPages, ReadingNow} from "./StudyPages";
import {StudyLocation} from "./PracticeCard";
import {TeachingCard} from "./PersonalTeaching";
import {ExperimentCard} from "./ExperimentCard";
import {StudySheet} from "./StudySheet";
import {GuidedStep, GuideChoices, uploadChatFile} from './StudyGuide';
import {ReminderReceipt} from "./ReminderReceipt";
import {formatBytes,toolNames,type Activity} from "./desktopData";
import {Fragment,useEffect,useLayoutEffect,useRef,useState,type DragEvent,type FormEvent,type KeyboardEvent} from "react";
import {WorkspaceMethods,MethodMessage,type MethodState} from './WorkspaceMethods';
import {freezeReader,type ReaderContext,type WorkspaceAction} from './workspaceReferences';
import type {StudySource} from "./StudyWorkspace";
import type {CitationSource} from "./RichContent";
import {agentCall,AgentError,terminal,useAgentConversation,type ChatFile,type Conversation,type MasteryGrade,type TurnOptions,type LearningMethod} from "./AgentClient";
import {Clarification,MasteryQuestion,Progress,ResearchPlan,NativeVisualization,NativeReport} from "./AgentProducts";
import "./Agent.css";
import {FeynmanInput} from './FeynmanInput';
import {SpeechPractice} from './SpeechPractice';
import {AgentKnowledge} from './AgentKnowledge';
import {chatClock,searchExcerpt} from './chatFormatting';

function chatNotice(value:string){
  if(value.length>300||!/[\u3400-\u9fff]/.test(value)||
    /traceback|bearer\s|https?:\/\/|(?:provider|session|run|agent|request)[_ -]?id|provider_error|reasoning_content|<think|<analysis|[\w.]+Error:|[{}]/i.test(value))
    return '请求未完成，请检查网络或稍后重试。';
  return value;
}

export type StepTrace = { name: string; label: string; state?: string };
export type CoEditReceipt = {
  kind: "note" | "annotation";
  created?: boolean;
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
  review?: {ref:{paper:string;question?:string};label:string;preview:string};
  course?: string;
  course_id?: string;
  asset_id?: string;
  asset_name?: string;
  reader?: ReaderContext;
  excerpt?: string;
  page?: number;
  note_id?: string;
  note_title?: string;
  recording_id?: string;
  segment?: number;
  link_id?: string;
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

const learningMethods:Record<LearningMethod,string>={visual:'交互可视化',research:'深度研究',exam:'模拟考试',socratic:'苏格拉底式引导',feynman:'费曼学习'};
export type AssistantSheet=''|'add'|'history'|'import'|'knowledge'|'speech'|'dictate'|'material';
type Props = {
  sheetControl?:{value:AssistantSheet;change:(value:AssistantSheet)=>void};
  userId?:string;
  lessonActions?:LessonActions;
  onExam?:(id:string,start:boolean)=>Promise<void>;
  report?:{id:string;show:(id:string)=>void;close:()=>void};
  preferences?:{help:string;setHelp:(v:string)=>void;reasoning:'auto'|'high';setReasoning:(v:'auto'|'high')=>void};
  chatView?:()=>{view_id:string;focus_epoch:number};
  onConversationChange?:()=>void;
  onAction?:(action:WorkspaceAction)=>void;
  onClosePanel?:()=>void;
  onReference?:(source:StudySource,ref?:string)=>void;
  assets?:import('./CourseFiles').CourseAsset[];
  historyHost?:HTMLDivElement|null;

  searchScope?:SearchScope;
  quiet?: boolean;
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
  viewAdvice: (goalId:string) => void;
  onAdviceAction?: (item: ProactiveBrief, action: "seen" | "later" | "ignore") => Promise<void>;
  activeContext?: ActiveContext | null;
  onClearContext?: () => void;
  onSelectionUsed?: (reading:ActiveContext) => void;
  suggestionCourse?:string;
  externalPrompt?: { seq: number; exam?:boolean; explain?:boolean; state?:MethodState; context?:ActiveContext; text: string; autoSend?: boolean; conversationId?:string; study?:Record<string,unknown> } | null;
  onOpenMemory?: () => void;
  onWorkspaceMutated?: (receipts: CoEditReceipt[]) => void;
  onNoteCreated?:(note:{id:string;revision:number})=>void;
  onNoteReceipt?:(id:string,createdRevision?:number)=>void;
  onSaveAnswer?: (text: string, source?: StudySource, title?: string) => void;
  onCreateFollowupGoal?: (title: string, course?: string) => Promise<void>;
};

type DraftFile = {scope:string;id:string; conversation:string; course?:string; file:File; saved?:ChatFile; error?:string;controller?:AbortController};

const studyPhases: Record<string,string> = {
  composing_quiz: '学习材料已整理好，正在据此出题…',
  checking_questions: '正在核对题目和选项…',
  checking_worked: '正在复算例题，检查每一步的提示…',
  checking_study: '正在核对学习内容…',
  reading_study: '正在读取刚上传的课件…',
  choosing_study: '正在查找依据，选择适合你的下一步…',
  checking_explanation: '正在核对推导…',
};

function waitingText({phase,run}:ReturnType<typeof useAgentConversation>) {
  if (phase.startsWith('preparing_')) return '正在整理'+(toolNames[phase.slice(10)]||'学习材料')+'…';
  if (Object.prototype.hasOwnProperty.call(studyPhases, phase)) return studyPhases[phase];
  if (run?.capability==='visualize') return '正在制作交互图…';
  if (run?.capability==='deep_question') return '正在根据你的要求出题…';
  return run?.state==='recovering'?'正在接续…':'正在思考…';
}

export function Assistant(props: Props) {
  const {active,compact,onMenu,onRecord,activeContext,onClearContext,externalPrompt,onSaveAnswer,onWorkspaceMutated}=props;
  const client=useAgentConversation(active||!!props.searchScope,undefined,props.onAction);
  const shownConversation=useRef<string|undefined>(undefined);
  useLayoutEffect(()=>{
    const id=client.conversation?.id;
    if(shownConversation.current&&id&&shownConversation.current!==id)props.onConversationChange?.();
    shownConversation.current=id;
  },[client.conversation?.id,props.onConversationChange]);
  const [fillPages,setFillPages]=useState<Record<string,string>>({});
  const [preview,setPreview]=useState<ChatFile>();
  const [preparing,setPreparing]=useState(false),sending=useRef(false);
  const [anchored,setAnchored]=useState<ActiveContext|null>(null);
  const context=anchored||activeContext;
  // Drafts belong to the current learning object. A page turn or changing
  // the rectangle within a document must not erase a half-typed question.
  const targetKey=context?.review?['exam',context.review.ref.paper,context.review.ref.question]:
    context?.recording_id?['audio',context.recording_id,context.segment]:
    context?.note_id?['note',context.note_id]:context?.asset_id?['paper',context.asset_id]:['chat'];
  const draftKey=JSON.stringify([client.conversation?.id,...targetKey]);
  const [reading,setReading]=useState<string>();
  const [trial,setTrial]=useState<{conversation:string;value:LineTrial}>();
  const activeTrial=trial&&trial.conversation===client.conversation?.id?trial.value:undefined;
  const [quoted,setQuoted]=useState<{conversation:string;id:string;text:string}|null>(null);
  const quote=quoted?.conversation===client.conversation?.id?quoted:null;
  const [returnTo,setReturnTo]=useState<{top:number;historical:Conversation|null;focus:string}|null>(null);
  const [materialSearch,setMaterialSearch]=useState('');
  const availableMaterials=props.assets?.filter(a=>a.name.toLowerCase().includes(materialSearch.trim().toLowerCase()))||[];
  const addTrigger=useRef<HTMLButtonElement>(null), sheetBox=useRef<HTMLElement>(null);
  const [expanded,setExpanded]=useState(false);
  useEffect(()=>{if(!active||!compact)setExpanded(false)},[active,compact]);
  const [previewContext,setPreviewContext]=useState(false);
  const [localHelp,localChange]=useState('');
  const [method,setMethod]=useState<LearningMethod>();
  const [replay,setReplay]=useState<{state:MethodState}>();
  const stateRef=useRef<MethodState|undefined>(undefined);
  function chooseMethod(value?:LearningMethod,state?:MethodState){
    if(value==='exam'||value==='research')setAnchored(old=>old?.review?null:old);
    setTrial(undefined);setReading(undefined);
    stateRef.current=state;
    setMethod(value);setMode('chat');setReplay(state?{state}:undefined);
  }
  const help=props.preferences?.help??localHelp,setHelp=props.preferences?.setHelp||localChange;
  const [drafts,setDrafts]=useState<Record<string,string>>({}),[mode,setMode]=useState('chat');
  const draft=drafts[draftKey]||'';
  const setDraft=(next:string|((value:string)=>string))=>setDrafts(values=>{
    const updated={...values};
    const v=typeof next==='function'?next(values[draftKey]||''):next;
    if(v)updated[draftKey]=v;else delete updated[draftKey];
    return updated;
  });
  useLayoutEffect(()=>{setTrial(undefined);setReading(undefined);setQuoted(null);setPreviewContext(false)},[draftKey]);
  const [rejectedDraft,setRejectedDraft]=useState<{conversation:string;text:string}|null>(null);
  const currentDraft=useRef(draft);
  currentDraft.current=draft;
  const [draftFiles,setDraftFiles]=useState<DraftFile[]>([]);
  const filePicker=useRef<HTMLInputElement>(null),camera=useRef<HTMLInputElement>(null);
  const [localSheet,setLocalSheet]=useState<AssistantSheet>('');
  const sheet=props.sheetControl?.value??localSheet,setSheet=props.sheetControl?.change??setLocalSheet;
  const sheetTitle=sheet&&({add:'添加',material:'已有资料',dictate:'语音输入',speech:'英语口语',knowledge:'资料组',history:'对话记录',import:'导入原程序对话'})[sheet];
  useLayoutEffect(()=>{
    const panel=sheetBox.current;
    if(!sheet||!panel)return;
    if(sheet!=='material')setMaterialSearch('');
    const anchor=()=>{
      if(sheet!=='add'||!addTrigger.current)return;
      const bounds=addTrigger.current.getBoundingClientRect();
      panel.style.setProperty('--chat-add-left',Math.max(10,Math.min(bounds.left,window.innerWidth-340))+'px');
      panel.style.setProperty('--chat-add-gap',Math.max(12,window.innerHeight-bounds.top+10)+'px');
    };
    anchor();
    panel.focus({preventScroll:true});
    window.addEventListener('resize',anchor);
    return ()=>window.removeEventListener('resize',anchor);
  },[sheet]);
  useEffect(()=>{
    if(!sheet)return;
    const escape=(event:globalThis.KeyboardEvent)=>{
      if(event.isComposing||event.defaultPrevented)return;
      if(event.key==='Escape'){event.preventDefault();setSheet('');}
      if(event.key==='Tab'){
        const panel=sheetBox.current;
        const controls=Array.from(panel?.querySelectorAll<HTMLElement>('button:enabled,summary,input:enabled,textarea:enabled,select:enabled')||[]).filter(el=>el.getClientRects().length);
        const first=controls[0],last=controls.at(-1);
        if(event.shiftKey&&(document.activeElement===first||document.activeElement===panel)){event.preventDefault();last?.focus();}
        else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus();}
      }
    };
    document.addEventListener('keydown',escape);
    return ()=>document.removeEventListener('keydown',escape);
  },[sheet]);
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
  const [rename,setRename]=useState<string|null>(null);
  const [studyOpen,setStudyOpen]=useState(false);
  const [messageMenu,setMessageMenu]=useState<string|null>(null),[dragging,setDragging]=useState(false),[away,setAway]=useState(false);
  const log=useRef<HTMLDivElement>(null),field=useRef<HTMLTextAreaElement>(null),stick=useRef(true),handled=useRef(0);
  const notified=useRef<Set<string>|null>(null);
  const waiting=client.run?.state==='waiting_input',busy=!!client.run&&!terminal(client.run.state)&&!waiting;
  const research=client.conversation?.research_run;
  const [researchScope,setResearchScope]=useState('course');
  const [researchBusy,setResearchBusy]=useState(false);
  const pendingResearch=useRef<{signature:string;id:string}|null>(null);
  async function researchCommand(kind:'cancel'|'reply',text='',answers:{questionId:string;text:string}[]=[]){
    if(!research||researchBusy)return;
    const signature=JSON.stringify([research.id,kind,text,answers]);
    if(pendingResearch.current?.signature!==signature)pendingResearch.current={signature,id:crypto.randomUUID()};
    setResearchBusy(true);
    try{
      await agentCall('runs/'+research.id+'/'+kind,{method:'POST',body:JSON.stringify({id:pendingResearch.current.id,text,answers})});
      pendingResearch.current=null;
      await client.reload();
    }catch(e){fail(e)}
    finally{setResearchBusy(false)}
  }
  const loaded=!!client.conversation, disabled=client.submitting||client.retryable||preparing;
  const attachments=draftFiles.filter(item=>item.conversation===client.conversation?.id&&item.scope===draftKey);
  const attachmentsPending=!waiting&&attachments.some(item=>!item.saved);
  const canAttach=loaded&&!busy&&!waiting&&!disabled;
  const atLimit=attachments.length>=5;
  useEffect(()=>{
    if(!active)return;
    let cancelled=false;
    const update=()=>void agentCall<typeof assessment>('assessment').then(value=>{if(!cancelled)setAssessment(value);}).catch(()=>{});
    update();const timer=setInterval(update,15000);
    return()=>{cancelled=true;clearInterval(timer);};
  },[active,client.run?.state]);
  const modes:Record<string,string>={chat:'对话',deep_solve:'深入解题',mastery_path:'引导学习',deep_question:'练习',deep_research:'研究',visualize:'可视化'};
  const messages=(historical||client.conversation)?.messages||[];
  useEffect(()=>{setHistorical(null);setFocused('');setReturnTo(null);},[client.conversation?.id]);
  useEffect(()=>{
    if(!searchOpen||!search.trim()||!client.conversation?.id){setMatches([]);return;}
    const control=new AbortController();
    const timer=setTimeout(()=>void agentCall<typeof matches>('conversations/'+client.conversation!.id+'/search?q='+encodeURIComponent(search.trim()),{},control.signal)
      .then(setMatches).catch(()=>{}),180);
    return()=>{clearTimeout(timer);control.abort();};
  },[searchOpen,search,client.conversation?.id]);
  useEffect(()=>{const context=[...(client.conversation?.messages||[])].reverse().find(m=>m.role==='user')?.data.context;setKnowledgeIds(context?.knowledge_ids||[]);setKnowledgeTitles(context?.knowledge_titles||[]);},[client.conversation?.id]);
  const grades=new Map<string,MasteryGrade>(),settled=new Set<string>();
  const origins=new Map<string,StudySource>();
  for(const message of messages){
    if(message.role==='user'&&message.run_id&&message.data.context){
      const {source,note_id}=message.data.context;
      origins.set(message.run_id,{...source,note_id});
    }
    for(const product of message.data.products||[])if(product.mastery_grade){grades.set(product.mastery_grade.question_id,product.mastery_grade);if(product.mastery_grade.final!==false)settled.add(product.mastery_grade.question_id);}
    for(const product of message.data.products||[])if(product.mastery_closed)settled.add(product.mastery_closed.question_id);
    if(message.data.completed_skip)settled.add(message.data.completed_skip.question_id);
  }
  useEffect(()=>{if(focused)articles.current.get(focused)?.scrollIntoView({block:'center'});},[focused,historical]);
  // Only manually attached material survives a change of page. A live selection
  // always comes from the paper, including when it changes during submission.
  const livePaper=compact&&!anchored&&!!context?.reader&&!context.note_id&&context.segment==null;
  const readerPrompt=context&&!waiting&&!busy&&!disabled&&!assessment;
  const passage=context?.reader?.selection;
  const contextLabel=context?.review?context.review.label:livePaper?'':context?.recording_id&&context.segment!=null&&context.start_ms!=null&&!context.note_id
    ? (context.course||'课堂录音')+' · '+chatClock(context.start_ms)+
      ' · 第 '+(context.segment+1)+' 段'+(context.asset_id&&context.page?' · 第 '+context.page+' 页':'')
    :context?.asset_id&&!context.note_id ? (context.asset_name||'课件')+(context.page?' · 第 '+context.page+' 页':'') : context?.note_title||(context?.note_id?'笔记':context?.recording_id&&context.segment!=null
    ? (context.course||'课堂录音')+' · 第 '+(context.segment+1)+' 段':context?.course||(context?.course_id?'课程':''));
  const knownReceipts=onWorkspaceMutated;
  useEffect(()=>{
    if(!client.conversation)return;
    if(!notified.current){notified.current=new Set(messages.map(m=>m.id));return;}
    for(const message of messages)if(!notified.current.has(message.id)){
      notified.current.add(message.id);if(message.data.receipts?.length||message.data.activities?.length||message.data.semester?.note_id||message.data.lesson_change?.id)knownReceipts?.(message.data.receipts||[]);
    }
  },[client.conversation,knownReceipts]);
  const displayed=useRef(''), manualScroll=useRef(false);
  const tail=messages[messages.length-1];
  const tailId=tail?.id;
  const examSeen=useRef<string|undefined>(undefined);
  useEffect(()=>{
    if(!historical&&tail?.role==='assistant'&&method==='socratic'&&tail.data.preferences?.help_level==='deep'&&!tail.data.preferences.method)chooseMethod();
    if(historical||!tail?.data.exam||tail.id===examSeen.current)return;
    examSeen.current=tail.id;
    if(tail.data.exam.state==='clarify'){if(!method)chooseMethod('exam')}
    else if(method==='exam')chooseMethod();
  },[tailId,historical]);
  const previousTurn=messages.findLast(m=>m.role==='user');
  const previousSource=previousTurn?.data.context?.source;
  const newPage=!!(compact&&readerPrompt&&context?.asset_id&&
    (previousSource?.asset_id!==context.asset_id||previousSource?.page!==context.page));
  const [earlier,setEarlier]=useState('');
  const classroom=!!context?.recording_id&&context.segment!=null&&!context.note_id;
  const question=context?.review?.ref;
  const previousExam=previousTurn?.data.context?.exam_ref;
  const paperId=[client.conversation?.id,context?.asset_id,question?.paper,question?.question,...(classroom?[context?.recording_id,context?.segment]:[])].join('.');
  const changedSource=question?question.paper!==previousExam?.paper||question.question!==previousExam?.question:classroom
    ? previousSource?.recording_id!==context?.recording_id||previousSource?.segment!==context?.segment
    : livePaper&&newPage&&previousSource?.asset_id!==context?.asset_id;
  const freshPaper=!!(changedSource&&earlier!==paperId&&
    !searchOpen&&!historical&&!focused&&!returnTo&&(classroom||!activeTrial)&&!quote&&!client.partial&&!waiting);
  const welcoming=loaded&&(!messages.length||freshPaper);
  const pendingGuide=tail?.data.activities?.some(a=>a.kind==='quiz'&&!a.answer&&!a.draft?.skipped)
    ? tail.data.study_guide : undefined;
  const studying=tail?.data.page_wait||tail?.data.study_pages?.length||tail?.data.reference_pages?.length||tail?.data.study_guide?.status==='active'||tail?.data.guide_material||tail?.data.guide_retry||
    tail?.data.study_retry||tail?.data.guide_options?.length||tail?.data.activities?.some(a=>
      (a.kind==='quiz'&&!a.answer&&!a.draft?.skipped)||
      (a.kind==='worked'&&(a.answer?.revealed||0)<a.product.steps.length));
  useLayoutEffect(()=>{
    displayed.current='';stick.current=true;manualScroll.current=false;setAway(false);
  },[client.conversation?.id]);
  // A width change reflows all previous replies. Keep the last reply in sight,
  // or the message the reader was looking at if they scrolled up deliberately.
  useLayoutEffect(()=>{
    const host=log.current;
    if(!host||!active)return;
    let width=host.clientWidth,height=host.clientHeight,positionTop=host.scrollTop;
    let anchor: {el:HTMLElement;progress:number}|undefined;
    const remember=()=>{
      if(!host.clientHeight)return;
      positionTop=host.scrollTop;
      if(stick.current&&!historical&&!tail?.data.activities?.length&&!tail?.data.study_pages?.length)return;
      const top=host.getBoundingClientRect().top;
      const el=Array.from(articles.current.values()).find(item=>{
        const rect=item.getBoundingClientRect();
        return rect.bottom>top&&rect.top<top+host.clientHeight;
      });
      if(el)anchor={el,progress:(top-el.getBoundingClientRect().top)/Math.max(1,el.offsetHeight)};
    };
    const reflowing=()=>host.clientWidth!==width||host.clientHeight!==height;
    const position=()=>{
      // Browser scroll clamping may run before the resize observer. That
      // temporary bottom position is not a user request to follow new turns.
      if(reflowing())return;
      // Focus navigation, browser find and workspace history can also scroll
      // up without firing a wheel, touch or key event on this element.
      if(host.scrollTop<positionTop-1&&stick.current&&!tail?.data.activities?.length&&!tail?.data.study_pages?.length)
        manualScroll.current=true;
      if(manualScroll.current){
        stick.current=host.scrollHeight-host.scrollTop-host.clientHeight<80;
        const article=tailId&&articles.current.get(tailId);
        const readingLast=article&&tail?.data.activities?.length&&article.getBoundingClientRect().top<=host.getBoundingClientRect().top+65;
        setAway(!stick.current&&!readingLast);
      }
      remember();
    };
    const observer=new ResizeObserver(()=>{
      if(!host.clientHeight||!host.clientWidth)return;
      const changed=reflowing(),rewrapped=host.clientWidth!==width;
      width=host.clientWidth;height=host.clientHeight;
      if(!changed){remember();return;}
      const last=tailId&&articles.current.get(tailId);
      const longExercise=last&&(tail?.data.activities?.length||tail?.data.study_pages?.length)&&last.offsetHeight>height*.86;
      if(stick.current&&!historical&&!longExercise)host.scrollTop=welcoming?0:host.scrollHeight;
      // Adding the return link changes only height. In that case preserve
      // the explicit quote/search target chosen by scrollIntoView.
      else if(rewrapped&&anchor?.el.isConnected){
        host.scrollTop+=anchor.el.getBoundingClientRect().top-host.getBoundingClientRect().top+
          anchor.progress*anchor.el.offsetHeight;
      }
      remember();
    });
    observer.observe(host);
    host.addEventListener('scroll',position);
    return ()=>{observer.disconnect();host.removeEventListener('scroll',position)};
  },[active,historical,tailId,tail?.data.activities?.length,tail?.data.study_pages?.length,welcoming]);
  useLayoutEffect(()=>{
    const host=log.current;
    if(!active||historical||!host||!host.clientHeight)return;
    if(welcoming){
      host.scrollTop=0;
      stick.current=true;
      manualScroll.current=false;
      setAway(false);
      return;
    }
    if(!stick.current)return;
    const el=tailId&&articles.current.get(tailId);
    const learning=!!(tail?.data.line_plot||tail?.data.activities?.length||tail?.data.study_pages?.length);
    // A refresh of the same activity may update a draft or receipt. Never
    // jump to the end of the answer when re-rendering that same question.
    if(learning&&displayed.current===tailId&&!busy)return;
    if(el&&learning&&el.offsetHeight>host.clientHeight*.86){
      host.scrollTop+=el.getBoundingClientRect().top-host.getBoundingClientRect().top-12;
    }else host.scrollTop=host.scrollHeight;
    displayed.current=tailId||'';
    setAway(false);
  },[active,historical,tailId,tail?.data.activities?.length,client.partial,client.run?.waiting,client.readingPages.length,busy,compact,welcoming]);
  useEffect(()=>{const el=field.current;if(el){el.style.height='auto';el.style.height=Math.min(el.scrollHeight,130)+'px';}},[draft,compact]);
  useLayoutEffect(()=>{
    if(!active||!compact) setAnchored(old=>old?.review?null:old);
  },[compact,active]);
  useEffect(()=>{
    if(!externalPrompt||!loaded||externalPrompt.seq===handled.current)return;
    handled.current=externalPrompt.seq;
    if(externalPrompt.context?.review){
      chooseMethod();setTrial(undefined);setPreviewContext(false);setEarlier('');setReturnTo(null);latest()
    }
    if(externalPrompt.exam)chooseMethod('exam');
    if(externalPrompt.explain){
      chooseMethod('feynman');
      setDraft(old=>old&&old!==externalPrompt.text?old+'\n\n'+externalPrompt.text:externalPrompt.text);
      field.current?.focus();return;
    }
    if(externalPrompt.state)chooseMethod(externalPrompt.state.kind==='wave'?'visual':externalPrompt.state.kind,externalPrompt.state);
    if(externalPrompt.study&&!busy&&!waiting&&!disabled){
      askFromStudy(externalPrompt.text,externalPrompt.study);return;
    }
    const target=externalPrompt.context||activeContext;
    if(!externalPrompt.conversationId&&target&&(target.review||target.asset_id||target.note_id||target.recording_id)){
      setAnchored(compact&&target.reader&&!target.recording_id?null:target);
    }
    if(externalPrompt.conversationId)void client.choose(externalPrompt.conversationId);
    if(externalPrompt.autoSend&&!busy&&!waiting)void sendText(externalPrompt.text,{});
    else if(externalPrompt.text)setDraft(old=>old&&old!==externalPrompt.text?old+'\n'+externalPrompt.text:externalPrompt.text);
    field.current?.focus();
  },[externalPrompt,loaded]);
  const fail=(e:unknown)=>client.setError(e instanceof Error?e.message:'暂时无法处理');
  async function older(){
    if(olderBusy||historical||!client.conversation?.before)return;
    const el=log.current;if(!el)return;
    setOlderBusy(true);
    const offset=el.scrollTop, height=el.scrollHeight;
    try{await client.loadOlder();requestAnimationFrame(()=>{el.scrollTop=offset+el.scrollHeight-height;});}
    catch(e){fail(e);}finally{setOlderBusy(false);}
  }
  function followMessage(id:string){
    setReturnTo({top:log.current?.scrollTop||0,historical,focus:focused});
    void locate(id);
  }
  function backToMessage(){
    if(!returnTo)return;
    setHistorical(returnTo.historical);setFocused(returnTo.focus);setReturnTo(null);
    requestAnimationFrame(()=>{
      const host=log.current;if(!host)return;
      host.scrollTop=returnTo.top;
      stick.current=!returnTo.historical&&host.scrollHeight-host.scrollTop-host.clientHeight<80;
      setAway(!stick.current&&!returnTo.historical);
    });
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
    setHistorical(null);setFocused('');stick.current=true;manualScroll.current=false;setAway(false);
    requestAnimationFrame(()=>{if(log.current)log.current.scrollTop=log.current.scrollHeight;});
  }
  function options():TurnOptions{
    const source:Record<string,unknown>={};
    if(context?.course_id)source.course_id=context.course_id;
    if(context?.asset_id){source.asset_id=context.asset_id;source.page=context.page||1;}
    if(context?.recording_id){
      source.recording_id=context.recording_id;
      if(context.segment!=null)source.segment=context.segment;
      if(context.link_id)source.link_id=context.link_id;
    }
    return {engine:mode==='chat'?'qwenpaw':'deeptutor',capability:mode,...(mode==='chat'?{config:{auto_route:true}}:{}),knowledge_ids:knowledgeIds,...(Object.keys(source).length?{source}:{}),...(context?.note_id?{note_id:context.note_id}:{})};
  }
  async function uploadAttachment(item:DraftFile){
    setDraftFiles(old=>old.map(file=>file.id===item.id?{...file,error:undefined}:file));
    try{
      const {id,name,size}=await uploadChatFile(item.file,item.id,item.course,item.controller?.signal);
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
      id:crypto.randomUUID(),scope:draftKey,conversation,course:context?.course_id,file,controller:new AbortController(),
    }));
    if(items.length<files.length)fail(new Error('每条最多 5 件。未添加 '+files.slice(items.length).map(f=>f.name).join('、')+'。请移除其他附件或分次发送。'));
    setDraftFiles(old=>[...old,...items]);
    for(const item of items)void uploadAttachment(item);
  }
  async function sendText(raw:string,override?:TurnOptions,readerShortcut=false,methodState?:MethodState){
    const quick=!!override||readerShortcut||!!methodState;
    const files=waiting||quick?[]:attachments.flatMap(item=>item.saved?[item.saved]:[]);
    const text=raw.trim()||(files.length?'请帮我看一下这些附件。':'');
    if(!text||!loaded||disabled||busy||sending.current||(!quick&&attachmentsPending))return;
    let prompt=help&&!waiting&&!override&&(mode==='chat'||readerShortcut)?'【帮助·'+help+'】'+advice[help as Level]+'。\n'+text:text;
    if(props.preferences)prompt=text;
    const target=anchored,reply=waiting&&!quick;
    const diagram=!quick&&!reply&&!method&&!activeTrial&&!context?reading:undefined;
    if(diagram){
      prompt+='\n\n图中参数：'+diagram;
      if(prompt.length>16000){client.setError('请缩短问题或移除图中参数');return}
    }
    const sendQuote=!quick&&!reply?quote:null;
    const chosenMethod=method;
    if(method==='visual'&&stateRef.current?.kind==='wave'&&!quick){
      const detail={text,ref:stateRef,reject:false};
      window.dispatchEvent(new CustomEvent('alan-wave-change',{detail}));
      if(detail.reject)return;
    }
    const chosenState=methodState||stateRef.current;
    const args:TurnOptions=override??(readerShortcut?{...options(),knowledge_ids:[],engine:'qwenpaw',capability:'chat',config:{auto_route:true}}:options());
    sending.current=true;setPreparing(true);
    try{
      if(!reply&&(!quick||readerShortcut)&&props.chatView)Object.assign(args,props.chatView());
      if(!override&&!reply&&context?.reader&&context.asset_id&&!context.note_id){
        const ref=await freezeReader(context,context.reader);
        if(ref){
          args.workspace_ref=ref;
          args.source={asset_id:context.asset_id,page:context.page||1,course_id:context.course_id};
        }
        else if(context.reader.selection?.text)prompt+='\n选段：'+context.reader.selection.text;
      }
      if(!reply&&!override&&context?.excerpt)prompt+='\n选段：'+context.excerpt;
      if(!reply&&!override&&props.preferences){
        if(help)args.help_level=help==='完整讲解'?'deep':help==='补一步'?'medium':'light';
        if(props.preferences.reasoning==='high')args.reasoning_effort='high';
        if(!readerShortcut&&chosenMethod){
          args.method=chosenMethod;
          if(chosenState)args.method_state=chosenState;
          if(chosenMethod==='visual'&&chosenState?.kind!=='wave'){
            args.engine='deeptutor';args.capability='visualize';args.config={render_mode:'html'};
          }
          if(chosenMethod==='research'){
            args.engine='deeptutor';args.capability='deep_research';args.config={research_scope:researchScope};args.reasoning_effort='high';
          }
        }
      }
      if(!quick&&!reply&&activeTrial&&!context?.review&&!context?.recording_id&&!context?.reader?.selection&&chosenMethod!=='exam'&&chosenMethod!=='research')args.line_state=activeTrial;
      if(!reply&&!quick&&context?.review)args.exam_ref=context.review.ref;
      if(sendQuote)args.quoted_message_id=sendQuote.id;
      if(files.length)args.attachment_ids=files.map(file=>file.id);
      latest();setReturnTo(null);
      function accepted(){
        if(args.research_from||args.method==='research'||args.capability==='visualize')chooseMethod();
        if(!reply&&context?.reader?.selection&&args.workspace_ref&&!anchored)props.onSelectionUsed?.(context);
        if(quick)return;
        if(diagram)setReading(old=>old===diagram?undefined:old);
        // The user can continue typing, pin a new source, or attach files while
        // the server validates this turn. Consume only the accepted draft.
        setDraft(old=>old===raw?'':old);
        setDraftFiles(old=>old.filter(item=>!files.some(file=>file.id===item.id)));
        if(!reply){
          if(args.line_state)setTrial(old=>old?.value===args.line_state?undefined:old);
          setAnchored(old=>old===target?null:old);
          setQuoted(old=>old===sendQuote?null:old);
        }
        if(matchMedia('(max-width:760px)').matches)field.current?.blur();
      }
      if(reply){await client.command('reply',text);accepted();}
      else await client.send(prompt,args,files,accepted,()=>{
        if(!quick&&client.conversation&&raw.trim()&&raw!==currentDraft.current)
          setRejectedDraft({conversation:client.conversation.id,text:raw});
      });
    }catch(e){if(!(e instanceof AgentError)&&!(e instanceof TypeError))fail(e);
      else if(e instanceof TypeError)client.setError('连接中断，已保留你的输入。');
    }finally{sending.current=false;setPreparing(false);}
  }
  async function collect(messageId:string,index?:number){
    if(!client.conversation)return;
    try{
      const note=await agentCall<{source:StudySource;id:string;revision:number;created?:boolean}>('conversations/'+client.conversation.id+'/messages/'+messageId+'/collect',
        {method:'POST',body:JSON.stringify({visualization:index})});
      onWorkspaceMutated?.([]);
      if(note.created)props.onNoteCreated?.(note);
      props.openStudy({...note.source,note_id:note.id});
    }catch(e){fail(e);}
  }
  function askFromStudy(text:string,study:Record<string,unknown>){
    if(!loaded||waiting||busy||disabled)return;
    latest();
    void client.send(text,{config:{auto_route:true,study}}).catch(fail);
  }
  useEffect(()=>{setRename(null)},[sheet,client.conversation?.id]);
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
  const nextActions={
    open:props.openStudy,save:onSaveAnswer,ask:askFromStudy,
    disabled:busy||disabled||waiting||!!assessment,
    changed:(value:Activity)=>{if(value.answer)onWorkspaceMutated?.([]);},
    compose:(text:string)=>{setDraft(text);field.current?.focus();},
  };
  const maySuggest=active&&loaded&&!props.quiet&&!nextActions.disabled&&!compact&&!draft&&!searchOpen&&
    rename===null&&!messageMenu&&!historical&&!context&&!sheet&&!attachments.length&&!knowledgeIds.length&&
    !away&&!studyOpen&&mode==='chat'&&!dragging;
  const course=props.suggestionCourse;
  const suggestions:{label:string;text:string;method?:LearningMethod}[]=question?[{
    label:question.question?'帮我看看错在哪一步':'先看最值得订正的地方',
    text:question.question?'对照题目条件，帮我看看我的答案错在哪一步。':'这份试卷我最该先订正什么？'
  }]:compact||classroom?[
    passage?{label:'这部分怎么理解？',text:'请讲解我框选的部分。'}:
    {label:context?.note_id?'帮我检查笔记里的思路':context?.segment!=null?'老师在这里强调了什么？':'帮我理清这一页的思路',
      text:context?.note_id?'帮我检查笔记里的思路。':context?.segment!=null?'老师在这里强调了什么？':'帮我理清这一页的思路。'}
  ]:method==='exam'?[
    {label:'从一门课开始',text:course?'我想做一次'+course+'的模拟考试。':'我想做一次模拟考试。'},
    {label:'用十分钟检查薄弱点',text:'用十分钟考一考我最近学得不扎实的地方。'}
  ]:[
    {label:'打开上次看到的课件，接着读',text:'打开我最近看过的课件，回到上次读到的位置。'},
    {label:'负载不变，为什么线长改变，输入阻抗也会变？',text:'负载不变，为什么线长改变，输入阻抗也会变？'},
    {label:'帮我整理'+(course||'一门课的')+'复习提纲',text:'帮我整理'+(course||'一门课的')+'复习提纲，按章节对照课堂记录和我以前问过的问题。',method:'research'},
    {label:'准备一次模拟考试',text:'我想做一次模拟考试。',method:'exam'}
  ];
  const chatTools=<>
    <button type="button" className="alan-icon" aria-label="对话记录" title="对话记录" onClick={()=>void showHistory()}><CalmIcon name="history"/></button>
    <button type="button" className="alan-icon" aria-label="新建对话" title="新建对话" disabled={busy||!loaded||!messages.length}
      onClick={()=>{latest();setReturnTo(null);chooseMethod();setAnchored(null);setQuoted(null);void client.choose()}}><CalmIcon name="edit"/></button>
  </>
  return <section className={'assistant'+(compact&&expanded?' is-expanded':'')+(dragging?' assistant--dragging':'')} aria-label="阿蓝对话" onDragOver={e=>{if(e.dataTransfer.types.includes('Files')){e.preventDefault();setDragging(canAttach);}}} onDragLeave={()=>setDragging(false)} onDrop={drop}>
    {props.searchScope&&<StudySearch scope={props.searchScope} conversation={client.conversation?.id} locate={locate}/>}
    {props.historyHost?createPortal(chatTools,props.historyHost):<header className="assistant-head">
      <h1>{compact&&<img src="/brand/alan-avatar.png" width="26" height="26" alt=""/>}{compact?'阿蓝':client.conversation?.title||'与阿蓝的对话'}</h1>
      <div className="assistant-tools">{chatTools}
        {compact&&<button type="button" className="resize-assistant" aria-label={expanded?'缩回下半屏':'展开对话'} onClick={()=>setExpanded(v=>!v)}><CalmIcon name={expanded?'down':'up'}/></button>}
        {compact&&props.onClosePanel&&<button className="calm-icon" aria-label="收起对话" onClick={props.onClosePanel}><CalmIcon name="close"/></button>}
      </div>
    </header>}
    {studyOpen&&<StudyNow placement="manual" close={()=>setStudyOpen(false)} {...nextActions}/>}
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
      {matches.map(item=><button type="button" key={item.id} onClick={()=>void locate(item.id)}>{searchExcerpt(item.text,search.trim())}</button>)}
      {!matches.length&&<small>暂无匹配消息</small>}
    </div>}
    {research&&<aside className="wm-research" aria-label="后台研究">
      <div><strong>{research.research_progress?.semester?'整理复习提纲':'后台研究'}</strong><span role="status">{research.state==='waiting_input'?'等待补充':research.state==='cancelling'?'正在停止':research.state==='queued'?'等待开始':research.state==='recovering'?'正在恢复':'进行中，可继续对话'}</span>
      <button className="calm-link" type="button" disabled={researchBusy||research.state==='cancelling'||research.research_progress?.committing} onClick={()=>void researchCommand('cancel')}>{research.research_progress?.committing?'写入中':research.research_progress?.semester?'停止整理':'停止研究'}</button></div>
      <Progress value={research.research_progress}/>
      {research.state==='waiting_input'&&(research.waiting?.questions?.length
        ? <Clarification key={research.id+research.waiting.text} questions={research.waiting.questions}
            disabled={researchBusy} onReply={(text,answers)=>void researchCommand('reply',text,answers)}/>
        : <form key={research.id} onSubmit={e=>{
            e.preventDefault();const text=String(new FormData(e.currentTarget).get('reply')||'').trim();
            if(text)void researchCommand('reply',text);
          }}><label>{research.waiting?.text||'请补充研究范围'}<input aria-label="补充研究范围" name="reply" required maxLength={16000}/></label>
          <button type="submit" disabled={researchBusy}>继续研究</button></form>)}
    </aside>}
    {returnTo&&<button type="button" className="calm-link" onClick={backToMessage}>返回原位置</button>}
    {historical&&!returnTo&&<button type="button" className="calm-link"  onClick={latest}>回到最新消息</button>}

    <div className="calm-conversation"><div className="chat-log" ref={log}
      onWheelCapture={()=>{manualScroll.current=true;}}
      onTouchMoveCapture={()=>{manualScroll.current=true;}}
      onPointerDownCapture={e=>{if(e.target===e.currentTarget)manualScroll.current=true;}}
      onKeyDownCapture={e=>{if(['PageUp','PageDown','Home','End','ArrowUp','ArrowDown'].includes(e.key))manualScroll.current=true;}}>
      <div className="chat-reading">
        {!freshPaper&&!historical&&client.conversation?.before&&<button type="button" className="calm-link" disabled={olderBusy} onClick={()=>void older()}>{olderBusy?'正在读取…':'查看更早消息'}</button>}
        {!loaded&&!client.error&&<p className="calm-muted" role="status">正在载入对话…</p>}
        {welcoming&&<div className={'desk-welcome'+(compact?' in-paper':'')}>
          {!compact&&<img src="/brand/alan-avatar.png" alt="" width="57" height="57"/>}
          <h2>{question?'想从哪一步开始复盘？':classroom?'关于这段课堂原声':compact?'一起看看？':method==='exam'?'这次想怎么考？':'今天想学点什么？'}</h2>
          {suggestions.map(s=><button type="button" key={s.label} onClick={()=>{
            if(s.method)chooseMethod(s.method);
            if(s.text)setDraft(old=>old?old.trimEnd()+' '+s.text:s.text);
            field.current?.focus()
          }}><span>{s.label}</span><CalmIcon name={s.method==='exam'?'check':'forward'}/></button>)}
          {freshPaper&&messages.length>0&&<button className="previous" type="button" onClick={()=>setEarlier(paperId)}><CalmIcon name="history"/>查看此前的对话</button>}
        </div>}
        {!freshPaper&&messages.map(message=>{
          const mine=message.role==='user',isCurrentQuestion=message.data.kind==='question'&&message.run_id===client.run?.id&&waiting;
          const cards=message.data.activities?.filter(a=>a.kind in toolNames)||[];
          const together=cards.some(a=>a.kind==='quiz')&&cards.some(a=>a.kind!=='quiz');
          const issue=message.data.study_issue,origin=message.data.study_source||origins.get(message.run_id||'');
          const materials=message.data.study_materials;
          const reference=mine||message.data.context?.explicit?message.data.context:undefined;
          const material=reference?.workspace_unavailable?undefined:reference?.source||(reference?.note_id?{}:undefined);
          const snapshot=reference?.workspace;
          const quotedId=reference?.quoted_message_id;
          const pages=message.data.study_pages;
          const references=message.data.reference_pages;
          const pageResult=!!pages?.length&&<>{message.text&&pages.some(p=>p.preview)&&<ChatMarkdown text={message.text}/>}
            <StudyPages pages={pages} run={message.run_id} {...nextActions}/></>;
          const next=!assessment&&!mine&&message.data.next_action;

          const copyText=message.data.action_text||message.text||message.data.files?.map(file=>file.name).join('\n')||
            message.data.products?.find(item=>item.visualization)?.visualization?.presentation?.title||'学习成果';
          const interactive=!!(cards.length||pages?.length||issue||materials?.length||message.data.study_retry||message.data.study_resumed);
          return <Fragment key={message.id}><article ref={element=>{if(element)articles.current.set(message.id,element);else articles.current.delete(message.id);}} tabIndex={0} className={'chat-message chat-message--'+(mine?'mine':'agent')+(focused===message.id?' chat-search-match':'')+(interactive?' chat-message--study':'')} onContextMenu={e=>{e.preventDefault();setMessageMenu(message.id);}} onKeyDown={e=>{if(e.key==='F10'&&e.shiftKey){e.preventDefault();setMessageMenu(message.id);}}}>
            {cards.map((card,i)=>{
              if(message.data.study_guide) {
                const guide=message.data.study_guide;
                const content=<GuidedStep key={card.id} item={card} guide={guide} text={message.text} {...nextActions}/>;
                return pendingGuide?.root===guide.root && pendingGuide.step>guide.step ?
                  <details key={card.id} className="study-reveal"><summary>回看第 {guide.step} 步 · 含解题线索</summary>{content}</details> : content;
              }
              const quizzes=cards.filter(a=>a.kind==='quiz');
              const panel=<StudySheet key={card.id} item={card}
                step={quizzes.length>1?(quizzes.indexOf(card)+1)+' / '+quizzes.length:undefined}
                open={props.openStudy} save={onSaveAnswer} ask={askFromStudy} disabled={busy||disabled||waiting}
                changed={value=>{if(value.answer){onWorkspaceMutated?.([]);if(value.answer.correct&&!historical)void client.reload();}}}/>;
              return together&&card.kind!=='quiz'?<details key={card.id} className="study-reveal"><summary>查看{toolNames[card.kind]} · 含解题线索</summary>{panel}</details>:panel;
            })}
            {pageResult&&(pendingGuide?<details className="study-reveal"><summary>回看查到的原文 · 含解题线索</summary>{pageResult}</details>:pageResult)}
            {!!materials?.length&&<section className="study-materials" aria-label="选择学习资料">
              <p>{message.data.material_prompt||message.text}</p>
              {materials.map(m=><div key={m.id}>
                <button type="button" disabled={disabled||waiting||busy} onClick={()=>askFromStudy('用第 '+m.index+' 份 · '+(m.course||m.name),
                  {material_run:message.run_id,asset_id:m.id})}>
                  <span>{m.index}</span>
                  <span><strong>{m.name}</strong><small>{[m.course||'未归入课程',m.term,formatBytes(m.size)].filter(Boolean).join(' · ')}</small></span>
                  <span>用这份</span>
                </button>
                {!!m.page&&<button type="button" onClick={()=>props.openStudy({asset_id:m.id,course_id:m.course_id||undefined,page:m.page})}
                  aria-label={'预览第 '+m.index+' 份的第 '+m.page+' 页'}>预览 ↗</button>}
              </div>)}
            </section>}
            {message.data.study_retry&&<div className="practice-notice" role="status">{message.text}
              <button disabled={disabled||waiting||busy} type="button" onClick={()=>askFromStudy('重试刚才的'+(toolNames[message.data.study_retry!]||'学习活动'),{retry_skill:message.run_id})}>用原资料重试</button></div>}
            {message.data.study_resumed&&<small className="calm-muted">已在后面的消息中继续</small>}
            {issue&&<div className="practice-notice" role="status">{issue.message}
              <button type="button" disabled={disabled||waiting||busy} onClick={()=>askFromStudy('只补剩下的题',{retry_run:message.run_id})}>只补 {issue.missing} 道</button></div>}
            {reference?.method_state&&<MethodMessage state={reference.method_state} open={chooseMethod}/>}
            {reference?.workspace_unavailable&&<small className="desktop-muted">引用的原件已不可用</small>}
            {!mine&&message.data.receipts?.map((receipt:CoEditReceipt,index)=>{
              const note=receipt.kind==='note',id=note?receipt.note_id:receipt.asset_id;
              if((!note&&receipt.kind!=='annotation')||!id||!/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(id))return null;
              const page=Number.isInteger(receipt.page)&&(receipt.page||0)>0?receipt.page:undefined;
              if(!note&&!page)return null;
              return <button type="button" key={index} className="message-source" onClick={()=>{
                if(!note)props.openStudy({asset_id:id,page});
                else if(props.onNoteReceipt)props.onNoteReceipt(id,receipt.created===true&&receipt.revision===1?receipt.revision:undefined);
                else props.openStudy({note_id:id});
              }}>{note?'查看已保存的笔记':'查看原页批注'}{page?' · 第 '+page+' 页':''}</button>;
            })}
            {quotedId&&<button className="message-source" onClick={()=>followMessage(quotedId)}><CalmIcon name="quote"/>{messages.find(m=>m.id===quotedId)?.text.slice(0,56)||'查看引用消息'}</button>}
            {reference&&material&&(material.asset_id||material.recording_id||reference.note_id)&&
              <button className="message-source" onClick={()=>{
                const src={...material,note_id:reference.note_id,name:material.name||snapshot?.title};
                if(props.onReference)props.onReference(src,reference.workspace_ref);
                else props.openStudy(src);
              }}><CalmIcon name={material.asset_id?'file':'mic'}/>
                {reference.note_id?'查看笔记':material.asset_id?'第 '+(material.page||1)+' 页'+(snapshot?.selection?.kind==='region'?' · 原页选区':snapshot?.selection?.text?' · '+snapshot.selection.text.slice(0,52):' · 查看原页'):'回听课堂标记'}
              </button>}
            {mine?<p className="chat-user-text">{message.text}</p>:isCurrentQuestion?<Clarification key={client.run!.id} questions={client.run!.waiting?.questions||[]} disabled={client.submitting} onReply={(text,answers)=>void client.command('reply',text,answers).catch(fail)}/>:!interactive&&!message.data.products?.some(p=>p.visualization||p.research_report)&&(message.data.kind==='scheduled_result'?
              <details><summary>{message.data.title||'安排的工作'} · {message.data.state==='error'?'运行未成功':'查看运行结果'}</summary><ChatMarkdown text={message.text}/></details>
              :<ChatMarkdown text={message.text} links={message.data.semester?.links} open={props.openStudy}/>)}
            {!mine&&message.data.semester&&(message.data.semester.state!=='clarify'||tailId===message.id)&&<SemesterReceipt item={message.data.semester} open={props.openStudy}
              fill={label=>{setDraft(old=>old.trim()?old.trimEnd()+' '+label:label);requestAnimationFrame(()=>field.current?.focus())}}
              disabled={disabled||busy||waiting}/>}
            {mine&&reference?.line_state&&<button type="button" className="talk-reading" onClick={()=>followMessage(reference.line_state!.message_id)}>{lineLabel(reference.line_state)}</button>}
            {!mine&&message.data.line_plot&&<LineExplorer key={message.id} id={message.id} initial={message.data.line_plot}
              change={value=>{setReading(undefined);setTrial({conversation:client.conversation!.id,value})}}/>}
            {!mine&&message.data.lesson_change?.id&&props.lessonActions&&<ChangeReceipt
              item={message.data.lesson_change} actions={props.lessonActions} updated={()=>void client.reload()}/>}
            {!mine&&message.data.classroom_clip&&<button className="classroom-clip" type="button" onClick={()=>props.openStudy(message.data.classroom_clip!)}>
              <span><CalmIcon name="play"/></span><span>{message.data.classroom_clip.course} · {new Date(message.data.classroom_clip.lesson_starts*1000).toLocaleDateString("zh-CN",{month:'long',day:'numeric'})}
              <small>回听原声　{chatClock(message.data.classroom_clip.start_ms)}–{chatClock(message.data.classroom_clip.end_ms)}</small></span>
            </button>}
            {!mine&&message.data.comparison&&<ComparisonSources run={message.run_id} item={message.data.comparison} open={props.openStudy}/>}
            {!mine&&message.data.exam&&<ExamMessage exam={message.data.exam} open={props.onExam} disabled={busy||waiting||disabled}
              edit={choice=>{
                chooseMethod('exam');
                if(message.data.exam?.state!=='clarify'||tailId!==message.id){
                  setQuoted({conversation:client.conversation!.id,id:message.id,text:message.data.exam!.requirements});
                }
                if(choice)setDraft(old=>old.trim()?old.trimEnd()+' '+choice:choice);
                requestAnimationFrame(()=>field.current?.focus());
              }}/>}
            {!!references?.length&&<details className="study-references" key={'ref'+!!pendingGuide}
                open={!!message.data.page_fallback&&!pendingGuide||undefined}>
              <summary>{pendingGuide?'回看参考原文 · 含解题线索':message.data.page_fallback?'查到的原页':'本次参考 · 查看原文或接着练'}</summary>
              <StudyPages pages={references} run={message.run_id} {...nextActions}/>
            </details>}
            {!mine&&(message.data.guide_options||message.data.guide_retry||message.data.guide_material)&&<GuideChoices uploaded={()=>onWorkspaceMutated?.([])} data={message.data} {...nextActions}/>}
            {!mine&&message.data.teaching&&<TeachingCard summary={message.data.teaching} {...nextActions}/>}
            {!mine&&!assessment&&message.data.opportunity&&<ExperimentCard key={message.data.opportunity.opportunity_id}
              offer={message.data.opportunity} {...nextActions}/>}
            {!mine&&message.data.study_now&&<StudyNow placement="link" link={message.data.study_now} {...nextActions}/>}
            {!mine&&message.data.study_week&&<StudyWeek anchor={message.data.study_week} {...nextActions}/>}
            <Progress value={message.data.research_progress}/>
            {message.data.research_from&&message.data.research_state!=='completed'&&<form onSubmit={e=>{
              e.preventDefault();const more=String(new FormData(e.currentTarget).get('supplement')||'');
              void sendText('继续研究',{engine:'deeptutor',capability:'deep_research',research_from:message.data.research_from,
                config:{background_research:true,confirmed_outline:message.data.research_outline_items,research_scope:message.data.research_progress?.scope,
                  research_supplement:more,research_resume:message.run_id}})
            }}><input name="supplement" aria-label="补充研究材料与要求" maxLength={2000}/><button disabled={busy||!!research}>按原提纲继续研究</button></form>}
            {message.data.products?.some(p=>p.research_report)&&client.conversation&&<NativeReport navigation={props.report}
              revise={message.data.research_from?scope=>void sendText('调整研究范围并另写一份',{engine:'deeptutor',capability:'deep_research',
                research_from:message.data.research_from,config:{confirmed_outline:message.data.research_outline_items,background_research:true,
                research_scope:message.data.research_progress?.scope,research_resume:message.run_id,research_supplement:scope}}):undefined}
              origin={origin||message.data.research_origin} onSource={props.openStudy} conversation={client.conversation.id} message={message.id} collect={()=>void collect(message.id)}/>}
            {(message.data.products||[]).map((p,index)=>p.mastery_question?<MasteryQuestion key={p.mastery_question.question_id} card={p.mastery_question} grade={grades.get(p.mastery_question.question_id)} disabled={busy||waiting||disabled||!loaded} answered={settled.has(p.mastery_question.question_id)} onAnswer={(text,answers)=>void sendText(text,{engine:'deeptutor',capability:'mastery_path',mastery_answer:{question_id:p.mastery_question!.question_id,text,...(answers?{answers}:{})}})} onSkip={()=>void sendText('跳过这题',{engine:'deeptutor',capability:'mastery_path',mastery_skip:{question_id:p.mastery_question!.question_id}})}/>:null)}
            {(message.data.products||[]).map((p,index)=>p.research_outline?<ResearchPlan key={'research'+index} outline={p.research_outline} disabled={!!research||busy||waiting||disabled} onConfirm={(items,scope)=>void sendText('按这个范围开始研究',{engine:'deeptutor',capability:'deep_research',research_from:message.id,config:{...p.research_outline!.research_config,confirmed_outline:items,background_research:true,research_scope:scope}})}/>:p.visualization?<NativeVisualization key={'visual'+index} value={p.visualization} onObserve={summary=>{setTrial(undefined);setReading(summary)}} conversation={client.conversation!.id} message={message.id} index={(message.data.products||[]).slice(0,index).filter(v=>v.visualization).length} collect={()=>void collect(message.id,(message.data.products||[]).slice(0,index).filter(v=>v.visualization).length)}/>:p.research_report?.partial?<p key={'partial'+index} role="status">部分研究未完成：{p.research_report.failed_block_titles?.join('、')||'可补充资料后继续'}</p>:null)}
            {message.data.files?.map(file=><div className="agent-file" key={file.id}><button type="button" onClick={()=>/\.html?$/i.test(file.name)?setPreview(file):props.openStudy({asset_id:file.id,name:file.name})}>
              {mine&&/\.(png|jpe?g|webp)$/i.test(file.name)&&<img src={'/api/files/'+file.id+'/image'} alt="" loading="lazy" onError={e=>{e.currentTarget.hidden=true;}}/>}
              <span>{file.name}</span>
              {mine&&file.preparation&&<small>{file.preparation}</small>}
            </button>{mine&&file.coverage&&<details className="attachment-coverage">
              <summary>核对第 {file.coverage.missing} 页</summary>
              <p>已提供正文或页图的页码为 {file.coverage.included||'无'}。缺页或仅有部分正文的页码为 {file.coverage.missing}。</p>
              <label>补读页码 <input type="number" min={1} max={file.coverage.count} value={fillPages[message.id+file.id]??file.coverage.first}
                onChange={e=>setFillPages({...fillPages,[message.id+file.id]:e.target.value})}/></label>
              <button type="button" disabled={busy||waiting||disabled} onClick={()=>{
                const page=Number(fillPages[message.id+file.id]??file.coverage!.first);
                if(!Number.isInteger(page)||page<1||page>file.coverage!.count)return fail(new Error('页码超出资料范围。'));
                void sendText('请补读第 '+page+' 页，核对补读内容是否影响原问题的结论。',{attachment_ids:[file.id],quoted_message_id:message.id,config:{auto_route:false}})
              }}>补读这一页</button>
            </details>}<a href={'/api/files/'+file.id} download={file.name}>下载</a></div>)}
            {!mine&&message.data.reminders?.map(r=><ReminderReceipt key={r.goal_id} goal={r} open={props.viewAdvice}/>)}
            {!mine&&message.data.study_prompt&&<details className="study-section review-question">
              <summary>查看原题与选项</summary>
              <ChatMarkdown text={message.data.study_prompt.question}/>
              <ol type="A">{message.data.study_prompt.options.map((text,i)=><li key={i}><ChatMarkdown text={text}/></li>)}</ol>
            </details>}
            {!mine&&message.data.study_source&&<StudyLocation source={message.data.study_source} open={props.openStudy}/>}
            {!mine&&message.role==='assistant'&&!!(message.text||message.data.files?.length||message.data.products?.length)&&!isCurrentQuestion&&<div className="chat-inline-actions alan-actions">
              <button type="button" title="复制" aria-label="复制" onClick={async()=>{try{await navigator.clipboard.writeText(copyText)}catch{client.setError('复制失败，可选中文字复制')}}}><CalmIcon name="copy"/></button>
              {onSaveAnswer&&!message.data.products?.some(p=>p.visualization)&&<button type="button" title="存入笔记" aria-label="存入笔记" onClick={()=>void collect(message.id,message.data.products?.some(p=>p.visualization)?0:undefined)}><CalmIcon name="edit"/></button>}
              <button type="button" title="引用" aria-label="引用" onClick={()=>{
                setQuoted({conversation:client.conversation!.id,id:message.id,text:copyText});
                field.current?.focus();
              }}><CalmIcon name="quote"/></button>
              {next&&<button type="button" disabled={busy||waiting||disabled} onClick={()=>{
                if(next.activity_id)askFromStudy('换个条件，再考我一道变式题',{activity_id:next.activity_id});
                else if(next.source?.asset_id&&/\.html?$/i.test(next.source.name||''))setPreview({id:next.source.asset_id,name:next.source.name!,size:0});
                else if(next.source)props.onReference?props.onReference(next.source,next.workspace_ref):props.openStudy(next.source)
              }}><CalmIcon name={next.activity_id?'check':'layers'}/>{next.label}</button>}
            </div>}
            {messageMenu===message.id&&<div className="calm-message-tools"><button type="button" onClick={()=>void navigator.clipboard.writeText(copyText).then(()=>setMessageMenu(null)).catch(()=>client.setError('复制失败，可选中文字复制'))}>复制</button><button type="button" onClick={()=>setMessageMenu(null)}>关闭</button></div>}
          </article>
          {mine&&message.data.can_restore&&<div className="chat-delivery" role="status">
            <span>{message.data.failure_reason||'回复未完成。'}</span>
            {message.data.can_retry&&message.run_id&&tailId===message.id
              ? <button type="button" disabled={disabled||busy||waiting||client.retryable} onClick={()=>void client.retryQuestion(message.run_id!).catch(fail)}>重试</button>
              : <button type="button" className="message-source" disabled={disabled||busy||waiting} onClick={()=>{
              if(draft.trim()||attachments.length||quote)return fail(new Error('当前草稿已保留。请先处理草稿，再取回这条问题。'));
              if(context)return fail(new Error('已保留当前关联。请先移除关联，再取回原问题。'));
              const previousIds=reference?.knowledge_ids||[];
              if(knowledgeIds.length&&knowledgeIds.join()!==previousIds.join())
                return fail(new Error('已保留当前学习资料。请先移除学习资料，再取回原问题。'));
              client.setError('');
              setDraft(message.text);
              setDraftFiles(old=>[...old,...(message.data.files||[]).map(saved=>({scope:draftKey,conversation:client.conversation!.id,id:saved.id,file:new File([],saved.name),saved}))]);
              setKnowledgeIds(previousIds);setKnowledgeTitles(reference?.knowledge_titles||[]);
              setHelp(reference?.help_level?({light:'只给提示',medium:'补一步',deep:'完整讲解'})[reference.help_level]:'');
              props.preferences?.setReasoning(reference?.reasoning_effort||'auto');
              chooseMethod(reference?.method,reference?.method_state);
              // Older failed research turns have no saved scope. Require a
              // deliberate switch before allowing web research on a retry.
              if(reference?.method==='research')setResearchScope(reference.research_scope||'course');
              if(quotedId)setQuoted({conversation:client.conversation!.id,id:quotedId,text:messages.find(m=>m.id===quotedId)?.text||'引用消息'});
              if(material&&!reference?.workspace_unavailable){
                const reader=snapshot?{view_id:snapshot.view_id,focus_epoch:snapshot.focus_epoch,selection:snapshot.selection,revision:Promise.resolve({revision:snapshot.target.revision})}:undefined;
                setAnchored({...material,note_id:reference?.note_id,asset_name:snapshot?.title||material.name,reader});
              }
              field.current?.focus();
            }}>取回草稿</button>}
          </div>}
          </Fragment>;
        })}
        {waiting&&!messages.some(m=>m.data.kind==='question'&&m.run_id===client.run?.id)&&<article className="chat-message chat-message--agent"><Clarification key={client.run!.id} questions={client.run!.waiting?.questions||[]} disabled={client.submitting} onReply={(text,answers)=>void client.command('reply',text,answers).catch(fail)}/></article>}
        {(busy||client.submitting&&!waiting)&&<article className="chat-message chat-message--agent chat-message--streaming">{client.partial?<ChatMarkdown text={client.partial} streaming/>:<><p className="reply-pending" role="status">{client.submitting&&method==='visual'?'正在制作交互图…':waitingText(client)}</p>
          {!waiting&&!assessment&&<ReadingNow pages={client.readingPages} open={props.openStudy}/>}</>}</article>}
      </div>
    </div>{away&&!search&&<button type="button" className="calm-jump" aria-label="回到最新消息" onClick={()=>{stick.current=true;manualScroll.current=false;setAway(false);log.current?.scrollTo({top:log.current.scrollHeight,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});}}><CalmIcon name="down"/></button>}</div>
    <footer className="chat-footer chat-surface">
      <div className="chat-options">
      {messages.length>0&&!tail?.data.study_now&&<StudyNow key={client.conversation?.id} placement="strip"
        matchCourse={previousSource?.course_id}
        active={maySuggest&&!studying&&!method&&!!previousSource?.course_id} {...nextActions}/>}
      {method&&method!=='research'&&method!=='exam'&&props.userId&&client.conversation&&
        <WorkspaceMethods courseId={context?.course_id} draft={draft} sourceText={context?.reader?.selection?.text||context?.excerpt} openSource={props.openStudy} key={client.conversation.id+method} user={props.userId} method={method} messages={messages}
          conversationId={client.conversation.id} disabled={busy||disabled||waiting} close={()=>chooseMethod()}
          replay={replay} stateRef={stateRef} send={(text,state)=>void sendText(text,undefined,false,state)}
          inputs={method==='feynman'&&<FeynmanInput key={client.conversation?.id} user={props.userId}
            ownQuote={quote&&messages.find(m=>m.id===quote.id&&m.role==='user')?.text||''}
            dictate={()=>setSheet('dictate')} insert={text=>setDraft(old=>old?old+'\n'+text:text)}/>}/>}
      {method==='research'&&<label className="research-mode">检索范围<select value={researchScope} onChange={e=>setResearchScope(e.target.value)}>
        <option value="course">只用本课资料</option><option value="web">扩展联网检索</option></select></label>}
      {!client.error&&client.conversation?.supports_high===false&&(props.preferences?.reasoning==='high'||method==='research')&&
        <p role="status" className="chat-status-line">{method==='research'?'当前账号不支持深度研究，输入会保留。':'当前账号不支持深度思考，请改选自动思考。'}</p>}
      </div>
      {client.error&&<p role="alert" className="chat-status-line">{chatNotice(client.error)} <button type="button" className="plain" disabled={client.submitting} onClick={()=>void client.retry().catch(fail)}>{client.retryable?'核对并重试':'重新加载'}</button></p>}
      {rejectedDraft&&rejectedDraft.conversation===client.conversation?.id&&<div className="chat-status-line">
        上条未发送 · {rejectedDraft.text.slice(0,40)}
        <button type="button" className="plain" disabled={disabled} onClick={()=>{
          setDraft(rejectedDraft.text);
          setRejectedDraft(draft.trim()?{conversation:rejectedDraft.conversation,text:draft}:null);
          field.current?.focus();
        }}>切换草稿</button>
        <button type="button" className="plain" onClick={()=>setRejectedDraft(null)}>移除未发送的草稿</button>
      </div>}
      {client.connecting&&<p role="status" className="chat-status-line">正在重新连接，任务记录会保留。</p>}
      <form className="composer-card" onSubmit={(e:FormEvent)=>{e.preventDefault();void sendText(draft);}}>
        {knowledgeIds.length>0&&<div className="composer-context-bar"><button type="button" className="context-chip" onClick={()=>setSheet('knowledge')}>{knowledgeTitles[0]||'资料组'}{knowledgeIds.length>1?' 等 '+knowledgeIds.length+' 组':''}</button><button type="button" aria-label="移除学习资料" onClick={()=>{setKnowledgeIds([]);setKnowledgeTitles([]);}}>×</button></div>}
        {reading&&!activeTrial&&!method&&!context&&<div className="talk-trial">
          <button type="button" onClick={()=>field.current?.focus()}>{reading}</button><button type="button" aria-label="不带图中参数" onClick={()=>setReading(undefined)}><CalmIcon name="close"/></button></div>}
        {activeTrial&&!classroom&&!passage&&method!=='exam'&&method!=='research'&&<div className="talk-trial">
          <button type="button" onClick={()=>followMessage(activeTrial.message_id)}>{lineLabel(activeTrial)}</button>
          <button type="button" aria-label="本次不带圆图参数" onClick={()=>setTrial(undefined)}><CalmIcon name="close"/></button></div>}
        {quote&&<div className="composer-context-bar"><button type="button" className="context-chip" onClick={()=>followMessage(quote.id)}>“ {quote.text.slice(0,72)}</button><button type="button" aria-label="移除引用消息" onClick={()=>setQuoted(null)}>×</button></div>}
        {(contextLabel||mode!=='chat')&&<div className="composer-context-bar">{contextLabel&&<span className="context-chip"><button type="button" className="reader-chip-label" aria-expanded={previewContext} title={passage?.text||contextLabel} onClick={()=>setPreviewContext(v=>!v)}>{newPage?'提问范围 · ':''}{contextLabel}{passage?.kind==='region'?' · 原页区域':passage?.text?' · '+passage.text.slice(0,60):context?.excerpt?' · '+context.excerpt.slice(0,60):''}</button><button type="button" className="context-chip__close" aria-label="移除当前关联" onClick={()=>{setAnchored(null);onClearContext?.()}}>×</button></span>}{mode!=='chat'&&<span className="context-chip">{modes[mode]}<button type="button" className="context-chip__close" aria-label="返回普通对话" onClick={()=>setMode('chat')}>×</button></span>}</div>}
        {previewContext&&contextLabel&&context&&<div className="desktop-notice" style={{display:context.review?"block":undefined,maxHeight:170,overflow:'auto'}}>
          <strong>{contextLabel}</strong>
          {context.review&&<p>{context.review.preview}</p>}
          {passage?.text&&<p>{passage.text}</p>}
          {!!passage?.rects?.length&&<svg viewBox="0 0 100 100" aria-label="选区在原页内的位置" width={92} height={110} style={{background:'#fff',border:'1px solid #bdd0ef'}}>
            {passage.rects.map(([x,y,w,h],i)=><rect key={i} x={100*x} y={100*y} width={100*w} height={100*h} fill="#528bdb" fillOpacity=".55"/>)}
          </svg>}
          {context.asset_id&&context.reader&&<button type="button" onClick={()=>void freezeReader(context,context.reader!).then(ref=>{
            if(ref)props.onReference?.({asset_id:context.asset_id,name:context.asset_name,page:context.page,course_id:context.course_id},ref)
          }).catch(fail)}>在原页查看或重新选择</button>}
        </div>}
        {compact&&anchored&&activeContext?.asset_id&&!activeContext.note_id&&(activeContext.asset_id!==anchored.asset_id||activeContext.page!==anchored.page)&&
          <button type="button" className="calm-link" onClick={()=>setAnchored(activeContext)}>改用当前第 {activeContext.page||1} 页</button>}

        <input ref={camera} type="file" hidden accept="image/*" capture="environment" onChange={e=>{const files=Array.from(e.currentTarget.files||[]);e.currentTarget.value='';attach(files);}}/>
        <input ref={filePicker} type="file" hidden multiple onChange={e=>{const files=Array.from(e.currentTarget.files||[]);e.currentTarget.value='';attach(files);}}/>
        {attachments.length>0&&<div className="agent-attachment-list" aria-label="本条消息的附件">
          {attachments.map(item=><div className="agent-attachment" key={item.id}>
            <span title={item.file.name}>{item.file.name}</span>
            {!item.saved&&<small role="status">{item.error||'正在上传…'}</small>}
            {item.error&&<button type="button" onClick={()=>void uploadAttachment(item)}>重试</button>}
            <button type="button" aria-label={'从消息移除 '+item.file.name} onClick={()=>{item.controller?.abort();setDraftFiles(old=>old.filter(file=>file.id!==item.id))}}>×</button>
          </div>)}
        </div>}
        <div className="composer">
        <button type="button" ref={addTrigger} className="agent-attach-button" aria-label="添加" aria-expanded={sheet==='add'} onClick={()=>{field.current?.blur();setSheet('add')}}><CalmIcon name="plus"/></button>
          <textarea ref={field} onPaste={e=>{if(canAttach&&e.clipboardData.files.length){e.preventDefault();attach(Array.from(e.clipboardData.files));}}} rows={1} maxLength={16000} aria-label="向阿蓝提问" placeholder={waiting?'回复阿蓝…':method==='feynman'?'用自己的话讲一个概念…':method==='visual'?'想观察什么变化？':method==='exam'?(tail?.data.exam?'补充或修改考试要求…':'想考哪部分？可以直接说…'):context?.review?(context.review.ref.question?'想问这道题的哪一步？':'这份试卷想怎么复盘？'):context?.reader?.selection?'问问框选的内容…':context?.asset_id?'问问这一页…':'发消息给阿蓝…'} value={draft} onChange={e=>{setDraft(e.target.value)}} onKeyDown={key}/>
          {!waiting&&mode==='chat'&&(props.preferences?<ConversationTools method={method} choose={chooseMethod} help={help} setHelp={setHelp}
            reasoning={props.preferences.reasoning} setReasoning={props.preferences.setReasoning} focus={()=>field.current?.focus()}/>:
            <HelpSelect auto value={help} change={setHelp} disabled={busy}/>)}
          <div className="composer-actions">
          <button type="button" className="voice-draft" aria-label="语音输入" title="语音输入，确认后填入草稿" onClick={()=>setSheet('dictate')}><CalmIcon name="mic"/></button>
          {busy?<button type="button" className="composer-send-btn composer-stop-btn" aria-label="停止生成" disabled={client.submitting||client.run?.state==='cancelling'} onClick={()=>void client.command('cancel').catch(fail)}><CalmIcon name="stop"/></button>:<button type="submit" className="composer-send-btn" aria-label="发送" disabled={(!draft.trim()&&!attachments.length)||!loaded||disabled||attachmentsPending||(waiting&&!draft.trim())}><CalmIcon name="up"/></button>}
        </div></div>
      </form>
    </footer>
    {preview&&<InteractiveFile file={preview} close={()=>setPreview(undefined)}/>}
    {sheet&&<div className={'calm-overlay chat-sheet-overlay'+(sheet==='history'||sheet==='import'?' alan-history':'')} onClick={()=>setSheet('')}>
      <section className={'calm-sheet agent-sheet chat-sheet chat-sheet-'+sheet} ref={sheetBox} tabIndex={-1} role="dialog" aria-modal="true" aria-label={sheetTitle} onClick={e=>e.stopPropagation()}>
      <div className="agent-sheet-head"><h2>{sheetTitle}</h2>
        {sheet==='history'&&<button type="button" onClick={()=>{setSheet('');setSearchOpen(true)}}><CalmIcon name="search"/>搜索当前对话</button>}
        {['import','knowledge','speech','material'].includes(sheet)?<button type="button" aria-label="返回" onClick={()=>setSheet(sheet==='import'?'history':'add')}><CalmIcon name="back"/>返回</button>:<button type="button" aria-label="关闭" onClick={()=>setSheet('')}><CalmIcon name="close"/></button>}</div>
      {sheet==='material'&&<>
        <input type="search" placeholder="按文件名查找" value={materialSearch} onChange={e=>setMaterialSearch(e.target.value)}/>
        {!availableMaterials.length&&<p className="chat-sheet-empty" role="status">没有匹配的资料，试试其他文件名。</p>}
        <div className="agent-history-list">{availableMaterials.map(a=>
          <button type="button" key={a.id} disabled={!canAttach||atLimit||attachments.some(f=>f.saved?.id===a.id)} onClick={()=>{
            setDraftFiles(old=>[...old,{scope:draftKey,conversation:client.conversation!.id,id:a.id,file:new File([],a.name),saved:{id:a.id,name:a.name,size:a.size}}]);
            setSheet('');field.current?.focus();
          }}><span>{a.name}</span><small>{a.course||'未归课'} · <span>{formatBytes(a.size)}</span></small></button>)}</div>
      </>}
      {sheet==='add'&&!!props.assets?.length&&<button type="button" disabled={!canAttach||atLimit} onClick={()=>setSheet('material')}><CalmIcon name="folder"/>已有资料</button>}
      {sheet==='dictate'&&<SpeechPractice dictate available={16000-draft.length-(draft?1:0)} onClose={()=>setSheet('')} onSend={text=>{setSheet('');setDraft(old=>old?old+'\n'+text:text);field.current?.focus()}}/>}
      {sheet==='add'&&readerPrompt&&context?.asset_id&&<>
        {['讲解这里','考我一道','画知识图谱','做记忆卡'].map((label,index)=><button type="button" key={label} onClick={()=>{
          setSheet('');setDraft(old=>[old,['请帮我讲解这里的内容。','请根据这里考我一道单选题，等我选完再讲。','请把这里整理成知识图谱。','请根据这里做几张记忆卡。'][index]].filter(Boolean).join('\n'));field.current?.focus()
        }}><CalmIcon name={['learn','check','layers','file'][index]}/>{label}</button>)}
      </>}
      {sheet==='add'&&atLimit&&<p role="status">本条已附 5 件。可先移除一件或分次发送。</p>}
      {sheet==='speech'&&<SpeechPractice onClose={()=>setSheet('')} onSend={text=>{setSheet('');if(method==='feynman'){setDraft(text);return}void sendText(text,{engine:'qwenpaw',capability:'chat',config:{speaking_practice:true}});}}/>}
      {sheet==='add'&&<button type="button" disabled={busy||waiting||!loaded} onClick={()=>setSheet('speech')}><CalmIcon name="chat"/>英语口语</button>}
      {sheet==='add'&&<button type="button" onClick={()=>setSheet('knowledge')}><CalmIcon name="layers"/>资料组</button>}
      {sheet==='knowledge'&&<AgentKnowledge assets={props.assets} selected={knowledgeIds} onChange={(ids,titles)=>{setKnowledgeIds(ids);setKnowledgeTitles(titles);}}/>}
      {sheet==='add'&&<><button type="button" disabled={!canAttach||atLimit} onClick={()=>{setSheet('');camera.current?.click()}}><CalmIcon name="camera"/>拍照解题</button><button type="button" onClick={()=>{if(!props.sheetControl)setSheet('');onRecord?.();}}><svg viewBox="0 0 24 24" aria-hidden="true" stroke="currentColor" fill="none" strokeWidth="1.8" strokeLinecap="round"><path d="M3 9v6m4-9v12m5-15v18m5-15v12m4-9v6"/></svg>课堂录音</button><button type="button" disabled={!canAttach||atLimit} onClick={()=>{setSheet('');filePicker.current?.click();}}><CalmIcon name="file"/>添加图片或文件</button>{waiting&&<button type="button" onClick={()=>{setSheet('');void client.command('cancel').catch(fail);}}><CalmIcon name="stop"/>结束本次学习</button>}</>}
      {sheet==='history'&&<>
      <div className="agent-list-tabs">
        <button type="button" aria-pressed={!archived} onClick={()=>void showHistory(false)}>最近</button>
        <button type="button" aria-pressed={archived} onClick={()=>void showHistory(true)}>已归档</button>
        <button type="button" disabled={nextActions.disabled} onClick={()=>{setSheet('');setStudyOpen(true)}}>接着学</button>
      </div>
      <div className="agent-history-list">{history.map(item=><div className="agent-history-row" key={item.id}>
        <button type="button" aria-current={item.id===client.conversation?.id?'page':undefined} disabled={archived||disabled} onClick={()=>void client.choose(item.id).then(()=>{setSheet('');setSearch('');})}>
          {item.title}<small>{new Date(item.updated).toLocaleString('zh-CN')}</small>
        </button>
        <button type="button" className="plain" onClick={()=>void archiveConversation(item)}>{archived?'恢复':'归档'}</button>
      </div>)}{!history.length&&<p className="calm-muted">{archived?'暂时没有已归档的对话。':'这里还没有对话。'}</p>}</div>
      <div className="history-quick">
       <button type="button" onClick={()=>void showNative()}>导入原程序对话</button>
       {rename===null?<button type="button" disabled={!client.conversation} onClick={()=>setRename(client.conversation?.title||'')}>重命名当前对话</button>:
       <form onSubmit={async e=>{e.preventDefault();const title=rename.trim();if(!title||!client.conversation)return;
        try{await agentCall('conversations/'+client.conversation.id,{method:'PATCH',body:JSON.stringify({title})});setRename(null);await client.reload();await showHistory()}catch(e){fail(e)}}}>
        <input aria-label="对话名称" autoFocus maxLength={200} value={rename} onChange={e=>setRename(e.target.value)}/>
        <button disabled={!rename.trim()}>保存</button><button type="button" onClick={()=>setRename(null)}>取消</button>
       </form>}
      </div></>}
      {sheet==='import'&&<><div className="agent-list-tabs">{[['deeptutor','DeepTutor'],['qwenpaw','QwenPaw']].map(([id,label])=><button type="button" key={id} aria-pressed={nativeEngine===id} disabled={importing} onClick={()=>void showNative(id)}>{label}</button>)}</div>{nativeSources.length>1&&<select aria-label="原程序来源" value={nativeSource} disabled={importing} onChange={e=>void showNative(nativeEngine,0,e.target.value)}>{nativeSources.map(source=><option key={source.id} value={source.id}>{source.title}</option>)}</select>}<p className="calm-muted">读取已授权的原程序记录，保留原会话并继续。</p><div className="agent-history-list">{nativeRows.map(item=><button type="button" key={item.id} disabled={importing} onClick={()=>void importNative(item.id)}>{item.title}</button>)}{!importing&&!nativeRows.length&&<p className="calm-muted">没有可导入的记录。</p>}{nativeEngine==='deeptutor'&&nativeRows.length>=nativeOffset+100&&<button type="button" disabled={importing} onClick={()=>void showNative(nativeEngine,nativeOffset+100,nativeSource)}>更多记录</button>}</div>{importing&&<p role="status">正在读取…</p>}</>}
    </section></div>}
  </section>;
}

function SemesterReceipt({item,open,fill,disabled}:{item:import('./AgentClient').SemesterPlan;
  open:(s:StudySource)=>void;fill:(v:string)=>void;disabled:boolean}){
  const [more,expand]=useState(false)
  if(item.state==='clarify'){
    const choices=item.labels||[]
    return <div className="talk-choices">{choices.slice(0,more?choices.length:4).map(name=>
      <button key={name} type="button" disabled={disabled} onClick={()=>fill(name)}>{name}</button>)}
      {choices.length>4&&<button onClick={()=>expand(!more)}>{more?'收起':'其他课程'}</button>}</div>
  }
  if(item.state==='empty'||item.state==='undone')return null
  return <div className="semester-receipt">
    {item.note_id&&<button type="button" onClick={()=>open({course_id:item.course_id,note_id:item.note_id})}>
      <CalmIcon name="edit"/><span>{item.title||'打开课程笔记'}</span><CalmIcon name="forward"/></button>}
    {!!item.coverage?.length&&<details><summary>查看整理范围{item.gaps?.length?` · ${item.gaps.length} 项需核对`:''}</summary>
      <ul>{item.coverage.map((s,i)=><li key={i}>{s}</li>)}</ul>
      {!!item.gaps?.length&&<><strong>未覆盖或需核对</strong><ul>{item.gaps.map((s,i)=><li key={i}>{s}</li>)}</ul></>}
    </details>}
  </div>
}
