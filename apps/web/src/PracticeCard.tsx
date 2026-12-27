import {useEffect, useRef, useState} from 'react';
import ChatMarkdown from './ChatMarkdown';
import {studyNoteTitle, type Activity, type ReflectionKind, type StudyDraft} from './desktopData';
import type {StudySource} from './StudyWorkspace';
import {AssistanceField} from './PersonalTeaching';
import type {Assistance} from './evidence';
import './PracticeCard.css';
import {QuizHelp} from './StudyControls';

export type StudyActions = {
  open:(source:StudySource)=>void;
  save?:(text:string, source:StudySource, title?:string)=>void;
  ask?:(text:string, study:Record<string, unknown>)=>void;
  changed?:(card:Activity)=>void;
  disabled?:boolean;
};
const blank:StudyDraft={choice:null,reason:'',skipped:false,revision:0};
const letter=(i:number)=>String.fromCharCode(65+i);

export function StudyLocation({source,open}:{source:StudySource;open:StudyActions['open']}) {
  if(source.unavailable)return <small>原资料已移除</small>;
  if(source.attachment_id)return <a className="study-attachment" href={'/api/files/'+encodeURIComponent(source.attachment_id)}
    download={source.attachment_name||'原附件'}>下载 {source.attachment_name||'原附件'} ↓</a>;
  if(!(source.asset_id||source.note_id||source.recording_id))return null;
  const text=source.asset_id?(source.name||'原资料')+(source.page?' · 第 '+source.page+' 页':'')
    :source.note_id?(source.note_title||'原笔记'):'课堂片段';
  return <button type="button" className="study-location" title={text} onClick={()=>open(source.asset_id?{...source,note_id:undefined}:source)}>
    <span>{source.ocr?"扫描识别 · ":""}{text}</span><span aria-hidden="true">↗</span></button>;
}

export async function studyCall(id:string, action?:'draft'|'answer'|'reply'|'recall'|'reflection'|'reveal'|'coaching', body?:unknown):Promise<Activity> {
  const response=await fetch('/api/workspace/activities/'+encodeURIComponent(id)+(action?'/'+action:''), {
    method:action?'POST':'GET', headers:{'Content-Type':'application/json','X-Learning-Client':'1'},
    body:action?JSON.stringify(body):undefined, keepalive:!!action, signal:AbortSignal.timeout(action==='reply'||action==='coaching'?90000:15000),
  });
  if(!response.ok){
    const error=await response.json().catch(()=>({}));
    throw new Error(typeof error.detail==='string'?error.detail:'暂时没有收到回执');
  }
  return response.json();
}

function different(a:StudyDraft,b:StudyDraft){
  return a.choice!==b.choice||a.reason!==b.reason||a.skipped!==b.skipped;
}

