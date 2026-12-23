import {useEffect, useRef, useState} from 'react'
import {jsonBody, type Api} from './CalmApp'
import {DesktopDialog} from './DesktopDialog'
import type {CourseAsset} from './CourseFiles'
import type {Lesson} from './desktopData'
import {captureTap, newSelection, pageLabel, type ReviewStart, type Selection, type Tap} from './lessonPath'
import './LessonReview.css'

type Mark = Tap & {
  revision:number; unavailable?:boolean
  audio?:{segment:number; start_ms:number; links?:Link[]; context:{segment:number; text:string; start_ms:number}[]}
}
type Link = {link_id:string; material_id:string; name:string; page:number; printed_page:number|null; excerpt:string; scan:boolean; ocr:boolean}
type Requirement = {claim_id:string; quote:string; session:string; source:string; status:string;
  required:boolean|null; label:string; start_ms?:number; page?:number}
type Plan = {
  mark:Mark; version:string; topic:string; gaps:string[]; requirements:Requirement[]
  sessions:string[]; session:string|null
  steps:{links:Link[]; role:string; label:string; why:string; stop:string}[]
  practice:{label:string; action:string; link_id:string}[]
}
type Props = {
  request:Api; initial:ReviewStart; assets:CourseAsset[]; lessons:Lesson[]
  close:()=>void; open:(entry:ReviewStart, link:Link)=>void; practice:(entry:ReviewStart,id:string)=>void
}
const roles:Record<string,string> = {primary:'主教材', supplement:'补充教材', slides:'课堂讲义',
  homework:'作业', syllabus:'教学大纲', notice:'课程通知'}
const states:Record<string,string> = {active:'本次', confirmed:'你已确认', conflict:'有冲突', unconfirmed:'发言人待核对',
  historic:'往年', superseded:'已修订', application:'后续应用', conditional:'附有条件'}
const clock = (ms:number)=> Math.floor(ms/60000)+':'+String(Math.floor(ms/1000)%60).padStart(2,'0')

export function LessonReview(props:Props){
  const [id, setId] = useState(props.initial.lesson)
  const lesson = props.lessons.find(l=>l.id===id&&!l.cancelled)
  return <div className="lesson-panel"><DesktopDialog title="课堂疑点与补读" close={props.close}>
    <div className="lesson-review">
      {props.lessons.length>1 || !lesson ? <label>课次<select value={id} onChange={e=>setId(e.target.value)}>
        <option value="">选择所学的课次</option>
        {props.lessons.filter(l=>!l.cancelled).map(l=><option key={l.id} value={l.id}>
          {l.course} · {new Date(l.starts*1000).toLocaleString()} {l.chapter}
        </option>)}
      </select></label> : <strong>{lesson?.course}</strong>}
      {lesson ? <LessonBody key={id} {...props} lesson={lesson}/> :
        <p>选择课次后可以保存页码、回听和整理资料。若还没有课次，请先在课程的上课安排里添加。</p>}
    </div>
  </DesktopDialog></div>
}

