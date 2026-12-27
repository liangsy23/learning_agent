import {useEffect, useLayoutEffect, useRef, useState, type PointerEvent} from 'react';
import {createPortal} from 'react-dom';
import {jsonBody, type Api} from './CalmApp';
import {InkEquation,InkExamples,InkExplanation,InkSteps,type InkStep} from './InkMath';
import {InkSolve} from './InkSolve';
import './InkReview.css';

type Props = {
  image:string; asset?:string; page?:number; request:Api; user:string;
  close:()=>void; onSaved:()=>void; onKeep?:()=>void|Promise<void>;
};
type Point = [number,number];
type Box = [number,number,number,number];
type Issue = {
  line:number; kind:string;
  title:string; hint:string; explanation:string; steps?:InkStep[];
};
export type Review = {
  model:string; source:'vision'|'manual'; rows:{text:string;box:Box|null;tex?:string}[];
  topic?:string; steps?:InkStep[];
  issues:Issue[]; status:'issues'|'consistent'|'uncertain'; message:string;
};
type Draft = {
  transcript:string;
  ink:Point[][];
  locations:Record<number,{text:string;box:Box}>;
  result?:Review;
  practice?:{id:string;transcript:string;asset?:string;page?:number;saved?:boolean;due?:string};
};
type Mode = 'read'|'write'|'locate'|'original';

export async function inkDraftKey(user:string,image:string){
  // Scope the local draft to the actual picture, including for uploads without an asset ID.
  const data = await crypto.subtle.digest('SHA-256',new TextEncoder().encode(image));
  const key = Array.from(new Uint8Array(data),n=>n.toString(16).padStart(2,'0')).join('');
  return 'alan-ink-review:'+user+':'+key;
}
export async function deleteInkDraft(user:string,image:string){
  localStorage.removeItem(await inkDraftKey(user,image));
}

function validBox(b:Box|null){
  return b?.length===4 && b.every(Number.isFinite) && b[0]>=0 && b[1]>=0 &&
    b[2]>0 && b[3]>0 && b[0]+b[2]<=1 && b[1]+b[3]<=1;
}
function bounds([x,y,w,h]:Box){
  return {left:x*100+'%',top:y*100+'%',width:w*100+'%',height:h*100+'%'};
}
function InkMarker({line,number,box,selected,focus}:{
  line:number;number:number|"?";box:Box;selected:boolean;focus:(line:number)=>void;
}){
  // Position relative to the image, never the surrounding paper or the export canvas.
  return <button type="button" className={number==="?"?"ir-circle ir-suggestion":"ir-circle"} style={bounds(box)}
    aria-label={number==='?'?'模型建议复核第 '+line+' 行':'第 '+line+' 行错处'} aria-pressed={selected} onClick={()=>focus(line)}>
    <svg className="ir-loop" viewBox="0 0 200 80" preserveAspectRatio="none" aria-hidden="true">
      <path vectorEffect="non-scaling-stroke"
        d="M112 4C63 -3 1 11 2 41C3 69 56 81 113 77C164 75 200 60 198 37C196 14 155 1 93 3"/>
    </svg>
    <span className="ir-number">
      <svg viewBox="0 0 17 12" aria-hidden="true"><path d="M16 4Q9 1 1 8M5 2 1 8l7 2"/></svg>
      {number}
    </span>
  </button>;
}
function region([x,y]:Point,[a,b]:Point):Box{
  return [Math.min(x,a),Math.min(y,b),Math.abs(x-a),Math.abs(y-b)];
}
function point(e:PointerEvent<HTMLCanvasElement>):Point{
  const r=e.currentTarget.getBoundingClientRect();
  const unit=(v:number)=>Math.round(Math.min(1,Math.max(0,v))*10000)/10000;
  return [unit((e.clientX-r.left)/r.width),unit((e.clientY-r.top)/r.height)];
}
function paint(canvas:HTMLCanvasElement,points:Point[]){
  const ctx=canvas.getContext('2d')!;
  const {width,height}=canvas;
  ctx.strokeStyle='#08764f';
  ctx.lineWidth=Math.max(1,width*.004);
  ctx.lineCap=ctx.lineJoin='round';
  ctx.beginPath();
  for(const [x,y] of points)ctx.lineTo(x*width,y*height);
  if(points.length===1)ctx.lineTo(points[0][0]*width+.1,points[0][1]*height);
  ctx.stroke();
}
function redraw(canvas:HTMLCanvasElement,lines:Point[][]){
  canvas.getContext('2d')!.clearRect(0,0,canvas.width,canvas.height);
  for(const line of lines)paint(canvas,line);
}

