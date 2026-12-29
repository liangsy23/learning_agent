import {useEffect, useRef, useState} from 'react';
import type {AgentMessage, ChatFile} from './AgentClient';
import type {Activity} from './desktopData';
import ChatMarkdown from './ChatMarkdown';
import {StudyLocation} from './PracticeCard';
import type {StudyActions} from './PracticeCard';
import {StudySheet} from './StudySheet';
import './StudyGuide.css';

type GuideActions = StudyActions & {ask: NonNullable<StudyActions['ask']>};
type Guide = NonNullable<AgentMessage['data']['study_guide']>;
const labels = {active:'', advanced:'已接着学', expired:'本轮已到期', closed:'本轮已结束'};

export function GuidedStep({guide, text, item, ...actions}: GuideActions & {
  guide: Guide; text: string; item: Activity;
}) {
  const [current, setCurrent] = useState(item);
  useEffect(() => {setCurrent(previous => {
    if (previous.id !== item.id) return item;
    if (item.kind === 'worked' && (previous.answer?.revision||0)>(item.answer?.revision||0)) return previous;
    if (item.kind !== 'quiz') return item;
    if (previous.answer && !item.answer) return previous;
    return !item.answer && (previous.draft?.revision || 0) > (item.draft?.revision || 0) ? previous : item;
  });}, [item]);
  const active = guide.status === 'active';
  const pending = item.kind === 'quiz' && !current.answer && !current.draft?.skipped;
  const reading = item.kind === 'worked' && (current.answer?.revealed||0) < current.product.steps.length;
  const unavailable = current.source.unavailable || current.source.changed;
  const submit = (action: string, prompt: string) =>
    actions.ask(prompt, {guide_run:guide.anchor, guide_action:action});
  return <section className="guide-step" aria-label={guide.course + '复习第' + guide.step + '步'}>
    <div className="guide-heading">
      <span>{guide.course}</span><span>第 {guide.step} 步</span>
      {guide.basis==='general' && <span>通用基础</span>}
      {!active && <span>{labels[guide.status]}</span>}
    </div>
    <div className="guide-intro">
      <ChatMarkdown text={guide.intro || text}/>
      {guide.support && <StudyLocation source={guide.support} open={actions.open}/>}
    </div>
    <StudySheet item={item} {...actions} changed={value => {
      setCurrent(value); actions.changed?.(value);
    }} ask={active && item.kind !== 'graph' ? prompt=>submit('test',prompt) : actions.ask}/>
    {active && <div className="guide-actions">
      {!pending && !reading && !unavailable && <button type="button" disabled={actions.disabled} className="guide-next"
        onClick={()=>submit('next',current.answer && item.kind === 'quiz' ? '按我的作答继续' : '接着上次复习')}>
        {current.answer && item.kind === 'quiz' ? '按作答继续' : '接着学'} <span aria-hidden="true">→</span>
      </button>}
      {!unavailable && (item.kind==='layers'||item.kind==='contrast') && <button type="button" disabled={actions.disabled}
        onClick={()=>submit('worked','来道例题')}>看一道例题</button>}
      {!unavailable && item.kind !== 'graph' && <button type="button" disabled={actions.disabled}
        onClick={()=>submit('explain','这一步换个角度讲，先不出新题')}>{pending ? '先讲一讲' : '换个角度讲'}</button>}
      <button type="button" className="guide-end" title="结束后会保留已有内容和作答" disabled={actions.disabled}
        onClick={()=>submit('close','结束这轮复习，保留记录')}>结束这轮</button>
    </div>}
  </section>;
}

export async function uploadChatFile(file:File,id:string,course?:string,signal?:AbortSignal) {
  if(file.size>64*1024*1024)throw new Error('文件上限为 64 MiB');
  const params=new URLSearchParams({name:file.name,upload_id:id});
  if(course)params.set('course_id',course);
  else params.set('suggest_course','true');
  const response=await fetch('/api/files?'+params,{
    method:'POST',body:file,signal,headers:{'X-Learning-Client':'1'},
  });
  if(!response.ok){
    const data=await response.json().catch(()=>({}));
    throw new Error(typeof data.detail==='string'?data.detail:'上传失败，请重试');
  }
  return await response.json() as ChatFile;
}

