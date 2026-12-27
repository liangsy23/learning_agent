import {useEffect,useLayoutEffect,useRef,useState} from 'react';
import {type Api,jsonBody} from './CalmApp';
import {InkEquation,InkSteps,type InkStep} from './InkMath';
import type {Review} from './InkReview';
import {formatPaddedClock} from './RichContent';
import './InkSolve.css';

type Choice={id:string;name:string};
type Source={
  id:string;kind:'book'|'slides'|'material'|'recording';title:string;quote:string;
  asset?:string;page?:number;recording?:string;start_ms?:number;end_ms?:number;
};
type Query={transcript:string;asset?:string;page?:number;course_id?:string;keyword?:string};
type Preview={
  courses:Choice[];course:Choice|null;books?:Choice[];locked:boolean;terms:string[];sources:Source[];
  progress:string[];token:string;provider:{model:string;local:boolean}|null;review:Review;
};
type Answer={
  mode:'grounded'|'general'|'insufficient';model:string;notice:string;focus_line:number|null;
  steps:(InkStep&{refs:string[]})[];
};
type Props=Pick<Query,'transcript'|'asset'|'page'>&{request:Api;onCheck:(value:Review)=>void;onSuggest:(line:number|null)=>void};

const endpoint='workspace/ink-solve';
const typeLabels={book:'教材',slides:'课件',material:'资料',recording:'课堂'};
const validId=(id?:string):id is string=>!!id&&/^[a-zA-Z0-9_-]{1,128}$/.test(id);

// Link only to the learning workspace. Neither model output nor snippets supply URLs.
function Reference({preview,index}:{preview:Preview;index:number}){
  const source=preview.sources[index];
  const query=new URLSearchParams();
  let where='';
  if(source.kind==='recording'){
    const ms=source.start_ms;
    if(validId(source.recording)&&ms!==undefined&&Number.isSafeInteger(ms)&&ms>=0){
      query.set('recording',source.recording);query.set('start',String(ms));
      where='回听 '+formatPaddedClock(ms);
    }
  }else if(validId(source.asset)&&source.page&&Number.isSafeInteger(source.page)&&source.page>0){
    query.set('asset',source.asset);query.set('page',String(source.page));
    where='第 '+source.page+' 页';
  }
  const label='['+(index+1)+'] '+typeLabels[source.kind]+' · '+source.title;
  if(!where)return <span>{label}</span>;
  if(validId(preview.course?.id))query.set('course',preview.course.id);
  return <a href={'/workspace?'+query} target="_blank" rel="noopener noreferrer" title="在新标签页打开原文或录音">
    {label} · {where}
  </a>;
}

function Sources({preview}:{preview:Preview}){
  const {sources,terms,progress}=preview;
  return <>
    {terms.length>0&&<small>检索词 · {terms.join('、')}</small>}
    {sources.length?<ol className="is-sources" aria-label="课程依据">
      {sources.map((source,index)=><li key={source.id}>
        <Reference preview={preview} index={index}/>
        <blockquote>{source.quote}</blockquote>
      </li>)}
    </ol>:<p className="is-missing">未找到可引用的教材或课堂片段。可调整课程或关键词重新查找。</p>}
    {progress.length>0?<div className="is-progress">
      <strong>学习进度</strong>
      {progress.map((line,i)=><p key={i}>{line}</p>)}
    </div>:<small>暂无可用的学习进度。</small>}
  </>;
}

