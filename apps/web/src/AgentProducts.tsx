import {useState,useRef,useEffect} from 'react';
import instrumentation from '../../../shared/diagram.js?raw';
import './diagram.css';
import {CalmIcon} from './CalmIcon';
import ChatMarkdown from './ChatMarkdown';
import {agentCall,type MasteryCard,type MasteryGrade,type Question,type ResearchOutline,type Visualization} from './AgentClient';
import type {StudySource} from './StudyWorkspace';
import {WaveEntry,waveTerms} from './WorkspaceMethods';
import {ReportFrame,ReportSharing} from './ReportSharing';

export function NativeReport({conversation,message,collect,navigation,origin,onSource,revise,fromFollow=false}:{fromFollow?:boolean;revise?:(scope:string)=>void;conversation:string;message:string;collect?:()=>void;
 navigation?:{id:string;show:(id:string)=>void;close:()=>void};origin?:StudySource;onSource?:(s:StudySource)=>void}){
 const [open,setOpen]=useState(false),[document,setDocument]=useState<unknown>(null),[error,setError]=useState('');
 const dialog=useRef<HTMLDialogElement>(null),[sharing,setSharing]=useState(false);
 const [fileId,setFileId]=useState(''),[revision,setRevision]=useState<{id:string;document:unknown}|null>(null);
 const [previewError,setPreviewError]=useState('');
 const [plot,plotting]=useState(false),[editing,edit]=useState(false),[scope,change]=useState('');
 const route=`conversations/${conversation}/messages/${message}/report`;
 const visible=open&&(!navigation||navigation.id===message);
 function close(){if(navigation)navigation.close();else setOpen(false);}
 async function show(){
   setError('');setSharing(false);setFileId('');setDocument(null);
   // A slow response must not reopen a report after the student has left it.
   if(!visible){setOpen(true);navigation?.show(message);}
   try{setDocument(await agentCall(route));}catch(e){setError((e as Error).message);}
 }
 useEffect(()=>{if(navigation?.id===message&&!open){setOpen(true);void agentCall(route).then(setDocument).catch(e=>setError(e.message))}},[navigation?.id,message]);
 useEffect(()=>{if(visible)dialog.current?.showModal();else dialog.current?.close();},[visible]);
 useEffect(()=>{
   setPreviewError('');
   if(!open||!fileId)return;
   const controller=new AbortController();
   agentCall(route+'/versions/'+encodeURIComponent(fileId),{},controller.signal)
     .then(doc=>{if(!controller.signal.aborted)setRevision({id:fileId,document:doc})})
     .catch(e=>{if(!controller.signal.aborted)setPreviewError((e as Error).message)});
   return()=>controller.abort();
 },[route,fileId,open]);
 const preview=fileId?(revision?.id===fileId?revision.document:null):document;
 const content=(preview as {markdown?:string})?.markdown||'';
 return <section className="agent-visual" style={fromFollow?{display:'contents'}:undefined}>{!fromFollow&&<button type="button" className="agent-visual-open" onClick={()=>void show()}><CalmIcon name="book"/><span><strong>研究报告</strong><small>打开完整报告</small></span><span aria-hidden="true">↗</span></button>}{collect&&<button type="button" className="desktop-save-answer" onClick={collect}>收进资料库</button>}
  <dialog ref={dialog} className="agent-visual-dialog" onCancel={e=>{e.preventDefault();close()}}><header><strong>研究报告</strong>
    {onSource&&origin&&(origin.asset_id||origin.note_id||origin.recording_id)&&!origin.unavailable&&
      <button type="button" onClick={()=>{if(!navigation)setOpen(false);onSource(origin)}}>查看原始依据</button>}<button type="button" aria-expanded={sharing} onClick={()=>{setSharing(!sharing);setFileId('')}}>分享</button><a href={fileId?'/api/files/'+encodeURIComponent(fileId):'/api/agent/'+route+'?download=true'} download>保存</a><button type="button" onClick={close}>{fromFollow?'返回跟进':'返回对话'}</button></header>
   {open&&<div className="report-trials">
    {Object.keys(waveTerms(content)).length>0&&<button onClick={()=>plotting(!plot)}>{plot?'返回报告':'用报告参数开波形'}</button>}
    {revise&&<button onClick={()=>edit(!editing)}>调整研究范围</button>}
    {editing&&<div><input value={scope} onChange={e=>change(e.target.value)} placeholder="写下要补充的方向" maxLength={2000}/>
     <button type="button" onClick={()=>edit(false)}>取消</button>
     <button type="button" disabled={!scope.trim()} onClick={()=>{edit(false);close();revise?.(scope)}}>按新范围另做一份</button></div>}
    {plot&&<WaveEntry title="报告中的反射参数" text={content} storageKey={'report.wave:'+conversation+':'+message}/>}
   </div>}
   {open&&sharing&&<ReportSharing key={route} route={route} selected={fileId} onSelect={setFileId} previewReady={!!preview}/>}
   {open&&(error?<p role="alert">{error} <button type="button" onClick={()=>void show()}>重试</button></p>:preview?<ReportFrame key={fileId} document={preview} onSource={onSource?src=>{if(!navigation)setOpen(false);onSource(src)}:undefined}/>:<p role="status">{previewError||'正在打开所选版本…'}</p>)}</dialog></section>;
}

