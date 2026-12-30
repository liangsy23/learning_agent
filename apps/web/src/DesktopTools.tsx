import {TimedExam} from './TimedExam';
import {useEffect,useRef,useState} from 'react';
import {type Api,jsonBody} from './CalmApp';
import type {CourseAsset} from './CourseFiles';
import {OutcomeDraft} from './OutcomeDraft';
import {Connections} from './StudyConnections';
import {type Note,type Activity,type Course,activityMarkdown,apiSource,toolNames} from './desktopData';
import type {StudySource} from './StudyWorkspace';
import {StudySheet} from './StudySheet';

export function DesktopTools({notes,localModel,request,assets,courses,courseId,activities,initialId,initialSource,onCourse,onSaved,onOpen,onAsk,onReview,onPlan}: {onReview?:import("react").ComponentProps<typeof TimedExam>["onAsk"];onPlan?:import("react").ComponentProps<typeof TimedExam>["onPlan"];notes:Note[];localModel?:string;request:Api;assets:CourseAsset[];courses:Course[];courseId:string;activities:Activity[];initialId?:string;initialSource?:StudySource|null;onCourse:(id:string)=>void;onSaved:()=>void;onOpen:(s:StudySource)=>void;onAsk?:(s:StudySource,text:string,study?:Record<string,unknown>)=>void}){
 const [asset,setAsset]=useState(''),[page,setPage]=useState(1);
 const [kind,setKind]=useState(()=>{
   const selected=new URLSearchParams(location.search).get('kind');
   return selected&&(Object.hasOwn(toolNames,selected)||selected==='exam')?selected:initialSource?.asset_id?'quiz':'layers';
 });
 const [active,setActive]=useState<Activity|null>(null),[busy,setBusy]=useState(!!initialId);
 const [error,setError]=useState(''),[notice,setNotice]=useState('');
 const [manualAsset,setManualAsset]=useState(false);
 const resultPanel=useRef<HTMLDivElement>(null);
 const prepared=useRef<{key:string;id:string}|null>(null);
 const filesFor=(target:string)=>assets.filter(a=>(!courseId||a.course_id===courseId)&&
   (/\.(pdf|pptx?|txt|md)$/i.test(a.name)||(target==='lab'&&/\.csv$/i.test(a.name))));
 const available=filesFor(kind);
 const current=available.find(a=>a.id===asset);
 const selectedAsset=kind==='exam'&&!manualAsset?'':current?.id||'';
 const csv=!!current&&/\.csv$/i.test(current.name);
 const descriptions:Record<string,string>={
   layers:'直观例子、专业解释和一句话总结',worked:'每步有提示、推理和检验',socratic:'一步步推理与讨论',quiz:'先作答，再看解释',graph:'看原句，沿关系练习',
   contrast:'从相同条件看区别',flashcards:'先回忆，再翻看答案',review:'提炼考点，逐项自检',lab:'核对记录、单位和缺项',
 };
 const actions:Record<string,string>={
   layers:'分层讲解',worked:'拆解一道例题',socratic:'开始讨论',quiz:'开始练习',graph:'梳理概念关系',
   contrast:'比较易混点',flashcards:'制作记忆卡',review:'整理复习提纲',lab:'核对实验记录',
 };
 function clear(){setError('');setNotice('');setActive(null);}
 function selectKind(id:string){
   const choices=filesFor(id);
   const preferred=id==='lab'&&!manualAsset&&choices.find(a=>/\.csv$/i.test(a.name));
   const next=preferred||choices.find(a=>a.id===asset)||choices[0];
   // The activity can arrive before the library. Keep its page until the file list is available.
   if(next&&next.id!==asset){setPage(1);setAsset(next.id);setManualAsset(false);}
   setKind(id);clear();
 }
 function reopen(a:Activity){
   setActive(a);setKind(a.kind);setManualAsset(true);
   setAsset(a.source.asset_id||a.source.attachment_id||'');
   setPage(a.source.page||1);setError('');setNotice('');
 }
 const readerAsset=!courseId||initialSource?.course_id===courseId?initialSource?.asset_id:undefined;
 useEffect(()=>{
   setManualAsset(!!readerAsset);setAsset(readerAsset||available[0]?.id||'');
   setPage(readerAsset?initialSource?.page||1:1);clear();
 },[courseId,readerAsset,initialSource?.page]);
 useEffect(()=>{if(!readerAsset&&!manualAsset&&!active&&!current&&available[0])setAsset(available[0].id);},[assets]);
 useEffect(()=>{
   if(!initialId){setBusy(false);return}
   const c=new AbortController();
   setBusy(true);
   void request('workspace/activities/'+encodeURIComponent(initialId),{signal:c.signal})
     .then(a=>{if(!c.signal.aborted)reopen(a)})
     .catch(e=>{if(!c.signal.aborted)setError(e.message)})
     .finally(()=>{if(!c.signal.aborted)setBusy(false)});
   return ()=>c.abort();
 },[initialId,request]);
 useEffect(()=>{
   if(busy)return;
   const params=new URLSearchParams();
   if(active){
     resultPanel.current?.scrollIntoView({block:'start'});
     params.set('activity',active.id);
     if(active.source.course_id)params.set('course',active.source.course_id);
   }else{
     params.set('kind',kind);
     if(asset){params.set('asset',asset);params.set('page',String(page))}
     if(courseId)params.set('course',courseId);
   }
   history.replaceState(history.state,'','/tools?'+params);
 },[active?.id,busy,asset,page,courseId,kind]);
 async function run(f:()=>Promise<void>){
   if(busy)return;
   setBusy(true);setError('');setNotice('');
   try{await f();}catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 async function generate(recall=false){
   if(!current)return;
   await run(async()=>{
     const source={asset_id:asset,page:csv?1:page,course_id:courseId||undefined};
     const key=JSON.stringify({kind,source,recall});
     if(prepared.current?.key!==key)prepared.current={key,id:crypto.randomUUID()};
     const a=await request('workspace/activities',jsonBody({id:prepared.current.id,kind,source,recall}));
     prepared.current=null;setActive(a);onSaved();
   });
 }
 async function save(text?:string,edge_index?:number){
   if(!active)return;
   await run(async()=>{
     const name=active.source.course||active.source.name||active.source.attachment_name||'学习记录';
     const content=text||activityMarkdown(active);
     const key=JSON.stringify({activity:active.id,edge_index,content});
     if(prepared.current?.key!==key)prepared.current={key,id:crypto.randomUUID()};
     const n=await request('workspace/notes',jsonBody({
       id:prepared.current.id,title:((toolNames[active.kind]||'学习成果')+' · '+name).slice(0,200),
       content,edge_index,source:apiSource(active.source),activity_id:active.id,
     }));
     prepared.current=null;
     if(n.content!==content)throw Error('已保存的内容有变动，请在资料库核对。');
     onSaved();setNotice('已存入资料库');onOpen({...n.source,note_id:n.id});
   });
 }
 return <section className="desktop-page">
   <div className="desktop-page-heading">
     <div><h1>学习工具</h1><p>{localModel
       ? <span title={localModel}>本机 Qwen3 4B · 只读取文字内容。生成后可回到原页核对。</span>
       : '也可以在对话里直接说“考我这页”或“把这章整理成复习提纲”。'}</p></div>
     <select disabled={busy} aria-label="学习工具课程" value={courseId} onChange={e=>onCourse(e.target.value)}>
       <option value="">全部课程</option>{courses.map(c=><option key={c.id} value={c.id}>{c.name} · {c.term}</option>)}
     </select>
   </div>
   <div className="desktop-tools-source">
     <label>学习资料<select disabled={busy} aria-label="学习资料" value={selectedAsset}
       onChange={e=>{setManualAsset(true);setAsset(e.target.value);setPage(1);clear();}}>
       <option value="">选择课件或资料</option>{available.map(a=><option key={a.id} value={a.id}>{a.name}</option>)}
     </select></label>
     {csv?<a className="desktop-link" href={'/api/files/'+encodeURIComponent(asset)} download={current?.name}>下载原始数据 ↓</a>:<>
       <label>页码<input aria-label="学习资料页码" disabled={busy||!selectedAsset} type="number" min={1} value={page}
         onChange={e=>{setPage(Math.max(1,Math.floor(Number(e.target.value))));clear();}}/></label>
       <button disabled={busy||!selectedAsset} onClick={()=>onOpen({asset_id:asset,page,course_id:courseId||undefined,name:current?.name})}>打开资料</button>
     </>}
   </div>
   {error&&<p className="desktop-error" role="alert">{error}</p>}{notice&&<p role="status">{notice}</p>}
   {selectedAsset&&!csv&&<small className="desktop-muted">AI 生成时会将所选页的文字和个人校订提供给学习服务。</small>}
   <div className="desktop-tools-layout">
     <nav className="desktop-tool-list" aria-label="选择学习工具">
       {Object.entries(toolNames).map(([id,name])=><button key={id} aria-pressed={kind===id} disabled={busy} onClick={()=>selectKind(id)}>
         {name}<small>{descriptions[id]}</small></button>)}
       <button disabled={busy} aria-pressed={kind==='exam'} onClick={()=>selectKind('exam')}>限时自测<small>限时作答，交卷后看批改</small></button>
     </nav>
     <div className="desktop-tool-result" ref={resultPanel}>
       {kind==='exam'?<TimedExam request={request} onOpen={onOpen} onAsk={onReview} onPlan={onPlan}
         source={selectedAsset?{asset_id:asset,page,course_id:courseId||undefined}:courseId?{course_id:courseId}:undefined}/>:
       !active?<><h2>{toolNames[kind]}</h2>
         <p className="desktop-muted">{csv?'按原始行号检查数值、缺测和采样时间，不改动原文件。':
           kind==='lab'?'选择 CSV 数据表，或选取带有实验记录的课件页。':available.length?'选择资料与页码后开始。':'先上传或选择课程资料。'}</p>
         <div className="desktop-result-actions">
           <button className="desktop-primary" disabled={busy||!current} onClick={()=>void generate()}>{busy?'正在处理…':actions[kind]}</button>
           {kind==='quiz'&&<button className="desktop-outline" disabled={busy||!current} onClick={()=>void generate(true)}>原文自测</button>}
         </div>
         {kind==='quiz'&&<p className="desktop-muted">开始练习会用 AI 出题。原文自测只考本页语句顺序，不调用模型。</p>}
       </>:<>
         <h2>{toolNames[active.kind]}</h2>
         {active.kind==='lab'&&active.product.table&&!active.source.unavailable&&<OutcomeDraft key={active.id} activity={active} notes={notes} assets={assets} open={onOpen} refresh={onSaved}/>}
         <StudySheet key={active.id} item={active} open={onOpen} disabled={busy}
           changed={value=>{setActive(value);if(value.answer)onSaved();}}
           save={active.kind==='graph'?(text,s)=>void save(text,s.edge_index):undefined}
           ask={onAsk?(text,hint)=>onAsk(active.source,text,hint):undefined}/>
         {active.kind==='graph'&&<Connections current={active} activities={activities} courses={courses} open={onOpen}/>}
         <div className="desktop-result-actions">
           <button className="desktop-outline" disabled={busy||active.source.unavailable} onClick={()=>void save()}>保存到资料库</button>
           {current&&<button disabled={busy} onClick={()=>void generate(active.source.basis==='recall')}>重新生成</button>}
         </div>
       </>}
     </div>
   </div>
   {!!activities.length&&<details className="desktop-tool-history"><summary>最近的学习活动</summary>
     {activities.filter(a=>!courseId||a.source.course_id===courseId).slice(0,20).map(a=>
       <button key={a.id} disabled={busy} onClick={()=>reopen(a)}>
         {toolNames[a.kind]} · {a.source.course||a.source.name||a.source.attachment_name||a.source.note_title||'学习资料'}{a.source.page?' · 第 '+a.source.page+' 页':''}
       </button>)}
   </details>}
 </section>;
}
