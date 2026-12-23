import {useState, type ComponentProps} from 'react'
import {LabTable} from './StudySheet'
import {learnerRequest} from './evidence'
import {chartPoint, display, signed, pickPulse, pickTime, type Impedance, type Trace, type Send} from './experiments'

type CSV = {name:string; audit:{observed:string[];check:string[];table:ComponentProps<typeof LabTable>['table']}}
type FileInfo = {id:string; name:string; course_id:string}

export function MeasuredData({path,course}:{path:string;course:string}){
  const [files,setFiles] = useState<FileInfo[]>()
  const [data,setData] = useState<CSV>()
  const [busy,setBusy] = useState(false)
  const [error,setError] = useState('')
  async function load(id?:string) {
    setError(''); setBusy(true); setData(undefined)
    try{
      if(id) setData(await learnerRequest<CSV>(path+'/csv/'+encodeURIComponent(id)))
      else setFiles((await learnerRequest<FileInfo[]>('files')).filter(f=>f.course_id===course&&/\.csv$/i.test(f.name)))
    }catch{ setError('文件已移走或暂时无法读取，请重新选择。') }
    finally{setBusy(false)}
  }
  return <details onToggle={e=>{if(e.currentTarget.open&&!files)void load()}}>
    <summary>另看实测数据 · 课程 CSV</summary>
    <small>按文件原始顺序核对缺测与时间间隔。保留空格和原行号，不参与模拟判分。</small>
    {busy&&<p role="status">正在核对原文件…</p>}
    {error&&<p role="alert">{error}</p>}
    {!files?.length&&files&&<p>本课还没有 CSV，可先到课程资料上传。</p>}
    <div className="work-actions">
      {files?.map(file=><button type="button" disabled={busy} key={file.id} onClick={()=>void load(file.id)}>{file.name}</button>)}
      <button type="button" disabled={busy} onClick={()=>void load()}>刷新文件</button>
    </div>
    {data&&<div className="lab-measured">
      <strong>文件记录 · {data.name}</strong>
      {data.audit.observed.map((line,i)=><p key={'o'+i}>{line}</p>)}
      {data.audit.check.map((line,i)=><p key={'c'+i}>{line}</p>)}
      <LabTable table={data.audit.table}/>
    </div>}
  </details>
}

function Reflection({value}:{value:Impedance}) {
  const {before,after} = value
  const [x0,y0]=chartPoint(before), [x1,y1]=chartPoint(after)
  return <div className="lab-plot">
    <svg viewBox="0 0 200 200" role="img" aria-label="反射系数复平面，空心为补偿前，实心为补偿后">
      <circle cx="100" cy="100" r="80" fill="none" stroke="currentColor" opacity=".5"/>
      <path d="M 14,100 H 186 M 100,14 V 186" fill="none" stroke="currentColor" opacity=".3"/>
      <g fontSize="10" fill="currentColor">
        <text x="144" y="115">实部</text><text x="107" y="31">虚部</text>
        <text x="80" y="114">0</text><text x="7" y="114">−1</text><text x="179" y="114">1</text>
      </g>
      <line x1={x0} y1={y0} x2={x1} y2={y1} stroke="currentColor" strokeDasharray="3,3"/>
      <circle cx={x0} cy={y0} r="6.5" stroke="#b65c19" strokeWidth="2" fill="none"/>
      <circle cx={x1} cy={y1} r="4.5" fill="#3265cf"/>
    </svg>
    <div>{[before,after].map((point,i)=><div className="lab-reading" key={i}>
      <strong>{i?'● 补偿后':'○ 补偿前'} · {point.matched?'匹配':'不匹配'}</strong>
      <span>{signed(point.r,point.residual)} Ω</span>
      <span>Γ = {signed(point.real,point.imag)}</span>
      <span>驻波比 {display(point.swr)}{point.swr===null?' · 全反射':''}</span>
    </div>)}</div>
  </div>
}

