import type {StudySource} from './StudyWorkspace';

export type Term = {id:string; name:string; starts_on:string|null; teaching_weeks:number; inferred?:boolean};
export type Course = {id:string; name:string; term_id:string; term:string; teacher:string; location:string};
export type Lesson = {id:string;course_id:string;course:string;term:string;starts:number;ends:number;cancelled:boolean;teacher:string;location:string;teaching_week:number|null;week_pattern:string;material_id:string|null;chapter:string};
export type Note = {id:string;title:string;revision:number;content?:string;source:StudySource};
export type Recording = {id:string;lesson_id:string;status:string;error:string|null;segments:{start_ms:number;end_ms:number;text:string}[]|null;evidence:{topic:string;segment:number;material_id?:string;chapter?:string}[]|null;question_segments?:number[];pending_marks_ms?:number[]};
export type Activity = {id:string;kind:string;source:StudySource;created?:number;product:Record<string,any>;answer:any};
export const toolNames:Record<string,string>={layers:'三层学习法',socratic:'苏格拉底式学习',quiz:'练习题',graph:'知识图谱'};
export function apiSource(s:StudySource){return {course_id:s.course_id,asset_id:s.asset_id,recording_id:s.recording_id,segment:s.segment,page:s.page};}
export function localDate(d:Date){return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;}
export function monday(d:Date){const v=new Date(d);v.setHours(0,0,0,0);v.setDate(v.getDate()-(v.getDay()+6)%7);return v;}
export function clock(seconds:number){return new Date(seconds*1000).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'});}
export function when(seconds:number){return new Date(seconds*1000).toLocaleDateString('zh-CN',{month:'numeric',day:'numeric',weekday:'short'});}
export function activityMarkdown(a:Activity){const p=a.product;return `# ${toolNames[a.kind]||'学习成果'}\n\n`+(a.kind==='layers'?`## 直观理解\n${p.intuition}\n\n## 概念原理\n${p.principle}\n\n## 迁移应用\n${p.transfer}`:a.kind==='quiz'?`${p.question}\n\n${(p.options||[]).map((v:string,i:number)=>`${String.fromCharCode(65+i)}. ${v}`).join('\n')}\n\n${p.explanation?'## 解析\n'+p.explanation:'尚未作答'}`:a.kind==='graph'?(p.edges||[]).map((e:any)=>`- ${e.start} → ${e.relation} → ${e.end}`).join('\n'):`${p.question}\n\n${Array.isArray(a.answer)?a.answer.map((t:any)=>`我的回答：${t.text}\n\n${t.feedback}\n\n${t.question}`).join('\n\n'):''}`);}