function LessonBody({request, initial, lesson, assets, open, practice}:Props & {lesson:Lesson}){
  const url = 'classroom/lessons/'+lesson.id
  const files = assets.filter(a=>((a.course_id===lesson.course_id && (!a.lesson_id||a.lesson_id===lesson.id))
    || (!a.course_id&&a.id===lesson.material_id)) && /\.(pdf|pptx?|md|txt)$/i.test(a.name))
  const preset = initial.lesson===lesson.id ? initial : {lesson:lesson.id, material:initial.material, page:initial.page}
  const [version,setVersion] = useState(0)
  const [choices,setChoices] = useState<Selection[]>([])
  const [marks,setMarks] = useState<Mark[]>([])
  const [active,setActive] = useState('')
  const [plan,setPlan] = useState<Plan>()
  const [book,setBook] = useState(files.find(a=>a.id===preset.material)?.id||lesson.material_id||files[0]?.id||'')
  const [page,setPage] = useState(String(preset.page||1))
  const [showInput,setShowInput] = useState(!!preset.material||!!preset.recording)
  const [editing,setEditing] = useState(false)
  const [annotation,setAnnotation] = useState<{link:Link; annotation:string; annotation_version:string}>()
  const [text,setText] = useState('')
  const [image,setImage] = useState<Link>()
  const [feedback,setFeedback] = useState('')
  const [error,setError] = useState('')
  const [busy,setBusy] = useState(true)
  const [explanation,setExplanation] = useState('')
  const audio = useRef<HTMLAudioElement>(null)
  const retries = useRef(new Map<string,string>())
  const selected = marks.find(m=>m.mark_id===active)
  const endpoint = (id:string)=>'classroom/marks/'+id
  const entry = {lesson:lesson.id, mark:active, session:plan?.session||undefined}

  function idFor(key:string){
    const map = retries.current
    if(!map.has(key)) map.set(key,crypto.randomUUID())
    return map.get(key)!
  }
  async function run(fn:()=>Promise<void>){
    setError(''); setFeedback(''); setBusy(true)
    try { await fn() }
    catch(e){
      if([403,404,409].includes((e as {status:number}).status)){setPlan(undefined); setAnnotation(undefined);setImage(undefined)}
      setError((e as Error).message||'网络中断，请重试。')
    } finally {setBusy(false)}
  }
  async function show(id:string, session?:string){
    setActive(id);setAnnotation(undefined);setPlan(undefined);setEditing(false);setImage(undefined);setExplanation('')
    if(id) setPlan(await request(endpoint(id)+'/route',jsonBody({session})))
  }
  async function refresh(id?:string){
    const [data,rows] = await Promise.all([request(url+'/reading'),request(url+'/marks')])
    setVersion(data.revision)
    setChoices(data.sources.map((s:Selection)=>({...newSelection(s.role,s.material_id),printed_offset:s.printed_offset})))
    setMarks(rows)
    const current:Mark|undefined=rows.find((m:Mark)=>m.mark_id===id)||rows[0]
    if(!current) setShowInput(true)
    if(current?.unavailable){setActive(current.mark_id);setPlan(undefined);setShowInput(true);setEditing(true)}
    else await show(current?.mark_id||'',current?.mark_id===preset.mark?preset.session:undefined)
  }
  useEffect(()=>{void run(()=>refresh(preset.mark))},[])
  function replace(index:number,fields:Partial<Selection>){
    setChoices(choices.map((s,i)=>i===index?{...s,...fields}:s))
  }
  function changeMark(correct:boolean){
    if(correct && selected){setBook(selected.material_id||files[0]?.id||'');setPage(String(selected.page||1))}
    setShowInput(true);setEditing(correct)
  }
  async function save(){
    const tap = captureTap(book, Number(page))
    let row:Mark
    if(editing && selected){
      row=await request(endpoint(active),jsonBody({revision:selected.revision, page:tap.page,
        material_id:book,file_revision:book},'PATCH'))
    } else {
      const signature = JSON.stringify([book,tap.page,preset.recording,preset.offset])
      tap.mark_id=idFor(signature)
      if(preset.recording){tap.recording_id=preset.recording;tap.offset_ms=preset.offset||0}
      row=await request(url+'/marks',jsonBody(tap,'PUT'))
      retries.current.delete(signature)
    }
    setShowInput(false)
    await refresh(row.mark_id)
    setFeedback('疑点已保存')
  }
  async function action(kind:string, fields:Record<string,unknown>){
    if(!plan)throw Error('请先刷新补读路线')
    const body = {kind,version:plan.version,session:plan.session,...fields}
    const signature=JSON.stringify(body)
    const value=await request(endpoint(active)+'/action',jsonBody({...body,request_id:idFor(signature)}))
    retries.current.delete(signature)
    return value
  }
  async function annotate(link:Link){
    const data=await action('annotation',{link_id:link.link_id})
    setText(''); setAnnotation({link,...data})
  }
  async function append(){
    if(!annotation)return
    await action('annotate',{link_id:annotation.link.link_id, annotation_version:annotation.annotation_version,content:text})
    setFeedback('已将补记追加到 '+annotation.link.name+' · '+pageLabel(annotation.link))
    setText(''); setAnnotation(undefined)
  }
  function play(ms:number){
    const player=audio.current
    if(!player)return
    player.currentTime=ms/1000
    void player.play().catch(()=>setError('无法自动回听，请点播放器。'))
  }
  const fileOptions=files.map(a=><option key={a.id} value={a.id}>{a.name}</option>)
  return <>
    <details className="lesson-sources">
      <summary>教材、讲义与作业 · 已选 {choices.length} 份</summary>
      <p>先在同课资料里上传文件，再按用途选择。印页不确定就留空。</p>
      {choices.map((s,i)=><div className="lesson-file" key={i}>
        <select aria-label={'资料用途 '+(i+1)} value={s.role} onChange={e=>replace(i,{role:e.target.value})}>
          {Object.entries(roles).map(([v,n])=><option value={v} key={v}>{n}</option>)}
        </select>
        <select aria-label={'资料文件 '+(i+1)} value={s.material_id} onChange={e=>replace(i,newSelection(s.role,e.target.value))}>
          <option value="">选择文件</option>{fileOptions}
        </select>
        <input aria-label={'PDF 页减印页 '+(i+1)} type="number" placeholder="PDF 页减印页" min="-6000" max="6000"
          value={s.printed_offset??''} onChange={e=>replace(i,{printed_offset:e.target.value===''?null:Number(e.target.value)})}/>
        <button aria-label={'移除资料 '+(i+1)} onClick={()=>setChoices(choices.filter((_,k)=>k!==i))}>移除</button>
      </div>)}
      <div className="lesson-actions">
        <button disabled={busy||choices.length>=10} onClick={()=>setChoices([...choices,newSelection(
          Object.keys(roles).find(role=>!choices.some(s=>s.role===role))||'supplement','')])}>添加资料</button>
        <button className="desktop-primary" disabled={busy||choices.some(s=>!s.material_id)}
          onClick={()=>void run(async()=>{
            await request(url+'/reading',jsonBody({revision:version,sources:choices},'PUT'))
            await refresh(active);setFeedback('已按最新资料重新定位')
          })}>保存资料</button>
      </div>
    </details>
    <div className="lesson-actions">
      {marks.length>0&&<select aria-label="切换疑点" value={active} disabled={busy} onChange={e=>void run(()=>show(e.target.value))}>
        {marks.map(m=><option key={m.mark_id} value={m.mark_id}>{m.unavailable?'原页已移走':
          (files.find(a=>a.id===m.material_id)?.name||'原页')+' · 第 '+m.page+' 页'}
          {m.offset_ms!=null?' · '+clock(m.offset_ms):' · 只标页'}</option>)}
      </select>}
      <button disabled={busy} onClick={()=>changeMark(false)}>新增疑点</button>
      {selected&&<button disabled={busy} onClick={()=>changeMark(true)}>校正页码</button>}
      <button disabled={busy} onClick={()=>void run(()=>refresh(active))}>刷新补读</button>
    </div>
    {showInput&&<div className="lesson-input">
      <p>{editing?'校正位置，保留原始时间点。':preset.recording?
        '标记录音 '+clock(preset.offset||0)+' 和以下原页。':'只保存当前页面，不关联录音。'}</p>
      <div className="lesson-actions">
        <select aria-label="疑点所在文件" value={book} onChange={e=>setBook(e.target.value)}>
          <option value="">选择同课资料</option>{fileOptions}
        </select>
        <label>物理页<input type="number" min="1" max="6000" value={page} onChange={e=>setPage(e.target.value)}/></label>
        <button disabled={busy||!book||!Number.isInteger(Number(page))||Number(page)<1||Number(page)>6000}
          className="desktop-primary" onClick={()=>void run(save)}>{editing?'保存校正':'保存疑点'}</button>
      </div>
    </div>}
    {(busy||error||feedback)&&<p role={error?'alert':'status'} className="lesson-message">
      {busy?'正在核对本课资料…':error||feedback}
    </p>}
    {plan&&<>
      {plan.mark.recording_id&&<div className="lesson-sound">
        <strong>课堂原声 · {clock(plan.mark.offset_ms||0)}</strong>
        <audio ref={audio} controls preload="metadata" src={'/api/classroom/recordings/'+plan.mark.recording_id+'/audio'}/>
        {plan.mark.audio ? <>
          <button onClick={()=>play(plan.mark.audio!.start_ms)}>从前一句回听</button>
          {plan.mark.audio.context.map(s=><button key={s.segment} className="lesson-utterance"
            aria-current={s.segment===plan.mark.audio!.segment} onClick={()=>play(s.start_ms)}>{clock(s.start_ms)}　{s.text}</button>)}
          {!!plan.mark.audio.links?.length&&<details className="lesson-audio-links">
            <summary>这段原声涉及的资料（{plan.mark.audio.links.length}）</summary>
            <div className="lesson-actions">{plan.mark.audio.links.map(link=>
              <button key={link.link_id} disabled={busy}
                onClick={()=>void run(async()=>open(entry,await action('open',{link_id:link.link_id})))}>
                {link.name} · {pageLabel(link)}
              </button>)}</div>
          </details>}
        </> : <p>标记附近还没有可核对的转写。</p>}
      </div>}
      <div className="lesson-actions">
        <h3>{plan.topic||'这一页'} · 补读路线</h3>
        <button disabled={busy} onClick={()=>void run(async()=>{
          const data=await request('workspace/classroom-step',jsonBody({asset_id:plan.mark.material_id,page:plan.mark.page}))
          setExplanation(data.explanation||data.reason)
        })}>讲讲这一页</button>
      </div>
      {explanation&&<p>{explanation}</p>}
      {plan.sessions.length>1&&<label>考核场次<select value={plan.session||''} disabled={busy}
        onChange={e=>void run(()=>show(active,e.target.value||undefined))}>
        <option value="">选择本次考核</option>{plan.sessions.map(s=><option key={s}>{s}</option>)}</select></label>}
      {plan.requirements.length>0&&<details className="lesson-claims" open={plan.requirements.some(r=>r.status==='conflict'||r.status==='unconfirmed')}>
        <summary>本课要求与依据</summary>
        {plan.requirements.map(r=><p key={r.claim_id}>
          <b>{states[r.status]} · {r.session} · {r.required===null?'':r.required?'要求':'不要求'}{r.label}</b>
          {r.source==='audio'&&r.start_ms!=null?<button onClick={()=>play(r.start_ms!)}>{clock(r.start_ms)}</button>:
            <small> · {roles[r.source]}第 {r.page} 页</small>}
          <span>“{r.quote}”</span>
          {r.required!==null&&['conflict','unconfirmed'].includes(r.status)&&<button disabled={busy}
            onClick={()=>void run(async()=>{await action('confirm',{claim_id:r.claim_id});await show(active,plan.session||undefined)})}>
            确认以这条为准</button>}
        </p>)}
      </details>}
      {plan.gaps.length>0&&<ul className="lesson-gaps">{plan.gaps.map((gap,i)=><li key={i}>{gap}</li>)}</ul>}
      <ol className="lesson-steps">{plan.steps.map((s,i)=><li key={i}>
        <strong>{s.label} · {s.links[0].name}</strong>
        <p>{s.why} {s.stop}</p>
        <div className="lesson-actions">{s.links.map(link=><button key={link.link_id} disabled={busy}
          className={s.role==='resume'?'desktop-primary':'desktop-outline'}
          onClick={()=>void run(async()=>open(entry,await action('open',{link_id:link.link_id})))}>
          {s.role==='resume'?'返回 ':''}{pageLabel(link)}
        </button>)}</div>
        <details>
          <summary>查看出处与批注</summary>
          {s.links.map(p=><div key={p.link_id} className="lesson-excerpt">
            <small>{pageLabel(p)}{p.ocr?' · 识别文字':''}</small>
            <p>{p.excerpt||'此页暂无文字，请看原图。'}</p>
            <div className="lesson-actions">
              {p.name.toLowerCase().endsWith('.pdf')&&<button onClick={()=>setImage(image===p?undefined:p)}>查看原图</button>}
              <button disabled={busy} onClick={()=>void run(()=>annotate(p))}>追加批注</button>
            </div>
            {image===p&&<img alt={p.name+' '+pageLabel(p)}
              src={'/api/'+endpoint(active)+'/image/'+p.link_id+'?version='+plan.version+
                (plan.session?'&session='+encodeURIComponent(plan.session):'')} onError={()=>setError('请刷新路线或打开原页。')}/>}
            {annotation?.link===p&&<>
              <p>{annotation.annotation||'本页还没有批注'}</p>
              <textarea aria-label="追加内容" placeholder="写下理解或疑问" maxLength={2000}
                value={text} onChange={e=>setText(e.target.value)}/>
              <button disabled={!text.trim()||busy} onClick={()=>void run(append)}>写回原页</button>
            </>}
          </div>)}
        </details>
      </li>)}</ol>
      <div className="lesson-actions">{plan.practice.map(item=><button key={item.action} disabled={busy}
        className="desktop-primary" onClick={()=>void run(async()=>{
          const receipt = await action('quiz',{link_id:item.link_id,action:item.action})
          practice(entry,receipt.activity_id)
        })}>练习 · {item.label}</button>)}</div>
    </>}
  </>
}
