import {InteractiveFile} from './InteractiveFile';
import {NativeReport} from './AgentProducts';
import {SourcePeek} from './SourcePeek';
import {useWorkspaceHistory} from './useWorkspaceHistory';
import {readRevision,resolveReader,type WorkspaceAction,type Revision} from './workspaceReferences';
import type {SearchPosition} from './StudySearch';
import type {ReaderTarget,ReaderSelection,PdfPosition} from './CoursePdf';
import {TimedExam} from './TimedExam';
import {Workbook} from './Workbook';
import { Brand } from "./Brand";
import {LessonReview} from './LessonReview';
import {type Capture, type ReviewStart, captureTap} from './lessonPath';
import { MathFormula } from './RichContent';
import {useCallback,useEffect,useLayoutEffect,useMemo,useRef,useState,type FormEvent} from 'react';
import {Assistant,type ActiveContext,type AssistantSheet} from './Assistant';
import {type Api,jsonBody} from './CalmApp';
import {type CourseAsset} from './CourseFiles';
import {type StudySource} from './StudyWorkspace';
import {CourseGuide,LessonGuide} from './StudyConnections';
import {activeLine,Transcript,StudyMenu,studyExcerpt,timeCode} from './StudyReading';
import {InkPractice} from './InkPractice';
import {InkReview,inkDraftKey} from './InkReview';
import {keepOriginal,type InkOriginal} from './inkArchive';
import {RemoteStudy} from './RemoteStudy';
import {VisualStudy,latest,snapshotKey,type Snapshot} from './VisualStudy';
import {DesktopReader} from './DesktopReader';
import {DesktopTools} from './DesktopTools';
import {DesktopDialog} from './DesktopDialog';
import {CalmIcon} from './CalmIcon';
import {CalmFollowups} from './CalmFollowups';
import {MemoryModal} from './MemoryModal';
import {QuickWeek,TrashList,covers,CourseProducts} from './StudyStorage';
import {BrowserRecording,SkipAudio} from './BrowserRecording';
import SchoolImport from './SchoolImport';
import {
  type Term,type Course,type Lesson,type Note,type Recording,type Activity,
  clock,when,monday,localDate,toolNames,studyTopics,apiSource,noteLabels,
  isAttachmentAsset,formatBytes,fileExt,naturalCompare,relativeTime,courseColor,
} from './desktopData';
import './desktop.css';
import './workspace.css';
import {studyDate,type Change,type LessonActions} from './LessonChange';
import {LearningHome} from './LearningHome';

