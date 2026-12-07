import {useState,useRef,useEffect} from 'react';
import {CalmIcon} from './CalmIcon';
import ChatMarkdown from './ChatMarkdown';
import {agentCall,type MasteryCard,type MasteryGrade,type Question,type ResearchOutline,type Visualization} from './AgentClient';

export function NativeReport({conversation,message}:{conversation:string;message:string}){
 const [open,setOpen]=useState(false),[document,setDocument]=useState<unknown>(null),[error,setError]=useState('');
 const dialog=useRef<HTMLDialogElement>(null),frame=useRef<HTMLIFrameElement>(null);
 const route=`conversations/${conversation}/messages/${message}/report`;
 async function show(){try{setError('');setDocument(await agentCall(route));setOpen(true);}catch(e){setError((e as Error).message);}}
 useEffect(()=>{if(open)dialog.current?.showModal();else dialog.current?.close();},[open]);
 return <section className="agent-visual"><button type="button" className="agent-visual-open" onClick={()=>void show()}><CalmIcon name="book"/><span><strong>研究报告</strong><small>打开完整报告</small></span><span aria-hidden="true">↗</span></button>{error&&<p role="alert">{error}</p>}<dialog ref={dialog} className="agent-visual-dialog" onCancel={()=>setOpen(false)}><header><strong>研究报告</strong><a href={'/api/agent/'+route+'?download=true'} download>保存</a><button type="button" onClick={()=>setOpen(false)}>关闭</button></header>{open&&<iframe ref={frame} title="研究报告" src="/report/index.html" sandbox="allow-scripts allow-popups allow-popups-to-escape-sandbox" referrerPolicy="no-referrer" onLoad={()=>frame.current?.contentWindow?.postMessage({type:'alan-report',document},'*')}/>}</dialog></section>;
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

export function NativeVisualization({value,conversation,message,index}:{value:Visualization;conversation:string;message:string;index:number}){
  const [open,setOpen]=useState(false),dialog=useRef<HTMLDialogElement>(null);
  useEffect(()=>{if(open)dialog.current?.showModal();else dialog.current?.close();},[open]);
  if(!['html','svg'].includes(value.render_type))return <p>这项成果的预览格式尚未接入。</p>;
  const url=`/api/agent/conversations/${conversation}/messages/${message}/visualizations/${index}`;
  const title=value.presentation?.title||'交互式学习图';
  return <section className="agent-visual"><button type="button" className="agent-visual-open" aria-label="打开交互图" onClick={()=>setOpen(true)}><CalmIcon name="sparkles"/><span><strong>{title}</strong><small>打开交互图</small></span><span aria-hidden="true">↗</span></button><dialog ref={dialog} className="agent-visual-dialog" onCancel={()=>setOpen(false)}><header><strong>{title}</strong><a href={url+'?download=true'} download>保存</a><button type="button" onClick={()=>setOpen(false)}>关闭</button></header>{open&&<iframe title={title} src={url} sandbox="allow-scripts" referrerPolicy="no-referrer"/>}</dialog></section>;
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
