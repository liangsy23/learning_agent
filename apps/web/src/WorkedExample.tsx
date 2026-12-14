import {useState} from 'react';
import type {Activity} from './desktopData';
import ChatMarkdown from './ChatMarkdown';
import {studyCall} from './PracticeCard';
import './WorkedExample.css';

type Step = {question:string; hint:string; result:string; reason:string};

export function WorkedExample({item,changed}:{item:Activity;changed:(value:Activity)=>void}){
  const steps = item.product.steps as Step[];
  const [expanded,setExpanded] = useState(false);
  const [hint,setHint] = useState(-1);
  const [opened,setOpened] = useState(0);
  const [saving,setSaving] = useState(false);
  const [unsaved,setUnsaved] = useState(false);
  const count = Math.max(opened,item.answer?.revealed||0);
  const next = steps[count];
  async function show(value:number,all=false){
    if(saving)return;
    setOpened(value);
    if(all)setExpanded(true);
    setSaving(true);
    setUnsaved(false);
    try{changed(await studyCall(item.id,'reveal',{count:value}));}
    catch{setUnsaved(true);}
    finally{setSaving(false);}
  }
  return <div className="worked-example">
    <div className="worked-problem"><ChatMarkdown text={item.product.problem}/></div>
    <div className="worked-progress">
      <span>{count===steps.length?'已展开全部步骤':'想一想第 '+(count+1)+' 步'} · 共 {steps.length} 步</span>
      {next && <button type="button" disabled={saving} onClick={()=>void show(steps.length,true)}>展开全部</button>}
      {!next && steps.length>1 && <button type="button" onClick={()=>setExpanded(!expanded)}>{expanded?'收起前几步':'回看全过程'}</button>}
    </div>
    {steps.slice(0,count).map((step,i)=><details className="worked-result" key={i} open={expanded||i===count-1}>
      <summary><span>{i+1}</span><ChatMarkdown text={step.question}/></summary>
      <ChatMarkdown text={step.result}/>
      <div className="worked-reason"><ChatMarkdown text={step.reason}/></div>
    </details>)}
    {next?<div className="worked-current" aria-live="polite">
      <ChatMarkdown text={next.question}/>
      {next.hint && hint===count && <div className="worked-tip"><ChatMarkdown text={next.hint}/></div>}
      <div className="practice-footer">
        <button type="button" disabled={saving} className="practice-primary" onClick={()=>void show(count+1)}>看这一步</button>
        {next.hint && <button type="button" aria-expanded={hint===count} onClick={()=>setHint(hint===count?-1:count)}>
          {hint===count?'收起提示':'先看提示'}
        </button>}
      </div>
    </div>:<div className="worked-check" aria-live="polite">
      <strong>怎么检验</strong><ChatMarkdown text={item.product.check}/>
    </div>}
    {unsaved&&count>(item.answer?.revealed||0)&&<div role="alert" className="worked-alert">
      这里已经展开，进度还没有同步。<button type="button" onClick={()=>void show(count)}>重试同步</button>
    </div>}
  </div>;
}