/** Serialize draft writes and final submission. A lost acknowledgement is reconciled by id. */
function useAttempt(item:Activity,changed?:StudyActions['changed']){
  const [card,setCard]=useState(item), [draft,setDraft]=useState(item.draft||blank);
  const [sync,setSync]=useState(''), [saving,setSaving]=useState(false);
  const [remote,setRemote]=useState<Activity|null>(null);
  const [previous,setPrevious]=useState<StudyDraft|null>(null);
  const [failedFlag,setFailedFlag]=useState<ReflectionKind|null>(null);
  const [error,setError]=useState('');
  const current=useRef(item), edit=useRef(item.draft||blank), dirty=useRef(false);
  const timer=useRef<number|undefined>(undefined), sending=useRef(false), conflict=useRef(false);
  const pending=useRef(Promise.resolve()), receipt=useRef(''), mounted=useRef(true);
  const onChange=useRef(changed);
  onChange.current=changed;
  const apply=(value:Activity, own=false)=>{
    if(current.current.answer&&!value.answer)return;
    if((value.reflection?.revision||0)<(current.current.reflection?.revision||0))return;
    const theirs=value.draft||blank;
    if(!value.answer&&theirs.revision<(current.current.draft?.revision||0))return;
    if(!own&&dirty.current&&!value.answer){
      if(theirs.revision>(current.current.draft?.revision||0)&&different(theirs,edit.current)){
        conflict.current=true;setRemote(value);setSync('');
      }
      return;
    }
    const newlyAnswered=!current.current.answer&&!!value.answer;
    const local=edit.current;
    if(mounted.current&&newlyAnswered&&(local.choice!==null||local.reason)&&
        (value.answer.choice!==local.choice||(value.answer.reason||'')!==local.reason)){
      // The accepted answer is authoritative. Preserve the other device's
      // local work in this view without posting it or storing it at logout.
      setPrevious(local);
    }
    current.current=value;
    if(value.answer||!own||!different(theirs,edit.current)){
      dirty.current=false;
      edit.current=theirs;
      if(mounted.current)setDraft(theirs);
    }
    if(mounted.current){
      setCard(value);setError('');setSync(value.answer?'':dirty.current?'保存中…':theirs.revision?'草稿已保存':'');
      if(value.answer||!dirty.current){setRemote(null);conflict.current=false;}
      if(own||newlyAnswered)onChange.current?.(value);
      if(own)window.dispatchEvent(new CustomEvent('alan-study-update',{detail:value}));
    }
  };
  const refresh=async()=>{
    if(sending.current||current.current.answer)return;
    try{const value=await studyCall(item.id);if(mounted.current&&!sending.current)apply(value);}
    catch{ /* Keep the local edit and expose errors on the next explicit save. */ }
  };
  function write(){
    window.clearTimeout(timer.current);
    if(!dirty.current||sending.current||conflict.current||current.current.answer)return;
    const snapshot=edit.current;
    pending.current=pending.current.then(async()=>{
      if(current.current.answer||conflict.current||!dirty.current||different(edit.current,snapshot))return;
      const before=current.current;
      try{
        const value=await studyCall(item.id,'draft',{...snapshot,version:item.product.version||1,revision:before.draft?.revision||0});
        apply(value,true);
      }catch{
        let latest:Activity|undefined;
        try{latest=await studyCall(item.id);}catch{}
        if(latest&&(latest.answer||!different(latest.draft||blank,snapshot)))apply(latest,true);
        else if(latest&&(latest.draft?.revision||0)>(before.draft?.revision||0))apply(latest);
        else if(mounted.current){setSync('');setError('草稿还没同步，请保持本页打开。');}
      }
    });
  }
  function update(changes:Partial<StudyDraft>, immediate=false){
    if(sending.current||current.current.answer||conflict.current)return;
    edit.current={...edit.current,...changes};
    receipt.current='';dirty.current=true;
    setDraft(edit.current);setError('');setSync('保存中…');
    window.clearTimeout(timer.current);
    if(immediate)write();
    else timer.current=window.setTimeout(write,450);
  }
  const [assistance,setAssistance]=useState<Assistance>("unknown");
  async function submit(){
    if(sending.current||edit.current.choice===null||current.current.answer||conflict.current)return;
    window.clearTimeout(timer.current);
    sending.current=true;setSaving(true);setError('');setSync('');
    const selected=edit.current;
    try{
      await pending.current;
      if(current.current.answer||conflict.current)return;
      const id=receipt.current||(receipt.current=crypto.randomUUID());
      const value=await studyCall(item.id,'answer',{choice:selected.choice,reason:selected.reason,assistance,
        version:item.product.version||1,revision:current.current.draft?.revision||0,submission_id:id});
      apply(value,true);
    }catch(e){
      let latest:Activity|undefined;
      try{latest=await studyCall(item.id);}catch{}
      if(latest?.answer)apply(latest,true);
      else{
        if(latest)apply(latest);
        setError(latest?'尚未提交。'+(e instanceof Error?e.message:'请重试。'):'未确认提交结果，重试时会核对同一份作答。');
      }
    }finally{sending.current=false;if(mounted.current)setSaving(false);}
  }
  async function reflect(kind:ReflectionKind){
    if(!current.current.answer||sending.current)return;
    sending.current=true;setSaving(true);setError('');setFailedFlag(null);
    const revision=current.current.reflection?.revision||0;
    try{
      apply(await studyCall(item.id,'reflection',{kind,revision}),true);
    }catch(e){
      try{
        const fresh=await studyCall(item.id);
        apply(fresh);
        if((fresh.reflection?.kind||'clear')===kind)return;
      }catch{
        if(mounted.current){setFailedFlag(kind);setError('说明还没同步，原答已保留。');}
        return;
      }
      if(mounted.current){
        const currentRevision=current.current.reflection?.revision||0;
        if(currentRevision===revision)setFailedFlag(kind);
        setError(currentRevision!==revision?'另一台设备已更正说明，已显示最新版本。':
          e instanceof Error?e.message:'说明暂未保存，请重试。');
      }
    }finally{sending.current=false;if(mounted.current)setSaving(false);}
  }
  function resolve(useMine:boolean){
    if(!remote)return;
    const local=edit.current;
    dirty.current=false;conflict.current=false;setRemote(null);apply(remote);
    if(useMine&&!remote.answer)update(local,true);
  }
  useEffect(()=>{apply(item);},[item]);
  useEffect(()=>{
    mounted.current=true;
    const visibility=()=>{if(document.hidden)write();else void refresh();};
    const online=()=>{if(dirty.current)write();else void refresh();};
    const fromPanel=(event:Event)=>{
      const next=(event as CustomEvent<Activity>).detail;
      if(next.id===item.id&&next!==current.current)apply(next);
    };
    window.addEventListener('alan-study-update',fromPanel);
    window.addEventListener('online',online);
    window.addEventListener('pagehide',write);
    document.addEventListener('visibilitychange',visibility);
    return()=>{
      mounted.current=false;
      window.removeEventListener('alan-study-update',fromPanel);
      window.removeEventListener('online',online);
      window.removeEventListener('pagehide',write);
      document.removeEventListener('visibilitychange',visibility);
      if(timer.current&&dirty.current)write();
    };
  },[item.id]);
  async function coach(){
    if(saving||!current.current.answer)return;
    setSaving(true);setError('');
    try{apply(await studyCall(item.id,'coaching',{}),true)}
    catch(e){if(mounted.current)setError((e as Error).message)}
    finally{if(mounted.current)setSaving(false)}
  }
  return {assistance,mark:(value:Assistance)=>{receipt.current="";setAssistance(value)},card,draft,update,coach,submit,write,sync,saving,remote,resolve,previous,error,reflect,failedFlag};
}