function Explanation({answer,preview,transcript}:{answer:Answer;preview:Preview;transcript:string}){
  const {steps,mode,notice,model,focus_line:focus}=answer;
  const checked=preview.review.status!=='uncertain';
  const line=focus&&Number.isSafeInteger(focus)?transcript.split('\n').filter(s=>s.trim())[focus-1]:null;
  function references(index:number){
    if(mode!=='grounded')return null;
    const refs=new Set(steps[index].refs);
    // An unknown reference must not turn into a guessed page or a model-provided link.
    const indices=preview.sources.flatMap((s,i)=>refs.has(s.id)?[i]:[]);
    return indices.length?<div className="is-refs">
      {indices.map(i=><Reference key={i} index={i} preview={preview}/>)}
    </div>:checked?null:<small>模型推导</small>;
  }
  return <div className="is-answer ink-explain">
    <strong>{mode==='general'?'通用知识讲解 · 未引用课程资料':mode==='grounded'?'结合课程资料的讲解':'依据不足，暂不能解答'}</strong>
    <small>{model}</small>
    {notice&&<p>{notice}</p>}
    {mode!=='insufficient'&&<>
      {line&&focus!==null&&(checked?<div className="is-focus ink-written">
        <span>验算提示 · 第 {focus} 行</span>
        <InkEquation text={line} tex={preview.review.rows[focus-1]?.tex}/>
      </div>:<p className="is-focus">模型建议关注第 {focus} 行（供参考）<br/>{line}</p>)}
      <InkSteps steps={steps} references={references}/>
    </>}
  </div>;
}