export function Clarification({questions,disabled,onReply}:{questions:Question[];disabled:boolean;onReply:(text:string,answers:{questionId:string;text:string}[])=>void}){
  const [values,setValues]=useState<Record<string,string[]>>({}), [free,setFree]=useState<Record<string,string>>({});
  return <div className="agent-questions">{questions.map(q=><fieldset key={q.id} disabled={disabled}>
    <legend>{q.prompt}</legend><div className="agent-options">{q.options?.map(option=><button type="button" key={option.label} aria-pressed={values[q.id]?.includes(option.label)||false} onClick={()=>setValues(old=>({...old,[q.id]:q.multi_select?(old[q.id]?.includes(option.label)?old[q.id].filter(v=>v!==option.label):[...(old[q.id]||[]),option.label]):[option.label]}))}>{option.label}</button>)}</div>
    <input aria-label={q.header||q.prompt} placeholder="也可以直接写…" value={free[q.id]||''} onChange={e=>setFree(old=>({...old,[q.id]:e.target.value}))}/>
  </fieldset>)}<button type="button" className="agent-card-submit" disabled={disabled||questions.some(q=>!free[q.id]?.trim()&&!values[q.id]?.length)} onClick={()=>{
    const answers=questions.map(q=>({questionId:q.id,text:[...(values[q.id]||[]),free[q.id]?.trim()].filter(Boolean).join('；')}));
    onReply(answers.map((a,i)=>`${questions[i].header||questions[i].prompt}：${a.text}`).join('\n'),answers);
  }}>继续</button><small>也可以在下方直接回复。</small></div>;
}