export function InkReview(props:Props){
  const {image,user}=props;
  const [loaded,setLoaded]=useState<{key:string;image:string;user:string}>();
  useEffect(()=>{
    if(!image)return;
    let cancelled=false;
    inkDraftKey(user,image).catch(()=>'').then(key=>{
      if(!cancelled)setLoaded({key,user,image});
    });
    return ()=>{cancelled=true};
  },[user,image]);
  // Formula-only checks have no original image, archive entry or per-image draft.
  if(!image)return createPortal(<ReviewSheet key={'formula:'+user} {...props} storageKey=""/>,document.body);
  if(!loaded||loaded.user!==user||loaded.image!==image)return null;
  // The native dialog keeps the keyboard inside this editor, even in the reader's sidebar.
  return createPortal(<ReviewSheet key={loaded.key} {...props} storageKey={loaded.key}/>,document.body);
}

function load(key:string){
  const empty:Draft={transcript:'',ink:[],locations:{}};
  if(!key)return {draft:empty,raw:undefined};
  try{
    const raw=localStorage.getItem(key);
    if(!raw)return {draft:empty,raw};
    const draft:Draft=JSON.parse(raw);
    if(typeof draft.transcript!=='string'||!Array.isArray(draft.ink)||!draft.locations)throw Error();
    return {draft,raw};
  }catch{return {draft:empty,raw:undefined}}
}

