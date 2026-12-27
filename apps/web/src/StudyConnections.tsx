import {type Activity,type Course,type Recording,type Lesson,when} from './desktopData';
import type {StudySource} from './StudyWorkspace';

type Edge={start:string;end:string;relation:string;evidence?:string};
function nodes(a:Activity){
  return new Set<string>((a.product.edges||[]).flatMap((edge:Edge)=>[edge.start,edge.end]).filter((s:string)=>s?.length>=2));
}
export function Connections({current,activities,courses,open}:{
  current:Activity;activities:Activity[];courses:Course[];open:(s:StudySource)=>void
}){
  if(!current.source.course_id||current.source.unavailable||current.source.changed)return null;
  const concepts=nodes(current);
  const others=activities.flatMap(a=>{
    if(a.kind!=='graph'||!a.source.course_id||a.source.course_id===current.source.course_id||
        a.source.unavailable||a.source.changed||!a.source.asset_id)return [];
    const course=courses.find(c=>c.id===a.source.course_id);
    if(!course)return [];
    const edge=(a.product.edges as Edge[]|undefined)?.find(e=>concepts.has(e.start)||concepts.has(e.end));
    return edge?[{a,edge,course}]:[];
  });
  if(!others.length)return null;
  return <details className="study-links">
    <summary>其他课程也提到的概念 · {others.length} 条</summary>
    <p>按图谱同名节点匹配，请对照两门课的原文核实含义。</p>
    {others.map(({a,edge,course})=><section key={a.id}>
      <strong>{course.name} · {edge.start} → {edge.relation} → {edge.end}</strong>
      {edge.evidence&&<p>{edge.evidence}</p>}
      <button className="desktop-link" onClick={()=>open(a.source)}>查看出处 · 第 {a.source.page||1} 页</button>
    </section>)}
  </details>
}

export function CourseGuide({records,lessons,open}:{
  records:Recording[];lessons:Lesson[];open:(s:StudySource)=>void
}){
  const rows=records.flatMap(record=>{
    const lesson=lessons.find(l=>l.id===record.lesson_id);
    if(!lesson)return [];
    return (record.evidence||[]).map(item=>({record,lesson,item}));
  }).sort((a,b)=>a.lesson.starts-b.lesson.starts||a.item.segment-b.item.segment);
  if(!rows.length)return null;
  const topics=new Map<string,typeof rows>();
  for(const row of rows){
    const title=row.item.topic.trim()||'未命名片段';
    topics.set(title,[...(topics.get(title)||[]),row]);
  }
  return <details className="study-links">
    <summary>本学期学习指南 · {topics.size} 个课堂主题</summary>
    <p>按本课的课堂整理汇总。展开主题对照原话和课件，重复出现次数仅供回顾。</p>
    {[...topics].map(([title,items])=><details key={title}>
      <summary>{title} · {items.length} 个片段{items.some(({record,item})=>record.question_segments?.includes(item.segment))?' · 有疑问':''}</summary>
      {items.map(({record,item,lesson},i)=>{
        const part=record.segments?.[item.segment];
        const source={recording_id:record.id,course_id:lesson.course_id,segment:item.segment,start_ms:part?.start_ms};
        return <section key={i}>
          <strong>{when(lesson.starts)}　{item.chapter}</strong>
          <p>{part?.text||'转写待核对'}</p>
          <button className="desktop-link" onClick={()=>open(source)}>回到课堂</button>
          {item.material_id&&item.page?<button className="desktop-link" onClick={()=>open({...source,asset_id:item.material_id,page:item.page})}>对照第 {item.page} 页</button>:<small>课件页码待核对</small>}
        </section>
      })}
    </details>)}
  </details>
}

export function LessonGuide({record,open,read}:{
  record:Recording;open:(s:StudySource)=>void;
  read:(e:NonNullable<Recording['evidence']>[number])=>void
}){
  const items=record.evidence||[];
  const doubts=(record.question_segments||[]).filter(i=>!items.some(e=>e.segment===i));
  if(!items.length&&!doubts.length)return <p>还没有可核对的课堂片段。转写后可先标记疑问。</p>;
  return <div className="study-links">
    <h2>本节学习指南</h2>
    <p>根据课堂整理和你的疑点生成。课件定位以已关联的页码为准。</p>
    {[...items,...doubts.map(segment=>({segment,topic:'待解决的疑问'} as typeof items[number]))]
      .sort((a,b)=>a.segment-b.segment).map((e,i)=>{
      const segment=record.segments?.[e.segment];
      return <section key={i}>
        <strong>{i+1}. {e.topic}</strong>
        {record.question_segments?.includes(e.segment)&&<small>　我的疑点</small>}
        <p>{segment?.text||'转写待核对'}</p>
        {segment&&<button className="desktop-link" onClick={()=>open({recording_id:record.id,segment:e.segment,start_ms:segment.start_ms})}>
          回听 {Math.floor(segment.start_ms/60000)}:{String(Math.floor(segment.start_ms/1000)%60).padStart(2,'0')}</button>}
        {e.material_id?<button className="desktop-link" onClick={()=>read(e)}>对照课件 {e.page?'第 '+e.page+' 页':e.chapter||'· 页码待核对'}</button>:<small>课件待关联</small>}
      </section>
    })}
  </div>
}
