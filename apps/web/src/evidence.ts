import type {StudySource} from './StudyWorkspace'

export const assistanceLabels = {
  unknown:'未标明', none:'独立完成', hint:'看过提示', solution:'看过解答', guess:'猜测'
}
export type Assistance = keyof typeof assistanceLabels
const states:Record<string,string> = {
  independent:'独立作答', assisted:'受过帮助', guess:'猜测', unknown:'帮助未标明',
  disputed:'存疑', withdrawn:'已撤回', partial:'部分正确'
}
export const statusLabel = (state:string)=>states[state] || states.unknown
export type Reference = {id:string; label:string; course?:string; state:string; answered_at_ms:number}
export type Evidence = Reference & {
  revision:number; pinned:boolean; source:StudySource; term?:string; location?:string; question:string;
  answer:string; reason?:string; feedback?:string; correct:boolean|null; correction?:{kind:string;timing?:string}
}
export type History = {available:boolean; enabled:boolean; restricted:boolean; items:Evidence[]; total:number}
export type Teaching = {
  run_id:string; skill:string; stage:'probe'|'repair'|'resume'|'skip'|'paused'; revision:number;
  reason:string; source:StudySource; common:string
}
export type Detail = Teaching & {
  change?:string; limit?:string; feedback?:string; records:Reference[];
  probe?:{prompt:string; image?:string; options:string[]}
}
export type Attempt = {revision:number; choice:number; reason:string; assistance:Assistance}
export type Receipt = Attempt & {request_id:string}
export function answerReceipt(data:Attempt, last?:Receipt):Receipt {
  return last && last.choice===data.choice && last.revision===data.revision &&
    last.assistance===data.assistance && last.reason===data.reason ?
    last : {...data, request_id:crypto.randomUUID()}
}
export function canReopen(item:Evidence) {
  const s = item.source
  return item.state!=='withdrawn' && !s.changed && !s.unavailable && !!(s.asset_id||s.note_id||s.recording_id)
}
export function correction(value:string, revision:number) {
  const [kind, timing='unknown'] = value.split(':')
  return {kind,timing,revision}
}

export class RequestError extends Error {
  status:number
  constructor(message:string,status:number) { super(message); this.status=status }
}

export async function learnerRequest<T>(path:string, method='GET', body?:unknown):Promise<T> {
  const response = await fetch('/api/'+path, {method,cache:'no-store',
    headers:{'Content-Type':'application/json','X-Learning-Client':'1'},
    body:body===undefined?undefined:JSON.stringify(body), signal:AbortSignal.timeout(20000)})
  if(!response.ok) {
    const data = await response.json().catch(()=>({}))
    throw new RequestError(typeof data.detail==='string'?data.detail:'操作没有完成，请重新打开核对。',response.status)
  }
  return response.json()
}
export const recordPath = (id:string)=>'assistant/evidence/'+encodeURIComponent(id)
export function announceHistory() {window.dispatchEvent(new Event('alan-evidence-change'))}
