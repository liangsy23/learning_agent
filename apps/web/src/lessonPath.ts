export type Selection = {role:string; material_id:string; file_revision:string; printed_offset:number|null}
export type Tap = {
  mark_id:string; page:number; material_id:string; file_revision:string
  recording_id?:string; offset_ms?:number
}
export type Capture = {lesson:string; save:(asset:string, page:number)=>Promise<Tap>}
export type ReviewStart = {
  lesson:string; page?:number; material?:string; recording?:string; offset?:number; mark?:string; session?:string
}
export type Location = {page:number; name?:string; printed_page?:number|null}

export function newSelection(role:string, id:string):Selection {
  return {role, material_id:id, file_revision:id, printed_offset:null}
}

export function pageLabel(location:Location){
  const suffix = location.name?.toLowerCase()
  if(suffix?.match(/\.pptx?$/)) return '幻灯片 ' + location.page
  if(suffix && !suffix.endsWith('.pdf')) return '第 ' + location.page + ' 页'
  return (location.printed_page ? '印页 ' + location.printed_page + ' · ' : '') + 'PDF ' + location.page
}

export function captureTap(asset:string, page:number, recording?:string, frames?:number):Tap {
  if(!asset || !Number.isInteger(page) || page<1) throw Error('请先选定原页')
  const tap:Tap = {mark_id:crypto.randomUUID(), material_id:asset, file_revision:asset, page}
  if(recording){
    if(frames===undefined || !Number.isSafeInteger(frames) || frames<0) throw Error('录音时间无效')
    tap.recording_id = recording
    tap.offset_ms = Math.floor(frames / 16) // Captured PCM frames at 16 kHz, not wall-clock seconds.
  }
  return tap
}

export function withCapture<T extends {id:string; marks?:Tap[]}>(row:T, tap:Tap):T {
  if(!row.id || row.id!==tap.recording_id) throw Error('录音已经切换，请确认当前课次。')
  const marks = row.marks || []
  if(marks.some(t=>t.mark_id===tap.mark_id)) return row
  if(marks.length>=64) throw Error('本次录音已保存 64 个疑点。')
  return {...row, marks:[...marks, tap]}
}
