import type {ReminderView} from './AgentClient';

const status:Record<string,string>={
  waiting:'已保存，等待手机同步', exact:'安卓设备已登记，提醒时需联网',
  approximate:'安卓设备已登记，系统可能延迟通知', blocked:'手机通知未开启',
  disabled:'阿蓝的安卓提醒已关闭', rest:'提醒落在休息时段，手机不会通知',
  posted:'安卓系统已发出通知', expired:'已过提醒有效期',
  paused:'已暂停提醒', completed:'事项已完成', removed:'这项提醒已移除',
  invalid:'这项提醒的时间无效，请重新设置',
};

export function ReminderStatus({goal}:{goal:Omit<ReminderView,'goal_id'>}){
  if(!goal.remind_at && !goal.delivery) return <>已记录 · 未设置提醒时间</>

  const zone=goal.timezone||'Asia/Shanghai';
  const clock=new Intl.DateTimeFormat('zh-CN',{timeZone:zone,month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false});
  return <>
    {!!goal.remind_at&&<time dateTime={new Date(goal.remind_at*1000).toISOString()}>
      {zone==='Asia/Shanghai'?'北京时间':zone} {clock.format(goal.remind_at*1000)}
    </time>}
    {goal.notify_at&&goal.remind_at&&goal.notify_at>goal.remind_at?
      <span>安静时段结束后提醒 · {clock.format(goal.notify_at*1000)}</span>:null}
    <span>{status[goal.delivery]||'等待手机同步'}</span>
  </>
}

export function ReminderReceipt({goal,open}:{goal:ReminderView;open:(goalId:string)=>void}){
  return <section className="chat-reminder" aria-label="提醒状态">
    {goal.title&&<strong>{goal.title}</strong>}
    <ReminderStatus goal={goal}/>
    {goal.delivery!=='removed'&&<button type="button" onClick={()=>open(goal.goal_id)}>查看事项</button>}
  </section>;
}