type View='exam'|'workbook'|'chat'|'schedule'|'course'|'library'|'work'|'record'|'tools'|'tasks';
type Data={terms:Term[];courses:Course[];lessons:Lesson[];assets:CourseAsset[];notes:Note[];recordings:Recording[];activities:Activity[];recent:any};
const empty:Data={terms:[],courses:[],lessons:[],assets:[],notes:[],recordings:[],activities:[],recent:null};
const paths:Record<string,View>={'/exam':'exam','/workbook':'workbook','/courses':'schedule','/library':'library','/workspace':'work','/tools':'tools','/advice':'tasks'};
function route(){
  const p=new URLSearchParams(location.search),source:StudySource={};
  for(const [key,param] of [['note_id','note'],['asset_id','asset'],['recording_id','recording'],['link_id','link'],['course_id','course'],['activity_id','activity']] as const){
    const v=p.get(param);if(v)source[key]=v;
  }
  const page=Number(p.get('page')),start=Number(p.get('start'));
  source.page=Number.isSafeInteger(page)&&page>0?page:1;
  if(source.recording_id&&p.has('segment')&&Number.isSafeInteger(Number(p.get('segment')))&&Number(p.get('segment'))>=0)source.segment=Number(p.get('segment'));
  if(source.recording_id&&p.has('start')&&Number.isSafeInteger(start)&&start>=0)source.start_ms=start;
  return {view:(source.recording_id&&!source.note_id&&!source.asset_id?'record':p.has('course')&&location.pathname==='/courses'?'course':paths[location.pathname]||'chat') as View,source};
}
function formData(e:FormEvent<HTMLFormElement>){e.preventDefault();return new FormData(e.currentTarget)}
const value=(f:FormData,k:string)=>String(f.get(k)||'').trim();
const inputDate=(seconds:number)=>{const d=new Date(seconds*1000);return localDate(d)+'T'+String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0')};

function NoteFields({note,notes}:{note:Note;notes:Note[]}){
  const [initial]=useState(note.source);
  const [links,setLinks]=useState(()=>notes.filter(n=>initial.related_notes?.includes(n.id)));
  const folders=[...new Set(notes.map(n=>n.source.folder).filter(Boolean))];
  return <>
    <input type="hidden" name="organization_version" value={initial.organization_version||0}/>
    <label>文件夹<input name="folder" list="note-folders" maxLength={60} placeholder="输入名称或选择已有文件夹" defaultValue={initial.folder}/></label>
    <datalist id="note-folders">{folders.map(f=><option value={f} key={f}/>)}</datalist>
    <label>标签<input name="tags" defaultValue={initial.tags?.join('，')} placeholder="用逗号分隔，最多 12 个"/></label>
    <label>关联笔记<select value="" disabled={links.length>=20} onChange={e=>{
      const next=notes.find(n=>n.id===e.target.value);
      if(next)setLinks([...links,next]);
    }}>
      <option value="">选择笔记，保存后可双向查看</option>
      {notes.filter(n=>n.id!==note.id&&!links.some(link=>link.id===n.id)).map(n=>
        <option value={n.id} key={n.id}>{n.title}{n.source.course?' · '+n.source.course:''}</option>)}
    </select></label>
    <div className="note-links">{links.map(n=><span key={n.id}>
      <input type="hidden" name="related" value={n.id}/>
      <button type="button" aria-label={'移除关联 '+n.title} onClick={()=>setLinks(links.filter(link=>link.id!==n.id))}>{n.title} ×</button>
    </span>)}</div>
  </>;
}

function Highlighted({text,query}:{text:string;query:string}){
  const q=query.trim();
  if(!q)return <>{text}</>;
  const esc=q.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
  const parts=text.split(new RegExp(`(${esc})`,'gi'));
  return <>{parts.map((part,i)=>part.toLowerCase()===q.toLowerCase()?<mark key={i} className="desktop-hl">{part}</mark>:part)}</>;
}

// Keep a late keyword in view without splitting a formula at the excerpt boundary.
function StudyPreview({text,query}:{text:string;query:string}){
  const hit=text.toLowerCase().indexOf(query.trim().toLowerCase());
  const start=Math.max(0,hit-36);
  const end=Math.max(start+150,hit+query.trim().length+20);
  let cursor=0;
  return <small className="study-preview">{start>0&&'…'}
    {text.split(/(\$\$[^$\n]+\$\$|\$[^$\n]+\$|\\\([^\n]+?\\\)|\\\[[^\n]+?\\\])/g).map((part,i)=>{
      const from=cursor;
      cursor+=part.length;
      if(cursor<=start||from>=end)return null;
      if(i%2){
        const n=part.startsWith('$')&&!part.startsWith('$$')?1:2;
        return <MathFormula key={i} tex={part.slice(n,-n)}/>;
      }
      return <Highlighted key={i} text={part.slice(Math.max(0,start-from),end-from)} query={query}/>;
    })}
    {text.length>end&&'…'}</small>;
}

export function DesktopApp({user,request,leave}:{user:{id:string;name:string;local_model?:string};request:Api;leave:()=>void}){
  const first=useRef(route());
  const [historyHost,setHistoryHost]=useState<HTMLDivElement|null>(null)
  const [requestedGoal,requestGoal]=useState<string>()
  const [addingTask,setAddingTask]=useState(false),[followHistory,setFollowHistory]=useState(false)
  const [bookJump,setBookJump]=useState<any>(null);
  const [sheet,setSheet]=useState<AssistantSheet>('');
  const [examId,setExamId]=useState<string>();
  const [searching,setSearching]=useState(false),[manage,setManage]=useState(false),[tz,setTz]=useState('Asia/Shanghai');
  useEffect(()=>{void request('advice/settings').then(p=>{if(p?.timezone){new Intl.DateTimeFormat('zh-CN',{timeZone:p.timezone});setTz(p.timezone)}}).catch(()=>{})},[request])
  const [view,setView]=useState<View>(first.current.view);
  useEffect(()=>{if(view!=='tasks'){setAddingTask(false);setFollowHistory(false)}},[view]);
  const [source,setSource]=useState<StudySource|null>(first.current.source.asset_id||first.current.source.note_id||first.current.source.recording_id?first.current.source:null);
  const [data,setData]=useState<Data>(empty),[loading,setLoading]=useState(true),[error,setError]=useState(''),[notice,setNotice]=useState('');
  const [termId,setTermId]=useState(''),[courseId,setCourseId]=useState(first.current.source.course_id||'');
  const [tab,setTab]=useState('week'),[courseTab,setCourseTab]=useState('notes');
  const [courseFilter,setCourseFilter]=useState(''),[noteLayout,setNoteLayout]=useState<'grid'|'list'>('grid'),[noteSort,setNoteSort]=useState<'updated'|'title'>('updated');
  const [courseMenuOpen,setCourseMenuOpen]=useState(false);
  const [railCollapsed,setRailCollapsed]=useState(false);
  useEffect(()=>{const media=matchMedia('(max-width:1100px)');
    const compact=()=>{if(media.matches)setRailCollapsed(false)};
    media.addEventListener('change',compact);return()=>media.removeEventListener('change',compact)},[]);

  const [openCompanion,setOpenCompanion]=useState(false);

  const [inkOriginal,setInkOriginal]=useState<InkOriginal>();
  const [inkVersion,setInkVersion]=useState(0);
  const [snapshot,setSnapshot]=useState<Snapshot|null>(null);
  const [resume,setResume]=useState(()=>latest(user.id));
  const [week,setWeek]=useState(()=>monday(new Date())),[assistant,setAssistant]=useState(false),[context,setContext]=useState<ActiveContext|null>(null),[prompt,setPrompt]=useState<any>(null),[sync,setSync]=useState(0);
  const activeQuestion=useRef<ActiveContext|null>(context);
  activeQuestion.current=context;
  const [modal,setModal]=useState<{type:string;id?:string;text?:string;origin?:StudySource;noteTitle?:string}|null>(null),[busy,setBusy]=useState(false),[memory,setMemory]=useState(false),[recordingOpen,setRecordingOpen]=useState(false),[settings,setSettings]=useState(false);
  const [bodySearch,setBodySearch]=useState<{title:string;snippet:string;source:StudySource}[]>([]);
  const [coverage,setCoverage]=useState({pending:0,incomplete:0});
  const [searchAttempt,retrySearch]=useState(0);
  const [searchState,setSearchState]=useState<'idle'|'loading'|'ready'|'failed'>('idle');
  const [libraryTab,setLibraryTab]=useState<'all'|'notes'|'files'|'attachments'|'results'>('all');
  const [query,setQuery]=useState(''),[libraryCourse,setLibraryCourse]=useState('');
  const [batchMode,setBatchMode]=useState(false),[selectedKeys,setSelectedKeys]=useState<string[]>([]),[batchTargetCourse,setBatchTargetCourse]=useState('');
  const [recordId,setRecordId]=useState(first.current.source.recording_id||''),[recordTab,setRecordTab]=useState('transcript'),[activityId,setActivityId]=useState(first.current.source.activity_id||'');
  const [uploading,setUploading]=useState(false);
  const [weekTarget,setWeekTarget]=useState('');
  const [weekOpen,setWeekOpen]=useState(false),[played,setPlayed]=useState(0),[seekVersion,setSeekVersion]=useState(0);
  const [retryFiles,setRetryFiles]=useState<{file:File;id:string;course?:string;message:string}[]>([]);
  const [uploadName,setUploadName]=useState('');
  const [undoNote,setUndoNote]=useState<{id:string;revision?:number;deleted?:boolean;previous?:Note}>();
  async function openNoteReceipt(id:string,createdRevision?:number){
    if(busy)return;
    setBusy(true);setError('');setUndoNote(undefined);
    try{
      const note=await request('workspace/notes/'+id);
      if(note.id!==id)throw Error('这篇笔记已不可用。');
      open({...note.source,note_id:id});
      if(createdRevision!==undefined){
        if(note.revision===createdRevision)setUndoNote({id,revision:createdRevision});
        else setNotice('笔记后来有修改，已保留最新内容。');
      }
    }catch(e){setError((e as Error).message)}
    finally{setBusy(false)}
  }
  function restoreNote(id:string){void mutate(async()=>{
    const n=await request('workspace/notes/'+id+'/undelete',{method:'POST'});
    setUndoNote(undefined);open({...n.source,note_id:n.id})
  },'已恢复原笔记和历史版本')}
  function undoChange(){
    const u=undoNote;if(!u)return;
    if(u.deleted){restoreNote(u.id);return}
    void mutate(async()=>{
      if(u.previous)await request('workspace/notes/'+u.id,jsonBody({title:u.previous.title,content:u.previous.content,revision:u.revision},'PUT'));
      else{await request('workspace/notes/'+u.id+'?expected_revision='+u.revision,{method:'DELETE'});if(source?.note_id===u.id)goBack()}
      setUndoNote(undefined)
    },'已撤销本次保存')
  }
  const [readerKey,setReaderKey]=useState(0);
  const [target,setTarget]=useState<ReaderTarget>();
  const [actionFile,setActionFile]=useState<{key:string;id:string;name:string;size:number}>();
  const pdfPosition=useRef<PdfPosition|undefined>(undefined),surface=useRef<HTMLDivElement>(null);
  const focus=useRef({id:crypto.randomUUID(),epoch:0});
  const leaveFocus=useCallback(()=>{focus.current.epoch++},[]);
  useEffect(()=>{
    // A second window can take keyboard focus while this one is still visible.
    // Returning here later must not revive a command sent before the switch.
    const lost=()=>{if(document.hidden||!document.hasFocus())leaveFocus()};
    window.addEventListener('blur',lost);
    document.addEventListener('visibilitychange',lost);
    return ()=>{
      window.removeEventListener('blur',lost);
      document.removeEventListener('visibilitychange',lost);
    };
  },[leaveFocus]);
  function focused(epoch:number){return focus.current.epoch===epoch&&!document.hidden&&document.hasFocus()}
  const searchPosition=useRef<SearchPosition>({query:'',filter:'全部',top:0});
  const [showWorkbook,setShowWorkbook]=useState(view==='workbook');
  const [reportId,setReportId]=useState('');
  const [followReport,setFollowReport]=useState<{message:string;conversation:string}>();
  const [examSetup,setExamSetup]=useState<{source?:StudySource;topic?:string}|undefined>(view==='exam'?{}:undefined);
  const [binding,setBinding]=useState(false);
  const fromArchive=useRef(false);
  const [writing,setWriting]=useState(false);
  const [replay,setReplay]=useState<{ms:number;play:boolean}>();
  const [priorTime,setPriorTime]=useState<number>();
  const [help,setHelp]=useState(''),[reasoning,setReasoning]=useState<'auto'|'high'>('auto');
  const marker=useRef<Capture|null>(null);
  const recordingHost=useRef<HTMLElement>(null);
  const [review,setReview]=useState<ReviewStart>();
  const [resumeReview,setResumeReview]=useState<ReviewStart>();

  async function markPage(material:string,page:number){
    const asset=data.assets.find(a=>a.id===material)
    const candidates=data.lessons.filter(l=>!l.cancelled && (l.material_id===material ||
      (l.course_id===asset?.course_id && (!asset?.lesson_id||asset.lesson_id===l.id))))
    try {
      if(marker.current){
        if(marker.current.lesson && !candidates.some(l=>l.id===marker.current?.lesson)){
          setNotice('该资料不属于正在录音的课次。请检查课堂资料。')
          return
        }
        await marker.current.save(material,page)
        setNotice('疑点已保存在本机，将随录音一起上传。')
        return
      }
      if(candidates.length!==1){
        setReview({lesson:'',material,page})
        return
      }
      const lesson=candidates[0].id
      const tap=captureTap(material,page)
      const row=await request('classroom/lessons/'+lesson+'/marks',jsonBody(tap,'PUT'))
      setReview({lesson,mark:row.mark_id})
    } catch (e){setNotice((e as Error).message||'未能保存，请重试。')}
  }

  const fileInput=useRef<HTMLInputElement>(null),audio=useRef<HTMLAudioElement>(null),sequence=useRef(0),alive=useRef(true),refreshSeq=useRef(0);
  const defaultTermSet=useRef(false);

  const selected=data.courses.find(c=>c.id===courseId),term=data.terms.find(t=>t.id===termId),activeRecording=data.recordings.find(r=>r.id===recordId),recordLesson=data.lessons.find(l=>l.id===activeRecording?.lesson_id);
  const [online,setOnline]=useState(navigator.onLine);
  useEffect(()=>{const sync=()=>setOnline(navigator.onLine);window.addEventListener('online',sync);window.addEventListener('offline',sync);
    return()=>{window.removeEventListener('online',sync);window.removeEventListener('offline',sync)}},[]);
  const recentObjectsKey='alan.recentObjects.'+user.id;
  type Visit=StudySource & {book_id?:string;page_id?:string;at_ms?:number};
  const [recentObjects,setRecentObjects]=useState<Visit[]>(()=>{
    try{const stored=JSON.parse(localStorage.getItem(recentObjectsKey)||'[]');return Array.isArray(stored)?stored.slice(0,10):[]}catch{return []}
  });
  const [writingAt,setWritingAt]=useState<Visit|null>(null);
  function objectKey(t:Visit|null){return t?.book_id||t?.note_id||t?.asset_id||t?.recording_id}
  const visiting=view==='workbook'&&writing?writingAt:['work','record'].includes(view)?source:null;
  useEffect(()=>{
    if(!visiting||!objectKey(visiting)||visiting.note_id==='new')return;
    const {note_id,asset_id,recording_id,course_id,page,segment,start_ms,book_id,page_id,name}:Visit=visiting;
    setRecentObjects(prev=>{
      const list=[{at_ms:Date.now(),note_id,asset_id,recording_id,course_id,page,segment,start_ms,book_id,page_id,name:book_id?name:undefined},...prev.filter(o=>objectKey(o)!==objectKey(visiting))].slice(0,10);
      try{localStorage.setItem(recentObjectsKey,JSON.stringify(list))}catch{}
      return list;
    })
  },[visiting,recentObjectsKey]);
  useLayoutEffect(()=>{
    const player=audio.current;
    if(view!=='record'||!recordId||!player)return;
    const remember=()=>{
      if(!player.readyState)return;
      const start_ms=Math.round(player.currentTime*1000);
      setRecentObjects(prev=>{
        const list=prev.map(item=>objectKey(item)===recordId?{...item,start_ms}:item);
        try{localStorage.setItem(recentObjectsKey,JSON.stringify(list))}catch{}
        return list;
      });
    };
    window.addEventListener('pagehide',remember);
    return ()=>{window.removeEventListener('pagehide',remember);remember()};
  },[view,recordId,!!activeRecording,recentObjectsKey]);
  function visitName(item:Visit){
    if(item.book_id)return item.name;
    if(item.note_id)return data.notes.find(n=>n.id===item.note_id)?.title;
    if(item.asset_id)return data.assets.find(a=>a.id===item.asset_id)?.name;
    const recording=data.recordings.find(r=>r.id===item.recording_id);
    const lesson=data.lessons.find(l=>l.id===recording?.lesson_id);
    return recording?(lesson?.course||'课堂')+' · 原声':undefined;
  }
  const remoteObjects:Visit[]=(data.recent?.history||[]).map((row:{source:Visit;at_ms?:number})=>({...row.source,at_ms:row.at_ms}));
  const historyItems=[...recentObjects,...remoteObjects,data.recent?.source as Visit|undefined].filter((o):o is Visit=>!!o&&!!objectKey(o))
    .sort((a,b)=>(b.at_ms||0)-(a.at_ms||0))
    .filter((o,i,a)=>a.findIndex(j=>objectKey(j)===objectKey(o))===i)
    .map(item=>({item,name:visitName(item),heading:(data.recent?.history||[]).find((row:{source:Visit})=>objectKey(row.source)===objectKey(item))?.heading})).filter(h=>!!h.name).slice(0,10);
  const pinnedKey='alan.pinned.'+user.id;
  const [pins,setPins]=useState<Visit[]>(()=>{
    try{const list=JSON.parse(localStorage.getItem(pinnedKey)||'[]');return Array.isArray(list)?list.filter(x=>!!objectKey(x)):[]}catch{return []}
  });
  const pinned=new Set(pins.map(objectKey));
  function togglePin(v:Visit){
    const next=pinned.has(objectKey(v))?pins.filter(p=>objectKey(v)!==objectKey(p)):[v,...pins];
    setPins(next);
    try{localStorage.setItem(pinnedKey,JSON.stringify(next))}catch{setNotice('当前浏览器不能记录固定项。')}
  }
  const pinnedItems=pins.map(p=>historyItems.find(h=>objectKey(h.item)===objectKey(p))||{item:p,name:visitName(p)}).filter(v=>v.name);
  function browseCourses(){
    if(view!=='schedule'||manage)navigate('schedule');
    setTimeout(()=>{
      const panel=document.querySelector<HTMLDetailsElement>('.course-collection');
      if(panel){
        panel.open=true;
        panel.scrollIntoView({block:'start'});
        panel.querySelector('summary')?.focus({preventScroll:true});
      }
    },0)
  }
  function resumeVisit(item:Visit){
    if(item.book_id){setBookJump({id:item.book_id,pageId:item.page_id});navigate('workbook')}
    else {
      const {at_ms,...location}=item;
      open(location);
      if(item.recording_id&&!item.asset_id&&!item.note_id&&item.start_ms!=null)setReplay({ms:item.start_ms,play:false});
    }
  }
  const [requestedLesson,setRequestedLesson]=useState<{id:string}|null>(null);
  const [courseAdd,setCourseAdd]=useState(false);
  const addMenu=useRef<HTMLDivElement>(null);
  useEffect(()=>{
    if(!courseAdd)return;
    const close=(e:Event)=>{if(!addMenu.current?.contains(e.target as Node))setCourseAdd(false)};
    const escape=(e:KeyboardEvent)=>{if(e.key==='Escape'){setCourseAdd(false);addMenu.current?.querySelector('button')?.focus()}};
    document.addEventListener('pointerdown',close);
    document.addEventListener('focusin',close);document.addEventListener('keydown',escape);
    return()=>{document.removeEventListener('pointerdown',close);
      document.removeEventListener('focusin',close);document.removeEventListener('keydown',escape)};
  },[courseAdd]);
  useEffect(()=>{
    function updated(e:MessageEvent){
      if(e.origin!==location.origin||e.source!==document.querySelector<HTMLIFrameElement>('.workspace-workbook')?.contentWindow||e.data?.type!=='book-position')return;
      const {id,pageId,number,title}=e.data;
      if(typeof id!=='string'||typeof title!=='string'||typeof pageId!=='string'||!Number.isSafeInteger(number))return;
      setWritingAt({book_id:id,page_id:pageId,page:number,name:title.slice(0,100)});
    }
    window.addEventListener('message',updated);return()=>window.removeEventListener('message',updated);
  },[]);
  const recentsKey='alan.recentCourses.'+user.id
  const [visited,setVisited]=useState<string[]>(()=>{
    try{const ids=JSON.parse(localStorage.getItem(recentsKey)||'[]');return Array.isArray(ids)?ids:[]}catch{return []}
  })
  useEffect(()=>{
    if(!courseId||!['course','work','record'].includes(view)||visited[0]===courseId)return
    const next=[courseId,...visited.filter(id=>id!==courseId)].slice(0,6)
    setVisited(next)
    try{localStorage.setItem(recentsKey,JSON.stringify(next))}catch{}
  },[courseId,view,visited,recentsKey])
  const recents=[...new Set([...visited,data.recent?.source?.course_id,
    data.assets.find(a=>a.id===data.recent?.source?.asset_id)?.course_id,
    ...data.notes.slice().sort((a,b)=>(b.updated_at||0)-(a.updated_at||0)).map(n=>n.source.course_id), ...data.courses.map(c=>c.id)])]
    .map(id=>data.courses.find(c=>c.id===id)).filter((c):c is Course=>!!c).slice(0,4)
  const currentCourses=data.courses.filter(c=>!termId||c.term_id===termId);
  const courseLessons=data.lessons.filter(l=>l.course_id===courseId);
  const courseNotes=data.notes.filter(n=>n.source.course_id===courseId);
  const courseAssetsAll=data.assets.filter(a=>a.course_id===courseId);
  const courseCoreAssets=useMemo(()=>courseAssetsAll.filter(a=>!isAttachmentAsset(a)).sort((a,b)=>naturalCompare(a.name,b.name)),[courseAssetsAll]);
  const courseAttachments=useMemo(()=>courseAssetsAll.filter(a=>isAttachmentAsset(a)).sort((a,b)=>naturalCompare(a.name,b.name)),[courseAssetsAll]);
  const courseRecordings=data.recordings.filter(r=>courseLessons.some(l=>l.id===r.lesson_id));
  const courseName=(id?:string|null)=>data.courses.find(c=>c.id===id)?.name||'';

  const refresh=useCallback(async()=>{
    const seq=++refreshSeq.current;
    const keys=['terms','courses','lessons','assets','notes','recordings','activities','recent'] as const;
    const urls=['classroom/terms','classroom/courses','classroom/lessons','files','workspace/notes','classroom/recordings','workspace/activities','workspace/reading-state?history=true'];
    const results=await Promise.allSettled(urls.map(p=>request(p)));
    if(!alive.current||seq!==refreshSeq.current)return;
    setData(previous=>{const next={...previous};results.forEach((r,i)=>{if(r.status==='fulfilled')(next as any)[keys[i]]=r.value});return next});
    const failures=results.flatMap((r,i)=>r.status==='rejected'?[`${({terms:'学期',courses:'课程',lessons:'课表',assets:'资料',notes:'笔记',recordings:'课堂记录',activities:'学习成果',recent:'阅读位置'} as Record<string,string>)[keys[i]]}：${r.reason.message}`]:[]);
    setError(failures.join('；'));setLoading(false);
  },[request]);

  useEffect(()=>{alive.current=true;void refresh();const tick=setInterval(()=>{if(document.visibilityState==='visible')void refresh()},60000);return()=>{alive.current=false;clearInterval(tick)}},[refresh]);
  useEffect(()=>{
    const onKey=(e:KeyboardEvent)=>{if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'&&!Array.from(document.querySelectorAll('[role=dialog]')).some(el=>el.getClientRects().length)){e.preventDefault();startSearch();return}if((e.metaKey||e.ctrlKey)&&e.key==='\\'){e.preventDefault();setRailCollapsed(v=>window.innerWidth>1100&&!v);}};
    window.addEventListener('keydown',onKey);return()=>window.removeEventListener('keydown',onKey);
  },[]);

  useEffect(()=>{
    if(!data.terms.length)return;
    if(data.terms.some(t=>t.id===termId)){defaultTermSet.current=true;return;}
    if(defaultTermSet.current&&!termId)return;
    const active=data.courses.find(c=>c.id===courseId),now=Date.now();
    const candidates=data.terms.filter(t=>t.starts_on&&now>=new Date(t.starts_on+'T00:00:00').getTime()&&now<new Date(t.starts_on+'T00:00:00').getTime()+t.teaching_weeks*7*86400000).sort((a,b)=>data.lessons.filter(l=>l.term===b.name).length-data.lessons.filter(l=>l.term===a.name).length);
    const nearest=[...data.lessons].filter(l=>!l.cancelled).sort((a,b)=>Math.abs(a.starts*1000-now)-Math.abs(b.starts*1000-now))[0];
    setTermId(active?.term_id||candidates[0]?.id||data.terms.find(t=>t.name===nearest?.term)?.id||data.terms[0].id);defaultTermSet.current=true;
  },[data.terms,courseId]);

  const sideList=()=>shell.current?.querySelector<HTMLElement>('.calm-record-sheet');
  const [peek,setPeek]=useState<StudySource>();
  function captureLocation(){
    const account=modal?.type==='account';
    const label=account?'账号菜单':recordingOpen?'录音列表':weekOpen?'周课表':reportId?'研究报告':binding?'历次核对':searching?'搜索结果':view==='work'&&!source?.note_id?'第 '+(source?.page||1)+' 页':view==='record'?'课堂原声':title;
    const log=document.querySelector('.desktop-assistant .chat-log');
    return {label,peek,reportId,source,view,writing,binding,weekOpen,week,weekTarget,courseId,termId,assistant,recordId,recordTab,activityId,manage,courseTab,tab,openCompanion,
      account,recordingOpen,sheet,memory,settings,followReport,followHistory,
      followTop:surface.current?.querySelector<HTMLElement>('.follow-page .calm-scroll')?.scrollTop,
      browsing:surface.current?.querySelector<HTMLDetailsElement>('.course-collection')?.open,
      listTop:sideList()?.scrollTop,
      top:surface.current?.scrollTop||0,conversation:log?.scrollTop,search:searching?searchPosition.current:undefined,
      audioTime:audio.current?Math.round(audio.current.currentTime*1000):undefined,priorTime,
      position:pdfPosition.current,selection:target?.page===source?.page?target?.selection:undefined};
  }
  const returning=useRef<ReturnType<typeof captureLocation>|undefined>(undefined);
  useLayoutEffect(()=>{
    const saved=returning.current;
    const page=surface.current;
    if(!page||!saved||saved.view!==view)return;
    returning.current=undefined;
    const courses=page.querySelector<HTMLDetailsElement>('.course-collection');
    if(courses)courses.open=!!saved.browsing;
    page.scrollTop=saved.top;
    const follow=page.querySelector<HTMLElement>('.follow-page .calm-scroll');
    if(follow)follow.scrollTop=saved.followTop||0;
  })
  function restoreLocation(saved?:ReturnType<typeof captureLocation>,layerOnly=false){
    setPeek(saved?.peek);
    setModal(saved?.account?{type:'account'}:null);setRecordingOpen(!!saved?.recordingOpen);
    setMemory(!!saved?.memory);setSettings(!!saved?.settings);setSheet(saved?.sheet||'');
    setAssistant(!!saved?.assistant);setWeekOpen(!!saved?.weekOpen);setWeekTarget(saved?.weekTarget||'');
    const listTop=saved?.listTop;
    if(listTop!=null)requestAnimationFrame(()=>{
      const list=sideList();
      if(list)list.scrollTop=listTop;
    });
    if(layerOnly){
      if(assistant&&!saved?.assistant)leaveFocus();
      if(view==='work'&&source)navigation.replace(url(view,source));
      return;
    }
    returning.current=saved;
    setFollowHistory(!!saved?.followHistory);
    const r=route();
    const next=saved?.source||r.source;
    focus.current.epoch++;
    setReportId(saved?.reportId||'');setFollowReport(saved?.followReport);setView(saved?.view||r.view);setManage(!!saved?.manage);setSnapshot(null);
    setSource(next.asset_id||next.note_id||next.recording_id?next:null);
    setActivityId(saved?.activityId||next.activity_id||'');setCourseId(saved?.courseId||next.course_id||'');
    setRecordId(saved?.recordId||next.recording_id||'');setRecordTab(saved?.recordTab||'transcript');
    if(saved?.week)setWeek(saved.week);
    if(saved){setTermId(saved.termId);setCourseTab(saved.courseTab);setTab(saved.tab);}
    if(saved?.view==='workbook'&&saved.writing!==writing){
      setWriting(saved.writing);
      document.querySelector<HTMLIFrameElement>('.workspace-workbook')?.contentWindow?.postMessage(
        {type:'book-view',writing:saved.writing},location.origin);
    }
    setOpenCompanion(!!saved?.openCompanion);setNotice('');setReview(undefined);setBinding(!!saved?.binding);
    if(saved?.search)searchPosition.current=saved.search;
    setSearching(!!saved?.search);
    setPriorTime(saved?.priorTime);setReplay(saved?.audioTime!=null?{ms:saved.audioTime,play:false}:undefined);
    pdfPosition.current=saved?.position;
    setReaderKey(n=>n+1);setTarget(next.asset_id?{key:crypto.randomUUID(),page:next.page||1,position:saved?.position,selection:saved?.selection}:undefined);
    requestAnimationFrame(()=>{
      if(surface.current&&!saved)surface.current.scrollTop=0;
      const log=document.querySelector('.desktop-assistant .chat-log');
      if(log&&saved?.conversation!=null)log.scrollTop=saved.conversation;
    });
  }
  const navigation=useWorkspaceHistory(captureLocation,restoreLocation);
  const shell=useRef<HTMLDivElement>(null);
  useEffect(()=>{
    const viewport=window.visualViewport, node=shell.current;
    if(!viewport||!node)return;
    let frame=0;
    const update=()=>{
      cancelAnimationFrame(frame);
      frame=requestAnimationFrame(()=>{
        const editing=document.activeElement?.matches('textarea, input, [contenteditable=true]');
        const covered=innerHeight-viewport.height;
        const shown=(editing||node.hasAttribute('data-ime')) && Math.abs(viewport.scale-1)<.02 && covered>100;
        node.toggleAttribute('data-ime',!!shown);
        if(shown){
          node.style.setProperty('--visible-height',viewport.height+'px');
          node.style.setProperty('--visible-top',viewport.offsetTop+'px');
        }else{
          node.style.removeProperty('--visible-height');
          node.style.removeProperty('--visible-top');
        }
      });
    };
    viewport.addEventListener('resize',update);
    viewport.addEventListener('scroll',update);
    document.addEventListener('focusin',update);
    window.addEventListener('resize',update);
    update();
    return ()=>{
      viewport.removeEventListener('resize',update);
      viewport.removeEventListener('scroll',update);
      document.removeEventListener('focusin',update);
      window.removeEventListener('resize',update);
      cancelAnimationFrame(frame);
    };
  },[]);
  function push(path:string){
    if(binding&&!fromArchive.current)navigation.replace(path);
    else navigation.push(path);
    fromArchive.current=false;setBinding(false);
    setPeek(undefined);
    setReportId('');focus.current.epoch++;pdfPosition.current=undefined;setTarget(undefined);setReplay(undefined);
    setPriorTime(undefined);setNotice('');setSearching(false);setSnapshot(null);
    if(surface.current)surface.current.scrollTop=0;
  }
  function workbookView(next:boolean){
    if(writing===next)return;
    if(view==='workbook'){
      // Opening a search hit takes the user straight to the editor. The
      // intermediate workbook shelf was never visited.
      if(navigation.back?.search && bookJump){
        if(!next)history.back();
      }else if(next)navigation.push(location.href);
      else if(navigation.back?.view==='workbook'&&!navigation.back.writing)history.back();
    }
    setWriting(next);
    if(next)setAssistant(false);
  }
  function startSearch(){
    if(document.querySelector('.alan-search'))return;
    navigation.push(location.href);focus.current.epoch++;
    searchPosition.current={query:'',filter:'全部',top:0};setSearching(true);
  }
  function showReport(id:string,conversation?:string){
    navigation.push(location.href);focus.current.epoch++;setReportId(id);
    setFollowReport(conversation?{message:id,conversation}:undefined);
  }
  function planExam(material?:StudySource,text=''){
    navigate('chat');
    setPrompt({seq:++sequence.current,exam:true,text,context:material?contextOf(material):undefined});
  }
  function reviewExam(review:NonNullable<ActiveContext["review"]>){
    setContext(null);showAssistant();
    setPrompt({seq:++sequence.current,text:'',context:{review}})
  }
  async function openExam(id:string,start=false){
    if(start)await request('workspace/exams/'+id+'/start',jsonBody({}));
    setExamId(id);setExamSetup({});navigate('exam');
  }
  function goBack(){
    if(navigation.back){history.back();return;}
    if(view==='work'&&selected)chooseCourse(selected);
    else navigate(view==='work'?'library':'schedule');
  }
  function showAccount(){navigation.pushLayer();setModal({type:'account'})}
  function showRecordings(){setRequestedLesson(null);navigation.pushLayer();setSheet('');setModal(null);setRecordingOpen(true)}
  function showWeek(focus?:Change){
    navigation.pushLayer();
    setWeekTarget(focus?.lesson_id||'');
    setWeek(monday(studyDate(focus?.starts??Date.now()/1000,focus?.zone||tz)));
    setWeekOpen(true);
    if(focus)void refresh();
  }
  const lessonActions:LessonActions={week:showWeek,undo:async id=>{
    await request('classroom/changes/'+encodeURIComponent(id)+'/undo',jsonBody({}));
    setSync(s=>s+1);void refresh()
  }};
  function showAssistant(){
    if(!assistant&&view!=='chat')navigation.pushLayer();
    setAssistant(true);
  }
  function closeAssistant(){if(navigation.layer)history.back();else setAssistant(false)}
  function changeSheet(next:AssistantSheet){
    if(!sheet&&next&&next!=='history'&&next!=='import')navigation.pushLayer();
    if(!next&&sheet&&sheet!=='history'&&sheet!=='import'&&navigation.layer){history.back();return}
    setSheet(next);
  }
  const returnLabel='返回'+(navigation.back?.label||(view==='work'?(selected?.name||'资料库'):'学习'));
  useEffect(()=>{if(view==='workbook')setShowWorkbook(true)},[view]);
  useEffect(()=>{
    const player=audio.current;
    if(view!=='record'||!player||!activeRecording)return;
    const at=replay?.ms??source?.start_ms??activeRecording.segments?.[source?.segment??-1]?.start_ms;
    if(at===undefined)return;
    let cancelled=false;
    const seek=()=>{
      player.currentTime=Math.min(Number.isFinite(player.duration)?player.duration:Infinity,Math.max(0,at/1000));
      const pending=pendingAction.current;
      if(pending?.action.op==='open_recording'&&pending.action.target.id===recordId){
        const arrived=()=>{if(!cancelled&&Math.abs(player.currentTime-at/1000)<.6)targetReady(pending.key)};
        if(!player.seeking)arrived();else player.addEventListener('seeked',arrived,{once:true});
      }
      if(replay?.play)void player.play().catch(()=>{if(!cancelled)setNotice('已定位到原声，请点播放器继续回听。')});
      else player.pause();
    };
    if(player.readyState>0)seek();else player.addEventListener('loadedmetadata',seek,{once:true});
    return()=>{cancelled=true;player.removeEventListener('loadedmetadata',seek)};
  },[view,recordId,activeRecording?.id,activeRecording?.status,source?.start_ms,source?.segment,replay]);
  useEffect(()=>{setPlayed(0)},[recordId]);
  function playAt(ms:number){
    if(audio.current)setPriorTime(Math.round(audio.current.currentTime*1000));
    setReplay({ms,play:true});setRecordTab('transcript');
  }
  const revision=useRef<{id:string;value:Promise<Revision>}|null>(null);
  useEffect(()=>{
    const id=view==='work'&&!source?.note_id&&source?.asset_id;
    revision.current=id?{id,value:readRevision(id)}:null;
  },[view,source?.asset_id,source?.note_id]);

  useEffect(()=>{
    if(view!=='work'||!source)return;
    const n=data.notes.find(n=>n.id===source.note_id),a=data.assets.find(a=>a.id===source.asset_id);
    const id=source.course_id||n?.source.course_id||a?.course_id;
    const c=data.courses.find(c=>c.id===id);
    if(c){if(courseId!==c.id)setCourseId(c.id);if(termId!==c.term_id)setTermId(c.term_id);}
    if((id&&!source.course_id)||(a&&!source.name))setSource(prev=>prev?{...prev,course_id:id||undefined,course:c?.name||prev.course,name:a?.name||prev.name}:prev);
  },[view,source?.note_id,source?.asset_id,data.notes,data.assets,data.courses]);

  const showingCrop=view==='work'&&assistant&&snapshot&&snapshot.asset===source?.asset_id&&!source?.note_id?snapshot:null;
  useEffect(()=>{if(view!=='work'||!assistant||snapshot?.asset!==source?.asset_id||source?.note_id)setSnapshot(null)},[view,assistant,source?.asset_id,source?.note_id]);
  const resumeAsset=resume&&data.assets.find(a=>a.id===resume.asset);
  function url(v:View,s:StudySource|null=null,id=courseId){const path=({exam:'/exam',workbook:'/workbook',schedule:'/courses',course:'/courses',library:'/library',work:'/workspace',record:'/workspace',tools:'/tools',tasks:'/advice',chat:'/'} as Record<View,string>)[v];const p=new URLSearchParams();if(v==='course'&&id)p.set('course',id);if(s){if(s.activity_id)p.set('activity',s.activity_id);if(s.note_id)p.set('note',s.note_id);if(s.asset_id)p.set('asset',s.asset_id);if(s.recording_id){p.set('recording',s.recording_id);if(s.link_id)p.set('link',s.link_id);if(s.start_ms!=null)p.set('start',String(s.start_ms));if(s.segment!=null)p.set('segment',String(s.segment));}if(s.course_id)p.set('course',s.course_id);if(s.page)p.set('page',String(s.page));}return path+(p.size?'?'+p:'');}
  function navigate(v:View,activity=''){setActivityId(activity);setCourseAdd(false);setSource(null);setAssistant(false);setManage(false);setView(v);setModal(null);setNotice('');setCourseMenuOpen(false);push(url(v,activity?{activity_id:activity}:null));}
  function chooseCourse(c:Course){setWeekOpen(false);setCourseId(c.id);setTermId(c.term_id);setCourseTab('notes');setCourseFilter('');setCourseMenuOpen(false);setView('course');setAssistant(false);setContext({course:c.name,course_id:c.id});setModal(null);push(url('course',null,c.id));}
  function openStudy(s:StudySource){
    if(s.book_id){setBookJump({id:s.book_id,pageId:s.page_id});navigate("workbook");return;}
    if(s.message_id||s.preview&&(s.recording_id||s.note_id||(s.asset_id&&/\.pdf$/i.test(s.name||'')))){
      navigation.pushLayer();setPeek(s);return;
    }
    open(s);
  }
  function open(s:StudySource,withCompanion=false){
    if(!s.name&&s.asset_id)s={...s,name:data.assets.find(a=>a.id===s.asset_id)?.name};
    setAssistant(false);
    setReaderKey(n=>n+1);setOpenCompanion(withCompanion);
    if(s.recording_id&&!s.asset_id&&!s.note_id){setRecordId(s.recording_id);setView('record');setRecordTab('transcript');setSource(s);const l=data.lessons.find(l=>l.id===data.recordings.find(r=>r.id===s.recording_id)?.lesson_id);if(l)setCourseId(l.course_id);push(url('record',s));
      const ms=s.start_ms??(s.segment!=null?data.recordings.find(r=>r.id===s.recording_id)?.segments?.[s.segment]?.start_ms:undefined);
      if(ms!=null)setReplay({ms,play:true});return;}
    const c=data.courses.find(c=>c.id===s.course_id);if(c){setCourseId(c.id);setTermId(c.term_id)}
    setSource(s);setView('work');setModal(null);push(url('work',s));setContext(contextOf(s));
    if(s.selection)setTarget({key:crypto.randomUUID(),page:s.page||1,selection:s.selection});
  }
  function contextOf(s:StudySource,selection?:ReaderSelection):ActiveContext{
    const id=s.asset_id;
    const reader=id&&!s.note_id&&(!s.recording_id||selection)&&/\.(pdf|pptx?|md|txt)$/i.test(s.name||data.assets.find(a=>a.id===id)?.name||'')?{view_id:focus.current.id,focus_epoch:focus.current.epoch,selection,
      revision:revision.current?.id===id?revision.current.value:readRevision(id)}:undefined;
    return {reader,excerpt:reader?undefined:selection?.text,course_id:s.course_id,course:s.course||courseName(s.course_id),asset_id:s.asset_id,asset_name:s.name||data.assets.find(a=>a.id===s.asset_id)?.name,page:s.page,note_id:s.note_id==='new'?undefined:s.note_id,note_title:data.notes.find(n=>n.id===s.note_id)?.title,recording_id:s.recording_id,segment:s.segment,link_id:s.link_id,start_ms:s.start_ms}}
  function surfaceContext():ActiveContext|null{
    if(view==='work'&&source)return contextOf(source);
    if(view==='record'&&source?.recording_id===recordId)return {...contextOf(source),course:recordLesson?.course,course_id:recordLesson?.course_id};
    if(view==='record')return {course:recordLesson?.course,course_id:recordLesson?.course_id,recording_id:activeRecording?.id};
    const c=view==='library'?data.courses.find(c=>c.id===libraryCourse):['course','tools'].includes(view)?selected:undefined;
    return c?{course:c.name,course_id:c.id}:null;
  }
  useEffect(()=>{setContext(previous=>previous?.reader?.selection&&previous.reader.focus_epoch===focus.current.epoch&&
    view==='work'&&previous.asset_id===source?.asset_id&&previous.page===source?.page?previous:surfaceContext())},
    [view,courseId,libraryCourse,recordId,source?.note_id,source?.asset_id,source?.page,source?.name]);
  function pendingRegion(s:StudySource){
    const pending=activeQuestion.current;
    if(view==='work'&&s.asset_id&&pending?.asset_id===s.asset_id&&pending.page===s.page&&
       pending.reader?.selection?.kind==='region')return pending.reader.selection;
  }
  function clearQuestion(){
    const old=activeQuestion.current;
    if(old?.reader?.selection?.kind==='region'){
      window.dispatchEvent(new CustomEvent('alan:consumed-region',{detail:{asset:old.asset_id,page:old.page}}));
    }
    setContext(null);
  }
  function ask(s:StudySource,text='',study?:Record<string,unknown>,selection?:ReaderSelection){
    // Reopening the panel is not a new selection. Only the still-visible
    // rectangle on this document and page survives until the first send.
    if(!selection&&!text&&!study)selection=pendingRegion(s);
    if(selection)focus.current.epoch++;
    const context=contextOf(s,selection);
    setSnapshot(null);setContext(context);showAssistant();
    setPrompt({seq:++sequence.current,text,context,study,autoSend:!!study});
  }
  async function openReference(source:StudySource,ref?:string){
    const epoch=focus.current.epoch;
    try{
      const result=ref?await resolveReader(ref,source):undefined;
      if(epoch!==focus.current.epoch)return;
      open(source);
      if(result)setTarget({key:crypto.randomUUID(),page:result.target.page,selection:result.selection});
    }catch(e){setNotice((e as Error).message||'原页已不可用。')}
  }
  const actions=useRef(new Set<string>());
  const pendingAction=useRef<{key:string;action:WorkspaceAction;timer:number;epoch:number}|null>(null);
  function ack(action:WorkspaceAction,status:'applied'|'deferred'|'failed'|'rejected'){
    const {run_id,action_id,view_id}=action;
    void request('agent/runs/'+encodeURIComponent(run_id)+'/workspace-actions/'+encodeURIComponent(action_id)+'/ack',
      jsonBody({view_id,status,revision:action.target?.revision})).catch(()=>setNotice('原页定位结果暂未同步。'));
  }
  function targetReady(key:string){
    const pending=pendingAction.current;
    if(pending?.key!==key)return;
    clearTimeout(pending.timer);pendingAction.current=null;
    ack(pending.action,focused(pending.epoch)?'applied':'deferred');
  }
  async function applyAction(action:WorkspaceAction){
    const id=action.run_id+':'+action.action_id;
    if(action.view_id!==focus.current.id||actions.current.has(id))return;
    actions.current.add(id);
    const t=action.target;
    const valid=()=>focused(action.expected_focus_epoch)&&
      (action.explicit?view==='chat'||assistant:view==='work'&&source?.asset_id===t.id&&!source.note_id&&source.page===t.page);
    if(!valid()||pendingAction.current||modal||settings||searching)return ack(action,'deferred');
    const key=crypto.randomUUID();
    function awaitArrival(){
      const epoch=focus.current.epoch;
      pendingAction.current={key,action,epoch,timer:window.setTimeout(()=>{
        if(pendingAction.current?.key!==key)return;
        pendingAction.current=null;ack(action,focused(epoch)?'failed':'deferred');
      },12000)};
    }
    try{
      if(action.explicit&&action.op==='open_html'&&t.kind==='html'){
        awaitArrival();setActionFile({key,id:t.id,name:t.name||'交互图',size:t.size||0});return;
      }
      if(action.explicit&&action.op==='open_note'&&t.kind==='note'){
        await request('workspace/notes/'+encodeURIComponent(t.id));
        if(!alive.current||!valid())return ack(action,'deferred');
        open({note_id:t.id});awaitArrival();setTarget({key,page:1});return;
      }
      if(action.explicit&&action.op==='open_recording'&&t.kind==='recording'){
        open({recording_id:t.id,segment:t.segment,start_ms:t.start_ms});awaitArrival();return;
      }
      if(!['open_page','focus_region'].includes(action.op)||t.kind!=='material'||!action.workspace_ref)return ack(action,'rejected');
      const ref=await resolveReader(action.workspace_ref,{asset_id:t.id,page:t.page});
      if(!alive.current||!valid()||pendingAction.current)return ack(action,'deferred');
      if(ref.target.revision!==t.revision)return ack(action,'rejected');
      if(action.explicit)open({asset_id:t.id,page:t.page,name:ref.title});
      awaitArrival();
      setTarget({key,page:ref.target.page,selection:ref.selection});
    }catch{ack(action,'failed')}
  }
  async function mutate(f:()=>Promise<void>,message='已保存'){if(busy)return;setBusy(true);setError('');try{await f();await refresh();setSync(s=>s+1);setModal(null);setNotice(message)}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  async function upload(file:File,retry?:{id:string;course?:string}){
    if(file.size>64*1024*1024){setError('文件上限为 64 MB');return}
    const id=retry?.id||crypto.randomUUID(),course=retry?retry.course:surfaceContext()?.course_id;
    setUploading(true);setUploadName(file.name);setError('');
    try{
      const p=new URLSearchParams({name:file.name,upload_id:id});
      if(course)p.set('course_id',course);else p.set('suggest_course','true');
      const a=await request('files?'+p,{method:'POST',body:file});
      setRetryFiles(items=>items.filter(x=>x.id!==id));
      await refresh();open({asset_id:a.id,name:a.name,course_id:a.course_id,page:1});
      setNotice(a.course?'资料已上传至 '+a.course:'资料已上传')
    }catch(e){
      setRetryFiles(items=>[...items.filter(x=>x.id!==id),{id,course,file,message:(e as Error).message}])
    }finally{setUploading(false);setUploadName('')}
  }
  function newNote(){const c=surfaceContext();open({note_id:'new',course_id:c?.course_id,course:c?.course})}
  function openAsset(a:CourseAsset,withCompanion=false){open({asset_id:a.id,name:a.name,course_id:a.course_id||undefined,course:a.course||undefined,page:1},withCompanion)}
  function openNote(n:Note){open({...n.source,note_id:n.id})}

  function toggleBatchKey(k:string){setSelectedKeys(prev=>prev.includes(k)?prev.filter(x=>x!==k):[...prev,k]);}
  async function runBatchAssign(){
    if(!selectedKeys.length)return;
    const target=batchTargetCourse||null;
    await mutate(async()=>{
      await Promise.all(selectedKeys.map(k=>{
        const [kind,id]=k.split(':');
        return request(kind==='note'?`workspace/notes/${id}/assignment`:`files/${id}/assignment`,jsonBody({course_id:target},'PATCH'));
      }));
      setSelectedKeys([]);setBatchMode(false);
    },`已更新 ${selectedKeys.length} 项的课程归属`);
  }
  async function runBatchDelete(){
    if(!selectedKeys.length||!window.confirm(`确定删除选中的 ${selectedKeys.length} 项吗？此操作不可撤销。`))return;
    await mutate(async()=>{
      await Promise.all(selectedKeys.map(k=>{
        const [kind,id]=k.split(':');
        return request((kind==='note'?'workspace/notes/':'files/')+id,{method:'DELETE'});
      }));
      setSelectedKeys([]);setBatchMode(false);
    },`已删除 ${selectedKeys.length} 项`);
  }

  const parentModule = view==='record' && navigation.back?.view==='tasks' ? 'tasks' :
    view==='exam'?'workbook':['course','record','work','library','tools'].includes(view)?'schedule':view;
  const nav=(id:View,name:string,ic:string)=><button key={id} aria-current={parentModule===id?'page':undefined} onClick={()=>navigate(id)}><CalmIcon name={ic}/><span>{name}</span></button>;
  const tabs=(items:[string,string][],active:string,change:(s:string)=>void)=><div className="desktop-tabs" role="tablist">{items.map(([id,name])=><button role="tab" aria-selected={active===id} key={id} onClick={()=>change(id)}>{name}</button>)}</div>;

  // Unified NoteCard Grid & Compact List Renderer (consistent padding: 18px 20px everywhere!)
  function renderNotesCollection(list:Note[],{showCourse,layout,hl}:{showCourse:boolean;layout:'grid'|'list';hl:string}){
    if(!list.length)return <p className="desktop-muted">还没有匹配的笔记。</p>;
    if(layout==='list'){
      return <div className="courseware-list">
        {list.map(n=>{
          const cName=courseName(n.source.course_id)||n.source.course;
          const [fg,bg]=courseColor(cName);
          const k='note:'+n.id,checked=selectedKeys.includes(k);
          return <div className={'courseware-row'+(checked?' is-selected':'')} key={n.id}>
            {batchMode&&<input type="checkbox" checked={checked} onChange={()=>toggleBatchKey(k)} aria-label={'选择 '+n.title}/>}
            <span className="ext-badge ext-note">笔记</span>
            <button className="courseware-row-main" onClick={()=>batchMode?toggleBatchKey(k):openNote(n)}>
              <div className="courseware-row-top">
                <strong><Highlighted text={n.title} query={hl}/></strong>
                {showCourse&&<span className="course-pill" style={{color:fg,background:bg}}>{cName||'未归属课程'}</span>}
              </div>
              {noteLabels(n)&&<small className="note-labels">{noteLabels(n)}</small>}
              {n.excerpt&&<small className="courseware-row-excerpt"><Highlighted text={studyExcerpt(n.excerpt)} query={hl}/></small>}
            </button>
            {n.updated_at&&<span className="row-time">{relativeTime(n.updated_at)}</span>}
            {!batchMode&&<button className="row-more" onClick={()=>setModal({type:'note-manage',id:n.id})} aria-label={'管理笔记 '+n.title}><CalmIcon name="more"/></button>}
          </div>;
        })}
      </div>;
    }
    return <div className="note-card-grid">
      {list.map(n=>{
        const cName=courseName(n.source.course_id)||n.source.course;
        const [fg,bg]=courseColor(cName);
        const k='note:'+n.id,checked=selectedKeys.includes(k);
        return <article className={'note-card'+(checked?' is-selected':'')} key={n.id} onClick={()=>batchMode?toggleBatchKey(k):openNote(n)}>
          <div className="note-card-top">
            {showCourse?<span className="course-pill" style={{color:fg,background:bg}}>{cName||'未归属课程'}</span>:<span className="note-card-time">{relativeTime(n.updated_at)||'笔记'}</span>}
            {batchMode?<input type="checkbox" checked={checked} onChange={()=>{}} aria-label={'选择 '+n.title}/>:
              <button className="note-card-more" onClick={e=>{e.stopPropagation();setModal({type:'note-manage',id:n.id})}} aria-label={'管理笔记 '+n.title}><CalmIcon name="more"/></button>}
          </div>
          <h3 className="note-card-title"><Highlighted text={n.title} query={hl}/></h3>
          {noteLabels(n)&&<small className="note-labels">{noteLabels(n)}</small>}
          <p className="note-card-excerpt">{n.excerpt?<Highlighted text={studyExcerpt(n.excerpt)} query={hl}/>:'点开查看或继续补充这篇笔记…'}</p>
          <div className="note-card-foot">
            <span>{showCourse?(relativeTime(n.updated_at)||'笔记'):(n.source.activity_id?'学习成果':'学习笔记')}</span>
            {!batchMode&&<button className="note-card-open" type="button" aria-label={'打开 '+n.title}>打开 →</button>}
          </div>
        </article>;
      })}
    </div>;
  }

  // Unified Compact Courseware List Renderer
  function renderCoursewareList(list:CourseAsset[],{showCourse,hl}:{showCourse:boolean;hl:string}){
    if(!list.length)return <p className="desktop-muted">还没有匹配的课件或资料。</p>;
    return <div className="courseware-list">
      {list.map(a=>{
        const ext=fileExt(a.name);
        const cName=courseName(a.course_id)||a.course||undefined;
        const [fg,bg]=courseColor(cName);
        const isPdf=/\.(pdf|pptx?)$/i.test(a.name);
        const k='asset:'+a.id,checked=selectedKeys.includes(k);
        return <div className={'courseware-row'+(checked?' is-selected':'')} key={a.id}>
          {batchMode&&<input type="checkbox" checked={checked} onChange={()=>toggleBatchKey(k)} aria-label={'选择 '+a.name}/>}
          <span className={'ext-badge ext-'+ext.toLowerCase()}>{ext}</span>
          <button className="courseware-row-main" onClick={()=>batchMode?toggleBatchKey(k):openAsset(a)}>
            <div className="courseware-row-top">
              <strong><Highlighted text={a.name} query={hl}/></strong>
              {showCourse&&<span className="course-pill" style={{color:fg,background:bg}}>{cName||'未归属课程'}</span>}
            </div>
            <small>{formatBytes(a.size)}</small>
          </button>
          {!batchMode&&<div className="courseware-row-actions">
            {isPdf&&<button className="desktop-link row-hover-action" onClick={()=>openAsset(a,true)}>对照记笔记</button>}
            <button className="row-more" onClick={()=>setModal({type:'asset-manage',id:a.id})} aria-label={'管理资料 '+a.name}><CalmIcon name="more"/></button>
          </div>}
        </div>;
      })}
    </div>;
  }

  // Visual Thumbnail Gallery for Inline Note Images & Attachments
  function renderAttachmentGallery(list:CourseAsset[],showCourse:boolean){
    if(!list.length)return <p className="desktop-muted">暂无笔记粘贴图片或图片附件。</p>;
    return <>
      <p className="attachment-banner">共 {list.length} 张图片，包含笔记内的插图。</p>
      <div className="attachment-gallery">
        {list.map(a=>{
          const cName=courseName(a.course_id)||a.course||undefined;
          const [fg,bg]=courseColor(cName);
          return <div className="attachment-card" key={a.id}>
            <button className="attachment-thumb" onClick={()=>openAsset(a)}>
              <img src={'/api/files/'+a.id+'/image'} alt={a.name} loading="lazy"/>
            </button>
            <div className="attachment-meta">
              <strong title={a.name}>{a.name}</strong>
              {list.filter(x=>x.name===a.name).length>1&&<small className="study-image-id">{formatBytes(a.size)} · 同名图片 {list.filter(x=>x.name===a.name).indexOf(a)+1}</small>}
              <div className="attachment-foot">
                {showCourse&&cName?<span className="course-pill" style={{color:fg,background:bg}}>{cName}</span>:<small>{formatBytes(a.size)}</small>}
                <button className="row-more" onClick={()=>setModal({type:'asset-manage',id:a.id})} aria-label={'管理 '+a.name}><CalmIcon name="more"/></button>
              </div>
            </div>
          </div>;
        })}
      </div>
    </>;
  }

  const byLesson=new Map(data.lessons.map(l=>[l.id,l]));
  const recordTime=(r:Recording)=>byLesson.get(r.lesson_id)?.starts||0;
  const latestRecords=(rows:Recording[])=>rows.slice().sort((a,b)=>recordTime(b)-recordTime(a));
  const recordingRows=(recordings:Recording[])=>recordings.length?latestRecords(recordings).map(r=>{
    const l=byLesson.get(r.lesson_id);
    const status=({ready:'已整理',failed:'处理失败',saved:'待处理',uploading:'上传中',queued:'处理中',transcribed:'分析中'} as Record<string,string>)[r.status]||r.status;
    return <div className="desktop-row study-record-row" key={r.id}>
      <span className="desktop-file-icon"><CalmIcon name="mic"/></span>
      <div className="desktop-row-main"><strong>{l?when(l.starts)+' '+clock(l.starts):r.archived_course||'课堂录音'}</strong>
      <small>{view!=='course'&&l?l.course+' · ':''}{status}</small></div>
      <button className="desktop-outline" onClick={()=>open({recording_id:r.id,course_id:l?.course_id})}>录音与转写</button>
      {l&&!l.cancelled&&<button onClick={()=>setReview({lesson:l.id})}>课堂疑点</button>}
    </div>
  }):<p className="desktop-muted">暂无课堂记录。录制后可以在这里回听和查看转写。</p>;

  function schedule(){
    const days=Array.from({length:7},(_,i)=>{const d=new Date(week);d.setDate(d.getDate()+i);return d});
    const first=term?.starts_on?new Date(term.starts_on+'T00:00:00'):null;const weekNo=first?Math.floor((week.getTime()-first.getTime())/(7*86400000))+1:null;
    const lessons=data.lessons.filter(l=>(!termId||data.courses.some(c=>c.id===l.course_id&&c.term_id===termId))&&!l.cancelled);
    const lessonIds=new Set(currentCourses.map(c=>c.id));
    const records=latestRecords(data.recordings.filter(r=>!termId||lessonIds.has(byLesson.get(r.lesson_id)?.course_id||'')));
    return <section className="desktop-page study-schedule"><div className="desktop-page-heading"><div className="desktop-actions"><button className="desktop-outline" onClick={()=>setModal({type:'import'})}>导入课表</button><button className="desktop-primary" onClick={()=>setModal({type:'course'})}>＋ 添加课程</button></div></div>
      <div className="desktop-filterbar"><select aria-label="选择学期" value={termId} onChange={e=>{setTermId(e.target.value);const t=data.terms.find(t=>t.id===e.target.value);const hasCurrent=data.lessons.some(l=>l.term===t?.name&&Math.abs(l.starts-Date.now()/1000)<90*86400);if(!hasCurrent&&t?.starts_on)setWeek(monday(new Date(t.starts_on+'T12:00:00')))}}><option value="">全部学期</option>{data.terms.map(t=><option key={t.id} value={t.id}>{t.name}</option>)}</select><button className="desktop-link" onClick={()=>setModal({type:'terms'})}>管理学期</button></div>
      {tabs([['week','本周课表'],['courses','我的课程'],['records','课堂记录']],tab,setTab)}
      {tab==='week'?<><div className="desktop-week-header"><strong>{weekNo&&weekNo>0&&weekNo<=(term?.teaching_weeks||52)?`第 ${weekNo} 周`:'周课表'} <small className="desktop-muted">{week.toLocaleDateString('zh-CN',{month:'numeric',day:'numeric'})} — {days[6].toLocaleDateString('zh-CN',{month:'numeric',day:'numeric'})}</small></strong><div className="desktop-actions"><button aria-label="上一周" onClick={()=>{const d=new Date(week);d.setDate(d.getDate()-7);setWeek(d)}}>‹</button><button onClick={()=>setWeek(monday(new Date()))}>本周</button><button aria-label="下一周" onClick={()=>{const d=new Date(week);d.setDate(d.getDate()+7);setWeek(d)}}>›</button></div></div><div className="study-table-scroll" role="region" tabIndex={0} aria-label="周课表，可横向滚动查看周末"><table className="desktop-week" aria-label="本周课表"><thead><tr><th>时段</th>{days.map((d,i)=><th key={i} className={localDate(d)===localDate(new Date())?'is-today':''}>{['周一','周二','周三','周四','周五','周六','周日'][i]}<small>{d.getMonth()+1}/{d.getDate()}</small></th>)}</tr></thead><tbody>{['上午','下午','晚上'].map((part,row)=><tr key={row}><td>{part}</td>{days.map((day,i)=><td key={i}>{lessons.filter(l=>{const d=new Date(l.starts*1000),h=d.getHours();return localDate(d)===localDate(day)&&(row===0?h<12:row===1?h>=12&&h<18:h>=18)}).map(l=><button className="desktop-slot" key={l.id} onClick={()=>setModal({type:'slot-detail',id:l.id})}><strong>{l.course}</strong><span>{clock(l.starts)}–{clock(l.ends)}</span><small>{l.location||'地点待定'}</small></button>)}</td>)}</tr>)}</tbody></table></div><div className="desktop-section-heading"><h2>最近的课堂</h2><button onClick={()=>setTab('records')}>全部课堂记录</button></div>{recordingRows(records.slice(0,2))}</>:tab==='courses'?<div className="desktop-course-list">{currentCourses.map(c=>{const nCnt=data.notes.filter(n=>n.source.course_id===c.id).length;const fCnt=data.assets.filter(a=>a.course_id===c.id&&!isAttachmentAsset(a)).length;return <div className="desktop-row" key={c.id}><button className="desktop-row-main" onClick={()=>chooseCourse(c)}><strong>{c.name}</strong><small>{[c.teacher||'教师未填写',c.location||'教室未填写',`${nCnt} 笔记 · ${fCnt} 课件`].join(' · ')}</small></button><button onClick={()=>setModal({type:'course',id:c.id})}>编辑</button><button className="desktop-danger" onClick={()=>setModal({type:'delete-course',id:c.id})}>删除</button></div>})}{!currentCourses.length&&<p className="desktop-empty">还没有课程，可以导入课表或添加课程。</p>}</div>:recordingRows(records)}
    </section>;
  }

  function coursePage(){
    if(!selected)return <div className="desktop-empty">课程暂时不可用。<button className="desktop-link" onClick={goBack}>{returnLabel}</button></div>;
    const now=Date.now()/1000;
    const upcoming=courseLessons.filter(l=>l.ends>now&&!l.cancelled).sort((a,b)=>a.starts-b.starts)
    const previous=courseLessons.filter(l=>l.ends<=now||l.cancelled).sort((a,b)=>b.starts-a.starts)
    const lessonRow=(l:Lesson)=><div className="desktop-row study-slot-row" key={l.id}>
      <button className="desktop-row-main" disabled={l.cancelled} onClick={()=>setModal({type:'slot-detail',id:l.id})}>
        <strong>{when(l.starts)} {clock(l.starts)}–{clock(l.ends)}</strong><small>{l.location||'地点待定'}{l.cancelled?' · 已取消':''}</small>
      </button>
      {!l.cancelled&&<><button onClick={()=>setReview({lesson:l.id})}>课堂疑点</button>
        <button className="desktop-outline" onClick={()=>setModal({type:'slot-detail',id:l.id})}>课次详情</button></>}
    </div>
    const cf=courseFilter.trim().toLowerCase();
    const shownNotes=[...courseNotes]
      .filter(n=>!cf||n.title.toLowerCase().includes(cf)||[n.excerpt,noteLabels(n)].join(' ').toLowerCase().includes(cf))
      .sort((a,b)=>noteSort==='title'?naturalCompare(a.title,b.title):(Number(b.updated_at||0)-Number(a.updated_at||0)));
    const shownFiles=courseCoreAssets.filter(a=>!cf||a.name.toLowerCase().includes(cf));

    return <section className="desktop-page study-course">
      <div className="desktop-page-heading">
        <div>
          <p>{[selected.term,selected.category,selected.teacher||'教师未填写',selected.location||'默认教室未填写'].filter(Boolean).join(' · ')}</p>
        </div>
        <div className="desktop-actions course-hero-actions">
          <button className="desktop-outline" disabled={uploading} onClick={()=>fileInput.current?.click()}><CalmIcon name="up"/>{uploading?'上传中…':'上传课件'}</button>
          <button className="desktop-primary" onClick={newNote}>＋ 新建笔记</button>
          <div className="course-more-wrap">
            <button type="button" className="desktop-outline" aria-label="更多课程选项" aria-expanded={courseMenuOpen} onClick={()=>setCourseMenuOpen(v=>!v)}><CalmIcon name="more"/></button>
            {courseMenuOpen&&<div className="course-more-menu">
              <button type="button" onClick={()=>{setCourseMenuOpen(false);setModal({type:'course',id:courseId})}}>编辑课程信息</button>
              <button type="button" className="desktop-danger" onClick={()=>{setCourseMenuOpen(false);setModal({type:'delete-course',id:courseId})}}>删除课程</button>
            </div>}
          </div>
        </div>
      </div>

      {tabs([
        ['notes',`笔记 (${courseNotes.length})`],
        ['files',`课件与教材 (${courseCoreAssets.length})`],
        ['attachments',`图片与附件 (${courseAttachments.length})`],
        ['records',`课堂记录 (${courseRecordings.length})`],
        ['products','作业与成果'],
        ['arrange','上课安排'],
      ],courseTab,next=>{setCourseTab(next);setCourseFilter('');setCourseMenuOpen(false)})}

      {courseTab==='notes'&&<>
        <div className="sub-toolbar">
          <input type="search" placeholder="筛选本课笔记标题或摘要…" value={courseFilter} onChange={e=>setCourseFilter(e.target.value)}/>
          <select aria-label="笔记排序" value={noteSort} onChange={e=>setNoteSort(e.target.value as 'updated'|'title')}>
            <option value="updated">按最近更新</option>
            <option value="title">按章节自然序</option>
          </select>
          <div className="view-toggle" role="group" aria-label="切换笔记视图">
            <button type="button" aria-pressed={noteLayout==='grid'} onClick={()=>setNoteLayout('grid')}>卡片网格</button>
            <button type="button" aria-pressed={noteLayout==='list'} onClick={()=>setNoteLayout('list')}>紧凑列表</button>
          </div>
        </div>
        {renderNotesCollection(shownNotes,{showCourse:false,layout:noteLayout,hl:courseFilter})}
      </>}

      {courseTab==='files'&&<>
        <div className="sub-toolbar">
          <input type="search" placeholder="筛选本课课件…" value={courseFilter} onChange={e=>setCourseFilter(e.target.value)}/>
          <small className="desktop-muted">已按章节自然序排列 · 内联贴图已收纳至「图片与附件」</small>
        </div>
        {renderCoursewareList(shownFiles,{showCourse:false,hl:courseFilter})}
      </>}

      {courseTab==='attachments'&&renderAttachmentGallery(courseAttachments,false)}
      {courseTab==='records'&&<>{courseRecordings.some(rec=>rec.audio_available!==false)&&<a className="desktop-link" download href={'/api/classroom/courses/'+selected.id+'/audio.zip'}>批量导出原声 ZIP</a>}{recordingRows(courseRecordings)}<CourseGuide records={courseRecordings} lessons={courseLessons} open={open}/></>}
      {courseTab==='products'&&<><div className="desktop-section-heading"><h2>作业、试算与报告</h2><button className="desktop-outline" onClick={()=>{setLibraryCourse(selected.id);setQuery('');setLibraryTab('results');navigate('library')}}>查看本课提问、讲解与练习</button></div><CourseProducts key={selected.id} course={selected.id} request={request} open={open}
        book={id=>{setBookJump({id});navigate('workbook')}}/></>}
      {courseTab==='arrange'&&<>
        <div className="desktop-section-heading"><h2>接下来的课次</h2><button className="desktop-outline" onClick={()=>setModal({type:'slot'})}><CalmIcon name="plus"/>添加课次</button></div>
        {upcoming.length?upcoming.map(lessonRow):<p className="desktop-muted">没有待上的课次。</p>}
        {!!previous.length&&<details className="past-lessons"><summary>已结束和已取消的课次 ({previous.length})</summary>{previous.map(lessonRow)}</details>}
      </>}
    </section>;
  }

  useEffect(()=>{
    setCoverage({pending:0,incomplete:0});
    setBodySearch([]);
    if(view!=='library'||query.trim().length<2){setSearchState('idle');return;}
    const control=new AbortController();
    setSearchState('loading');
    const params=new URLSearchParams({q:query.trim().slice(0,160),detail:'true'});
    if(libraryCourse)params.set('course_id',libraryCourse);
    let timer:number, refreshes=0;
    async function search(){
      try{
        const result=await request('workspace/library-search?'+params,{signal:control.signal});
        if(control.signal.aborted)return;
        const pending=Number(result.pending)||0;
        setBodySearch(Array.isArray(result)?result:result.matches);
        setCoverage({pending,incomplete:Number(result.incomplete)||0});
        setSearchState('ready');
        if(pending>0&&refreshes<8)timer=window.setTimeout(search,Math.min(8000,1500*++refreshes));
      }catch{if(!control.signal.aborted)setSearchState('failed');}
    }
    timer=window.setTimeout(search,220);
    return()=>{clearTimeout(timer);control.abort();};
  },[view,query,libraryCourse,request,data.assets.length,data.notes.length,searchAttempt]);

  // A batch is scoped to one list. A change of scope never carries a hidden selection.
  useLayoutEffect(()=>{
    setSelectedKeys([]);setBatchTargetCourse('');
    if(view!=='library'||libraryTab==='results'||libraryTab==='attachments')setBatchMode(false)
  },[view,libraryTab,libraryCourse,query])
  function library(){
    const q=query.trim().toLowerCase();
    const matches=(name:string,extra?:string,id?:string)=>!q||[name,extra||'',courseName(id)].join(' ').toLowerCase().includes(q);
    const notes=data.notes.filter(n=>(!libraryCourse||n.source.course_id===libraryCourse)&&matches(n.title,[n.excerpt,noteLabels(n)].join(' '),n.source.course_id));
    const coreAssets=data.assets.filter(a=>!isAttachmentAsset(a)&&(!libraryCourse||a.course_id===libraryCourse)&&matches(a.name,'',a.course_id||undefined)).sort((a,b)=>naturalCompare(a.name,b.name));
    const attachAssets=data.assets.filter(a=>isAttachmentAsset(a)&&(!libraryCourse||a.course_id===libraryCourse)&&matches(a.name,'',a.course_id||undefined)).sort((a,b)=>naturalCompare(a.name,b.name));
    const savedResults=notes.filter(n=>n.source.activity_id);
    const linked=new Set(savedResults.map(n=>n.source.activity_id));
    const activities=data.activities.filter(a=>(!libraryCourse||a.source.course_id===libraryCourse)&&!linked.has(a.id))
      .map(a=>({a,topics:studyTopics(a)}))
      .filter(({a,topics})=>matches(toolNames[a.kind]||'学习成果',topics.join(' '),a.source.course_id));
    const resultCount=savedResults.length+activities.length;
    // A file can match on its title and on several different pages.
    const matchedNotes=new Set(bodySearch.flatMap(({source:s})=>s.note_id?[s.note_id]:[]))
    const matchedFiles=new Set(bodySearch.flatMap(({source:s})=>s.asset_id&&!s.note_id?[s.asset_id]:[]))
    const distinctNotes=notes.filter(n=>!matchedNotes.has(n.id)), distinctFiles=coreAssets.filter(a=>!matchedFiles.has(a.id));
    const fileCount=distinctFiles.length+matchedFiles.size, noteCount=distinctNotes.length+matchedNotes.size;
    const totals={all:fileCount+noteCount,notes:noteCount,files:fileCount,attachments:attachAssets.length,results:resultCount};
    const searchContent=libraryTab==='all'||libraryTab==='files'||libraryTab==='notes';
    const visibleHits=bodySearch.filter(({source:s})=>libraryTab==='all'||(libraryTab==='files'&&s.asset_id&&!s.note_id)||(libraryTab==='notes'&&s.note_id));
    const groups=new Map<string,typeof visibleHits>()
    for(const hit of visibleHits){
      const id=hit.source.note_id?'note:'+hit.source.note_id:'asset:'+hit.source.asset_id
      groups.set(id,[...(groups.get(id)||[]),hit])
    }
    const selectable=new Map<string,string>()
    if(libraryTab==='all'||libraryTab==='notes')distinctNotes.forEach(n=>selectable.set('note:'+n.id,'笔记 · '+n.title))
    if(libraryTab==='all'||libraryTab==='files')distinctFiles.forEach(a=>selectable.set('asset:'+a.id,'课件 · '+a.name))
    groups.forEach(([hit],id)=>{if(hit.source.note_id||hit.source.asset_id)selectable.set(id,(hit.source.note_id?'笔记':'课件')+' · '+hit.title)})
    const allVisible=selectedKeys.length>0&&selectedKeys.every(id=>selectable.has(id))
    const exitBatch=()=>{setBatchMode(false);setSelectedKeys([])}
    const recentItems=[
      ...(data.recent?.source?[{key:'recent-top',title:data.recent.title||'继续阅读',sub:data.recent.source.course||'上次阅读',kind:data.recent.source.note_id?'note':'file',open:()=>open(data.recent.source)}]:[]),
      ...data.notes.filter(n=>n.id!==data.recent?.source?.note_id).slice(0,2).map(n=>({key:'rn-'+n.id,title:n.title,sub:courseName(n.source.course_id)||'学习笔记',kind:'note',open:()=>openNote(n)})),
    ].slice(0,3);

    return <section className="desktop-page study-library">
      <div className="desktop-page-heading">
        <div className="desktop-actions">
          {batchMode?<button className="desktop-outline" onClick={exitBatch}><CalmIcon name="close"/>退出批量整理</button>:<>
            <button className="desktop-primary" onClick={newNote}><CalmIcon name="plus"/>新建笔记</button>
            <button className="desktop-outline" disabled={uploading} onClick={()=>fileInput.current?.click()}><CalmIcon name="up"/>{uploading?'上传中…':'上传资料'}</button>
            {searchContent&&<button type="button" className="desktop-outline" onClick={()=>{setSelectedKeys([]);setBatchMode(true)}}><CalmIcon name="check"/>批量整理</button>}
            <StudyMenu label="更多资料操作"><button onClick={()=>setModal({type:'trash'})}>已删除的笔记</button></StudyMenu>
          </>}
        </div>
      </div>

      {/* Unified Single-Row Library Toolbar */}
      <div className="library-toolbar">
        <div className="library-pills" role="tablist" aria-label="资料分类">
          {([
            ['all',`课件与笔记 (${totals.all})`],
            ['notes',`笔记 (${totals.notes})`],
            ['files',`课件 (${totals.files})`],
            ['attachments',`图片附件 (${attachAssets.length})`],
            ['results',`学习成果 (${totals.results})`],
          ] as const).map(([id,label])=><button key={id} role="tab" aria-selected={libraryTab===id} onClick={()=>{if(id!==libraryTab)setSelectedKeys([]);setLibraryTab(id)}}>{label}</button>)}
        </div>
        <select aria-label="资料所属课程" value={libraryCourse} onChange={e=>setLibraryCourse(e.target.value)}>
          <option value="">全部课程</option>
          {data.courses.map(c=><option key={c.id} value={c.id}>{c.name} · {c.term}</option>)}
        </select>
        <input aria-label="搜索资料与笔记" type="search" placeholder="搜索标题、文件夹、标签和正文…" value={query} onChange={e=>setQuery(e.target.value)}/>
      </div>

      {/* Compact Recent Strip (Moved out of cramped sidebar!) */}
      {!batchMode&&!q&&!libraryCourse&&libraryTab==='all'&&recentItems.length>0&&<div className="recent-strip">
        <div className="recent-strip-label">最近打开</div>
        <div className="recent-strip-grid">
          {recentItems.map(item=><button key={item.key} className="recent-card" onClick={item.open}>
            <span className={'ext-badge '+(item.kind==='note'?'ext-note':'ext-pdf')}>{item.kind==='note'?'笔记':'资料'}</span>
            <div><strong>{item.title}</strong><small>{item.sub}</small></div>
          </button>)}
        </div>
      </div>}

      {/* Full-Text Search Results */}
      {searchContent&&q.length>=2&&<section className="desktop-body-search" aria-label="正文匹配">
        {searchState==='loading'&&<p className="desktop-muted" role="status">正在检索正文…</p>}
        {(coverage.pending>0||coverage.incomplete>0||searchState==='failed')&&<div className="desktop-muted" role="status">
          {coverage.pending>0&&<span>还有 {coverage.pending} 份资料正在提取正文。 </span>}
          {coverage.incomplete>0&&<span>有 {coverage.incomplete} 份资料的正文未能完整检索，可按标题打开原件。 </span>}
          {searchState==='failed'&&<span>正文检索暂时不可用，仍可按标题查找。 </span>}
          <button type="button" className="desktop-link" onClick={()=>retrySearch(i=>i+1)}>刷新结果</button>
        </div>}
        {groups.size>0&&<div className="desktop-section-heading"><h2>正文匹配 · {groups.size} 份资料</h2></div>}
        <div className="courseware-list">
          {[...groups].map(([id,hits])=>{
            const item=hits[0], cName=courseName(item.source.course_id)||item.source.course;
            return <div className="courseware-row study-hit" key={id}>
              {batchMode&&selectable.has(id)&&<input type="checkbox" aria-label={'选择 '+item.title} checked={selectedKeys.includes(id)} onChange={()=>toggleBatchKey(id)}/>}
              <span className={'ext-badge '+(item.source.note_id?'ext-note':'ext-pdf')}>{item.source.note_id?'笔记':'课件'}</span>
              <div className="study-hit-body">
                <button className="courseware-row-main" onClick={()=>batchMode?selectable.has(id)&&toggleBatchKey(id):open(item.source)}>
                  <span className="courseware-row-top"><strong>{item.title}</strong>{cName&&<span className="course-pill">{cName}</span>}</span>
                  <small className="courseware-row-excerpt">
                    {item.source.page?'第 '+item.source.page+' 页 · ':''}{item.source.ocr?'扫描识别 · ':''}
                    <Highlighted text={studyExcerpt(item.snippet)} query={query}/>
                  </small>
                </button>
                {!batchMode&&hits.length>1&&<details><summary>其他 {hits.length-1} 处匹配</summary>
                  {hits.slice(1).map((hit,i)=><button key={i} onClick={()=>open(hit.source)}>
                    {hit.source.page?'第 '+hit.source.page+' 页 · ':''}<Highlighted text={studyExcerpt(hit.snippet)} query={query}/>
                  </button>)}</details>}
              </div>
            </div>
          })}
        </div>
      </section>}

      {/* Notes Section */}
      {['all','notes'].includes(libraryTab)&&distinctNotes.length>0&&<>
        <div className="desktop-section-heading">
          <h2>{q?'标题与标签匹配 · 笔记':'笔记 ('+notes.length+')'}</h2>
          <div className="view-toggle" role="group" aria-label="切换笔记视图">
            <button type="button" aria-pressed={noteLayout==='grid'} onClick={()=>setNoteLayout('grid')}>卡片网格</button>
            <button type="button" aria-pressed={noteLayout==='list'} onClick={()=>setNoteLayout('list')}>紧凑列表</button>
          </div>
        </div>
        {renderNotesCollection(distinctNotes,{showCourse:true,layout:noteLayout,hl:query})}
      </>}

      {/* Courseware Section */}
      {['all','files'].includes(libraryTab)&&distinctFiles.length>0&&<>
        <div className="desktop-section-heading">
          <h2>{q?'标题匹配 · 课件':'课件与教材 ('+coreAssets.length+')'}</h2>
          {libraryTab==='all'&&attachAssets.length>0&&<button className="desktop-link" onClick={()=>setLibraryTab('attachments')}>已收纳 {attachAssets.length} 张图片附件 →</button>}
        </div>
        {renderCoursewareList(distinctFiles,{showCourse:true,hl:query})}
      </>}

      {libraryTab==='attachments'&&attachAssets.length>0&&renderAttachmentGallery(attachAssets,true)}

      {libraryTab==='results'&&<>
        <h2 className="study-results-label">提问、讲解、知识图谱与练习</h2>
        {savedResults.length>0&&renderNotesCollection(savedResults,{showCourse:true,layout:noteLayout,hl:query})}
        {activities.map(({a,topics})=>{
          const preview=topics.find(t=>t.toLowerCase().includes(q))||topics[0]||'继续学习';
          const s=a.source;
          const source=s.unavailable?'原资料已不可用':[courseName(s.course_id)||s.course,s.name||s.attachment_name||s.note_title,
            s.page&&'第 '+s.page+' 页',s.changed&&'笔记已更新'].filter(Boolean).join(' · ');
          const openResult=()=>{setCourseId(s.course_id||'');navigate('tools',a.id)};
          return <div className="desktop-row" key={a.id}>
            <span className="desktop-file-icon"><CalmIcon name="sparkles"/></span>
            <button className="desktop-row-main" onClick={openResult}>
              <strong>{toolNames[a.kind]||'学习成果'}{source&&' · '+source}</strong>
              <StudyPreview text={preview} query={query}/>
            </button>
            <button onClick={openResult}>打开</button>
          </div>;
        })}
      </>}

      {q&&libraryTab!=='results'&&resultCount>0&&<button className="desktop-link" onClick={()=>setLibraryTab('results')}>查看 {resultCount} 份相关学习成果 →</button>}
      {!totals[libraryTab]&&(!searchContent||(!coverage.pending&&!coverage.incomplete&&!['loading','failed'].includes(searchState)))&&
        <div className="desktop-empty">当前分类没有匹配的资料。
          {libraryTab!=='all'&&totals.all>0&&<button className="desktop-link" onClick={()=>setLibraryTab('all')}>查看课件与笔记</button>}
        </div>}

      {batchMode&&searchContent&&<div className="batch-bar">
        <span className="batch-description" title={selectedKeys.map(k=>selectable.get(k)).join('、')}>已选 <strong>{selectedKeys.length}</strong> 项{selectedKeys.length>0&&' · '+(allVisible?selectable.get(selectedKeys[0])+(selectedKeys.length>1?' 等':''):'筛选结果已变更，请取消后重新选择')}</span>
        <select aria-label="目标课程" value={batchTargetCourse} onChange={e=>setBatchTargetCourse(e.target.value)}>
          <option value="">移出课程（未归属）</option>
          {data.courses.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
        <button type="button" className="desktop-primary" disabled={busy||!allVisible} onClick={()=>void runBatchAssign()}>应用归属</button>
        <button type="button" className="desktop-delete" disabled={busy||!allVisible} onClick={()=>void runBatchDelete()}>批量删除</button>
        <button type="button" onClick={exitBatch}>取消</button>
      </div>}
    </section>;
  }

  async function openQuote(r:Recording,e:NonNullable<Recording['evidence']>[number]){
    if(!e.material_id||busy)return;
    setBusy(true);
    try{
      const match=e.chapter?.match(/第\s*(\d+)\s*页|\b(?:p\.?|page)\s*(\d+)|课件\s*·\s*(\d+)\s*$/i);
      const page=e.page&&Number.isSafeInteger(e.page)&&e.page>0?e.page:Number(match?.[1]||match?.[2]||match?.[3]);
      const located=Number.isSafeInteger(page)&&page>0;
      // Resolve authenticated links again in case the source has changed.
      const origin=e.link_id?await request('classroom/recordings/'+r.id+'/links/'+e.link_id):
        {asset_id:e.material_id,course_id:recordLesson?.course_id,page:located?page:1};
      open({...origin,recording_id:r.id,segment:e.segment,link_id:e.link_id,start_ms:r.segments?.[e.segment]?.start_ms});
      if(!e.link_id&&!located)setNotice('这条出处未提供准确页码，已打开课件首页。');
    }catch(err){
      setError(err instanceof Error?err.message:'引用已失效，请刷新课堂记录');
    }finally{setBusy(false)}
  }
  function recording(){if(!activeRecording)return <div className="desktop-empty">找不到这段录音，可能已移除或暂时无法加载。<button className="desktop-link" onClick={goBack}>{returnLabel}</button></div>;const r=activeRecording;
    const index=activeLine(r,played);
    const linked=r.evidence?.find(e=>e.segment===index&&e.material_id);
    function askAt(segment:number,start_ms:number){
      audio.current?.pause();
      const matches=r.evidence?.filter(e=>e.segment===segment&&e.material_id&&e.page)||[];
      const hit=matches.length===1?matches[0]:undefined;
      ask({recording_id:r.id,segment,start_ms,course_id:recordLesson?.course_id,course:recordLesson?.course,
        asset_id:hit?.material_id,page:hit?.page,link_id:hit?.link_id})
    }
    return <section className={'desktop-page study-playback'+(recordTab==='transcript'?' following':'')}>
      <div className="study-playback-heading">{!recordLesson&&r.archived_course&&<strong>{r.archived_course}</strong>}
        {recordLesson&&<span>{when(recordLesson.starts)} {clock(recordLesson.starts)}</span>}
      </div>
      {r.status!=='uploading'&&r.audio_available!==false&&<div className="workspace-audio">
      <audio key={r.id} ref={audio} onSeeking={e=>{setPlayed(Math.round(e.currentTarget.currentTime*1000));setSeekVersion(n=>n+1)}} onTimeUpdate={e=>setPlayed(Math.round(e.currentTarget.currentTime*1000))} controls preload="metadata" src={'/api/classroom/recordings/'+r.id+'/audio'} onError={()=>setNotice('原声暂时无法播放，可在课堂录音中检查本机副本。')}/>
      <SkipAudio player={audio} seconds={-5}/><SkipAudio player={audio} seconds={5}/>
      <select key={r.id+'speed'} aria-label="回听倍速" defaultValue="1" onChange={e=>{if(audio.current)audio.current.playbackRate=Number(e.target.value)}}>
       {[.75,1,1.25,1.5,2].map(n=><option key={n} value={n}>{n}×</option>)}</select>
      {linked&&<button onClick={()=>void openQuote(r,linked)}>{linked.page?'查看第 '+linked.page+' 页':'打开关联课件'}</button>}
      {priorTime!=null&&<button onClick={()=>{setReplay({ms:priorTime,play:false});setPriorTime(undefined)}}>回到 {timeCode(priorTime)}</button>}
      <StudyMenu label="更多回听操作">
        {recordLesson&&!recordLesson.cancelled&&<button onClick={()=>{
          audio.current?.pause()
          setReview({lesson:recordLesson.id,recording:r.id,offset:Math.round((audio.current?.currentTime||0)*1000)})
        }}>从这里补读</button>}
        <button disabled={busy} onClick={()=>void mutate(async()=>{await request('classroom/recordings/'+r.id+'/marks',jsonBody({offset_ms:Math.round((audio.current?.currentTime||0)*1000)}))},'已保存时间标记')}>添加时间书签</button>
        {recordLesson?.material_id&&<button onClick={()=>open({asset_id:recordLesson.material_id!,course_id:recordLesson.course_id,page:1})}>打开对应课件</button>}
        <a download={'课堂原声-'+r.id+'.wav'} href={'/api/classroom/recordings/'+r.id+'/audio'}>导出原声</a>
      </StudyMenu>
    </div>}
    {!!r.marks_ms?.length&&<details className="study-bookmarks"><summary>时间书签 ({r.marks_ms.length})</summary><div className="desktop-actions">{r.marks_ms.map(ms=><span key={ms}>
      <button className="desktop-link" onClick={()=>playAt(ms)}>听 {timeCode(ms)}</button>
      <button disabled={busy} onClick={()=>void mutate(async()=>{await request('classroom/recordings/'+r.id+'/marks/'+ms,{method:'DELETE'})},'已移除时间标记')}>移除</button>
    </span>)}</div></details>}
    {r.audio_available===false&&<p>{r.audio_released?'云端原声已移除，已有转写和标记仍保留。':'云端原声不可用，请检查原设备上的本机副本。'}</p>}
    <div className="desktop-record-status">{Boolean(r.pending_marks_ms?.length)&&<p>已保存 {r.pending_marks_ms?.length} 处疑点，转写后可回听。</p>}{r.error&&<p className="desktop-error">{r.error}</p>}{!r.archived&&(!r.audio_released||!!r.segments?.length)&&['failed','saved'].includes(r.status)&&<button disabled={busy} onClick={()=>void mutate(async()=>{await request('classroom/recordings/'+r.id+'/process',{method:'POST'})},'已提交处理')}>提交处理</button>}</div>{tabs([['transcript','录音转写'],['summary','课堂整理'],['guide','学习指南']],recordTab,setRecordTab)}{recordTab==='guide'?<LessonGuide record={r} open={open} read={e=>void openQuote(r,e)}/>:recordTab==='transcript'?
      <Transcript key={r.id} index={index} seek={seekVersion} record={r} busy={busy}
        ask={askAt} playAt={playAt}
        mark={i=>void mutate(async()=>{await request('classroom/recordings/'+r.id+'/questions/'+i,{method:r.question_segments?.includes(i)?'DELETE':'PUT'})},
          r.question_segments?.includes(i)?'已取消疑点':'已标为我的疑问')}/>:<>{r.evidence?.map((e,i)=><div className="desktop-row" key={e.link_id||i}><div className="desktop-row-main"><strong>{e.topic}</strong><small>{e.chapter||''}</small></div><button onClick={()=>{const s=r.segments?.[e.segment];if(s)playAt(s.start_ms);else setNotice('未找到这一段原声。')}}>回听</button>{e.material_id&&<button disabled={busy} onClick={()=>void openQuote(r,e)}>{e.link_id?'打开原页':'打开课件'}</button>}</div>)}{!r.evidence?.length&&<p className="desktop-muted">课堂整理尚未就绪。</p>}</>}</section>}

  // Accurate Today / Next Lesson Pill for Topbar (fixes bug showing another day's class as today!)
  function calendar(){setWeekOpen(false);setTab('week');navigate('schedule');setManage(true)}
  const searchButton=<button className="alan-icon" aria-label="搜索" title="搜索 · Ctrl K" onClick={startSearch}><CalmIcon name="search"/></button>;
  const linkedIds=source?.note_id?data.notes.find(n=>n.id===source.note_id)?.source.related_notes:undefined;
  const title=({exam:'模拟考试',workbook:'作业本',chat:'对话',schedule:manage?'课程与课表':'学习',course:selected?.name||'课程',library:'资料库',work:source?.note_id?data.notes.find(n=>n.id===source.note_id)?.title||'笔记':source?.name||'阅读资料',record:recordLesson?.course||'课堂记录',tools:'学习方法',tasks:'跟进'} as Record<View,string>)[view];

  function modalContents(){if(!modal)return null;const c=data.courses.find(c=>c.id===modal.id),l=data.lessons.find(l=>l.id===modal.id),t=data.terms.find(t=>t.id===modal.id),n=data.notes.find(n=>n.id===modal.id),a=data.assets.find(a=>a.id===modal.id);const close=()=>{if(!busy)setModal(null)};
    if(modal.type==='course')return <DesktopDialog title={c?'编辑课程':'添加课程'} close={close}><form onSubmit={e=>{const f=formData(e);void mutate(async()=>{const saved=await request('classroom/courses'+(c?'/'+c.id:''),jsonBody({name:value(f,'name'),term_id:value(f,'term'),teacher:value(f,'teacher'),location:value(f,'location')},c?'PUT':'POST'));await request('classroom/courses/'+saved.id+'/style',jsonBody({category:value(f,'category'),cover:value(f,'cover')},'PUT'));setCourseId(saved.id);setTermId(saved.term_id);setView('course');setCourseTab('notes');push(url('course',null,saved.id))},c?'课程信息已更新':'课程已创建，可继续添加上课安排')}}><label>课程名称<input name="name" defaultValue={c?.name} maxLength={120} required/></label><label>所属学期<select name="term" required defaultValue={c?.term_id||termId}><option value="">请选择学期</option>{data.terms.map(t=><option value={t.id} key={t.id}>{t.name}</option>)}</select></label>{!data.terms.length&&<button type="button" className="desktop-link" onClick={()=>setModal({type:'term'})}>先创建学期</button>}<div className="desktop-fields"><label>课程分类<input name="category" maxLength={40} defaultValue={c?.category} placeholder="例如人文"/></label><label>课程封面<select name="cover" defaultValue={c?.cover||''}><option value="">按课程名自动匹配</option>{Object.entries(covers).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select></label></div><div className="desktop-fields"><label>默认教师<input name="teacher" defaultValue={c?.teacher} maxLength={120}/></label><label>默认教室<input name="location" defaultValue={c?.location} maxLength={120}/></label></div><p className="desktop-muted desktop-small">默认教师和教室用于新增课次；已有课次可在课表中单独调整。</p><footer><button type="button" onClick={close}>取消</button><button className="desktop-primary" disabled={busy||!data.terms.length}>保存课程</button></footer></form></DesktopDialog>;
    if(modal.type==='delete-course'&&c){const ls=data.lessons.filter(l=>l.course_id===c.id),rs=data.recordings.filter(r=>ls.some(l=>l.id===r.lesson_id));return <DesktopDialog title={'删除《'+c.name+'》？'} close={close}><p>将删除这门课程、{ls.length} 个课次和相关提醒。{rs.length} 条课堂原声会解除课程关联并归档，仍可从录音列表回听。已预约的错题提醒一并取消，练习对话移入归档。</p><div className="desktop-notice">课件和已保存的笔记会保留在资料库。</div>{rs.some(rec=>rec.audio_available!==false)&&<a className="desktop-link" download href={'/api/classroom/courses/'+c.id+'/audio.zip'}>导出此课可用的云端原声</a>}<footer><button onClick={close}>取消</button><button className="desktop-delete" disabled={busy} onClick={()=>void mutate(async()=>{await request('classroom/courses/'+c.id,{method:'DELETE'});if(courseId===c.id){setCourseId('');setSource(null);setContext(null);setAssistant(false)}setView('schedule');setTab('courses');push('/courses')},'课程已删除，原声已归档，课件和笔记保留')}>删除课程</button></footer></DesktopDialog>}
    if(modal.type==='terms')return <DesktopDialog title="管理学期" close={close}>{data.terms.map(t=><div className="desktop-row" key={t.id}><div className="desktop-row-main"><strong>{t.name}</strong><small>{t.starts_on?(t.inferred?'按课表推算：':'第一周周一：')+t.starts_on:'尚未设置开学日期'} · {t.teaching_weeks} 周</small></div><button onClick={()=>setModal({type:'term',id:t.id})}>编辑</button></div>)}<button className="desktop-outline" onClick={()=>setModal({type:'term'})}>＋ 新建学期</button></DesktopDialog>;
    if(modal.type==='term')return <DesktopDialog title={t?'编辑学期':'新建学期'} close={close}><form onSubmit={e=>{const f=formData(e);void mutate(async()=>{const result=await request('classroom/terms'+(t?'/'+t.id:''),jsonBody({name:value(f,'name'),starts_on:value(f,'date')||null,teaching_weeks:Number(f.get('weeks'))},t?'PUT':'POST'));setTermId(result.id)},'学期已保存；已有课次时间不变')}}><label>学期名称<input name="name" required maxLength={120} defaultValue={t?.name}/></label><div className="desktop-fields"><label>第一教学周周一<input type="date" name="date" defaultValue={t?.starts_on||''}/></label><label>教学周数<input type="number" name="weeks" min={1} max={52} required defaultValue={t?.teaching_weeks||20}/></label></div><p className="desktop-muted desktop-small">修改教学周基准不会自动移动已经排好的课程。</p><footer><button type="button" onClick={close}>取消</button><button className="desktop-primary" disabled={busy}>保存学期</button></footer></form></DesktopDialog>;
    if(modal.type==='slot-detail'&&l)return <DesktopDialog title={l.course} close={close}><p>{when(l.starts)} {clock(l.starts)}–{clock(l.ends)}</p><p className="desktop-muted">{l.teacher} · {l.location||'地点待定'}</p><div className="desktop-modal-actions study-slot-actions"><button onClick={()=>{const c=data.courses.find(c=>c.id===l.course_id);if(c)chooseCourse(c)}}>进入课程</button><button onClick={()=>{close();setReview({lesson:l.id})}}>课堂疑点</button><button onClick={()=>setModal({type:'slot',id:l.id})}>调整本次课</button>{l.ends>Date.now()/1000&&<button className="desktop-danger" onClick={()=>setModal({type:'cancel-slot',id:l.id})}>取消本次课</button>}</div></DesktopDialog>;
    if(modal.type==='cancel-slot'&&l)return <DesktopDialog title="取消本次课？" close={close}><p>{l.course} · {when(l.starts)} {clock(l.starts)}</p><p className="desktop-muted">只取消这次上课，其他课次、课件和笔记保留。</p><footer><button onClick={close}>返回</button><button className="desktop-delete" disabled={busy} onClick={()=>void mutate(async()=>{await request('classroom/lessons/'+l.id,{method:'DELETE'})},'本次课已取消')}>确认取消</button></footer></DesktopDialog>;
    if(modal.type==='slot')return <DesktopDialog title={l?'调整本次课':'添加课次'} close={close}><form onSubmit={e=>{const f=formData(e),co=data.courses.find(c=>c.id===(l?.course_id||value(f,'course')))||selected;if(!co){setError('请选择课程');return;}const start=new Date(value(f,'start')),end=new Date(value(f,'end'));if(!Number.isFinite(start.getTime())||end<=start){setError('下课时间必须晚于上课时间');return;}const th=data.terms.find(t=>t.id===co.term_id),base=th?.starts_on?new Date(th.starts_on+'T00:00:00'):null;void mutate(async()=>{await request(l?'classroom/lessons/'+l.id:'classroom/schedule',jsonBody({starts:start.toISOString(),ends:end.toISOString(),teacher:value(f,'teacher'),location:value(f,'location'),material_id:value(f,'material')||null,chapter:l?.chapter||'',...(!l?{term:co.term,course:co.name,first_week:Number(f.get('first_week'))||Math.max(1,base?Math.floor((monday(start).getTime()-base.getTime())/(7*86400000))+1:1),weeks:Number(f.get('weeks'))||1,week_pattern:value(f,'pattern')||'all',timezone:Intl.DateTimeFormat().resolvedOptions().timeZone}:{})},l?'PUT':'POST'))},l?'本次课已调整':'课次已添加')}}><label>课程<select name="course" defaultValue={l?.course_id||courseId} required disabled={!!l}><option value="">选择课程</option>{data.courses.map(c=><option key={c.id} value={c.id}>{c.name} · {c.term}</option>)}</select></label><div className="desktop-fields"><label>上课时间<input type="datetime-local" name="start" required defaultValue={l?inputDate(l.starts):localDate(week)+'T08:00'}/></label><label>下课时间<input type="datetime-local" name="end" required defaultValue={l?inputDate(l.ends):localDate(week)+'T09:35'}/></label></div><div className="desktop-fields"><label>教师<input name="teacher" defaultValue={l?.teacher||selected?.teacher||''} maxLength={120}/></label><label>教室<input name="location" defaultValue={l?.location||selected?.location||''} maxLength={120}/></label></div><label>关联课件<select name="material" defaultValue={l?.material_id||''}><option value="">暂不关联</option>{data.assets.filter(a=>!isAttachmentAsset(a)).map(a=><option key={a.id} value={a.id}>{a.name}</option>)}</select></label>{!l&&<div className="desktop-fields"><label>起始教学周<input name="first_week" type="number" min={1} max={52} defaultValue={1}/></label><label>覆盖周数<input name="weeks" type="number" min={1} max={52} defaultValue={1}/></label><label>重复规则<select name="pattern"><option value="all">每周</option><option value="odd">单周</option><option value="even">双周</option></select></label></div>}<footer><button type="button" onClick={close}>取消</button><button className="desktop-primary" disabled={busy}>保存安排</button></footer></form></DesktopDialog>;
    if((modal.type==='asset-manage'&&a)||(modal.type==='note-manage'&&n)){
      const item=a||n!;
      return <DesktopDialog title={n?'管理笔记':'管理资料'} close={close}>
        <p>{n?.title||a?.name}</p>
        <form onSubmit={e=>{
          const f=formData(e);
          const tags=value(f,'tags').split(/[,，、]/).map(t=>t.trim().replace(/^#+/,'')).filter(Boolean);
          if(tags.length>12||tags.some(t=>t.length>24)){setError('标签最多 12 个，每个不超过 24 字。');return}
          const body={course_id:value(f,'course')||null,...(n?{
            folder:value(f,'folder'),tags,related_notes:f.getAll('related'),
            organization_version:Number(value(f,'organization_version'))
          }:{})};
          void mutate(async()=>{
            await request((n?'workspace/notes/':'files/')+item.id+'/assignment',jsonBody(body,'PATCH'));
          },n?'笔记分类已更新':'资料归属已更新');
        }}>
          <label>所属课程<select name="course" defaultValue={n?.source.course_id||a?.course_id||''}>
            <option value="">未归属课程</option>
            {data.courses.map(c=><option key={c.id} value={c.id}>{c.name} · {c.term}</option>)}
          </select></label>
          {n&&<NoteFields note={n} notes={data.notes}/>}
          <footer className="study-manage-footer">
            <button className="desktop-danger" type="button" disabled={busy}
              onClick={()=>setModal({type:'delete-item',id:item.id,text:n?'note':'asset'})}>{n?'删除笔记':'删除资料'}</button>
            <button className="desktop-primary" disabled={busy}>{n?'保存分类':'保存归属'}</button>
          </footer>
        </form>
      </DesktopDialog>;
    }
    if(modal.type==='trash')return <DesktopDialog title="已删除的笔记" close={close}><TrashList request={request} restore={restoreNote}/></DesktopDialog>;
    if(modal.type==='delete-item')return <DesktopDialog title={modal.text==='note'?"删除这篇笔记？":"删除这份资料？"} close={close}><p>{n?.title||a?.name}</p><footer><button onClick={close}>取消</button><button className="desktop-delete" disabled={busy} onClick={()=>void mutate(async()=>{await request((modal.text==='note'?'workspace/notes/':'files/')+modal.id+(n?'?expected_revision='+n.revision:''),{method:'DELETE'});if(n)setUndoNote({id:n.id,deleted:true})},modal.text==='note'?'笔记已删除':'资料已删除')}>确认删除</button></footer></DesktopDialog>;
    if(modal.type==='save-answer'){
      // Only the issuing message owns the citation. The reader may since have moved.
      const origin=modal.origin||{};
      const title=courseName(origin.course_id)||origin.name||origin.note_title;
      const initialTitle=modal.noteTitle||(title?title+' · 学习笔记':'学习笔记');
      const targets=data.notes.filter(n=>!origin.course_id||n.source.course_id===origin.course_id);
      const existing=targets.find(n=>n.id===origin.note_id);
      return <DesktopDialog title="补入笔记" close={close}><form onSubmit={e=>{
        const f=formData(e),id=value(f,'note');
        void mutate(async()=>{
          let saved,previous;
          if(id){
            const n=await request('workspace/notes/'+id);previous=n;
            saved=await request('workspace/notes/'+id,jsonBody({revision:n.revision,title:n.title,content:n.content+'\n\n'+modal.text},'PUT'));
          }else{
            saved=await request('workspace/notes',jsonBody({id:crypto.randomUUID(),title:value(f,'title')||initialTitle,
              content:modal.text,source:apiSource(origin),activity_id:origin.activity_id,edge_index:origin.edge_index}));
          }
          setUndoNote({id:saved.id,revision:saved.revision,previous});open({...saved.source,note_id:saved.id});setAssistant(true);
        },'回复已补入笔记');
      }}>
        {origin.asset_id&&<small>{origin.name||'原资料'}{origin.page?' · 第 '+origin.page+' 页':''}</small>}
        <label>保存位置<select name="note" defaultValue={existing?.id||''}>
          <option value="">新建笔记</option>{targets.map(n=><option key={n.id} value={n.id}>{n.title}</option>)}
        </select></label>
        <label>新笔记标题<input name="title" defaultValue={initialTitle} maxLength={160}/></label>
        <footer><button type="button" onClick={close}>取消</button><button className="desktop-primary" disabled={busy}>保存到笔记</button></footer>
      </form></DesktopDialog>;
    }
    return null;
  }

  return <div ref={shell} className={'calm-app desktop-app alan-desk'+(railCollapsed?' rail-collapsed':'')+(assistant&&view!=='chat'?' paired':'')} data-view={view}>
    <aside className="desktop-rail">
      <div className="desktop-brand">
        <Brand/>{searchButton}
        <button type="button" className="rail-collapse-btn" title="收起侧栏 (Ctrl+\)" aria-label="收起侧栏" onClick={()=>setRailCollapsed(true)}><CalmIcon name="panel"/></button>
      </div>
      <nav className="desktop-nav" aria-label="主导航">
        {nav('chat','对话','chat')}
        {nav('schedule','学习','book')}
        {nav('workbook','作业本','edit')}{nav('tasks','跟进','check')}
      </nav>
      <div className="desktop-rail-scroll">
        <div className="desktop-rail-head">我的课程<button aria-label="添加课程" onClick={()=>setModal({type:'course'})}><CalmIcon name="plus"/></button></div>
        <nav className="desktop-course-nav" aria-label="我的课程">
          {recents.map(c=><button key={c.id} title={c.name+' · '+c.term}
             aria-current={courseId===c.id&&['course','work','record'].includes(view)?'page':undefined}
             onClick={()=>chooseCourse(c)}>
             <CalmIcon name="book"/><span className="rail-course-name">{c.name}
               {recents.some(other=>other.name===c.name&&other.id!==c.id)?' · '+c.term:''}</span>
          </button>)}
          <button className="desk-see-all" onClick={browseCourses}><CalmIcon name="learn"/><span>全部课程</span><CalmIcon name="forward"/></button>
        </nav>
        {!!pinnedItems.length&&<><div className="desktop-rail-head">已固定</div>
          <nav aria-label="已固定" className="desktop-course-nav">
            {pinnedItems.map(({item,name})=><div className="rail-pin" key={objectKey(item)}>
              <button title={name+(item.page?' · 第 '+item.page+' 页':'')} onClick={()=>resumeVisit(item)}>
                <CalmIcon name={item.book_id||item.note_id?'edit':item.asset_id?'file':'mic'}/><span className="rail-course-name">{name}</span>
              </button>
              <button title="取消固定" aria-label={'取消固定 '+name} onClick={()=>togglePin(item)}><CalmIcon name="close"/></button>
            </div>)}
          </nav></>}
      </div>
      <div className="desktop-rail-footer">

        <button className="rail-discover" onClick={()=>navigate('tools')}><CalmIcon name="explore"/><span>探索阿蓝</span></button>
        <button className="desktop-user" aria-label="账号设置" aria-expanded={modal?.type==='account'} onClick={showAccount}>
          <span>{user.name.slice(0,1).toUpperCase()}</span><strong>{user.name}</strong><CalmIcon name="more"/>
        </button>
      </div>
    </aside>

    <main ref={recordingHost} className="desktop-main">
      {view!=='work'&&!(view==='workbook'&&writing)&&<header className={'desktop-topbar alan-top-'+view}>
        <div className="desktop-breadcrumb">
          {railCollapsed&&<button type="button" className="rail-expand-btn" title="展开侧栏 (Ctrl+\)" aria-label="展开侧栏" onClick={()=>setRailCollapsed(false)}><CalmIcon name="panel"/></button>}
          {railCollapsed&&<span className="alan-rail-search">{searchButton}</span>}

          {(manage||['record','library','course','tools','exam'].includes(view)||(navigation.back?.search))&&
            <button className="workspace-back" aria-label={returnLabel} title={returnLabel} onClick={goBack}><CalmIcon name="back"/><span>{returnLabel===("返回"+title)?"返回":returnLabel}</span></button>}<strong title={title}>{title}</strong>
        </div>
        <div className="desktop-actions">
          {view==='chat'&&<div className="dialogue-tools" ref={setHistoryHost}/>}
          {view==='schedule'&&!manage&&<>
            <button className="browse-shortcut" aria-label="全部课程" onClick={browseCourses}>课程</button>
            <button className="library-shortcut" aria-label="资料库" onClick={()=>navigate('library')}><CalmIcon name="folder"/><span>资料库</span></button>
            <div className="study-add" ref={addMenu}>
              <button aria-label="添加" aria-expanded={courseAdd} onClick={()=>setCourseAdd(v=>!v)}><CalmIcon name="plus"/><span>添加</span></button>
              {courseAdd&&<div className="desk-menu" onClick={()=>setCourseAdd(false)}>
                <button disabled={uploading} onClick={()=>fileInput.current?.click()}><CalmIcon name="up"/>上传资料</button>
                <button onClick={()=>setModal({type:'course'})}><CalmIcon name="book"/>添加课程</button>
                <button onClick={()=>setModal({type:'import'})}><CalmIcon name="calendar"/>导入课表</button>
                <button onClick={showRecordings}><CalmIcon name="mic"/>课堂录音</button>
              </div>}
            </div>
          </>}
          {view==='tools'&&resumeReview&&<button onClick={()=>setReview(resumeReview)}>回到补读</button>}
          {!['chat','workbook','tasks','record','schedule','exam'].includes(view)&&<button className="alan-icon" aria-label="课堂录音" onClick={showRecordings}><CalmIcon name="mic"/></button>}
          <div className="alan-mobile">{searchButton}</div>

          {view==='tasks'&&<button type="button" className="follow-history" aria-label={followHistory?'返回跟进':'历史记录'} aria-pressed={followHistory} onClick={()=>{setAddingTask(false);setFollowHistory(v=>!v)}}><CalmIcon name={followHistory?'back':'history'}/><span>{followHistory?'返回跟进':'历史'}</span></button>}
          {view==='tasks'&&<button className="alan-icon" aria-label="提醒设置" title="提醒设置" onClick={()=>{navigation.pushLayer();setSettings(true)}}><CalmIcon name="settings"/></button>}
          {view==='workbook'&&!writing&&<><button className="book-exam" onClick={()=>planExam()}><CalmIcon name="check"/>模拟考试</button>
            <button className="book-new" onClick={()=>setBookJump({create:true})}><CalmIcon name="plus"/>新建作业</button></>}
          {!['chat','schedule','tasks','workbook','exam'].includes(view)&&<button className="surface-assist" aria-pressed={assistant} onClick={()=>{if(assistant)closeAssistant();else{
                setContext(surfaceContext());showAssistant()
              }}}>{assistant?'收起助手':'问助手'}</button>}
          {view==='tasks'&&<button className="follow-add" aria-label={addingTask?'收起添加':'添加提醒'} aria-expanded={addingTask} onClick={()=>{setFollowHistory(false);setAddingTask(v=>!v)}}><CalmIcon name={addingTask?'close':'plus'}/><span>{addingTask?'收起':'提醒'}</span></button>}
          <button className={'desktop-mobile-account'+(railCollapsed?' is-visible':'')} aria-label="账号设置" onClick={showAccount}><span>{user.name.slice(0,1).toUpperCase()}</span></button>
        </div>
      </header>}
      {!online&&<div className="desktop-notice" role="status">离线中 · 可继续编辑本机作业，提问和同步需要网络。</div>}
      {loading&&<div className="desktop-notice" role="status">正在加载学习资料…</div>}
      {error&&<div className="desktop-error" role="alert">{error}<button onClick={()=>void refresh()}>重试加载</button></div>}
      {uploading&&<div role="status" className="desktop-notice">正在上传 {uploadName}</div>}
      {retryFiles.map(item=><div key={item.id} role="alert" className="desktop-notice">{item.file.name} · {item.message}
       <button disabled={uploading} onClick={()=>void upload(item.file,item)}>重试上传</button>
       <button onClick={()=>setRetryFiles(rows=>rows.filter(r=>r.id!==item.id))}>移除</button></div>)}
      {undoNote&&<div className="desktop-notice" role="status">{undoNote.deleted?'笔记已移到回收站':'已写入笔记'}
       <button disabled={busy} onClick={undoChange}>{undoNote.deleted?'撤销删除':'撤销保存'}</button>
       <button aria-label="关闭撤销提示" onClick={()=>setUndoNote(undefined)}>×</button></div>}
      {notice&&<div className="desktop-notice" role="status">{notice}<button aria-label="关闭提示" onClick={()=>setNotice('')}>×</button></div>}

      <div data-panel={view} className={'desktop-body'+(view==='chat'?' desktop-body-chat':'')+(assistant&&view!=='chat'?' desktop-with-assistant':'')}>
        <div ref={surface} className={'desktop-surface'+(view==='work'?' desktop-surface-reader':'')} hidden={view==='chat'}>
          {examSetup&&<div className="desktop-page workspace-exam" hidden={view!=='exam'}>
            <TimedExam key={examId||"list"} initialId={examId} onPlan={planExam} request={request} source={examSetup.source} initialTopic={examSetup.topic} onOpen={s=>openStudy({...s,preview:true,name:s.name||data.assets.find(a=>a.id===s.asset_id)?.name})} onAsk={reviewExam}/>
          </div>}
          {(showWorkbook||view==='workbook')&&<Workbook openBinding={()=>{if(view==='workbook'&&writing&&!binding){navigation.push(location.href);setBinding(true)}}} jump={bookJump} courses={data.courses} user={user.id} request={request} visible={view==='workbook'} onWriting={workbookView}
            binding={binding} close={goBack} open={(s,archive)=>{fromArchive.current=!!archive;open(s);if(s.selection)setTarget({key:crypto.randomUUID(),page:s.page||1,selection:s.selection})}} assets={data.assets} recordings={data.recordings} lessons={data.lessons}/>}
          {view==='workbook'||view==='exam'?null:view==='schedule'?manage?schedule():<LearningHome visits={historyItems} resume={resumeVisit} togglePin={togglePin} pinned={pinned}
             record={l=>{showRecordings();setRequestedLesson({id:l.id})}} library={()=>navigate('library')} user={user.id} {...data} term={termId} onTerm={setTermId} open={open} choose={chooseCourse} calendar={()=>showWeek()} manage={calendar} timezone={tz} unavailable={error.includes('课表：')}/>:
           view==='course'?coursePage():
           view==='library'?library():
           view==='record'?recording():
           view==='tools'?<DesktopTools onReview={reviewExam} onPlan={planExam} notes={data.notes} localModel={user.local_model} request={request} assets={data.assets.filter(a=>!isAttachmentAsset(a))} courses={data.courses} courseId={courseId} onCourse={setCourseId} activities={data.activities} initialId={activityId} initialSource={source} onSaved={()=>void refresh()} onOpen={open} onAsk={ask}/>:
           view==='tasks'?<CalmFollowups lessonActions={lessonActions} historyMode={followHistory} askAt={s=>ask(s)} originFor={s=>{
             const rec=data.recordings.find(r=>r.id===s.recording_id);
             const lesson=rec&&data.lessons.find(l=>l.id===rec.lesson_id);
             return {name:lesson?.course||s.course||courseName(s.course_id),date:lesson?when(lesson.starts):'',courseId:lesson?.course_id||s.course_id}
           }} showReport={showReport} requestedGoal={requestedGoal} onGoalOpened={()=>requestGoal(undefined)} goBook={(id,pageId)=>{setBookJump({id,pageId});navigate('workbook')}} goExam={id=>{void openExam(id)}} adding={addingTask} added={()=>setAddingTask(false)} request={request} openStudy={openStudy} onMenu={()=>{navigation.pushLayer();setSettings(true)}} onAsk={(text,conversationId,state?:import('./WorkspaceMethods').MethodState)=>{navigate('chat');setPrompt({seq:++sequence.current,text,conversationId,state})}}/>:
           view==='work'&&source?<div className="desktop-workbench">
             <DesktopReader original={(id,pageId)=>{setBookJump({id,pageId});navigate('workbook')}} book={s=>{
               const crop=!s.selection&&showingCrop?.asset===s.asset_id?showingCrop:null;
               const origin=crop?{...s,page:crop.page,selection:{kind:'region',rects:crop.region?[crop.region]:[]}}:s;
               setBookJump({source:origin,text:s.selection?.text,image:crop?.image});
               navigate('workbook')
             }} returnLabel={returnLabel} target={target} onTargetReady={targetReady}
               onOpenSource={s=>s.snapshot_id?void openReference(s,s.snapshot_id):openStudy(s)}
               explain={text=>{setSnapshot(null);showAssistant();setPrompt({seq:++sequence.current,text,explain:true})}}
               onPosition={p=>{pdfPosition.current=p}}
               onCrop={crop=>{
                 if(!source.asset_id)return;
                 focus.current.epoch++;
                 const next={...crop,id:crypto.randomUUID(),asset:source.asset_id,turns:[]};
                 setSnapshot(next);setResume(next);
                 setAssistant(true);
               }}
               relatedAssets={courseId?courseAssetsAll:data.assets}
               relatedNotes={courseId?courseNotes:data.notes}
               linkedNotes={source.note_id?data.notes.filter(n=>n.id!==source.note_id&&(
                 n.source.related_notes?.includes(source.note_id!)||
                 linkedIds?.includes(n.id)
               )):[]}
               onManage={id=>setModal({type:'note-manage',id})}
               courseName={courseName(source.course_id)||selected?.name}
               assistant={assistant}
               initialCompanion={openCompanion}
               onCloseAssistant={closeAssistant}
               onReturnCrop={!assistant&&resume&&resume.asset===source.asset_id?()=>{
                 if(resume.page!==source.page)open({asset_id:resume.asset,page:resume.page,course_id:source.course_id});
                 setSnapshot(resume);setAssistant(true);
               }:undefined}
               onLibrary={goBack}
               onDoubt={(id,page)=>void markPage(id,page)}
               onRecord={showRecordings}
               onResume={resumeReview?()=>setReview(resumeReview):undefined}
               onOpenAsset={openAsset}
               onOpenNote={openNote}
               key={readerKey+':'+(source.note_id==='new'?'new:'+source.course_id:source.note_id||source.asset_id)}
               request={request}
               source={source}
               userKey={user.id}
               sync={sync}
               onChange={s=>{
                 // A page turn must not attach an old recording excerpt to the new page.
                 const next=s.page!==source.page&&source.recording_id
                   ?{...s,recording_id:undefined,link_id:undefined,segment:undefined,start_ms:undefined}:s;
                 if(next.page!==source.page||next.asset_id!==source.asset_id){
                   focus.current.epoch++;pdfPosition.current=undefined;setTarget(undefined);
                 }
                 setSource(next);setContext(contextOf(next));navigation.replace(url('work',next));
               }}
               onSaved={()=>{setSync(s=>s+1);void refresh()}}
               onAsk={ask}
               onLearn={s=>{
                 setActivityId('');setSource(s);setCourseId(s.course_id||'');setAssistant(false);setView('tools');
                 push(url('tools',{asset_id:s.asset_id,page:s.page,course_id:s.course_id}));
               }}
               onReplay={s=>open({recording_id:s.recording_id,segment:s.segment,start_ms:s.start_ms,course_id:s.course_id})}
             />
           </div>:<div className="desktop-empty">从左侧选择课程或资料，继续学习。</div>}
          {view==='workbook'&&!writing&&<InkPractice
            user={user.id} request={request} edit={setInkOriginal} revision={inkVersion}/>}
          {view==='schedule'&&!manage&&<RemoteStudy user={user.id} assets={data.assets} resume={s=>{
            open({asset_id:s.asset,name:data.assets.find(a=>a.id===s.asset)?.name,page:s.page});setSnapshot(s);setResume(s);setAssistant(true)
          }}/>}
          {resume&&resumeAsset&&view==='schedule'&&!manage&&<div className="ink-return">
            <strong>继续推导</strong>
            <span>{resumeAsset.name} · 第 {resume.page} 页<br/>{resume.level||resume.turns.at(-1)?.level} · {(resume.draft||resume.thought||resume.turns.at(-1)?.question||'已保存选区').slice(0,50)}</span>
            <button onClick={()=>{open({asset_id:resume.asset,name:resumeAsset.name,page:resume.page,course_id:resumeAsset.course_id||undefined});setSnapshot(resume);setAssistant(true)}}>回到圈选</button>
            <button aria-label="移除本机最近选区记录" onClick={()=>{localStorage.removeItem(snapshotKey(user.id));setResume(null)}}>×</button>
          </div>}
        </div>
        <aside className={'desktop-assistant'+(showingCrop?' with-ink':'')} hidden={view!=='chat'&&!assistant} aria-label="学习助手对话">
          {showingCrop&&<VisualStudy key={showingCrop.id} user={user.id} snapshot={showingCrop} request={request}
            reference={showingCrop.region&&showingCrop.region[2]>0&&showingCrop.region[3]>0?()=>{
              ask({...source,asset_id:showingCrop.asset,page:showingCrop.page},'',undefined,{kind:'region',rects:[showingCrop.region!]});
            }:undefined}
            review={()=>setInkOriginal({image:showingCrop.image,asset:showingCrop.asset,page:showingCrop.page})}
            close={()=>{setSnapshot(null);setAssistant(false)}}
            update={next=>{
              setSnapshot(old=>old?.id===showingCrop.id?next:old);
              setResume(old=>old?.id===showingCrop.id?next:old);
            }}
            note={(text,origin)=>setModal({type:'save-answer',text,origin:{...origin,course_id:source?.course_id},noteTitle:'第 '+origin.page+' 页 · 圈选推导'})}
            learn={()=>{const s={...source,asset_id:showingCrop.asset,page:showingCrop.page};setActivityId('');setSource(s);setCourseId(s.course_id||'');setAssistant(false);setView('tools');push(url('tools',s))}}
          />}
          {actionFile&&<InteractiveFile file={actionFile} ready={()=>targetReady(actionFile.key)} close={()=>setActionFile(undefined)}/>}
          <Assistant lessonActions={lessonActions} suggestionCourse={recents[0]?.name} onSelectionUsed={sent=>{
              if(activeQuestion.current!==sent)return;
              setContext(surfaceContext());
              setTarget(undefined);
              window.dispatchEvent(new CustomEvent('alan:consumed-region',{detail:{asset:sent.asset_id,page:sent.page}}));
            }} onNoteReceipt={openNoteReceipt} onNoteCreated={n=>setUndoNote({id:n.id,revision:n.revision})} chatView={()=>({view_id:focus.current.id,focus_epoch:focus.current.epoch})} userId={user.id} onExam={openExam} report={{id:followReport?'':reportId,show:showReport,close:goBack}} assets={data.assets} onAction={applyAction} onConversationChange={leaveFocus} onReference={openReference} onClosePanel={closeAssistant} sheetControl={{value:sheet,change:changeSheet}}
            preferences={{help,setHelp,reasoning,setReasoning}} historyHost={historyHost} searchScope={searching?{request,...data,book:id=>{setBookJump({id});navigate("workbook")},position:searchPosition.current,dismiss:()=>setSearching(false),close:goBack,chat:()=>navigate('chat'),open,course:chooseCourse,library:()=>navigate('library')}:undefined} quiet={recordingOpen||!!modal||settings||!!review||!!showingCrop} active={view==='chat'||assistant} compact={view!=='chat'} adviceCount={0} openStudy={openStudy} viewAdvice={id=>{requestGoal(id);navigate('tasks')}} activeContext={context} onClearContext={clearQuestion} externalPrompt={prompt} onOpenMemory={()=>{navigation.pushLayer();setMemory(true)}} onRecord={showRecordings} onMenu={showAccount} onWorkspaceMutated={()=>{setSync(s=>s+1);void refresh()}} onSaveAnswer={(text,origin,noteTitle)=>setModal({type:'save-answer',text,origin,noteTitle})}/>
        </aside>
      </div>
    </main>

    {!manage&&['chat','schedule','tasks','workbook'].includes(view)&&!(view==='workbook'&&writing)&&<nav className="desktop-mobile-nav" aria-label="主导航">
      {nav('chat','对话','chat')}{nav('schedule','学习','book')}{nav('workbook','作业本','edit')}{nav('tasks','跟进','check')}
    </nav>}
    <DesktopDialog title="导入课表" open={modal?.type==='import'} close={()=>{if(!busy)setModal(null)}}><SchoolImport onDetected={()=>setModal({type:'import'})} request={request} onImported={()=>{void refresh();setModal(null);setNotice('课表已导入')}}/><details className="desktop-import-csv"><summary>从 CSV 文件导入</summary><a href="/timetable-template.csv" download>下载 CSV 模板</a><form onSubmit={e=>{const f=formData(e),file=f.get('csv');if(!(file instanceof File)||!file.size)return;void mutate(async()=>{const r=await request('classroom/schedule/import',{method:'POST',headers:{'Content-Type':'text/csv; charset=utf-8'},body:file});setNotice(`已导入 ${r.created} 个课次`)},'课表已导入')}}><label>课表文件<input type="file" name="csv" accept=".csv" required/></label><button className="desktop-primary" disabled={busy}>导入课表</button></form></details></DesktopDialog>
    {inkOriginal&&<InkReview {...inkOriginal} request={request} user={user.id}
      close={()=>{setInkOriginal(undefined);setInkVersion(n=>n+1)}}
      onKeep={async()=>{
        const key=await inkDraftKey(user.id,inkOriginal.image);
        await keepOriginal(user.id,key,inkOriginal);
        setInkVersion(n=>n+1);
      }}
      onSaved={()=>{setInkVersion(n=>n+1);setNotice('已安排同类练习，可在「跟进」的「错题复习」里查看。')}}/>}
    {/* Keep the report iframe mounted while its source replaces the follow-up list. */}
    {followReport&&<NativeReport key={followReport.message} fromFollow {...followReport}
      navigation={{id:reportId,show:showReport,close:goBack}} onSource={open}/>}
    {modalContents()}
    {modal?.type==='account'&&<DesktopDialog title={user.name} close={goBack}><div className="desktop-account-menu">
      <p className="chat-account-note">对话和伴读共用下方偏好。更改后从下一次提问生效，刷新网页后恢复自动。</p>
      <label>帮助程度<select value={help} onChange={e=>setHelp(e.target.value)}><option value="">自动</option><option value="只给提示">轻度 · 只给提示</option><option value="补一步">中度 · 补一步</option><option value="完整讲解">深度 · 完整讲解</option></select></label>
      <label>思考投入<select value={reasoning} onChange={e=>setReasoning(e.target.value==='high'?'high':'auto')}><option value="auto">自动</option><option value="high">深度思考</option></select></label>
      <button onClick={()=>{setLibraryTab('notes');navigate('library')}}>我的笔记</button>
      <button onClick={showRecordings}>课堂录音</button>
      <button onClick={()=>{navigation.pushLayer();setModal(null);setMemory(true)}}>关于你</button><button onClick={()=>{navigation.pushLayer();setModal(null);setSettings(true)}}>提醒设置</button><button className="desktop-danger" onClick={()=>void mutate(async()=>{await request('logout',{method:'POST'});leave()},'')}>退出登录</button></div></DesktopDialog>}
    {modal&&error&&<div className="desktop-dialog-error" role="alert">{error}</div>}
    {review&&<LessonReview initial={review} assets={data.assets} lessons={data.lessons} request={request}
      close={()=>{setReview(undefined);setResumeReview(undefined);setSync(n=>n+1)}}
      open={(entry,link)=>{
        setReview(undefined);setResumeReview(entry);setSync(n=>n+1)
        const lesson=data.lessons.find(l=>l.id===entry.lesson)
        open({asset_id:link.material_id,course_id:lesson?.course_id,course:lesson?.course,page:link.page,name:link.name})
      }}
      practice={(entry,id)=>{
        setReview(undefined);setResumeReview(entry);setActivityId(id)
        setCourseId(data.lessons.find(l=>l.id===entry.lesson)?.course_id||'')
        navigate('tools');void refresh()
      }}
    />}
    {weekOpen&&<QuickWeek target={weekTarget} timezone={tz} week={week} change={setWeek} lessons={data.lessons.filter(l=>!!weekTarget||!termId||currentCourses.some(c=>c.id===l.course_id))} courses={data.courses}
      choose={chooseCourse} close={goBack} manage={calendar}/>}
    <BrowserRecording requestedLesson={requestedLesson} liveHost={recordingHost} openCloud={id=>{setRecordingOpen(false);open({recording_id:id});void refresh()}} marker={marker} request={request} lessons={data.lessons} owner={user.id} visible={recordingOpen} close={()=>{if(recordingOpen)goBack();else showRecordings();void refresh()}}/>
    {peek&&<SourcePeek request={request} source={peek} close={goBack}
      origin={view==='exam'?'试卷':view==='tasks'?'跟进':view==='work'?(source?.note_id?'笔记':'课件'):'对话'}
      recording={peek.recording_id?data.recordings.find(r=>r.id===peek.recording_id):undefined}
      study={s=>{setPeek(undefined);open(s)}}/>}
    <MemoryModal open={memory} onClose={goBack} request={request} openStudy={open}/>
    {settings&&<CalmFollowups request={request} settingsOnly onMenu={goBack} onAsk={()=>{}}/>}
    <input ref={fileInput} type="file" hidden multiple onChange={async e=>{const files=Array.from(e.target.files||[]);e.target.value='';for(const file of files)await upload(file)}}/>
  </div>;
}
