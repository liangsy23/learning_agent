import {useState} from 'react';
import type {Activity,Note} from './desktopData';
import type {CourseAsset} from './CourseFiles';
import type {StudySource} from './StudyWorkspace';
import {workspaceApi} from './StudyControls';
import ChatMarkdown from './ChatMarkdown';

type Row={line:number;values:string[]};
const plain=(s:string)=>s.replace(/\[/g,'［').replace(/\]/g,'］').replace(/[|\\*_`<>#]/g,'\\$&').replace(/\s+/g,' ').slice(0,600);

export function OutcomeDraft({activity,assets,notes,open,refresh}:{
  activity:Activity;assets:CourseAsset[];notes:Note[];open:(source:StudySource)=>void;refresh:()=>void;
}){
  const table=activity.product.table;
  const [name,title]=useState('实验报告'),[note,select]=useState(''),[material,choose]=useState(''),[page,locate]=useState(1);
  const [lines,pick]=useState<number[]>([]),[analysis,explain]=useState(''),[result,conclude]=useState('');
  const [error,fail]=useState(''),[busy,lock]=useState(false);
  const [draft,preview]=useState(''),[saved,keep]=useState('');
  const [id]=useState(()=>crypto.randomUUID());
  const attachment=activity.source.attachment_name||'实验记录';
  const picked:Row[]=table.rows.filter((row:Row)=>lines.includes(row.line));
  async function assemble(){
    lock(true);fail('');
    try{
      const [source,entry]=await Promise.all([workspaceApi('materials/'+material+'?page='+page),workspaceApi('notes/'+note)]);
      if(!source.text?.trim()||source.page!==page)throw Error('当前页没有可引用的正文，请选择能提取文字的页面。');
      const header=['CSV 行',...table.labels.map(plain)];
      const rows=picked.map(row=>'| '+[row.line,...row.values.map(x=>plain(x)||'缺测')].join(' | ')+' |');
      const basis='原表第 '+picked.map(x=>x.line).join('、')+' 行';
      preview([
        '# '+name,
        '## 课堂依据',
        '['+plain(source.name)+' · 第 '+page+' 页](/workspace?asset='+material+'&page='+page+')',
        '> '+plain(source.text),
        '## 我的笔记',
        '['+plain(entry.title)+' · 版本 '+entry.revision+'](/workspace?note='+note+')',
        '> '+plain(entry.content),
        '## 数据与分析',
        '['+plain(attachment)+' · '+basis+'](/tools?activity='+activity.id+')',
        ['| '+header.join(' | ')+' |','| '+header.map(()=> '---').join(' | ')+' |',...rows].join('\n'),
        analysis,
        '## 结论',
        result+'（依据：'+basis+'）'
      ].join('\n\n'));
    }catch(e){fail((e as Error).message)}finally{lock(false)}
  }
  async function save(){
    lock(true);fail('');
    try{
      const n=await workspaceApi('notes',{id,title:name.trim(),content:draft,source:{},activity_id:activity.id});
      if(n.content!==draft)throw Error('服务器已有另一版草稿，请在笔记中核对。');
      keep(n.id);refresh();
    }catch(e){fail((e as Error).message)}finally{lock(false)}
  }
  return <details className="study-control outcome">
    <summary>整理成实验报告或课程设计</summary>
    {draft?<>
      <ChatMarkdown text={draft} note/>
      {!saved&&<><details><summary>编辑草稿正文</summary>
        <textarea rows={9} aria-label="成果草稿" maxLength={64000} value={draft} onChange={e=>preview(e.target.value)}/>
      </details>
      <button type="button" disabled={busy||!draft.trim()} onClick={save}>保存为成果笔记</button>　
      <button type="button" disabled={busy} onClick={()=>preview('')}>重新选取依据</button></>}
      {saved&&<button onClick={()=>open({note_id:saved})}>打开已保存的成果</button>}
    </>:<>
      <p>选择来源，写下你的判断。保留文件、页码、笔记版本与原始数据行。</p>
      <label>成果标题<input aria-label="成果标题" value={name} onChange={e=>title(e.target.value)} maxLength={160}/></label>
      <label>课堂课件<select value={material} onChange={e=>choose(e.target.value)}>
        <option value="">选择课件</option>
        {assets.filter(a=>/\.(pdf|pptx?)$/i.test(a.name)).map(a=><option key={a.id} value={a.id}>{a.name}</option>)}
      </select></label>
      <label>引用页码<input type="number" min="1" value={page} onChange={e=>locate(Number(e.target.value))}/></label>
      <label>个人笔记<select value={note} onChange={e=>select(e.target.value)}>
        <option value="">选择笔记</option>{notes.map(n=><option key={n.id} value={n.id}>{n.title}</option>)}
      </select></label>
      <strong>{attachment}　·　{table.labels.join(' / ')}</strong>
      {table.truncated&&<p>原表较大，这里仅显示已核查的样本行。</p>}
      {table.rows.map((row:Row)=><label key={row.line} style={{justifyContent:'start'}}>
        <input type="checkbox" style={{width:'auto'}} checked={lines.includes(row.line)}
          onChange={e=>pick(e.target.checked?[...lines,row.line]:lines.filter(n=>n!==row.line))}/>
        第 {row.line} 行　{row.values.map(v=>v||'缺测').join(' / ')}
      </label>)}
      <textarea aria-label="分析过程" value={analysis} onChange={e=>explain(e.target.value)} maxLength={8000} placeholder="分析过程与计算依据"/>
      <textarea aria-label="成果结论" value={result} onChange={e=>conclude(e.target.value)} maxLength={4000} placeholder="可由所选数据支持的结论"/>
      <button type="button" disabled={busy||!material||!note||!name.trim()||!Number.isInteger(page)||page<1||!picked.length||!analysis.trim()||!result.trim()} onClick={assemble}>生成可编辑草稿</button>
    </>}
    {error&&<p role="alert">{error}</p>}
  </details>;
}