export function Progress({value}:{value?:import('./AgentClient').ResearchProgress}){
 if(!value)return null;
 if(value.semester)return <details className="research-progress"><summary>{value.status||'查找课程资料'}</summary>
   <ProgressDetails value={value}/>
 </details>
 return <details className="research-progress"><summary>材料与进度 · {value.tools.length} 条工具记录</summary>
  <ProgressDetails value={value}/>
 </details>
}
export function ProgressDetails({value}:{value:import('./AgentClient').ResearchProgress}){
 if(value.semester)return <><strong>{value.title}</strong>{value.materials?.map((line,i)=><p key={i}>{line}</p>)}<p>离开后可在「跟进」查看。</p></>
 return <>
  <p>{value.scope==='course'?'只用本课资料':'允许扩展联网'} · {value.stage}</p>
  <p>{value.materials?.join('、')||'未附课程材料'}</p>
  <p>检索与核验按工具记录展示。{value.effort==='high'?'模型请求高推理':'模型沿用服务配置'}，各阶段实际采用档位未回传。</p>
  {value.tools?.map((item,i)=><p key={i}>{item.host||item.name} · {item.status}</p>)}
 </>
}
export function ResearchPlan({outline,disabled,onConfirm}:{outline:ResearchOutline;disabled:boolean;onConfirm:(items:ResearchOutline['sub_topics'],scope:string)=>void}){
  const [scope,choose]=useState(outline.progress?.scope||'web');
  const [items,setItems]=useState(outline.sub_topics),[editing,setEditing]=useState(false);
  return <section className="agent-research-plan"><strong>研究范围</strong><p>{outline.topic}</p>
   <p>已选材料 · {outline.progress?.materials?.join('、')||'未附课程材料'}</p>
   <label>检索范围<select value={scope} onChange={e=>choose(e.target.value as 'web'|'course')}>
    <option value="course">只用本课资料</option><option value="web">扩展联网检索</option></select></label>
   <Progress value={outline.progress}/>{editing?items.map((item,i)=><label key={i}>方向 {i+1}<input aria-label={'研究方向 '+(i+1)} value={item.title} onChange={e=>setItems(old=>old.map((v,n)=>n===i?{...v,title:e.target.value}:v))}/></label>):<ol>{items.map((item,i)=><li key={i}>{item.title}</li>)}</ol>}<div className="agent-card-actions"><button type="button" className="agent-card-submit" disabled={disabled||items.some(i=>!i.title.trim())} onClick={()=>onConfirm(items,scope)}>开始研究</button><button type="button" className="plain" disabled={disabled} onClick={()=>setEditing(v=>!v)}>{editing?'收起编辑':'调整范围'}</button></div></section>;
}

type DiagramSnapshot={values:string[][];version:number;hit?:number[]};
const recentDiagrams=new Map<string,DiagramSnapshot>();
function observed(data:DiagramSnapshot){
  if(!data||!Array.isArray(data.values)||data.values.length>12)return '';
  return data.values.flatMap(row=>{
    if(!Array.isArray(row)||row.length!==3||!row.every(v=>typeof v==='string'&&v.length<=24))return [];
    const [name,raw,shown]=row;
    if(!/^[a-zA-Z0-9\u3400-\u9fffα-ωΩλ]{1,14}$/.test(name)||!Number.isFinite(+raw)||!/^[-+\d. ]{1,12}[a-zA-ZΩ°%]{0,6}$/.test(shown))return [];
    return [name+' '+shown];
  }).join(' · ');
}
export function NativeVisualization({value,conversation,message,index,collect,onObserve}:{value:Visualization;conversation:string;message:string;index:number;collect?:()=>void;onObserve?:(summary:string)=>void}){
  const [open,setOpen]=useState(false),dialog=useRef<HTMLDialogElement>(null),frame=useRef<HTMLIFrameElement>(null);
  const url=`/api/agent/conversations/${conversation}/messages/${message}/visualizations/${index}`;
  const kind=value.render_type==='svg'?'静态示意图':'交互图';
  const title=value.presentation?.title||kind;
  const observer=useRef(onObserve);observer.current=onObserve;
  useEffect(()=>{
    function receive(e:MessageEvent){
      if(!frame.current||e.source!==frame.current.contentWindow)return;
      const data=e.data?.alanDiagram as DiagramSnapshot;
      const summary=observed(data);
      if(!summary)return;
      const hit=Array.isArray(data.hit)&&data.hit.length===3&&data.hit.every(Number.isFinite)?data.hit.slice():undefined;
      recentDiagrams.set(url,{values:data.values.map(row=>Array.isArray(row)?row.slice(0,3).map(v=>String(v).slice(0,24)):[]),hit,version:0});
      if(recentDiagrams.size>32)recentDiagrams.delete(recentDiagrams.keys().next().value!);
      observer.current?.(summary);
    }
    window.addEventListener('message',receive);
    return ()=>window.removeEventListener('message',receive);
  },[url]);
  if(!['html','svg'].includes(value.render_type))return <p>这项成果的预览格式尚未接入。</p>;
  const data=value.payload?.data;
  const markup=typeof data==='string'?`<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; base-uri 'none'; form-action 'none'"><meta name="viewport" content="width=device-width,initial-scale=1">${data}<script>${instrumentation}</script>`:undefined;
  // One browsing context for both sizes, including canvas-only interactions.
  return <section className="alan-diagram">
    <dialog className="diagram-surface" ref={dialog} aria-label={title} onClose={()=>setOpen(false)}>
      <div className="diagram-tools">
        <button type="button" aria-label={open?'关闭':'打开'+kind} onClick={()=>{
          if(open)dialog.current?.close();else{dialog.current?.showModal();setOpen(true)}
        }}>{open?'收起':'放大查看'}</button>
        {collect&&<button type="button" onClick={()=>{dialog.current?.close();collect()}}>收进资料库</button>}
        {open&&<a href={url+'?download=true'} download>下载</a>}
      </div>
      <iframe loading="lazy" ref={frame} title={title} srcDoc={markup} src={markup?undefined:url} sandbox="allow-scripts" referrerPolicy="no-referrer"
        onLoad={()=>{const data=recentDiagrams.get(url);if(data)frame.current?.contentWindow?.postMessage({alanRestore:data},'*')}}/>
    </dialog>
  </section>;
}

