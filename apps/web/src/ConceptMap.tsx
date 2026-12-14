import {Fragment,useEffect,useMemo,useRef,useState} from 'react';
import ChatMarkdown from './ChatMarkdown';
import './ConceptMap.css';

export type Edge={start:string; relation:string; end:string; why?:string; evidence?:string};
type Props={
  links?:{index:number;title:string;node:string}[][];
  edges:Edge[];initial?:number;focus?:string;omitted?:number;
  progress?:{labels:Record<string,string>;suggested?:number};
  onAskConcept?:(concept:string,index:number)=>void;
  onPractice?:(edge:Edge,index:number)=>void;
  onSave?:(edge:Edge,index:number)=>void;
  openNote?:(index:number)=>(()=>void)|undefined;
  disabled?:boolean;
};

/** Partition by shared concept. Every relationship is drawn once, in document
 * flow. Label width, user font size and the number of components are unbounded. */
export function branches(edges:Edge[],focus:string){
  const pending=new Set(edges.map((_,i)=>i)), groups:{root:string;indices:number[]}[]=[];
  while(pending.size){
    const degrees=new Map<string,number>();
    for(const i of pending){
      for(const label of [edges[i].start,edges[i].end])degrees.set(label,(degrees.get(label)||0)+1);
    }
    const root=focus&&degrees.has(focus)?focus:Array.from(degrees.keys()).sort((a,b)=>degrees.get(b)!-degrees.get(a)!)[0];
    const indices=Array.from(pending).filter(i=>edges[i].start===root||edges[i].end===root);
    for(const i of indices)pending.delete(i);
    groups.push({root,indices});
  }
  return groups;
}

type Branch = {label:string; size:number; depth:number; children:{via:number; branch:Branch}[]};

/** Render a branching path once per concept. Mixed-direction graphs, cycles,
 * large graphs and converging paths fall back to the relationship explorer. */
export function directedForest(edges:Edge[],focus:string):Branch[]|null {
  if (edges.length < 3 || edges.length > 10) return null;
  const from=new Map<string,number[]>(), children=new Set<string>();
  const nodes=edges.slice();
  for(const [i,e] of edges.entries()){
    if(children.has(e.end))return null;
    children.add(e.end);
    if(!from.has(e.start))from.set(e.start,[]);
    from.get(e.start)!.push(i);
  }
  // A bare symbol can have a numeric example elsewhere on the same page.
  // Group it visually with a dashed divider. It is not a new fact or quiz ID.
  for(const label of Array.from(from.keys())){
    if(children.has(label))continue;
    const match=/^([A-Za-zΑ-Ωα-ω](?:_\d{1,3})?)\s*(?:等于|[=＝])\s*[+-]?(?:\d+\s*\/\s*[1-9]\d*|\d+\.?\d*|\.\d+)$/.exec(label);
    if(!match || !children.has(match[1]) || edges.some(e=>e.start===match[1]))continue;
    const variable=match[1];
    if(!from.has(variable))from.set(variable,[]);
    from.get(variable)!.push(nodes.length);
    nodes.push({start:variable,relation:'取值',end:label});
    children.add(label);
  }
  let reached=0;
  function tree(label:string):Branch{
    const next=(from.get(label)||[]).map(i=>({via:i,branch:tree(nodes[i].end)}));
    reached+=next.length;
    return {label,children:next,size:next.reduce((n,c)=>n+c.branch.size,0)||1,
      depth:Math.max(0,...next.map(c=>c.branch.depth+1))};
  }
  // Unique incoming edges make a cycle unreachable from any root. The count
  // check also rejects disjoint cycles so we never silently drop a relation.
  const roots=Array.from(from.keys()).filter(k=>!children.has(k)).map(tree);
  if(reached!==nodes.length || !roots.some(x=>x.depth>1) ||
     roots.some(x=>x.size>4||x.depth>4) || roots.length>3)return null;
  return roots.sort((a,b)=>Number(b.label===focus)-Number(a.label===focus)||b.depth-a.depth);
}