export function SeriesBench({value,send}:{value:Impedance;send?:Send}){
  const [load,setLoad]=useState({r:value.r,x:value.x,xs:value.xs})
  const [edited,change]=useState(false)
  const controls = [['r','电阻 R',0,150],['x','负载电抗 X',-100,100],['xs','串联电抗 Xₛ',-100,100]] as const
  return <>
    <Reflection value={value}/>
    {send&&<>
      {controls.map(([k,label,min,max])=><label className="lab-control" key={k}>
        <span>{label}</span>
        <input aria-label={label} type="range" min={min} max={max} value={load[k]}
          onChange={e=>{change(true);setLoad({...load,[k]:Number(e.target.value)})}}/>
        <output>{display(load[k])} Ω</output>
      </label>)}
      <div className="work-actions">
        <button type="button" className="work-primary" onClick={()=>void send('simulate',load)}>核对参数</button>
        <button type="button" onClick={()=>{change(true);setLoad({...load,xs:-load.x})}}>令 Xₛ = −X</button>
        {edited&&<small>图中仍为上次核对值</small>}
      </div>
    </>}
  </>
}

export function PulseBench({value,send}:{value:Trace;send?:Send}){
  const [position,setPosition] = useState(value.position)
  const [marks,setMarks] = useState<number[]>(value.emit==null?[]:[value.emit,value.echo!])
  const [cursor,setCursor] = useState(0)
  const path = value.samples.map((v,i)=>(i?'L':'M')+i+','+(96-v*84).toFixed(2)).join(' ')
  const pending = position!==value.position
  const select = (time:number)=>{setCursor(time);setMarks(before=>pickPulse(before,time))}
  return <>
    <div className="lab-reading">
      <strong>模拟时域波形 · 波速 {display(value.speed/1e8)} × 10⁸ m/s</strong>
      <small>横轴为时间（μs），纵轴为相对幅度。图中断点位于 {display(value.position)} m。</small>
    </div>
    <svg className="lab-wave" viewBox="0 0 320 118" role="img" aria-label="发射与回波波形"
      onClick={e=>{
        if(!send||pending)return
        const rect=e.currentTarget.getBoundingClientRect()
        select(pickTime((e.clientX-rect.left)/rect.width,value))
      }}>
      {[0,.5,1,1.5,2,2.5,3].map(t=><g key={t} transform={'translate('+(20+t*100)+' 0)'}>
        <path d="M 0 8 V 98" stroke="currentColor" opacity=".18"/>
        <text y="112" fontSize="10" textAnchor={t===3?'end':'middle'} fill="currentColor">{t}</text>
      </g>)}
      <path d={path} fill="none" stroke="#336aca" strokeWidth="2"/>
      {!pending&&marks.map((time,i)=><line key={i} x1={20+time*100} x2={20+time*100}
        y1="6" y2="100" stroke={i?'#b8591b':'#168065'} strokeWidth="2"/>)}
    </svg>
    {send&&<label className="lab-control">断点位置
      <input type="range" min="1" max="210" step="0.5" aria-label="断点位置" value={position}
        onChange={e=>{setPosition(Number(e.target.value));setMarks([])}}/>
      <output>{display(position)} m</output>
    </label>}
    {send&&pending?<button type="button" onClick={()=>void send('simulate',{position})}>移动断点</button>:<>
      {send&&<>
        <p>在图上依次点发射峰和回波峰，也可用下方光标选择。</p>
        <label className="lab-control">时间光标
          <input type="range" aria-label="时间光标" min={value.min_us} max={value.max_us} step=".01"
            value={cursor} onChange={e=>setCursor(Number(e.target.value))}/>
          <output>{cursor.toFixed(2)} μs</output>
        </label>
        <div className="work-actions">
          <button type="button" onClick={()=>select(cursor)}>{marks.length===1?'标回波':'标发射'}</button>
          <span>发射 {marks[0]?.toFixed(2)??'—'} · 回波 {marks[1]?.toFixed(2)??'—'} μs</span>
          <button type="button" className="work-primary" disabled={marks.length!==2}
            onClick={()=>void send('simulate',{position,emit:marks[0],echo:marks[1]})}>重算距离</button>
        </div>
      </>}
      {value.estimate!=null&&<p role="status">上次估计 {display(value.estimate)} m · {value.on_peaks?'两处读数在峰顶附近':'标记偏离峰顶，请核对发射和回波'}</p>}
    </>}
  </>
}
