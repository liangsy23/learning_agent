import type {StudySource} from './StudyWorkspace';
import type {CourseAsset} from './CourseFiles';

export type Term = {id:string; name:string; starts_on:string|null; teaching_weeks:number; inferred?:boolean};
export type Course = {category?:string;cover?:string;id:string; name:string; term_id:string; term:string; teacher:string; location:string};
export type Lesson = {change?:import("./LessonChange").Change;timezone?:string;id:string;course_id:string;course:string;term:string;starts:number;ends:number;cancelled:boolean;teacher:string;location:string;teaching_week:number|null;week_pattern:string;material_id:string|null;chapter:string};
export type NoteAddition = {id:string;title:string;intact:boolean;source:{
 kind:string;name?:string;number?:number;book_id?:string;page_id?:string;links?:Array<{id?:string;label:string;source:StudySource}>
}};
export type Note = {
  additions?:NoteAddition[];
  id:string;
  title:string;
  revision:number;
  content?:string;
  excerpt?:string;
  updated_at?:number|null;
  created_at?:number|null;
  source:StudySource;
};
export type Recording = {marks_ms?:number[];audio_available?:boolean;audio_released?:boolean;archived?:boolean;archived_course?:string;id:string;lesson_id:string;status:string;error:string|null;segments:{start_ms:number;end_ms:number;text:string}[]|null;evidence:{topic:string;segment:number;material_id?:string;chapter?:string;link_id?:string;page?:number}[]|null;question_segments?:number[];pending_marks_ms?:number[]};
export type StudyDraft = {choice:number|null;reason:string;skipped:boolean;revision:number};
export type ReflectionKind = 'clear'|'guess'|'hint'|'disputed';
export type Activity = {id:string;kind:string;source:StudySource;created?:number;product:Record<string,any>;answer:any;draft?:StudyDraft;
  saved_notes?:Record<string,string>;
  reflection?:{kind:ReflectionKind;revision:number;at:number};
  edge_links?:{index:number;title:string;node:string}[][];
  edge_progress?:{labels:Record<string,string>;suggested?:number}};
export const toolNames:Record<string,string>={layers:'分层讲解',worked:'例题拆解',socratic:'启发式提问',quiz:'单选练习',graph:'知识图谱',contrast:'易混点辨析',flashcards:'记忆卡',lab:'实验核对',review:'复习提纲'};
export function noteLabels(n:Note){
  return [n.source.folder,...(n.source.tags||[]).map(tag=>'#'+tag)].filter(Boolean).join(' · ');
}