export function practiceNote(item:Activity){
  const p=item.product, a=item.answer;
  return [p.question,...p.options.map((s:string,i:number)=>letter(i)+'. '+s),
    a&&'我的选择为 '+letter(a.choice)+' · '+p.options[a.choice],
    a?.reason&&'当时的思路\n\n'+a.reason,
    a&&'正确选项为 '+letter(p.correct)+'\n\n'+p.explanation,
    p.coaching&&'思路分析\n\n'+p.coaching.feedback+'\n\n自检 · '+p.coaching.next_step,
    item.source.name&&item.source.name+(item.source.page?' · 第 '+item.source.page+' 页':'')].filter(Boolean).join('\n\n');
}

const reflectionText={clear:'补充说明',guess:'这次是蒙的',hint:'看过提示',disputed:'题目存疑'};

export function PracticeCard({item,open,ask,save,changed,disabled,step}:{item:Activity;step?:string}&StudyActions){
  const {assistance,mark,card,draft,update,coach,submit,write,sync,saving,error,remote,resolve,previous,reflect,failedFlag}=useAttempt(item,changed);
  const flag=card.reflection?.kind||'clear';
  const p=card.product, a=card.answer, choice=a?.choice??draft.choice;
  const blocked=saving||!!remote;
  const [reasonOpen,setReasonOpen]=useState(!!draft.reason);
  const feedback=useRef<HTMLDivElement>(null), wasSubmitted=useRef(!!a);
  useEffect(()=>{
    if(a&&!wasSubmitted.current){
      feedback.current?.focus({preventScroll:true});
      feedback.current?.scrollIntoView({block:'nearest'});
    }
    wasSubmitted.current=!!a;
  },[a]);
  return <section className="practice-card" aria-label={'单选练习'+(step||'')}>
    <div className="practice-heading">
      <span>单选{step?' · '+step:''}</span>
      <StudyLocation open={open} source={card.source}/>
    </div>
    <div className="practice-question"><ChatMarkdown text={p.question}/></div>
    {!step&&<QuizHelp key={card.id} card={card} draft={draft} blocked={blocked||!!disabled}/>}
    {draft.skipped&&!a?<div className="practice-footer">
      <span>已跳过，不计对错</span><button type="button" disabled={blocked} onClick={()=>update({skipped:false},true)}>继续作答</button>
    </div>:<>
      <div className="practice-choices" role="group" aria-label="选择一项">
        {p.options.map((s:string,i:number)=><button key={i} type="button" aria-pressed={choice===i}
          data-status={a&&p.correct===i?'right':a&&a.choice===i?'wrong':undefined}
          disabled={!!a||blocked} onClick={()=>update({choice:i},true)}>
          <span className="practice-letter">{letter(i)}</span>
          <ChatMarkdown text={s}/>
          {a&&(p.correct===i||a.choice===i)&&<small>{p.correct===i?'正确':'你选的'}</small>}
        </button>)}
      </div>
      {a?<div ref={feedback} tabIndex={-1} className="practice-review">
        <strong role="status">{a.correct?'答对了，选 '+letter(a.choice):'你选了 '+letter(a.choice)+'，这题选 '+letter(p.correct)}</strong>
        {a.reason&&<blockquote>{a.reason}</blockquote>}
        {previous&&<details className="practice-notice">
          <summary>查看这台设备上的未交草稿{previous.choice!==null?' · '+letter(previous.choice):''}</summary>
          <p>这份草稿没有提交，仅保留在当前页面。</p>
          {previous.reason&&<blockquote>{previous.reason}</blockquote>}
        </details>}
        <ChatMarkdown text={p.explanation}/>
        {card.source.basis!=='recall'&&flag!=='disputed'&&!card.source.unavailable&&!card.source.changed&&(p.coaching?
          <section className="study-tip" aria-label="思路分析">
            <strong>思路分析</strong><ChatMarkdown text={p.coaching.feedback}/>
            <strong>自检</strong><ChatMarkdown text={p.coaching.next_step}/>
          </section>:<button type="button" disabled={saving||disabled} onClick={()=>void coach()}>
            {saving?'处理中…':a.reason?'分析我的思路':'对照选项讲解'}
          </button>)}
        <details className="practice-reflection">
          <summary>{reflectionText[flag]}{flag==='clear'?'':' · 修改'}</summary>
          <div className="practice-footer">
            {(['guess','hint','disputed'] as const).map(key=><button type="button" key={key} aria-pressed={flag===key}
              disabled={saving||card.source.unavailable||card.source.changed} onClick={()=>void reflect(key)}>{reflectionText[key]}</button>)}
            {flag!=='clear'&&<button type="button" disabled={saving} onClick={()=>void reflect('clear')}>撤销说明</button>}
          </div>
          <small role="status">{saving?'正在同步…':flag==='disputed'?'已排除这道题的统计与复练，原答保留。':
            flag==='clear'?'按需补充，原答和批改结果都会保留。':'已记录，下次复习可以独立再试一次。'}</small>
        </details>
        <div className="practice-footer">
          {ask&&!card.source.unavailable&&!card.source.changed&&<button type="button" className="practice-primary" disabled={disabled} onClick={()=>ask('换个条件，再考我一道变式题',{activity_id:card.id})}>再练一道</button>}
          {save&&!card.source.unavailable&&<button type="button" onClick={()=>save(practiceNote(card),{...card.source,activity_id:card.id},studyNoteTitle(card))}>记入笔记</button>}
        </div>
      </div>:<>
        <AssistanceField value={assistance} change={mark} disabled={blocked}/>
        {(reasonOpen||draft.reason)?<label className="practice-reason">我的思路（选填）
          <textarea aria-label="我的思路" maxLength={2000} rows={2} value={draft.reason} autoFocus={!draft.reason&&reasonOpen}
            onBlur={write} placeholder="为什么选这一项？" disabled={blocked} onChange={e=>update({reason:e.target.value})}/>
        </label>:<button type="button" className="practice-reason-link" disabled={blocked} onClick={()=>setReasonOpen(true)}>＋ 写下思路</button>}
        <div className="practice-footer">
          <button className="practice-primary" type="button" disabled={choice===null||blocked} onClick={()=>void submit()}>
            {saving?'核对中…':choice===null?'提交答案':'提交 '+letter(choice)}</button>
          <button type="button" disabled={blocked} onClick={()=>update({skipped:true},true)}>先跳过</button>
          <small>{sync}</small>
        </div>
      </>}
    </>}
    {remote&&<div className="practice-notice" role="alert">
      另一台设备更新了草稿{remote.draft?.choice!=null?'，选了 '+letter(remote.draft.choice):''}。{remote.draft?.reason}
      <div className="practice-footer"><button type="button" onClick={()=>resolve(false)}>用同步草稿</button>
        <button type="button" onClick={()=>resolve(true)}>保留这份</button></div></div>}
    {error&&!remote&&<div className="practice-notice" role="alert">{error}
      {failedFlag?<button type="button" onClick={()=>void reflect(failedFlag)}>重试</button>:
        !a&&<button type="button" onClick={error.includes('提交')?()=>void submit():write}>重试</button>}</div>}
  </section>;
}
