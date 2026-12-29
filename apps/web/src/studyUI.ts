import ui from '../../../shared/study-ui.json';
export {ui};
export type Scene = keyof typeof ui.scenes;
export function cover(name:string,choice?:string){
 const title=name.normalize('NFKC').toLowerCase();
 const normalized=title.replace(/[^\p{L}\p{N}+]/gu,'');
 const english=' '+title.replace(/[^a-z+]+/g,' ')+' ';
 let best=0,art='',index=0,hash=0;
 for(let i=0;i<normalized.length;i++)hash=(31*hash+normalized.charCodeAt(i))>>>0;
 for(const subject of ui.subjects)for(const word of subject.words){
   const latin=/^[a-z]/.test(word);
   const score=latin?word.split(' ').length+2:word.length;
   if(score>best&&(latin?english.includes(' '+word+' '):normalized.includes(word))){
     best=score;art=subject.id;index=subject.palette;
   }
 }
 if(!best){art=ui.fallback[hash%ui.fallback.length];index=Math.floor(hash/ui.fallback.length)%ui.colors.length}
 const override=ui.subjects.find(s=>s.id===choice)
 if(override){art=override.id;index=override.palette}
 return {art,path:ui.shapes[art as keyof typeof ui.shapes],colors:ui.colors[index]};
}

export function lessonState<T extends {starts:number;ends:number;cancelled:boolean}>(rows:T[],now:number,day:(t:number)=>string){
 const valid=rows.filter(l=>!l.cancelled&&l.ends>l.starts).sort((a,b)=>a.starts-b.starts)
 const lesson=valid.find(l=>l.ends>now)
 const today=day(now),past=valid.some(l=>day(l.starts)===today&&l.ends<=now)
 let scene:Scene='clear',label='今天没有课',detail='享受自己的时间'
 if(!valid.length){label='还没有课表';detail='导入课表，查看上课时间'}
 else if(lesson&&lesson.starts<=now){scene='openBook';label='正在上课';detail='距离下课还有 '+Math.ceil((lesson.ends-now)/60)+' 分钟'}
 else if(lesson&&day(lesson.starts)===today){
   const left=Math.ceil((lesson.starts-now)/60)
   scene=past?'cup':'alarm';label=past?'课间休息':left<=30?'快上课了':'今天有课'
   detail=(past?'下一节课还有 ':'还有 ')+(left>=60?Math.floor(left/60)+' 小时 ':'')+(left%60?left%60+' 分钟':'')
 }else if(past){scene='night';label='今天的课都结束了';detail='今晚可以自由安排啦'}
 return {scene,label,detail,lesson,next:valid.find(l=>l.starts>now)}
}
export function suggestion(text:string,skill?:string){
 if(/暂时无法|请求失败|请重试|已取消|已停止|操作失败/.test(text))return
 if(skill) return ui.actions.find(action=>action.after.includes(skill))
 return ui.actions.find(action=>action.words.some(word=>text.includes(word)))
}
