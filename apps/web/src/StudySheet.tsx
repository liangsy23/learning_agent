import {useEffect,useState} from 'react';
import ChatMarkdown from './ChatMarkdown';
import {ConceptMap} from './ConceptMap';
import {WorkedExample} from './WorkedExample';
import {activityMarkdown,studyNoteTitle,toolNames,type Activity} from './desktopData';
import {PracticeCard,StudyLocation,studyCall,type StudyActions} from './PracticeCard';
import type {StudySource} from './StudyWorkspace';
import './StudySheet.css';

type LabRow={line:number;values:string[];check?:boolean};
export function LabTable({table}:{table:{labels:string[];truncated:boolean;rows:LabRow[];focus?:number[]}}){
  const [all,setAll]=useState(false);
  const highlighted=table.focus?.length&&table.focus.length<table.rows.length;
  const rows=highlighted&&!all?table.rows.filter(r=>table.focus?.includes(r.line)):table.rows;
  return <details className="study-section">
    <summary>核对原始数据{table.truncated?'（节选）':''}</summary>
    {!!highlighted&&<button type="button" className="desktop-link" onClick={()=>setAll(!all)}>
      {all?'只看待核对行及相邻数据':table.truncated?'展开更多样本行':'显示全部行'}
    </button>}
    <div className="study-table" tabIndex={0} role="region" aria-label="实验记录原表">
      <table><thead><tr><th scope="col">行</th>
        {table.labels.map((v,i)=><th scope="col" key={i}>{v}</th>)}</tr></thead>
        <tbody>{rows.map(r=><tr key={r.line} data-check={r.check}>
          <th scope="row">{r.line}{r.check&&<em> · 核对</em>}</th>
          {Array.from({length:Math.max(r.values.length,table.labels.length)},(_,i)=><td key={i}>{r.values[i]||<em>空</em>}</td>)}
        </tr>)}</tbody>
      </table>
    </div>
  </details>;
}

function Flashcards({item,changed}:{item:Activity;changed:(v:Activity)=>void}){
  const cards=item.product.cards as {front:string;back:string}[];
  const progress=item.answer?.remembered||{};
  const [index,setIndex]=useState(()=>{
    const again=cards.findIndex((_,i)=>progress[i]===false);
    return again>=0?again:Math.max(0,cards.findIndex((_,i)=>progress[i]!==true));
  });
  const [flipped,setFlipped]=useState(false), [busy,setBusy]=useState(false), [error,setError]=useState('');
  const remaining=cards.map((_,i)=>i).filter(i=>progress[i]!==true);
  function move(next:number){setIndex((next+cards.length)%cards.length);setFlipped(false);}
  async function rate(remembered:boolean){
    if(busy)return;
    setBusy(true);setError('');
    try{
      const value=await studyCall(item.id,'recall',{index,remembered,revision:item.answer?.revision||0});
      changed(value);
      const todo=cards.map((_,i)=>i).filter(i=>value.answer.remembered[i]!==true);
      if(todo.length)move(todo.find(i=>i>index)??todo[0]);
    }catch(e){
      setError(e instanceof Error?e.message:'这次进度没有同步');
      try{changed(await studyCall(item.id));}catch{}
    }finally{setBusy(false);}
  }
  return <>
    <div className="study-switcher">
      <button type="button" disabled={busy||cards.length<2} aria-label="上一张" onClick={()=>move(index-1)}>←</button>
      <span>第 {index+1} / {cards.length} 张 · {remaining.length?'还剩 '+remaining.length+' 张':'本轮完成'}</span>
      <button type="button" disabled={busy||cards.length<2} aria-label="下一张" onClick={()=>move(index+1)}>→</button>
    </div>
    <div className="study-flash">
      <ChatMarkdown text={cards[index].front}/>
      {flipped?<div className="study-flash-back"><ChatMarkdown text={cards[index].back}/></div>:
        <button type="button" onClick={()=>setFlipped(true)}>翻看背面</button>}
    </div>
    {flipped&&<div className="practice-footer">
      <button type="button" disabled={busy} className="practice-primary" onClick={()=>void rate(true)}>想起来了</button>
      <button type="button" disabled={busy} onClick={()=>void rate(false)}>再看一遍</button>
    </div>}
    {error&&<p role="alert">{error}</p>}
  </>;
}