export function InkSolve({transcript,asset,page,request,onCheck,onSuggest}:Props){
  const panel=useRef<HTMLElement>(null);
  const active=useRef<AbortController|null>(null);
  const [busy,setBusy]=useState<'search'|'solve'|null>('search');
  const [error,fail]=useState('');
  const [keyword,setKeyword]=useState('');
  const [catalog,setCatalog]=useState<{courses:Choice[];books:Choice[];locked:boolean;id:string;book:string}>({
    courses:[],books:[],locked:false,id:'',book:'',
  });
  const [session,setSession]=useState<{query:Query;preview:Preview}>();
  const [answer,setAnswer]=useState<Answer>();
  const preview=session?.preview;
  const grounded=!!preview?.sources.length;

  // The model can point to a line, but cannot create a verified issue or a practice record.
  useLayoutEffect(()=>{
    const focus=answer?.focus_line;
    if(!focus||answer.mode==='insufficient'||preview?.review.status!=='uncertain')return;
    onSuggest(focus);
    return ()=>onSuggest(null);
  },[answer,preview,onSuggest]);

  function cancel(){
    active.current?.abort();active.current=null;
    setAnswer(undefined);setSession(undefined);setBusy(null);fail('');
  }
  function finish(controller:AbortController){
    if(active.current!==controller)return;
    active.current=null;setBusy(null);
  }
  async function lookup(id:string,book=catalog.book){
    cancel();
    const lines=transcript.split('\n').map(s=>s.trim()).filter(Boolean);
    if(!lines.length||lines.length>32||lines.some(s=>s.length>160)){
      fail('请分行输入题目和作答，每行最多 160 字，最多 32 行。');return;
    }
    const query:Query={transcript,asset:asset||book||undefined,page:asset?page:undefined,
      course_id:catalog.locked?undefined:id||undefined,keyword:keyword.trim()||undefined};
    const controller=new AbortController();
    active.current=controller;setBusy('search');
    try{
      const data:Preview=await request(endpoint+'/preview',{
        ...jsonBody(query),signal:controller.signal,cache:'no-store',
      });
      if(controller.signal.aborted)return;
      const books=data.books??[];
      // Keep the selection visible and removable if it falls outside the refreshed list.
      const selected=catalog.books.find(b=>b.id===book);
      setCatalog({courses:data.courses,locked:data.locked,id:data.course?.id||'',book,
        books:selected&&!books.some(b=>b.id===book)?[selected,...books]:books});
      setSession({query,preview:data});
      onCheck(data.review);
    }catch(e){
      if(!controller.signal.aborted)fail((e as Error).message||'检索失败，请重新查找。');
    }finally{finish(controller)}
  }

  // The parent mounts this short-lived panel only after "按教材解题" is tapped.
  // Closing it or editing the transcript discards the whole preview and answer.
  useLayoutEffect(()=>{
    let closed=false;
    queueMicrotask(()=>{if(!closed)void lookup('')});
    return ()=>{closed=true;active.current?.abort();active.current=null};
  },[]);
  useEffect(()=>{
    const frame=requestAnimationFrame(()=>{
      const root=panel.current;
      if(!root)return;
      const target=answer?root.querySelector('.is-answer'):error?root.querySelector('[role=alert]'):root;
      target?.scrollIntoView({block:'nearest'});
    });
    return ()=>cancelAnimationFrame(frame);
  },[session,answer,error]);

  async function generate(general:boolean){
    if(active.current||!session||!preview?.provider||grounded===general)return;
    const controller=new AbortController();
    active.current=controller;setBusy('solve');fail('');setAnswer(undefined);
    try{
      // Match the reviewed request exactly, including an implicitly selected course.
      const value:Answer=await request(endpoint,{
        ...jsonBody({...session.query,token:preview.token,allow_general:general}),
        signal:controller.signal,cache:'no-store',
      });
      if(controller.signal.aborted)return;
      if(value.mode!=='insufficient'&&value.mode!==(general?'general':'grounded')){
        fail('讲解依据与本次确认不一致，请重新查找。');setSession(undefined);return;
      }
      setAnswer(value);
    }catch(e){
      if(controller.signal.aborted)return;
      if((e as {status?:number}).status===409){
        setSession(undefined);
        const detail=(e as Error).message;
        fail(detail?.includes('考核')?detail:'检索依据已变化，请重新查找并确认。');
      }else fail((e as Error).message||'生成失败，请稍后重试。');
    }finally{finish(controller)}
  }

  return <section ref={panel} className="ink-solve" aria-label="教材解题" aria-busy={!!busy}>
    <h3>教材解题</h3>
    <p className="is-summary">先在学习后端查找课程依据。生成前不会发送给讲解模型。</p>
    <label>解题课程
      <select aria-label="解题课程" value={catalog.id} disabled={catalog.locked||!catalog.courses.length}
        onChange={event=>{
          const id=event.target.value;
          setCatalog({...catalog,id});void lookup(id);
        }}>
        {!catalog.locked&&<option value="">{catalog.courses.length?'自动匹配课程':busy?'正在读取课程…':'暂无课程'}</option>}
        {catalog.courses.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}
      </select>
    </label>
    {catalog.locked&&<small>已按这份资料所属课程检索。</small>}
    {!asset&&catalog.books.length>0&&<label>未归课资料
      <select aria-label="未归课资料" value={catalog.book} onChange={event=>{
        const book=event.target.value;
        setCatalog({...catalog,book});void lookup(catalog.id,book);
      }}>
        <option value="">不额外指定资料</option>
        {catalog.books.map(b=><option key={b.id} value={b.id}>{b.name}</option>)}
      </select>
    </label>}
    <form onSubmit={e=>{e.preventDefault();void lookup(catalog.id)}}>
      <input aria-label="知识点关键词" placeholder="补充知识点关键词" value={keyword} maxLength={80} autoComplete="off"
        onChange={e=>{cancel();setKeyword(e.target.value)}}/>
      <button type="submit" disabled={busy==='search'}>重新查找</button>
    </form>
    {busy==='search'&&<p role="status">正在查找教材与课堂片段…</p>}
    {preview&&<>
      <Sources preview={preview}/>
      <div className="is-consent">
        {preview.provider?<><strong>{preview.provider.local?'本地模型':'外部模型'} · {preview.provider.model}</strong>
          <p>点击下方按钮将发送题目与作答、验算要点、关键词{grounded?'、课程名、以上片段和进度摘要。':'。通用讲解不发送课程名或进度。'}不发送图片或录音。</p>
          <button type="button" className="ir-primary" disabled={!!busy} onClick={()=>void generate(!grounded)}>
            {busy==='solve'?'正在生成…':grounded?'生成讲解':'使用通用知识讲解'}
          </button>
        </>:<p>讲解模型尚未配置，仍可查看课程依据和本地验算结果。</p>}
      </div>
    </>}
    {error&&<p role="alert">{error}</p>}
    {answer&&preview&&<Explanation answer={answer} preview={preview} transcript={transcript}/>}
  </section>;
}