export function MasteryQuestion({card,grade,disabled,answered,onAnswer,onSkip}:{card:MasteryCard;grade?:MasteryGrade;disabled:boolean;answered:boolean;onAnswer:(text:string,answers?:Record<string,string>)=>void;onSkip:()=>void}){
  const [answer,setAnswer]=useState(''),[group,setGroup]=useState<Record<string,string>>({});
  const closed=answered||!!grade&&grade.final!==false,parts=card.questions?.length?card.questions:[card];
  return <section className="agent-mastery" aria-label="学习题卡">
    {card.objective?.name&&<small>{card.objective.name}</small>}
    {card.questions?.length&&<ChatMarkdown text={card.prompt}/>}
    {parts.map(q=><div key={q.question_id}><ChatMarkdown text={q.prompt}/>
      <div className="agent-options">{q.options?.map(option=><button type="button" key={option.label} disabled={disabled||closed} aria-pressed={(card.questions?.length?group[q.question_id]:answer)===option.label} onClick={()=>card.questions?.length?setGroup(old=>({...old,[q.question_id]:option.label})):setAnswer(option.label)}><b>{option.label}</b><ChatMarkdown text={option.body}/></button>)}</div>
      {!closed&&<textarea rows={2} aria-label={parts.length===1?'题目作答':'作答：'+q.prompt} placeholder="写下答案或思路，不确定也可以说…" disabled={disabled} value={card.questions?.length?group[q.question_id]||'':answer} onChange={e=>card.questions?.length?setGroup(old=>({...old,[q.question_id]:e.target.value})):setAnswer(e.target.value)}/>}</div>)}
    {grade&&<div className="agent-grade" role="status"><strong>{grade.final===false?'还需要补充':grade.is_correct===true?'回答正确':grade.is_correct===false?'再看一下这一步':'本题反馈'}</strong>
      {(grade.feedback||grade.explanation)&&<ChatMarkdown text={grade.feedback||grade.explanation||''}/>}
      {grade.correct_body&&<ChatMarkdown text={`参考答案：${grade.correct_label||''} ${grade.correct_body}`}/>}</div>}
    {!closed&&<div className="agent-card-actions"><button type="button" className="agent-card-submit" disabled={disabled||(card.questions?.length?parts.some(q=>!group[q.question_id]?.trim()):!answer.trim())} onClick={()=>onAnswer(card.questions?.length?parts.map(q=>group[q.question_id]).join('\n'):answer,card.questions?.length?group:undefined)}>提交答案</button><button type="button" className="plain" disabled={disabled} onClick={onSkip}>跳过这题</button></div>}
    {closed&&!grade&&<small>本题已处理</small>}
  </section>;
}