function Discussion({item,changed}:{item:Activity;changed:(v:Activity)=>void}){
  const [text,setText]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const turns=item.answer||[];
  async function reply(){
    if(!text.trim()||busy)return;
    setBusy(true);setError('');
    try{
      changed(await studyCall(item.id,'reply',{text,turn:turns.length}));setText('');
    }catch{
      try{
        const latest=await studyCall(item.id);
        changed(latest);
        if(latest.answer?.[turns.length]?.text===text){setText('');return;}
      }catch{}
      setError('还没收到这一步的回复，已保留你的思路。');
    }finally{setBusy(false);}
  }
  return <>
    <ChatMarkdown text={item.product.question}/>
    {turns.map((t:any,i:number)=><div key={i} className="study-discussion">
      <blockquote>{t.text}</blockquote><ChatMarkdown text={t.feedback}/><ChatMarkdown text={t.question}/>
    </div>)}
    {turns.length<10&&<>
      <label className="practice-reason">你的想法<textarea rows={2} maxLength={1200} value={text} disabled={busy}
        onChange={e=>setText(e.target.value)}/></label>
      <div className="practice-footer"><button type="button" disabled={!text.trim()||busy} className="practice-primary"
        onClick={()=>void reply()}>{busy?'正在读你的思路…':'继续讨论'}</button></div>
    </>}
    {error&&<p role="alert">{error}</p>}
  </>;
}

