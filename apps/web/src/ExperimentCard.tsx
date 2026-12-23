import {useEffect, useRef, useState} from 'react'
import {announceHistory, assistanceLabels, learnerRequest, RequestError, type Assistance} from './evidence'
import {AssistanceField} from './PersonalTeaching'
import {labPath, requestFor, signed, display, type Check, type Experiment, type Offer,
  type Send, type Request, type Values, type Impedance, type Trace} from './experiments'
import {SeriesBench, PulseBench, MeasuredData} from './ExperimentBench'
import type {StudySource} from './StudyWorkspace'
import './ExperimentCard.css'

type Place = {open:(source:StudySource)=>void; disabled?:boolean; onChat?:(id:string)=>void}

function Decision({lab,send}:{lab:Experiment;send:Send}) {
  const [values,set]=useState<Values>({})
  const [help,setHelp]=useState<Assistance>('unknown')
  const [reason,write]=useState('')
  const transfer=lab.state==='transfer'
  const series=lab.template==='impedance'
  const prompt=(transfer?lab.trial:lab.parameters)!
  const ready=series?!!values.direction && values.match!==undefined:
    values.meters!==undefined && (!prompt.scenario||!!values.missing)
  const buttons=(key:string,items:[string,string|boolean][]) =>
    <div className="work-options">{items.map(([v,label])=><button type="button" key={v}
      aria-pressed={values[key]===label} onClick={()=>set({...values,[key]:label})}>{v}</button>)}</div>
  return <section className="lab-decision">
    <strong>{transfer?'换条件 · 自己判断':'先预测 · 保留第一次判断'}</strong>
    {series?<>
      <p className="lab-case">负载 {signed(prompt.r,prompt.x)} Ω</p>
      <fieldset><legend>为了抵消虚部，串联电抗选什么方向？</legend>
        {buttons('direction',[['正电抗','positive'],['负电抗','negative']])}</fieldset>
      <fieldset><legend>假设虚部恰好抵消，此时能否匹配？</legend>
        {buttons('match',[['能匹配',true],['仍不匹配',false]])}</fieldset>
    </>:<>
      <p className="lab-case">波速 {display(prompt.speed/1e8)} × 10⁸ m/s · 往返时差 {prompt.delay_us} μs</p>
      <label>断点距端口多少米？
        <input type="number" step="any" min="0" max="1000000" inputMode="decimal" placeholder="输入距离，单位 m"
          value={typeof values.meters==='number'?values.meters:''}
          onChange={e=>{
            const next={...values}
            if(e.target.value==='')delete next.meters
            else next.meters=e.target.valueAsNumber
            set(next)
          }}/>
      </label>
      <div className="work-actions">
        <button type="button" aria-pressed={values.meters===null}
          onClick={()=>set({...values,meters:null})}>条件不足</button>
      </div>
      {prompt.scenario&&<fieldset>
        <legend>再看另一条线。{prompt.scenario}为什么不能直接测距？</legend>
        {buttons('missing',[['缺少波速','speed'],['没有往返时间','time'],['无法分辨回波','echo']])}
      </fieldset>}
    </>}
    {lab.hint?<p className="lab-hint">提示 · {lab.hint}</p>:
      <button type="button" onClick={()=>void send('hint')}>看一点提示</button>}
    <label className="lab-reason">判断依据（可选）
      <input maxLength={600} value={reason} onChange={e=>write(e.target.value)}/>
    </label>
    <div className="work-actions">
      {!lab.hint?<AssistanceField value={help} change={setHelp}/>:<small>已记录本次提示</small>}
      <button className="work-primary" type="button" disabled={!ready}
        onClick={()=>void send(transfer?'grade':'predict',values,help,reason)}>
        {transfer?'提交新判断':'记录预测并验证'}</button>
    </div>
  </section>
}

function Feedback({items}:{items:Check[]}) {
  return <div className="lab-results">
    {items.map(item=><div key={item.skill_id} data-correct={item.correct}>
      <strong>{item.label} · {item.correct?'正确':'需要再看'}</strong>
      <p>{item.question}</p>
      <p>你的选择为「{item.answer}」。{item.feedback}</p>
    </div>)}
  </div>
}

function Bench({lab,send,path}:{lab:Experiment;send:Send;path:string}){
  const done=lab.state==='done'
  const props={send:done?undefined:send,key:lab.revision}
  return <>
    {done?<section><strong>新条件判分</strong>
      <Feedback items={lab.evaluation!}/>
      <small>只记录实际核对的步骤。{lab.template==='impedance'?'未评估完整匹配网络设计。':''}</small>
    </section>:<strong>模拟验证 · 已调参 {lab.changes} 次</strong>}
    <details open={!done}><summary>首次预测 · {assistanceLabels[lab.prediction!.assistance]}</summary>
      <Feedback items={lab.prediction!.results}/>
    </details>
    {done&&<strong>上次模拟 · 保留原来的参数</strong>}
    <p>{lab.basis_formula}</p>
    {lab.template==='impedance'
      ?<SeriesBench key={props.key} value={lab.observation as Impedance} send={props.send}/>
      :<>
        <PulseBench key={props.key} value={lab.observation as Trace} send={props.send}/>
        {lab.source?.course_id&&<MeasuredData path={path} course={lab.source.course_id}/>}
      </>}
    <p>{lab.counterexample}</p>
    {!done&&<button className="work-primary" type="button" onClick={()=>void send('transfer')}>换一组条件独立判断</button>}
  </>
}

