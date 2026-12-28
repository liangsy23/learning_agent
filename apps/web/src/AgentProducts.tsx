import {useState,useRef,useEffect} from 'react';
import {CalmIcon} from './CalmIcon';
import ChatMarkdown from './ChatMarkdown';
import {agentCall,type MasteryCard,type MasteryGrade,type Question,type ResearchOutline,type Visualization} from './AgentClient';
import type {StudySource} from './StudyWorkspace';
import {ReportFrame,ReportSharing} from './ReportSharing';

export function NativeReport({conversation,message,collect,navigation,origin,onSource}:{conversation:string;message:string;collect?:()=>void;
 navigation?:{id:string;show:(id:string)=>void;close:()=>void};origin?:StudySource;onSource?:(s:StudySource)=>void}){
 const [open,setOpen]=useState(false),[document,setDocument]=useState<unknown>(null),[error,setError]=useState('');
 const dialog=useRef<HTMLDialogElement>(null),[sharing,setSharing]=useState(false);
 const [fileId,setFileId]=useState(''),[revision,setRevision]=useState<{id:string;document:unknown}|null>(null);
 const [previewError,setPreviewError]=useState('');
 const route=`conversations/${conversation}/messages/${message}/report`;
 const visible=open&&(!navigation||navigation.id===message);
 function close(){if(navigation)navigation.close();else setOpen(false);}
 async function show(){
   setError('');setSharing(false);setFileId('');setDocument(null);
   // A slow response must not reopen a report after the student has left it.
   if(!visible){setOpen(true);navigation?.show(message);}
   try{setDocument(await agentCall(route));}catch(e){setError((e as Error).message);}
 }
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
 return <section className="agent-visual"><button type="button" className="agent-visual-open" onClick={()=>void show()}><CalmIcon name="book"/><span><strong>研究报告</strong><small>打开完整报告</small></span><span aria-hidden="true">↗</span></button>{collect&&<button type="button" className="desktop-save-answer" onClick={collect}>收进资料库</button>}
  <dialog ref={dialog} className="agent-visual-dialog" onCancel={e=>{e.preventDefault();close()}}><header><strong>研究报告</strong>
    {onSource&&origin&&(origin.asset_id||origin.note_id||origin.recording_id)&&!origin.unavailable&&
      <button type="button" onClick={()=>{if(!navigation)setOpen(false);onSource(origin)}}>查看原始依据</button>}<button type="button" aria-expanded={sharing} onClick={()=>{setSharing(!sharing);setFileId('')}}>分享</button><a href={fileId?'/api/files/'+encodeURIComponent(fileId):'/api/agent/'+route+'?download=true'} download>保存</a><button type="button" onClick={close}>返回对话</button></header>
   {open&&sharing&&<ReportSharing key={route} route={route} selected={fileId} onSelect={setFileId} previewReady={!!preview}/>}
   {open&&(error?<p role="alert">{error} <button type="button" onClick={()=>void show()}>重试</button></p>:preview?<ReportFrame key={fileId} document={preview}/>:<p role="status">{previewError||'正在打开所选版本…'}</p>)}</dialog></section>;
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

export function ResearchPlan({outline,disabled,onConfirm}:{outline:ResearchOutline;disabled:boolean;onConfirm:(items:ResearchOutline['sub_topics'])=>void}){
  const [items,setItems]=useState(outline.sub_topics),[editing,setEditing]=useState(false);
  return <section className="agent-research-plan"><strong>研究范围</strong><p>{outline.topic}</p>{editing?items.map((item,i)=><label key={i}>方向 {i+1}<input aria-label={'研究方向 '+(i+1)} value={item.title} onChange={e=>setItems(old=>old.map((v,n)=>n===i?{...v,title:e.target.value}:v))}/></label>):<ol>{items.map((item,i)=><li key={i}>{item.title}</li>)}</ol>}<div className="agent-card-actions"><button type="button" className="agent-card-submit" disabled={disabled||items.some(i=>!i.title.trim())} onClick={()=>onConfirm(items)}>开始研究</button><button type="button" className="plain" disabled={disabled} onClick={()=>setEditing(v=>!v)}>{editing?'收起编辑':'调整范围'}</button></div></section>;
}

export function NativeVisualization({value,conversation,message,index,collect}:{value:Visualization;conversation:string;message:string;index:number;collect?:()=>void}){
  const [open,setOpen]=useState(false),dialog=useRef<HTMLDialogElement>(null);
  useEffect(()=>{if(open)dialog.current?.showModal();else dialog.current?.close();},[open]);
  if(!['html','svg'].includes(value.render_type))return <p>这项成果的预览格式尚未接入。</p>;
  const url=`/api/agent/conversations/${conversation}/messages/${message}/visualizations/${index}`;
  const title=value.presentation?.title||'交互式学习图';
  return <section className="agent-visual"><button type="button" className="agent-visual-open" aria-label="打开交互图" onClick={()=>setOpen(true)}><CalmIcon name="sparkles"/><span><strong>{title}</strong><small>打开交互图</small></span><span aria-hidden="true">↗</span></button>{collect&&<button type="button" className="desktop-save-answer" onClick={collect}>收进资料库</button>}<dialog ref={dialog} className="agent-visual-dialog" onCancel={()=>setOpen(false)}><header><strong>{title}</strong><a href={url+'?download=true'} download>保存</a><button type="button" onClick={()=>setOpen(false)}>关闭</button></header>{open&&<iframe title={title} src={url} sandbox="allow-scripts" referrerPolicy="no-referrer"/>}</dialog></section>;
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
