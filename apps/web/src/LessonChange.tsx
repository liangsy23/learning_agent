import {useState} from 'react'
import {CalmIcon} from './CalmIcon'
import './lessonChange.css'

export type Change = {
 id:string;lesson_id:string;course_id:string;course:string;old_starts:number;old_when:string;old_room?:string
 starts:number;ends:number;when:string;room:string;lead:number;remind_at:number;remind_when:string;zone:string
 state:'applied'|'changed'|'undone'|'ended'
}
export type LessonActions = {week:(change:Change)=>void;undo:(id:string)=>Promise<void>}

export function studyDate(at:number,timeZone:string){
 const fields=new Intl.DateTimeFormat('en-CA',{timeZone,year:'numeric',month:'numeric',day:'numeric'}).formatToParts(at*1000)
 const value=(type:string)=>Number(fields.find(f=>f.type===type)?.value)
 return new Date(value('year'),value('month')-1,value('day'))
}

export function ChangeReceipt({item,actions,updated,short=false}:{
 item:Change;actions:LessonActions;updated:()=>void;short?:boolean
}){
 const [busy,setBusy]=useState(false),[error,warn]=useState(''),[restored,mark]=useState(false)
 const state=restored?'undone':item.state
 if(!item.id)return null
 if(state==='undone')return <p className="lesson-change-status" role="status">已撤销本次调课，课表与提醒已恢复。</p>
 if(state==='changed')return <p className="lesson-change-status">之后又有变动，请以最新课表为准。</p>
 const active=state==='applied'&&item.starts>Date.now()/1000
 async function undo(){
   setBusy(true);warn('')
   try{await actions.undo(item.id);mark(true);updated()}
   catch(e){warn((e as Error).message||'未能撤销，请核对课表。')}
   finally{setBusy(false)}
 }
 const sameDay=item.when.split(' ')[0]===item.remind_when.split(' ')[0]
 return <section className={'lesson-change'+(short?' brief':'')} aria-label={'调课安排 · '+item.course}>
   <div className="change-from"><CalmIcon name="calendar"/><span>{item.course}</span></div>
   <div className="change-when"><span>{item.old_when}</span><CalmIcon name="forward"/><strong>{item.when}</strong></div>
   <div className="change-room">{item.room||'教室待定'}{item.lead>0&&<>　·　{sameDay?item.remind_when.slice(-5):item.remind_when} 提醒</>}</div>
   {active&&!short&&item.lead>0&&<p>安卓同步课表并允许通知后，在手机上提醒。</p>}
   {state==='ended'&&<p>这节课已结束</p>}
   <div className="change-buttons">
     <button type="button" onClick={()=>actions.week(item)}>查看课表</button>
     {active&&<button type="button" disabled={busy} onClick={()=>void undo()}>{busy?'正在恢复…':'撤销修改'}</button>}
   </div>
   {error&&<p role="alert">{error}</p>}
 </section>
}