export function ExperimentCard({offer,open,disabled,onChat}:Place&{offer:Offer}){
  const path=labPath+'/'+encodeURIComponent(offer.opportunity_id)
  const [lab,update]=useState<Experiment>(offer)
  const [expanded,expand]=useState(false)
  const [busy,working]=useState(false)
  const [error,warn]=useState('')
  const [hidden,hide]=useState(false)
  const [retry,refresh]=useState(0)
  const last=useRef<Request|undefined>(undefined)
  const executing=useRef(false)
  const root=useRef<HTMLElement|null>(null)
  function fail(e:unknown) {
    if(e instanceof RequestError && [401,403,404].includes(e.status)){
      hide(true)
      return
    }
    warn(e instanceof RequestError?e.message:'还没收到回执。请重试原操作或重新读取。')
  }
  useEffect(()=>{
    let live=true,timer=0
    const load=async(n:number)=>{
      try {
        const view=await learnerRequest<Experiment>(path)
        if(!live||executing.current)return
        update(old=>old.revision<=view.revision?view:old)
        if(view.state==='pending'&&n<35)timer=window.setTimeout(()=>void load(n+1),n<6?1000:3000)
      }catch(e){if(live)fail(e)}
    }
    void load(0)
    return ()=>{live=false;window.clearTimeout(timer)}
  },[path,retry,offer.revision])
  useEffect(()=>{
    const id=window.setTimeout(()=>hide(true),Math.max(0,lab.expires-Date.now()))
    return ()=>window.clearTimeout(id)
  },[lab.expires])
  const send:Send=async(kind,values,assistance,reason)=>{
    if(executing.current||disabled)return
    executing.current=true;working(true);warn('')
    const data=requestFor({kind,revision:lab.revision,values,assistance,reason},last.current)
    last.current=data
    try {
      const current=await learnerRequest<Experiment>(path,'POST',data)
      last.current=undefined
      if(current.state==='dismissed'||(onChat&&!current.kept)){hide(true);return}
      update(current)
      if(kind==='grade')announceHistory()
      if(kind==='start'||kind==='revisit')expand(true)
      if(kind==='later')expand(false)
      if(['start','predict','transfer','grade','revisit'].includes(kind)) {
        requestAnimationFrame(()=>root.current?.scrollIntoView({block:'nearest'}))
      }
    }catch(e){fail(e)}
    finally{executing.current=false;working(false)}
  }
  async function resume() {
    if(lab.state==='done')return send('revisit')
    working(true);warn('')
    try {update(await learnerRequest<Experiment>(path));expand(true)}
    catch(e){fail(e)}
    finally{working(false)}
  }
  if(hidden||lab.state==='dismissed'||(lab.state==='pending'&&!error))return null
  const offered=lab.state==='offered'||lab.state==='later'
  return <section className="work-teaching lab-card" ref={root} aria-label="动手验证" aria-busy={busy}>
    {lab.state!=='pending'&&<>
      <div className="lab-meta">
        <span>动手验证 · 约 {lab.minutes} 分钟</span>
        {expanded&&<button type="button" onClick={()=>expand(false)}>收起</button>}
      </div>
      <h3>{lab.title}</h3>
      <fieldset disabled={busy||disabled}>
        {(offered||expanded)&&<>
          <p>{lab.focus}</p><small>{lab.fixed}</small>
        </>}
        {expanded&&lab.parameters&&(lab.state==='predict'||lab.state==='transfer')&&
          <Decision key={lab.state} lab={lab} send={send}/>}
        {expanded&&lab.observation&&<Bench lab={lab} path={path} send={send}/>}
        <div className="work-actions">
          {offered&&<button type="button" className="work-primary" onClick={()=>void send('start')}>试一次</button>}
          {lab.state==='offered'&&<button type="button" onClick={()=>void send('later')}>稍后</button>}
          {!offered&&!expanded&&<button type="button" onClick={()=>void resume()}>{lab.state==='done'?'回看验证结果':'继续验证'}</button>}
          <button type="button" onClick={()=>void send(lab.kept?'forget':'keep')}>{lab.kept?'移出跟进':'保留到跟进'}</button>
          {offered&&<button type="button" onClick={()=>void send('dismiss')}>本课不再推荐此实验</button>}
        </div>
      </fieldset>
      <details><summary>为什么建议我试这个？</summary>
        <p>{lab.why}</p><blockquote>{lab.basis}</blockquote>
        <small>实验模板 v{lab.version} · {new Date(lab.expires).toLocaleString('zh-CN')} 前有效</small>
      </details>
      <div className="lab-links">
        {(lab.source?.asset_id||lab.source?.recording_id||lab.source?.note_id)&&
          <button type="button" onClick={()=>open(lab.source!)}>回到原题</button>}
        {onChat&&<button type="button" onClick={()=>onChat(lab.conversation_id)}>打开原对话</button>}
      </div>
    </>}
    {error&&<p role="alert">{error} <button type="button" onClick={()=>{warn('');refresh(v=>v+1)}}>重新读取</button></p>}
  </section>
}

export function SavedExperiments(props:Place){
  const [items,set]=useState<Offer[]>([])
  const [failed,fail]=useState(false)
  const [attempt,again]=useState(0)
  useEffect(()=>{
    let live=true
    learnerRequest<{items:Offer[]}>(labPath).then(data=>{if(live)set(data.items)})
      .catch(()=>{if(live)fail(true)})
    return ()=>{live=false}
  },[attempt])
  if(failed)return <button type="button" onClick={()=>{fail(false);again(x=>x+1)}}>重新读取保留的实验</button>
  if(!items.length)return null
  return <section className="lab-saved">
    <h2 className="calm-page-title">保留的实践</h2>
    {items.map(item=><ExperimentCard key={item.opportunity_id} offer={item} {...props}/>)}
  </section>
}
