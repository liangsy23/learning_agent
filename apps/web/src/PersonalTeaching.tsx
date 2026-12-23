import {useEffect, useRef, useState} from 'react'
import type {StudySource} from './StudyWorkspace'
import {announceHistory, answerReceipt, assistanceLabels, canReopen, correction, learnerRequest,
  recordPath, RequestError, statusLabel, type Assistance, type Detail, type Evidence, type History,
  type Receipt, type Reference, type Teaching} from './evidence'
import './PersonalTeaching.css'

type Open = {open:(source:StudySource)=>void}
const date = (ref:Reference) => new Date(ref.answered_at_ms).toLocaleDateString('zh-CN')
const failure = (e:unknown) => e instanceof RequestError ? e.message : '暂时没有收到回执，请检查连接后重试。'
const unavailable = (e:unknown) => e instanceof RequestError && [401,403,404,409].includes(e.status)

export function AssistanceField({value, change, disabled}:{value:Assistance;
  change:(value:Assistance)=>void; disabled?:boolean}) {
  return <label className="work-help">这次作答
    <select disabled={disabled} value={value} onChange={event=>change(event.target.value as Assistance)}>
      {Object.entries(assistanceLabels).map(([key,title])=><option key={key} value={key}>{title}</option>)}
    </select>
  </label>
}

function Original({item, open, onEdit}:{item:Evidence; onEdit?:()=>void}&Open) {
  const [busy, setBusy] = useState(false)
  const [error,setError] = useState('')
  const [hidden,setHidden] = useState(false)
  const [change,setChange] = useState('')
  const path = recordPath(item.id)
  async function act(edit?:object) {
    setBusy(true);setError('')
    try {
      if(edit) {
        await learnerRequest(path,'PATCH',edit)
        setHidden(true); announceHistory(); onEdit?.()
      } else {
        const current = await learnerRequest<Evidence>(path)
        if(canReopen(current)) open(current.source)
        else {setHidden(true);setError('原页已失效。')}
      }
    } catch(e) {setError(failure(e));if(unavailable(e))setHidden(true)}
    finally {setBusy(false)}
  }
  const withdrawn = item.state==='withdrawn'
  if(hidden)return error?<small role="alert">{error}</small>:null
  return <div className="work-record">
    <small>{[item.term,item.course,date(item),statusLabel(item.state)].filter(Boolean).join(' · ')}</small>
    <p>{item.question}</p>
    <p><b>我的原答</b> {item.answer} · {item.correct==null?'部分正确':item.correct?'正确':'答错'}</p>
    {item.reason&&<p><b>当时的思路</b> {item.reason}</p>}
    {item.feedback&&<details><summary>看当时的反馈</summary><p>{item.feedback}</p></details>}
    {item.correction?.kind&&item.correction.kind!=='clear'&&<small>已补充说明 · {{
      hint:'看过提示', solution:'看过解答', disputed:'题目存疑', guess:'猜测', withdraw:'已撤回'
    }[item.correction.kind]}{item.correction.timing==='after'?'（提交后）':item.correction.timing==='before'?'（提交前）':''}</small>}
    <div className="work-actions">
      {canReopen(item)&&<button type="button" disabled={busy} onClick={()=>void act()}>
        回看原页{item.source.page?' · 第 '+item.source.page+' 页':''}</button>}
      {onEdit&&!withdrawn&&item.source.asset_id&&<button type="button" disabled={busy}
        onClick={()=>void act({revision:item.revision,pinned:!item.pinned})}>
        {item.pinned?'取消收藏':'收藏关键图'}</button>}
      {onEdit&&<button type="button" disabled={busy} onClick={()=>void act(correction(withdrawn?'clear':'withdraw',item.revision))}>
        {withdrawn?'恢复使用':'撤回这条证据'}</button>}
    </div>
    {onEdit&&!withdrawn&&<div className="work-actions">
      <select aria-label="更正作答说明" value={change} disabled={busy} onChange={e=>setChange(e.target.value)}>
        <option value="">更正作答说明</option>
        <option value="hint:before">提交前看过提示</option><option value="hint:after">提交后才看提示</option>
        <option value="solution:before">提交前看过解答</option><option value="solution:after">提交后才看解答</option>
        <option value="guess">当时是猜的</option><option value="disputed">题目存疑</option>
        <option value="clear">撤销补充说明</option>
      </select>
      <button type="button" disabled={busy||!change} onClick={()=>void act(correction(change,item.revision))}>保存说明</button>
    </div>}
    {error&&<small role="alert">{error}</small>}
  </div>
}