// A simple chain is easier to follow in reading order. Keep the original
// edge indices for notes and questions even when the model shuffled them.
function pathOrder(edges:Edge[]){
  if(edges.length<2||edges.length>5)return null;
  const next=new Map(edges.map((e,i)=>[e.start,i]));
  const ends=new Set(edges.map(e=>e.end));
  const heads=edges.filter(e=>!ends.has(e.start));
  if(next.size!==edges.length||ends.size!==edges.length||heads.length!==1)return null;
  const order:number[]=[];
  let node=heads[0].start;
  while(next.has(node)){
    const i=next.get(node)!;
    order.push(i);
    next.delete(node);
    node=edges[i].end;
  }
  return order.length===edges.length?order:null;
}

export function ConceptMap({edges,initial,focus='',omitted=0,progress,links,onAskConcept,onPractice,onSave,openNote,disabled}:Props){
  const suggested=progress?.suggested;
  const [selection,setSelection]=useState(initial ?? suggested ?? 0);
  const selected=edges[selection]?selection:0, edge=edges[selected];
  const jumpToNote=openNote?.(selected);
  const [subject,setSubject]=useState('');
  const [recalling,setRecalling]=useState(false),[shown,setShown]=useState(false);
  const [startAt,setStartAt]=useState(0);
  const [layoutHeight,setLayoutHeight]=useState(0);
  const recall=useRef<HTMLDialogElement>(null);
  const section=useRef<HTMLElement>(null);
  const trigger=useRef<HTMLButtonElement>(null);
  useEffect(()=>{
    if(!recalling)return;
    const modal=recall.current;
    modal?.showModal();
    return ()=>{modal?.close();trigger.current?.focus({preventScroll:true})};
  },[recalling]);
  const covered=recalling&&!shown;
  const trail=useMemo(()=>pathOrder(edges),[edges]);
  const forest=useMemo(()=>!trail && !subject ? directedForest(edges,focus) : null,[trail,edges,focus,subject]);
  const [overview,setOverview]=useState(()=>!window.matchMedia('(max-width: 540px)').matches);
  const detail=useRef<HTMLDivElement>(null);
  const canvas=useRef<HTMLDivElement>(null);
  const concepts=useMemo(()=>Array.from(new Set(edges.flatMap(e=>[e.start,e.end]))),[edges]);
  const groups=useMemo(()=>branches(edges,subject||focus),[edges,subject,focus]);
  const visible=subject?groups.filter(g=>g.root===subject):groups;
  const normal=subject?(visible[0]?.indices||[]):trail||edges.map((_,i)=>i);
  const order=recalling?[...normal.slice(startAt),...normal.slice(0,startAt)]:normal;
  const index=order.indexOf(selected);
  if(!edge)return <p role="status">这份材料没有可展开的关系。可以换一段原文再试。</p>;
  function choose(i:number,go=false){
    setSelection(i);setShown(false);recall.current?.scrollTo(0,0);
    requestAnimationFrame(()=>{
      const active=Array.from(canvas.current?.querySelectorAll<HTMLElement>('[aria-pressed=true]')||[]).find(n=>n.offsetWidth);
      if(active&&canvas.current){
        const box=canvas.current.getBoundingClientRect(),pos=active.getBoundingClientRect();
        if(pos.left<box.left||pos.right>box.right) canvas.current.scrollLeft+=pos.left-box.left-16;
        if(pos.top<box.top||pos.bottom>box.bottom) canvas.current.scrollTop+=pos.top-box.top-16;
      }
      if(go)detail.current?.scrollIntoView({block:'nearest'});
    });
  }
  function move(step:number){
    if(order.length)choose(order[(index+step+order.length)%order.length]);
  }
  function filter(label:string){
    setSubject(label);
    if(label){
      const i=edges.findIndex(e=>e.start===label||e.end===label);
      if(i!==-1)choose(i);
    }
  }
  const mark=(i:number)=>{
    const label=progress?.labels[i];
    return label?<small className="map-mark" data-solved={label==='上次答对'}>{label}</small>:null;
  };
  const nearby=(links?.[selected]??[]).filter(x=>edges[x.index] && x.index!==selected);
  const triple=(e:Edge)=>e.start+' → '+e.relation+' → '+e.end;
  function draw(node:Branch,incoming?:number):React.ReactNode {
    const source=node.children.some(c=>c.via===selected);
    return <div className="concept-tree" key={node.label}>
      <button type="button" className="concept-node" onClick={()=>filter(node.label)}
        title={'聚焦 '+node.label} data-emphasis={source?'start':incoming===selected?'end':undefined}>
        {node.label}
      </button>
      {!!node.children.length && <div className="concept-fork">
        {node.children.map(({via,branch})=>{
          if(via>=edges.length)return <div key={via} className="concept-route" style={{flexGrow:branch.size}}>
            <span className="concept-variant" title="同一变量的取值分组，不计入关系"><span>取值</span></span>
            {draw(branch,via)}
          </div>;
          const relation=edges[via];
          return <div key={via} className="concept-route" style={{flexGrow:branch.size}}>
            <button type="button" className="concept-transition"
              aria-pressed={via===selected} aria-label={triple(relation)} onClick={()=>choose(via,true)}>
              <span>{relation.relation}</span>{mark(via)}<i aria-hidden="true"/>
            </button>
            {draw(branch,via)}
          </div>;
        })}
      </div>}
    </div>;
  }
  const content=<>
    <div className="concept-toolbar">
      {recalling?<span>先在心里补全这条关系</span>:<label><span>聚焦概念</span><select value={subject} onChange={e=>filter(e.target.value)}>
        <option value="">全部 {concepts.length} 个概念</option>
        {concepts.map(c=><option key={c} value={c}>{c}</option>)}
      </select></label>}
      <div>
        {!recalling&&<button type="button" onClick={()=>setOverview(!overview)}>{overview?'逐条读':'展开关系图'}</button>}
        <button type="button" ref={trigger} onClick={()=>{
          if(!recalling){
            setLayoutHeight(section.current?.offsetHeight||0);
            setStartAt(Math.max(0,index));
          }
          setRecalling(!recalling);setShown(false);
        }}>
          {recalling?'退出回想':'遮住结果'}
        </button>
      </div>
    </div>
    {overview&&!recalling&&<div ref={canvas} className="concept-atlas" aria-label="概念关系可视化图谱">
      {trail&&!subject?<div className="concept-trail">
        {trail.map((i,n)=>{
          const e=edges[i];
          return <Fragment key={i}>
            <button type="button" className="trail-step" onClick={()=>filter(e.start)}
              data-emphasis={i===selected?'start':n&&trail[n-1]===selected?'end':undefined}>{e.start}</button>
            <button className="trail-link" type="button" aria-pressed={i===selected} aria-label={triple(e)}
              onClick={()=>choose(i,true)}><span>{e.relation}</span><i aria-hidden="true"/>{mark(i)}</button>
          </Fragment>;
        })}
        <button type="button" className="trail-step" onClick={()=>filter(edges[trail.at(-1)!].end)}
          data-emphasis={trail.at(-1)===selected?'end':undefined}>{edges[trail.at(-1)!].end}</button>
      </div>:<>
        {forest && <div className="concept-forest" data-columns={forest.length===2&&forest.every(x=>x.size===1)}>{forest.map(root=>draw(root))}</div>}
        <div className="concept-tree-fallback">{visible.map(group=><div className="concept-branch" key={group.root}>
        <button type="button" className="concept-root" title="聚焦这个概念" onClick={()=>filter(subject===group.root?'':group.root)}>
          {group.root}
        </button>
        <div className="concept-leaves">
          {group.indices.map(i=>{
            const e=edges[i],back=e.end===group.root;
            return <button key={i} aria-pressed={i===selected} aria-label={triple(e)} type="button"
              className={'concept-connection'+(back?' is-incoming':'')} onClick={()=>choose(i,true)}>
              <span className="concept-verb"><span>{e.relation}</span><i aria-hidden="true"/></span>
              <span className="concept-child">{back?e.start:e.end}{mark(i)}</span>
            </button>;
          })}
        </div>
      </div>)}</div></>}
    </div>}
    <div ref={detail} className="concept-detail" tabIndex={-1}>
      <div className="concept-count">
        <span>{subject?'相关关系':'关系'} {index+1} / {order.length}</span>
        {!recalling && progress && <div className="concept-progress">
        {progress.labels[selected] && <span>{progress.labels[selected]}</span>}
        {suggested !== undefined && suggested !== selected &&
          <button type="button" onClick={()=>{setSubject('');choose(suggested,true);}}>
            回到{progress.labels[suggested]}的关系 →
          </button>}
        </div>}
        {order.length>1&&<div>
          <button aria-label="上一条关系" type="button" onClick={()=>move(-1)}>←</button>
          <button aria-label="下一条关系" type="button" onClick={()=>move(1)}>→</button>
        </div>}
      </div>
      <div aria-live="polite" aria-atomic="true">
        <div className="concept-fact"><strong>{edge.start}</strong><span>{edge.relation}</span>
          {covered?<button type="button" className="concept-cover" onClick={()=>setShown(true)}>想好了，查看结果</button>:<strong>{edge.end}</strong>}
        </div>
        {!covered&&<>
          {edge.why&&<ChatMarkdown text={edge.why}/>}
          {edge.evidence?<details key={selected} className="concept-evidence" onToggle={e=>{
            if(e.currentTarget.open)detail.current?.scrollIntoView({block:'nearest'});
          }}>
            <summary>核对原句</summary><blockquote>{edge.evidence}</blockquote>
          </details>:<p className="concept-missing">这条关系没有可核对的原句。</p>}
        </>}
      </div>
      {!recalling && nearby.length>0 && <nav className="concept-nearby" aria-label="相邻关系">
        {nearby.map(link=><button type="button" key={link.index} onClick={()=>{
          if(subject&&!order.includes(link.index))setSubject('');
          choose(link.index,true);
        }}><span>{link.title}</span> {link.node} <span aria-hidden="true">↗</span></button>)}
      </nav>}
      {!covered&&<div className="practice-footer">
        {recalling&&<button type="button" className="practice-primary" onClick={()=>{
          if(index===order.length-1)setRecalling(false);else move(1);
        }}>{index===order.length-1?'结束回想':'回想下一条'}</button>}
        {!recalling&&onPractice&&<button type="button" disabled={disabled} className="practice-primary"
          onClick={()=>onPractice(edge,selected)}>考我这条</button>}
        {!recalling&&onAskConcept&&<button type="button" disabled={disabled} onClick={()=>onAskConcept('解释这个关系成立的条件，举个例子。'+triple(edge),selected)}>讲解这条</button>}
        {!recalling&&jumpToNote&&<button type="button" onClick={jumpToNote}>打开笔记</button>}
        {!recalling&&onSave&&<button type="button" onClick={()=>onSave(edge,selected)}>{jumpToNote?'另存':'记入笔记'}</button>}
      </div>}
    </div>
    {omitted>0&&<small>已略去 {omitted} 条未能核对的关系。</small>}
  </>;
  return <section ref={section} className="concept-explorer" aria-label="知识图谱"
    style={{minHeight:recalling?layoutHeight:undefined}}>
    {recalling?<dialog ref={recall} className="concept-recall" aria-label="图谱回想"
      onCancel={e=>{e.preventDefault();setRecalling(false);}}>
      {content}
    </dialog>:content}
  </section>;
}