type SheetProps=StudyActions&{item:Activity;initialEdge?:number;step?:string};
export function StudySheet(props:SheetProps){
  const {item,open,ask,save,disabled,initialEdge}=props;
  const [current,setCurrent]=useState(item);
  useEffect(()=>{setCurrent(old=>{
    if(old.id!==item.id)return item;
    if((item.kind==='flashcards'||item.kind==='worked')&&(old.answer?.revision||0)>(item.answer?.revision||0))return old;
    if(item.kind==='socratic'&&(old.answer?.length||0)>(item.answer?.length||0))return old;
    return item;
  });},[item]);
  function changed(next:Activity){setCurrent(next);props.changed?.(next);}
  if(item.kind==='quiz')return <PracticeCard {...props}/>;
  const p=current.product;
  const existing=current.saved_notes?.whole;
  const origin={...current.source,activity_id:current.id};
  return <section className={'study-sheet study-sheet-'+item.kind} aria-label={toolNames[item.kind]}>
    <div className="practice-heading"><span>{toolNames[current.kind]}</span>
      <StudyLocation open={open} source={current.source}/></div>
    {p.basis==='general'&&<p className="concept-missing">按主题梳理，未引用课件。</p>}
    {current.source.changed&&<small>原笔记有更新。这里保留的是之前的学习记录。</small>}
    {current.kind==='graph'?<ConceptMap edges={p.edges} initial={initialEdge} focus={p.focus} progress={current.edge_progress} links={current.edge_links}
      omitted={p.omitted} disabled={disabled||current.source.unavailable||current.source.changed}
      onPractice={ask?(e,i)=>ask('就“'+e.start+'”这条关系，考我一道单选题',{activity_id:item.id,edge_index:i}):undefined}
      onAskConcept={ask?(t,i)=>ask(t,{activity_id:item.id,edge_index:i,explain:true}):undefined}
      openNote={save?i=>{
        const id=current.saved_notes?.[i];
        return id ? ()=>open({note_id:id}) : undefined;
      }:undefined}
      onSave={save&&!current.source.unavailable?(_,i)=>save(activityMarkdown(current,i),{...origin,edge_index:i},studyNoteTitle(current,i)):undefined}/>:
     current.kind==='worked'?<WorkedExample key={current.id} item={current} changed={changed}/>:
     current.kind==='flashcards'?<Flashcards item={current} changed={changed}/>:
     current.kind==='socratic'?<Discussion item={current} changed={changed}/>:
     current.kind==='contrast'?<>
       <div className="study-columns"><strong>{p.left}</strong><strong>{p.right}</strong></div>
       {p.differences.map((r:any,i:number)=><div key={i} className="study-difference">
         <h4>{r.aspect}</h4><div className="study-columns"><ChatMarkdown text={r.left}/><ChatMarkdown text={r.right}/></div>
       </div>)}<div className="study-tip"><ChatMarkdown text={p.takeaway}/></div>
     </>:current.kind==='lab'?<>
       {p.table&&<LabTable table={p.table}/>}
       <h4>已有记录</h4>{p.observed.map((s:string,i:number)=><ChatMarkdown key={i} text={s}/>)}
       {p.check.length>0&&<><h4>建议核对</h4>{p.check.map((s:string,i:number)=><ChatMarkdown key={i} text={s}/>)}</>}
       <div className="study-tip"><ChatMarkdown text={p.next_step}/></div>
     </>:current.kind==='review'?p.points.map((v:any,i:number)=>
       <details key={i} open={i===0} className="study-section">
         <summary>{i+1}　{v.concept}</summary><ChatMarkdown text={v.essential}/>
         <div className="study-tip"><small>自检</small><ChatMarkdown text={v.question}/></div>
       </details>):current.kind==='layers'?
       [['直观理解','intuition'],['概念原理','principle'],['一句话总结','summary'],['迁移应用','transfer']].filter(([,key])=>p[key]).map(([title,key],i)=>
         <details key={key} open={i===0} className="study-section"><summary>{title}</summary><ChatMarkdown text={p[key]}/></details>)
       :<p>暂时无法展开这项学习成果。</p>}
    {current.kind!=='graph'&&<div className="practice-footer">
      {ask&&current.kind!=='lab'&&!current.source.unavailable&&!current.source.changed&&<button type="button" disabled={disabled}
        onClick={()=>ask(current.kind==='worked'?'用相同原理换个条件，考我一道单选题':'就刚才的内容考我一道单选题',{activity_id:item.id})}>
        {current.kind==='worked'?'换条件试一题':'考我一下'}</button>}
      {save&&existing&&<button type="button" onClick={()=>open({note_id:existing})}>打开笔记</button>}
      {save&&!current.source.unavailable&&<button type="button" onClick={()=>save(activityMarkdown(current),origin,studyNoteTitle(current))}>
        {existing?'另存':current.kind==='worked'?'整题记入笔记':'记入笔记'}</button>}
    </div>}
  </section>;
}

/** The note stores a stable activity id, not a parsed arrow label. */
export function LinkedStudy({source,...actions}:StudyActions&{source:StudySource}){
  const [item,setItem]=useState<Activity|null>(null),[busy,setBusy]=useState(false),[error,setError]=useState('');
  const [expanded,setExpanded]=useState(false);
  const id=source.activity_id;
  if(!id)return null;
  async function toggle(){
    if(expanded){setExpanded(false);return;}
    setBusy(true);setError('');
    try{setItem(await studyCall(id!));setExpanded(true);}
    catch{setError('没有找到原学习活动，仍可阅读笔记。');}
    finally{setBusy(false);}
  }
  return <div className="study-linked">
    <button type="button" disabled={busy} aria-expanded={expanded} onClick={()=>void toggle()}>
      {busy?'读取中…':expanded?'收起学习活动':source.edge_index!=null?'回到这条关系 ↗':'继续原学习活动 ↗'}</button>
    {expanded&&item?.id===id&&<StudySheet key={id} item={item} initialEdge={source.edge_index} {...actions}/>}
    {error&&<small role="alert">{error}</small>}
  </div>;
}