function ReviewSheet({image,asset,page,request,close,onSaved,onKeep,storageKey}:Props & {storageKey:string}){
  const textOnly=!image;
  const dialog=useRef<HTMLDialogElement>(null);
  const sheet=useRef<HTMLDivElement>(null);
  const explanation=useRef<HTMLDivElement>(null);
  const original=useRef<HTMLImageElement>(null);
  const layer=useRef<HTMLCanvasElement>(null);
  const drag=useRef<{id:number;points:Point[]} | null>(null);
  const [initial]=useState(()=>load(storageKey));
  const version=useRef(initial.raw),kept=useRef(false);
  const [draft,setDraft]=useState(initial.draft);
  const current=useRef(draft);
  const [localError,setLocalError]=useState(!textOnly&&initial.raw===undefined?'本机存储不可用，离开前请下载订正版。':'');
  const [historyError,setHistoryError]=useState('');
  const [receiptState,setReceiptState]=useState(initial.draft.practice?.saved?'checking':'verified');
  const [checkAgain,recheck]=useState(0);
  const [mode,setMode]=useState<Mode>('read');
  const [ready,setReady]=useState(false);
  const [zoom,setZoom]=useState(false);
  const [rect,setRect]=useState<Box|null>(null);
  const [provider,setProvider]=useState<{model:string;local:boolean}|null>();
  const [retry,setRetry]=useState(0);
  const [busy,setBusy]=useState<'vision'|'manual'|'practice'|null>(null);
  const [error,fail]=useState('');
  const [confirmed,confirmIssue]=useState(false);
  const [checking,setChecking]=useState(false);
  const [solving,setSolving]=useState(false);
  const [suggestion,suggest]=useState<number|null>(null);
  const [localReview,setLocalReview]=useState<Review>();
  const [selected,select]=useState(()=>draft.result?.issues[0]?.line||1);
  const active=useRef<AbortController|null>(null);
  const {transcript,ink,locations,practice}=draft;
  const result=draft.result||localReview;
  const issues=result?.status==='issues'?result.issues:[];
  const lines=[...new Set(issues.map(i=>i.line))].filter(n=>result?.rows[n-1]);
  const row=result?.rows[selected-1];
  const ordinal=lines.indexOf(selected)+1;
  const annotated=ordinal>0&&!!row;
  const samePractice=practice?.transcript===transcript&&practice.asset===asset&&practice.page===page;
  const saved=samePractice&&practice?.saved;
  const editing=mode==='write'||mode==='locate';
  const primary=result?.rows[0];
  const mathProblem=primary&&(primary.tex||result?.topic);
  const standalone=textOnly||!!result?.steps?.length;

  useLayoutEffect(()=>{
    if(textOnly)return;
    // On touch screens a quick stroke can otherwise eat the next button tap as a fling.
    const canvas=layer.current!;
    function drawTouch(e:TouchEvent){
      if(canvas.classList.contains('ir-editing')&&e.cancelable)e.preventDefault();
    }
    canvas.addEventListener('touchstart',drawTouch,{passive:false});
    return ()=>canvas.removeEventListener('touchstart',drawTouch);
  },[textOnly]);
  useLayoutEffect(()=>{
    const modal=dialog.current!;
    modal.showModal();
    return ()=>{active.current?.abort();modal.close()};
  },[]);
  useEffect(()=>{
    if(textOnly)return;
    const controller=new AbortController();
    setProvider(undefined);
    // Only fetch the model name and availability. The original stays here until a click.
    request('workspace/ink-review',{signal:controller.signal})
      .then(value=>{if(!controller.signal.aborted)setProvider(value)})
      .catch(()=>{if(!controller.signal.aborted)setProvider(null)});
    return ()=>controller.abort();
  },[request,retry,textOnly]);

  useEffect(()=>{
    const receipt=initial.draft.practice;
    if(!receipt?.saved||current.current.practice?.id!==receipt.id)return;
    const controller=new AbortController();
    setReceiptState('checking');
    // A local receipt can outlive the practice plan, or its next date can change.
    request('workspace/ink-practice',{signal:controller.signal}).then((rows:{id:string;due_at:string}[])=>{
      if(controller.signal.aborted||current.current.practice?.id!==receipt.id)return;
      const item=rows.find(row=>row.id===receipt.id);
      if(!item)update({practice:undefined},false);
      else if(item.due_at!==current.current.practice?.due)update({practice:{...receipt,due:item.due_at}},false);
      setReceiptState('verified');
    }).catch(()=>{
      if(!controller.signal.aborted&&current.current.practice?.id===receipt.id)setReceiptState('unknown');
    });
    return ()=>controller.abort();
  },[initial,request,checkAgain]);

  function update(changes:Partial<Draft>,keep=true){
    const next={...current.current,...changes};
    current.current=next;setDraft(next);
    if(textOnly)return;
    if(version.current!==undefined){
      try{
        if(localStorage.getItem(storageKey)!==version.current){
          setLocalError('另一窗口已更改或删除此稿。请先下载订正版，当前修改未覆盖本机记录。');
        }else{
          const raw=JSON.stringify(next);
          localStorage.setItem(storageKey,raw);
          version.current=raw;setLocalError('');
        }
      }catch{setLocalError('本机空间不足或存储受限，离开前请下载订正版。')}
    }
    if(keep&&onKeep&&!kept.current){
      kept.current=true;
      Promise.resolve().then(onKeep).catch(()=>{
        setHistoryError('原稿未能保存到本机历史，离开前请下载订正版。');
      });
    }
  }

  function boxFor(line:number){
    const item=result?.rows[line-1],manual=locations[line];
    if(item&&manual?.text===item.text&&validBox(manual.box))return manual.box;
    return result?.source==='vision'&&item&&validBox(item.box)?item.box:null;
  }
  function cancelStroke(){
    drag.current=null;setRect(null);
    if(layer.current)redraw(layer.current,current.current.ink);
  }
  function changeMode(next:Mode){
    cancelStroke();setMode(next);
  }
  function start(e:PointerEvent<HTMLCanvasElement>){
    if(!editing||!ready||drag.current||!e.isPrimary||e.button!==0)return;
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current={id:e.pointerId,points:[point(e)]};
    if(mode==='write')paint(e.currentTarget,drag.current.points);
  }
  function move(e:PointerEvent<HTMLCanvasElement>){
    const stroke=drag.current;
    if(!stroke||stroke.id!==e.pointerId)return;
    const next=point(e),last=stroke.points.at(-1)!;
    if(mode==='locate'){setRect(region(stroke.points[0],next));return}
    if(last[0]===next[0]&&last[1]===next[1])return;
    stroke.points.push(next);
    paint(e.currentTarget,[last,next]);
  }
  function end(e:PointerEvent<HTMLCanvasElement>){
    const stroke=drag.current;
    if(!stroke||stroke.id!==e.pointerId)return;
    move(e);drag.current=null;setRect(null);
    if(mode==='write'){
      const lines=[...current.current.ink,stroke.points];
      redraw(e.currentTarget,lines);update({ink:lines});
    }else if(mode==='locate'&&row){
      const box=region(stroke.points[0],point(e));
      if(box[2]*e.currentTarget.clientWidth<6||box[3]*e.currentTarget.clientHeight<6)return;
      update({locations:{...locations,[selected]:{text:row.text,box}}});
      setMode('read');
    }
  }
  function download(){
    if(!ready||!layer.current||!original.current)return;
    const output=document.createElement('canvas');
    output.width=layer.current.width;output.height=layer.current.height;
    const ctx=output.getContext('2d')!;
    ctx.drawImage(original.current,0,0,output.width,output.height);
    // The red marks and other review controls are UI only.
    ctx.drawImage(layer.current,0,0);
    output.toBlob(blob=>{
      if(!blob){fail('无法导出图片，请重试。');return}
      const link=document.createElement('a');
      link.href=URL.createObjectURL(blob);link.download='阿蓝-订正版.png';link.click();
      window.setTimeout(()=>URL.revokeObjectURL(link.href),30000);
    },'image/png');
  }

  function editTranscript(value:string){
    setSolving(false);setLocalReview(undefined);
    if(mode==='locate')changeMode('read');
    update({transcript:value,result:undefined});
    confirmIssue(false);fail('');
  }
  async function review(source:'manual'|'vision'){
    if(busy||active.current||(source==='vision'&&textOnly))return;
    if(source==='manual'){
      const rows=transcript.split('\n').map(s=>s.trim()).filter(Boolean);
      if(!rows.length||rows.length>32||rows.some(s=>s.length>160)){
        fail('请填写 1 至 32 行，每行不超过 160 字。');return;
      }
    }
    const controller=new AbortController();
    setSolving(false);
    active.current=controller;setBusy(source);fail('');
    try{
      const value:Review=await request('workspace/ink-review',{
        ...jsonBody({image:source==='vision'?image:undefined,asset,page,transcript:source==='manual'?transcript:undefined}),
        signal:controller.signal,
      });
      if(controller.signal.aborted)return;
      const text=value.rows.map(r=>r.text).join('\n');
      update({result:value,transcript:text||transcript});
      setLocalReview(undefined);
      setChecking(false);
      select(value.issues[0]?.line||1);confirmIssue(false);changeMode('read');
      if(value.status==='issues')requestAnimationFrame(()=>sheet.current?.scrollIntoView({block:'start'}));
    }catch(e){
      if(!controller.signal.aborted)fail((e as Error).message||'暂时无法复核，请稍后再试。');
    }finally{
      active.current=null;
      if(!controller.signal.aborted)setBusy(null);
    }
  }

  async function save(){
    if(active.current||!confirmed||!issues.length||saved)return;
    const controller=new AbortController();
    active.current=controller;setBusy('practice');fail('');
    try{
      // Persist the id before sending. Retrying after a lost response must not duplicate a task.
      const body={id:samePractice?practice!.id:crypto.randomUUID(),asset,page,transcript};
      update({practice:body});
      const receipt=await request('workspace/ink-practice',{...jsonBody(body),signal:controller.signal});
      if(controller.signal.aborted)return;
      update({practice:{...body,saved:true,due:receipt?.due_at}});
      setReceiptState('verified');
      onSaved();
    }catch(e){
      if(!controller.signal.aborted)fail((e as Error).message||'保存失败，请重试。');
    }finally{
      active.current=null;
      if(!controller.signal.aborted)setBusy(null);
    }
  }
  function focusIssue(line:number){
    select(line);setChecking(false);changeMode('read');
    requestAnimationFrame(()=>explanation.current?.scrollIntoView({block:'nearest'}));
  }
  const canFold=!!result&&result.status!=='uncertain';
  function showCheck(review:Review){
    // A text-only preview cannot replace a visual review, its boxes or the saved draft.
    if(current.current.result||review.status==='uncertain'||localReview)return;
    setLocalReview(review);select(review.issues[0]?.line||1);setChecking(false);
  }
  function dismiss(){
    if((localError||historyError)&&kept.current&&!window.confirm('有未保存在本机的修改，仍要关闭吗？'))return;
    close();
  }
  const suggestedBox=solving&&suggestion&&suggestion>=2&&result?.status==='uncertain'&&result.source==='vision'
    ?boxFor(suggestion):null;
  const title=textOnly?'公式验算':'手写批改';
  return <dialog className={'ink-review'+(annotated||standalone||solving?' ir-lesson':'')+(textOnly?' ir-formula':'')} ref={dialog} aria-label={title}
    onCancel={e=>{e.preventDefault();dismiss()}} onKeyDown={e=>e.stopPropagation()}>
    <div className="ir-header">
      <h2>{title}</h2>{page&&<span>第 {page} 页</span>}
      <button type="button" onClick={dismiss}>关闭</button>
    </div>
    <div className="ir-body">
      {!textOnly&&<div className="ir-work" ref={sheet}>
        <div className="ir-tools" role="group" aria-label="订正工具">
          <button aria-pressed={mode==='write'} onClick={()=>changeMode(mode==='write'?'read':'write')}>手写订正</button>
          <button disabled={!ink.length||mode==='original'} onClick={()=>{
            const lines=ink.slice(0,-1);cancelStroke();update({ink:lines});redraw(layer.current!,lines);
          }}>撤销</button>
          <button aria-pressed={mode==='original'} onClick={()=>changeMode(mode==='original'?'read':'original')}>
            {mode==='original'?'返回订正':'查看原稿'}
          </button>
          <button aria-pressed={zoom} onClick={()=>setZoom(!zoom)} aria-label={zoom?'适合宽度':'放大'} title={zoom?'适合宽度':'放大'}>
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <circle cx="10" cy="10" r="7"/><path d="m15 15 6 6M7 10h6"/>{!zoom&&<path d="M10 7v6"/>}
            </svg>
            <span>{zoom?'适合宽度':'放大'}</span>
          </button>
          <button onClick={download} disabled={!ready||!ink.length} aria-label="下载订正版" title="下载订正版">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5"/></svg>
            <span>下载订正版</span>
          </button>
        </div>
        <div className="ir-scroll">
          <div className={zoom?'ir-frame ir-zoom':'ir-frame'}>
            <div className="ir-paper">
              <img ref={original} src={image} alt="待批改的手写原稿" draggable={false}
                onError={()=>fail('无法读取原稿，请重新选择图片。')}
                onLoad={e=>{
                  const c=layer.current!;
                  c.width=e.currentTarget.naturalWidth;c.height=e.currentTarget.naturalHeight;
                  c.closest<HTMLElement>('.ir-frame')!.style.setProperty('--page-aspect',String(c.width/c.height));
                  redraw(c,current.current.ink);setReady(true);
                }}/>
              <canvas ref={layer} aria-label="订正笔迹层" className={editing?'ir-editing':''} hidden={mode==='original'}
                onPointerDown={start} onPointerMove={move} onPointerUp={end}
                onPointerCancel={cancelStroke} onLostPointerCapture={()=>{if(drag.current)cancelStroke()}}/>
              {mode==='read'&&lines.map((n,i)=>{
                const box=boxFor(n);
                return box&&<InkMarker key={n} line={n} number={i+1} box={box}
                  selected={selected===n} focus={focusIssue}/>;
              })}
              {mode==='read'&&suggestedBox&&suggestion&&<InkMarker line={suggestion} number="?" box={suggestedBox}
                selected={false} focus={()=>dialog.current?.querySelector('.is-answer')?.scrollIntoView({block:'start'})}/>}
              {rect&&<span className="ir-drag" style={bounds(rect)}/>}
            </div>
          </div>
        </div>
        <div className="ir-tip" role="status">
          {mode==='write'?'用手指或笔在原稿上订正，再点「手写订正」结束。':
           mode==='locate'?<>请在原图拖框标出第 {selected} 行错处。<button onClick={()=>changeMode('read')}>取消定位</button></>:
           mode==='original'?'原稿对比中，订正笔迹和批改标记已隐藏。':
           suggestedBox?'点虚线问号看模型建议，此处未经独立验算。':
           lines.some(n=>boxFor(n))?'点红圈看讲解，绿色订正只保留在本机。':
           '绿色订正笔迹只保留在本机，下载时会与原稿合并。'}
        </div>
        {localError&&<p role="alert">{localError}</p>}
        {historyError&&<p role="alert">{historyError}</p>}
      </div>}
      <div className="ir-side">
        {canFold&&<div className="ir-action ir-switch">
          <div className="ir-lines" role="group" aria-label="选择错处" hidden={!annotated}>
            {lines.map((n,i)=><button key={n} aria-pressed={selected===n} onClick={()=>focusIssue(n)}>
              <span className="ir-number">{i+1}</span>第 {n} 行
            </button>)}
          </div>
          <button aria-expanded={checking} aria-controls="ir-transcript" onClick={()=>setChecking(!checking)}>
            {checking?'收起转录':'核对转录'}
          </button>
        </div>}
        <div id="ir-transcript" hidden={canFold&&!checking}>
          {!textOnly&&<>
          <div className="ir-action">
            <h3>核对推导</h3>
            <button className="ir-primary" disabled={!ready||!!busy||!provider}
              onClick={()=>void review('vision')}>{busy==='vision'?'正在识别…':'识别原稿'}</button>
          </div>
          {provider?<p className="ir-sub">请先遮住隐私信息。点「识别原稿」后，{provider.local?'本机':'外部'}模型 {provider.model} 将收到这张原图，不含订正层。</p>:
           provider===null?<p className="ir-sub">识图暂不可用，可以按行转录。 <button onClick={()=>setRetry(n=>n+1)}>重试连接</button></p>:
           <p className="ir-sub">正在检查识图服务，未发送图片。</p>}
          </>}
          <InkExamples busy={!!busy} transcript={transcript} fill={value=>{
            if(!current.current.transcript&&!active.current)editTranscript(value);
          }}/>
          <label className="ir-input">逐行转录
            <textarea aria-label="逐行转录" value={transcript} maxLength={4096} rows={4}
              spellCheck={false} autoCorrect="off" autoCapitalize="off"
              disabled={!!busy} placeholder={textOnly?'输入任意学科的题目，可换行补充你的作答。':'填写或核对题目和作答，每行写一步。'}
              onChange={e=>editTranscript(e.target.value)}/>
          </label>
          <small>数学可按行复核。各科都能先查教材，确认后再生成讲解。两者均不发图。</small>
        </div>
        <div className="ir-check-actions">
          {(!canFold||checking)&&<button onClick={()=>void review('manual')} disabled={!!busy||!transcript.trim()}>
            {busy==='manual'?'复核中…':'按行复核'}
          </button>}
          <button className="ir-primary" aria-expanded={solving} disabled={!transcript.trim()||!!busy}
            onClick={()=>setSolving(!solving)}>{solving?'收起解题':'按教材解题'}</button>
        </div>
        {error&&<p role="alert">{error}</p>}
        {result&&<div className={'ir-report ir-'+result.status}>
          {(result.topic||!lines.length)&&<h3>{result.topic&&<span>{result.topic} · </span>}
            {annotated?'需要订正':result.status==='consistent'?(result.topic?'验算通过':'暂未发现矛盾'):'待核对'}
          </h3>}
          <p role="status" className={annotated?'ir-summary':''}>{result.message}</p>
          {mathProblem&&<div className="ink-written ir-problem"><span>题目</span><InkEquation text={primary.text} tex={primary.tex}/></div>}
          {mathProblem&&!annotated&&result.rows.slice(1).map((item,index)=>
            <div key={index} className="ink-written"><span>第 {index+2} 行</span><InkEquation text={item.text} tex={item.tex}/></div>)}
          {result.status==='consistent'&&!!result.steps?.length&&<div className="ink-explain">
            <details><summary>完整解析</summary><InkSteps steps={result.steps}/></details>
          </div>}
          {annotated&&<>
            <div ref={explanation} className="ir-explanation">
              {issues.filter(i=>i.line===selected).map((issue,i)=>
                <InkExplanation key={selected+'-'+i} issue={issue} original={row.text} tex={row.tex}
                  label={textOnly?'作答':'原稿'} number={ordinal}/>)}
              {!textOnly&&<div className="ir-action ir-position">
                <small>{result.source==='vision'?result.model:'手动复核'} · {locations[selected]?.text===row.text?'手动标注':boxFor(selected)?'原图已圈出':'原图未定位'}</small>
                <button onClick={()=>{
                  changeMode('locate');sheet.current?.scrollIntoView({block:'nearest'});
                }}>{boxFor(selected)?'重新定位':'手动定位'}</button>
              </div>}
            </div>
            <div className="ir-practice">
              {saved&&receiptState==='checking'?<p role="status">正在核对复习计划…</p>:
               saved&&receiptState==='unknown'?<p role="status">暂时无法核对复习计划。 <button onClick={()=>recheck(n=>n+1)}>重新核对</button></p>:
               saved?<p role="status">已保存错因，复习已安排{practice?.due?'在 '+new Date(practice.due).toLocaleString():''}。</p>:<>
                <label><input type="checkbox" checked={confirmed} disabled={!!busy}
                  onChange={e=>confirmIssue(e.target.checked)}/> 已核对转录和错因</label>
                <button className="ir-primary" disabled={!confirmed||!!busy} onClick={()=>void save()}>
                  {busy==='practice'?'正在保存…':'保存错因并安排复习'}
                </button>
              </>}
            </div>
          </>}
        </div>}
        {solving&&<InkSolve transcript={transcript} asset={asset} page={page} request={request} onCheck={showCheck} onSuggest={suggest}/>}
      </div>
    </div>
  </dialog>;
}