export function HistoryPanel({open,changed}:Open&{changed:()=>void}) {
  const [data,setData] = useState<History>()
  const [offset,setOffset] = useState(0)
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  const [mode,setMode] = useState<'all'|'pinned'>('all')
  const limit = 8
  const serial = useRef(0)
  async function read(start=offset, view=mode) {
    const id = ++serial.current
    setBusy(true);setError('')
    try {
      const current = await learnerRequest<History>('assistant/evidence?limit='+limit+'&offset='+start+
        (view==='pinned'?'&pinned=true':''))
      if(id===serial.current) {
        setData(current);setOffset(start);setMode(view)
      }
    } catch(e) {if(id===serial.current){setError(failure(e)); setData(undefined)}}
    finally {if(id===serial.current)setBusy(false)}
  }
  useEffect(()=>{void read();return ()=>{serial.current++}},[])
  const refresh = ()=>{void read();changed()}
  async function toggle() {
    setBusy(true)
    try {
      await learnerRequest('assistant/evidence/settings','PUT',{enabled:!data?.enabled})
      setData(undefined);announceHistory();changed();await read(0,'all')
    } catch(e) {setBusy(false);setError(failure(e))}
  }
  return <article className="memory-card work-history">
    <div className="work-heading"><b>学习证据</b>
      {data?.available&&<button type="button" disabled={busy} onClick={()=>void toggle()}>
        {data.enabled?'关闭个人历史':'开启个人历史'}</button>}
    </div>
    {busy&&<small role="status">正在核对…</small>}
    {error&&<p role="alert">{error} <button type="button" onClick={()=>void read()}>重新读取</button></p>}
    {data&&(!data.available?<small>此服务未开放跨课历史。</small>:!data.enabled?
      <small>个人历史已关闭。原答仍会保留。</small>:data.restricted?
      <small>考核期间先独立完成，结束后再看原答。</small>:
      <details>
        <summary>查看原答与关键图</summary>
        <small>只用可核对的独立作答决定是否跳过。收藏和更正说明不会改动原答。</small>
        <div className="work-actions">
          <button type="button" disabled={busy} aria-pressed={mode==='all'} onClick={()=>void read(0,'all')}>全部记录</button>
          <button type="button" disabled={busy} aria-pressed={mode==='pinned'} onClick={()=>void read(0,'pinned')}>已收藏</button>
          <button type="button" disabled={busy} onClick={()=>void read()}>刷新记录</button>
        </div>
        {data.items.map(item=><details key={item.id} className="work-past">
          <summary>{item.pinned?'★ ':''}{date(item)} · {item.label} · {statusLabel(item.state)}</summary>
          <Original key={item.id+item.revision} item={item} open={open} onEdit={refresh}/>
        </details>)}
        {!data.items.length&&<p>{mode==='all'?'还没有可核对的作答。':'还没有收藏。'}</p>}
        <div className="work-actions">
          {offset>0&&<button disabled={busy} type="button" onClick={()=>void read(Math.max(0,offset-limit))}>上一页</button>}
          {offset+limit<data.total&&<button disabled={busy} type="button" onClick={()=>void read(offset+limit)}>下一页</button>}
        </div>
      </details>)}
  </article>
}

