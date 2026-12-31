import {useEffect,useRef,useState} from 'react';
import {ExamMarkdown} from './ExamMarkdown';
import {jsonBody,type Api} from './CalmApp';

type Pen=[number,number];
export type ExamQuestionData={id:string;source?:import('./StudyWorkspace').StudySource;strokes:Pen[][];ink_revision:number;help:Record<string,string>;options:string[];multiple:boolean};

export function ExamInk({request,id,data,editing,allowHelp,pending,update}:{request:Api;id:string;data:ExamQuestionData;editing:boolean;allowHelp:boolean;pending:(id:string,unsaved:boolean)=>void;update:(q:ExamQuestionData)=>void}){
  const [replacing,confirmReplace]=useState(false);
  const key='alan-exam-ink:'+id+':'+data.id;
  const [initial]=useState(()=>{
    if(editing)try{
      const local=JSON.parse(sessionStorage.getItem(key)||'null');
      if(Array.isArray(local?.strokes)&&JSON.stringify(local.strokes)!==JSON.stringify(data.strokes))
        return {strokes:local.strokes as Pen[][],conflict:local.revision!==data.ink_revision}
    }catch{/* Fall through to the authenticated server revision. */}
    return {strokes:data.strokes,conflict:false}
  });
  const [strokes,draw]=useState(initial.strokes);
  const [error,fail]=useState(initial.conflict?'本题手写稿在另一端有改动，请核对后选择。':''),[busy,setBusy]=useState(false);
  const pen=useRef<number|null>(null);
  const revision=useRef(data.ink_revision);
  const saved=useRef(data.strokes);
  useEffect(()=>{
    if(data.ink_revision>revision.current&&strokes===saved.current){
      revision.current=data.ink_revision;saved.current=data.strokes;draw(data.strokes)
    }
  },[data.ink_revision]);
  useEffect(()=>{
    const changed=strokes!==saved.current;
    pending(data.id,editing&&changed);
    if(!changed||!editing)sessionStorage.removeItem(key);
    else if(pen.current===null)try{
      sessionStorage.setItem(key,JSON.stringify({revision:revision.current,strokes}))
    }catch{fail('暂时无法保存本地副本，请在离开前手动同步。')}
  },[editing,strokes,busy]);
  const path='workspace/exams/'+id+'/questions/'+data.id;
  async function submit(kind?:string){
    if(busy||!editing)return;
    setBusy(true);fail('');
    try{
      const result:ExamQuestionData=await request(path+(kind?'/help':'/ink'),jsonBody(kind?{kind}:{revision:revision.current,strokes},kind?'POST':'PUT'));
      if(!kind){revision.current=result.ink_revision;saved.current=strokes;sessionStorage.removeItem(key)}
      update(result)
    }catch(e){fail((e as Error).message||'本题暂时无法保存，请重试')}
    finally{setBusy(false)}
  }
  useEffect(()=>{
    if(!editing||busy||strokes===saved.current||pen.current!==null||error)return;
    const timer=setTimeout(()=>void submit(),220);return()=>clearTimeout(timer)
  },[strokes,editing,busy,error]);
  const point=(e:React.PointerEvent<SVGSVGElement>):Pen=>{
    const r=e.currentTarget.getBoundingClientRect(),ratio=(n:number)=>Math.max(0,Math.min(1,Math.round(n*10000)/10000));
    return [ratio((e.clientX-r.left)/r.width),ratio((e.clientY-r.top)/r.height)]
  };
  return <div className="exam-ink">
    {(editing||strokes.length>0)&&<details open={!editing||undefined}>
      <summary>手写步骤{strokes.length?' · '+strokes.length+' 笔':''}</summary>
      <svg viewBox="0 0 840 400" aria-label="本题手写答题纸"
        onPointerDown={e=>{if(!editing||pen.current!==null)return;e.currentTarget.setPointerCapture(e.pointerId);pen.current=e.pointerId;draw([...strokes,[point(e)]])}}
        onPointerMove={e=>{if(pen.current!==e.pointerId)return;const p=point(e);draw(old=>[...old.slice(0,-1),[...old.at(-1)!,p]])}}
        onLostPointerCapture={()=>{pen.current=null;draw(old=>old.slice())}}>
        {strokes.map((s,i)=><polyline key={i} fill="none" stroke="#193352" strokeWidth="3.2" strokeLinecap="round" strokeLinejoin="round" points={s.map(([x,y])=>(840*x)+','+(400*y)).join(' ')}/>)}
      </svg>
      {editing&&<><button type="button" disabled={!strokes.length} onClick={()=>draw(strokes.slice(0,-1))}>撤销一笔</button>
        <button type="button" disabled={busy} onClick={()=>void submit()}>{busy?'正在同步':saved.current===strokes?'手写已同步':'保存手写'}</button></>}
      <small>手写内容保留在本题，自动评分依据文字作答，手写部分待复核。</small>
    </details>}
    {editing&&allowHelp&&<>{!data.help.hint&&<button disabled={busy} onClick={()=>void submit('hint')}>给我一点提示</button>}
      {!data.help.solution&&<button disabled={busy} onClick={()=>void submit('solution')}>查看解答并标为受助</button>}</>}
    {Object.entries(data.help).map(([kind,text])=><div className="exam-guidance" key={kind}><b>{kind==='hint'?'已使用提示':'已看解答'}</b><ExamMarkdown text={text}/></div>)}
    {error&&<p role="alert">{error}</p>}
    {editing&&error&&<button onClick={async()=>{
      if(!replacing){confirmReplace(true);return}
      confirmReplace(false);
      try{
        const remote=(await request('workspace/exams/'+id)).question_data.find((v:ExamQuestionData)=>v.id===data.id);
        if(!remote)throw Error('本题不存在');
        revision.current=remote.ink_revision;saved.current=remote.strokes;draw(remote.strokes);update(remote);fail('')
      }catch(e){fail((e as Error).message)}
    }}>{replacing?'确认用服务器笔迹替换本题手写稿':'读取服务器手写稿'}</button>}
    {replacing&&<button onClick={()=>confirmReplace(false)}>保留本机笔迹</button>}
  </div>
}