export function apiSource(s:StudySource){return {course_id:s.course_id,asset_id:s.asset_id,recording_id:s.recording_id,segment:s.segment,link_id:s.link_id,page:s.page};}
export function localDate(d:Date){return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;}
export function monday(d:Date){const v=new Date(d);v.setHours(0,0,0,0);v.setDate(v.getDate()-(v.getDay()+6)%7);return v;}
export function clock(seconds:number){return new Date(seconds*1000).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit'});}
export function when(seconds:number){return new Date(seconds*1000).toLocaleDateString('zh-CN',{month:'numeric',day:'numeric',weekday:'short'});}
/** Only the study topic belongs in result previews. Keep submitted answers,
 * explanations, flashcard backs and conversation history out of this surface. */
export function studyTopics({product:p,source:s}:Activity):string[]{
  return [
    p.problem,p.question,p.focus,p.intuition,p.left,p.right,
    ...(p.edges||[]).flatMap((e:any)=>[e.start,e.end]),
    ...(p.cards||[]).map((c:any)=>c.front),
    ...(p.points||[]).map((c:any)=>c.concept),
    s.attachment_name,s.name,s.note_title,s.course,
  ].filter((t):t is string=>typeof t==='string'&&t.trim().length>0);
}
export function studyNoteTitle(a:Activity,edge?:number) {
  const p=a.product;
  const part=(value:string,n:number)=>{
    const clean=value.replace(/^\s*(?:自拟例题|例题|题目)\s*[:：]?\s*/u,'')
      .replace(/[$`]|\*\*/gu,'').replace(/\s+/gu,' ').trim().replace(/[。！？.!?]+$/u,'');
    const chars=Array.from(clean);
    return chars.length>n ? chars.slice(0,n).join('')+'…' : clean;
  };
  if(a.kind==='graph' && edge!==undefined && p.edges?.[edge]){
    const e=p.edges[edge];
    return part(e.start,24)+' · '+part(e.end,24);
  }
  if(a.kind==='worked' && p.problem) return '例题 · '+part(p.problem,40);
  if(a.kind==='contrast' && p.left && p.right) return part(p.left,24)+' 与 '+part(p.right,24);
  if(a.kind==='quiz' && p.question) return '练习 · '+part(p.question,40);
}
export function activityMarkdown(a:Activity,index?:number){
  const p=a.product;
  let lines:string[]=[];
  switch(a.kind){
    case 'layers':lines=['## 直观理解',p.intuition,'## 概念原理',p.principle,p.summary&&'## 一句话总结',p.summary,'## 迁移应用',p.transfer];break;
    case 'quiz':lines=[p.question,...p.options.map((v:string,i:number)=>String.fromCharCode(65+i)+'. '+v),
      a.answer?'我选了 '+String.fromCharCode(65+a.answer.choice):'尚未作答',a.answer?.reason,
      p.explanation&&'正确选项为 '+String.fromCharCode(65+p.correct),p.explanation,p.coaching?.feedback,p.coaching&&'自检 · '+p.coaching.next_step];break;
    case 'graph':lines=p.edges.flatMap((e:any,i:number)=>index===undefined||index===i?
      ['## '+e.start+' → '+e.relation+' → '+e.end,e.why,e.evidence&&'> '+e.evidence.replace(/\n/g,'\n> ')]:[]);break;
    case 'contrast':lines=[...p.differences.flatMap((r:any)=>['## '+r.aspect,p.left+' · '+r.left,p.right+' · '+r.right]),p.takeaway];break;
    case 'worked':
      lines=[p.problem,...p.steps.flatMap((s:any,n:number)=>['## '+(n+1)+'. '+s.question,s.result,s.reason]),'## 怎么检验',p.check];
      break;
    case 'flashcards':lines=p.cards.flatMap((c:any)=>['## '+c.front,c.back]);break;
    case 'review':lines=p.points.flatMap((c:any)=>['## '+c.concept,c.essential,'自检 · '+c.question]);break;
    case 'lab':lines=['## 已有记录',...p.observed,'## 建议核对',...p.check,p.next_step];break;
    case 'socratic':lines=[p.question,...(a.answer||[]).flatMap((t:any)=>['我的回答',t.text,t.feedback,t.question])];break;
  }
  const source=a.source.name||a.source.note_title||a.source.attachment_name;
  const label=source&&source+(a.source.page?' · 第 '+a.source.page+' 页':'');
  const ref=label&&a.source.asset_id?'['+label.replace(/[\\[\]\r\n]/g,' ')+'](/workspace?asset='+encodeURIComponent(a.source.asset_id)+'&page='+(a.source.page||1)+')':label;
  return ['# '+(toolNames[a.kind]||'学习成果'),...lines,ref].filter(Boolean).join('\n\n');
}

const IMAGE_EXT = /\.(png|jpe?g|webp|gif|bmp)$/i;
export function isAttachmentAsset(asset: CourseAsset): boolean {
  return asset.role === 'attachment' || IMAGE_EXT.test(asset.name || '');
}

export function formatBytes(bytes: number): string {
  if (bytes >= 1024 * 1024) return (bytes / 1024 / 1024).toFixed(1) + ' MB';
  if (bytes >= 1024) return Math.round(bytes / 1024) + ' KB';
  return bytes + ' B';
}

export function fileExt(name: string): string {
  const m = (name || '').match(/\.([a-z0-9]{1,5})$/i);
  return (m ? m[1] : '文件').toUpperCase();
}

export function naturalCompare(a: string, b: string): number {
  return a.localeCompare(b, 'zh-CN', { numeric: true, sensitivity: 'base' });
}

export function relativeTime(epochSeconds?: number | null): string {
  if (!epochSeconds) return '';
  const diff = Math.floor(Date.now() / 1000 - epochSeconds);
  if (diff < 90) return '刚刚';
  if (diff < 3600) return Math.floor(diff / 60) + ' 分钟前';
  if (diff < 86400) return Math.floor(diff / 3600) + ' 小时前';
  if (diff < 86400 * 7) return Math.floor(diff / 86400) + ' 天前';
  return new Date(epochSeconds * 1000).toLocaleDateString('zh-CN', { month: 'numeric', day: 'numeric' });
}

const COURSE_PALETTE: [string, string][] = [
  ['#2563eb', '#eff6ff'],
  ['#0d9488', '#f0fdfa'],
  ['#7c3aed', '#f5f3ff'],
  ['#d97706', '#fffbeb'],
  ['#db2777', '#fdf2f8'],
  ['#475569', '#f1f5f9'],
];

export function courseColor(name?: string): [string, string] {
  if (!name) return ['#b45309', '#fef3c7'];
  let hash = 0;
  for (let i = 0; i < name.length; i++) hash = ((hash << 5) - hash + name.charCodeAt(i)) | 0;
  return COURSE_PALETTE[Math.abs(hash) % COURSE_PALETTE.length];
}

export type DocHeading = { index: number; level: number; text: string };
export function extractHeadings(markdown: string, docTitle?: string): DocHeading[] {
  const result: DocHeading[] = [];
  let inCode = false;
  let skippedFirstH1 = false;
  for (const raw of (markdown || '').split(/\r?\n/)) {
    const line = raw.trim();
    if (line.startsWith('```')) { inCode = !inCode; continue; }
    if (inCode) continue;
    const m = line.match(/^(#{1,4})\s+(.+)$/);
    if (!m) continue;
    const level = m[1].length;
    const text = m[2].replace(/\*\*|`|[$]/g, '').trim();
    if (!skippedFirstH1 && level === 1 && docTitle && text === docTitle.trim() && result.length === 0) {
      skippedFirstH1 = true;
      continue;
    }
    result.push({ index: result.length, level, text });
  }
  return result;
}