type FilePrompt = NonNullable<AgentMessage['data']['guide_material']>;
type GuidePick = {file: File; id: string};
type PickActions = Pick<GuideActions, 'ask'|'disabled'> & {uploaded?:()=>void};

function GuideUpload({prompt,ask,disabled,uploaded}: PickActions & {prompt: FilePrompt}) {
  const input = useRef<HTMLInputElement>(null);
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState('');
  const [attempt,setAttempt] = useState<GuidePick>();
  const [saved,setSaved] = useState<string>();
  const current = useRef<PickActions>({ask,disabled});
  const visible = useRef(false);
  useEffect(()=>{current.current={ask,disabled,uploaded};},[ask,disabled,uploaded]);
  useEffect(()=>{visible.current=true;return ()=>{visible.current=false;};},[]);
  const resume = (id?:string) => current.current.ask('按《'+prompt.course+'》的课件继续复习', {
    guide_action:'material',guide_run:prompt.anchor,...(id?{guide_asset:id}:{}),
  });
  async function upload(pick:GuidePick) {
    setBusy(true); setError(''); setAttempt(pick); setSaved(undefined);
    try {
      const file=await uploadChatFile(pick.file,pick.id,prompt.course_id);
      if (!visible.current) return;
      setSaved(file.id); setAttempt(undefined);
      current.current.uploaded?.();
      if (!current.current.disabled) resume(file.id);
    } catch(e) {
      if (visible.current) setError(e instanceof Error?e.message:'上传失败，请重试');
    } finally {
      if (visible.current) setBusy(false);
    }
  }
  const check = saved || prompt.status==='pending' || prompt.status==='ready';
  return <div className="guide-upload">
    <input hidden type="file" aria-label="选择课件" ref={input} disabled={busy||disabled}
      onChange={e=>{
        const file=e.currentTarget.files?.[0];
        e.currentTarget.value='';
        if (file) void upload({file,id:crypto.randomUUID()});
      }}/>
    <div className="guide-actions">
      <button type="button" className={check?'':'guide-next'} disabled={disabled||busy} onClick={()=>input.current?.click()}>
        {busy?'正在上传课件…':check||error?'换一份课件':'上传课件并继续'}
      </button>
      {error && attempt ? <button type="button" disabled={disabled||busy} onClick={()=>void upload(attempt)}>重试上传</button>
        : <button type="button" className={check?'guide-next':''} disabled={disabled||busy} onClick={()=>resume(saved)}>
          {check?'继续复习':'已传到课程，继续'}
        </button>}
    </div>
    {error && <div role="alert">{error}</div>}
  </div>;
}

export function GuideChoices({data,ask,disabled,uploaded}: GuideActions & PickActions & {data:AgentMessage['data']}) {
  if (data.guide_material) return <GuideUpload key={data.guide_material.anchor}
    prompt={data.guide_material} ask={ask} disabled={disabled} uploaded={uploaded}/>;
  if (data.guide_retry) return <>
    {data.guide_recall && <div className="guide-recall">
      <span>先回想原图这条关系 · 不计分</span>
      <p>{data.guide_recall.start}　→　{data.guide_recall.relation}　→　？</p>
      <details key={data.guide_retry}>
        <summary><span>揭开结果</span><span>重新遮住</span></summary>
        <strong>{data.guide_recall.end}</strong>
      </details>
    </div>}
    <div className="guide-actions">
      <button type="button" className={data.guide_recall?'':'guide-next'} disabled={disabled}
        onClick={()=>ask('只重试刚才这一步',{guide_action:'retry',guide_run:data.guide_retry})}>只重试这一步</button>
    </div>
  </>;
  if (!data.guide_options?.length) return null;
  return <div className="guide-choices">
    {data.guide_options.map(o=><button type="button" key={o.anchor} disabled={disabled}
      onClick={()=>ask('接着复习' + o.course,{guide_action:'next',guide_run:o.anchor})}>
      <b>{o.course} · 第 {o.step} 步</b><span>{o.goal}</span>
    </button>)}
  </div>;
}