export function TeachingCard({summary,open,disabled}:Open&{summary:Teaching;disabled?:boolean}) {
  const [current,setCurrent] = useState<Detail>()
  const [record,setRecord] = useState<Evidence>()
  const [choice,choose] = useState<number>()
  const [reason,setReason] = useState('')
  const [help,setHelp] = useState<Assistance>('unknown')
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  const receipt = useRef<Receipt|undefined>(undefined)
  const serial = useRef(0)
  const path='agent/teaching/'+summary.run_id
  function reset() {choose(undefined);setReason('');setHelp('unknown');receipt.current=undefined}
  async function run(action:'load'|'submit'|'open'|'old'='load', old?:Reference) {
    const id=++serial.current
    setBusy(true);setError('');setRecord(undefined)
    try {
      const submit = action==='submit'&&!!current&&choice!==undefined
      if(submit)receipt.current=answerReceipt({choice,revision:current.revision,assistance:help,reason},receipt.current)
      const next = submit?await learnerRequest<Detail>(path+'/answer','POST',receipt.current):await learnerRequest<Detail>(path)
      if(id!==serial.current)return
      if(next.revision!==current?.revision||submit) reset()
      setCurrent(next)
      if(action==='open')open(next.source)
      if(action==='old'&&old&&next.records.some(r=>r.id===old.id)) {
        const original=await learnerRequest<Evidence>(recordPath(old.id))
        if(id===serial.current)setRecord(original)
      }
    } catch(e) {
      if(id!==serial.current)return
      setError(failure(e))
      if(unavailable(e)){reset();setCurrent(undefined)}
    } finally {if(id===serial.current)setBusy(false)}
  }
  useEffect(()=>{
    const update=()=>{setCurrent(undefined);void run()}
    update()
    window.addEventListener('alan-evidence-change',update)
    return ()=>{serial.current++;window.removeEventListener('alan-evidence-change',update)}
  },[summary.run_id,summary.revision])
  return <section className="work-teaching" aria-label="本题起点">
    {current&&<>
      <div className="work-heading"><b>{{probe:'先核对一步',repair:'只补这一步',skip:'从变化处开始',resume:'接回原题',paused:'回看原页'}[current.stage]}</b>
        <small>{current.skill}</small></div>
      <p>{current.feedback||current.reason}</p>
      {current.probe&&<fieldset disabled={disabled||busy}>
        <legend>{current.probe.prompt}</legend>
        {current.probe.image&&<img src={current.probe.image} alt="阻抗圆图上的红点"/>}
        <div className="work-options">{current.probe.options.map((text,i)=><button type="button" key={i}
          aria-pressed={i===choice} onClick={()=>choose(i)}>{text}</button>)}</div>
        <input aria-label="核对思路" maxLength={600} value={reason} onChange={e=>setReason(e.target.value)} placeholder="当时怎么想的（选填）"/>
        <div className="work-actions">
          <AssistanceField value={help} change={setHelp} disabled={busy}/>
          <button type="button" className="work-primary" disabled={choice===undefined} onClick={()=>void run('submit')}>核对这一步</button>
        </div>
      </fieldset>}
      {current.change&&<p>{current.change}。{current.limit}。</p>}
      <details><summary>为什么从这里开始</summary>
        {current.feedback&&<p>{current.reason}</p>}<p>共同步骤 · {current.common}</p>
        <div className="work-actions">{current.records.map(r=><button type="button" key={r.id} disabled={busy}
          onClick={()=>void run('old',r)}>看原答 · {date(r)} · {r.course}</button>)}</div>
        {record&&<Original key={record.id} item={record} open={open}/>}
      </details>
      {(current.source.asset_id||current.source.recording_id||current.source.note_id)&&
        <button type="button" disabled={busy} onClick={()=>void run('open')}>回到当前题目</button>}
    </>}
    {busy&&<small role="status">核对中…</small>}
    {error&&<p role="alert">{error} <button type="button" onClick={()=>void run()}>重新读取</button></p>}
  </section>
}
