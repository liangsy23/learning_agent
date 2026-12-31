import {useState} from 'react'
import {CalmIcon} from './CalmIcon'
import {chatClock} from './chatFormatting'
import type {StudySource} from './StudyWorkspace'
import type {ReminderView} from './AgentClient'
import {ReminderStatus} from './ReminderReceipt'

type Reminder=Omit<ReminderView,'goal_id'>
export type ClassReminders={
 ready:boolean;find:(name:string)=>Reminder|undefined;open:(name:string)=>void
}

function ReminderLine({name,goal,edit}:{name:string;goal:Reminder;edit:()=>void}){
 const scheduled=goal.remind_at&&!['expired','invalid','removed','paused','posted'].includes(goal.delivery)
 return <button type="button" className="class-reminder" onClick={edit} data-delivery={goal.delivery}>
   <CalmIcon name="bell"/>
   <span className="class-reminder-text">
     <strong>{name}提醒{scheduled?' · 已安排':''}</strong>
     <ReminderStatus goal={goal}/>
   </span>
   <span className="class-reminder-edit">改时间</span>
 </button>
}

export type Notice={
 key:string; title:string; action?:string; course?:string; course_id?:string; days?:number; day?:string;
 anchors?:StudySource[]; early?:boolean; reason:string; status:string
}
export function FollowDate<T extends Notice>({entries,open,reminders,act,busy}:{
 entries:T[];open:(source:StudySource)=>void;reminders:ClassReminders;
 act:(item:T,op:string)=>void;busy:boolean
}){
 const [show,expand]=useState('')
 const [options,menu]=useState(false)
 const item=entries[0]
 const [,month,day]=item.day!.split('-').map(Number)
 const days=item.days!
 const date=month+' 月 '+day+' 日'
 const test=entries.find(i=>i.action==='exam'), work=entries.find(i=>i.action==='homework')
 const title=item.course+(test?'考试':'')
 const byDate=work?.early?date+'前交作业':date+'交作业'
 const anchors=work?.anchors||[]
 const section=work?'homework':'exam'
 const reminderTitle=work?item.course+' · '+byDate:title
 const primary=reminders.find(reminderTitle)
 const examReminder=work&&test?reminders.find(title):undefined
 return <article className="follow-date">
  <div className="follow-date-head">
   <span className="date-paper"><span>{month} 月</span>{day}</span>
   <div><small>{days>1?'还有 '+days+' 天':days===1?'明天':days===0?'今天':'待确认'}{test&&<button type="button" aria-label="回听考试安排" className="exam-evidence" aria-expanded={show==='exam'} onClick={()=>expand(show==='exam'?'':'exam')}>{test.reason.includes('–')?test.reason.split('日').at(-1)?.trim():'考试原话'}<CalmIcon name="sound"/></button>}</small>
    <h3>{title}</h3></div>
   <div className="fq-menu" onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget as Node))menu(false)}} onKeyDown={e=>{if(e.key==="Escape")menu(false)}}>
    <button type="button" aria-label="安排选项" aria-expanded={options} onClick={()=>menu(!options)}><CalmIcon name="more"/></button>
    {options&&<div className="fq-options" onClick={()=>menu(false)}>
     {test&&<button disabled={busy} onClick={()=>act(test,'ignored')}>收起考试</button>}
     {work&&<button disabled={busy} onClick={()=>act(work,'ignored')}>收起作业</button>}
     {test&&work&&!examReminder&&<button disabled={!reminders.ready} onClick={()=>reminders.open(title)}>设置考试提醒</button>}
    </div>}
   </div>
  </div>
  {examReminder&&<ReminderLine name="考试" goal={examReminder} edit={()=>reminders.open(title)}/>}
  {work&&<div className="homework-due">
   <button type="button" aria-label="已交作业" title="标记已交作业" disabled={busy} onClick={()=>act(work,'done')}>
    <span aria-hidden="true"/>{days<=0?'作业交了吗？':byDate}
   </button>
   <p>{days<=0&&<>{byDate}。<span>已交的话，点圆圈确认。</span></>}
    {work.early&&anchors.length>1?'老师先提到 '+date+'，随后补充要提前交。':''}
    {work.reason.includes('几点')?'没有说明具体几点。':work.reason}</p>
  </div>}
  {(work||!primary)&&<div className="notice-actions">
    {work&&<button aria-expanded={show===section} onClick={()=>expand(show===section?'':section)}><CalmIcon name="sound"/>{anchors.length===2?'两段原话':'课堂原话'}<span aria-hidden>{show===section?'⌃':'⌄'}</span></button>}
    {!primary&&<button disabled={!reminders.ready} onClick={()=>reminders.open(reminderTitle)}><CalmIcon name="bell"/>{reminders.ready?'设个提醒':'正在读取提醒…'}</button>}
  </div>}
  {primary&&<ReminderLine name={work?'作业':'考试'} goal={primary} edit={()=>reminders.open(reminderTitle)}/>}
  {show&&entries.some(c=>c.action===show)&&<div className="notice-quotes">
    {entries.filter(c=>c.action===show).map(c=><div key={c.key}>
      <small className="listen-context">{c.action==='homework'?'作业要求':'考试安排'} · 点时间听前后原话</small>
      {c.anchors?.map(a=><button key={a.start_ms} onClick={()=>open(a)}>
       <span><CalmIcon name="play"/>{chatClock(a.start_ms||0)}</span>
       <span>{a.quote}</span>
      </button>)}
    </div>)}
  </div>}
 </article>
}
