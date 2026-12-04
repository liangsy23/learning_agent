import { useEffect, useRef, useState } from "react";
// @ts-ignore Vite bundles the same school adapter used by Android.
import collector from "../../../shared/school-collector.js?raw";

export const BUPT_URL = "https://webvpn.bupt.edu.cn/https-443/77726476706e69737468656265737421fae0469069327d406a468ca88d1b203b/jsxsd/framework/xsMain_bjyddx.jsp";

export default function SchoolImport({ request, onImported, onDetected }: {request: (p:string, init?:RequestInit)=>Promise<any>; onImported:()=>void; onDetected?:()=>void}) {
  const [snapshot, setSnapshot] = useState<any>(null);
  const [preview, setPreview] = useState<any>(null);
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const bookmark = useRef<HTMLAnchorElement>(null);
  const opener = useRef<Window | null>(null);
  const json = (body:any) => ({method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)});
  async function inspect(data:any) {
    onDetected?.();
    setExpanded(true); setBusy(true); setPreview(null); setSnapshot(null); setNotice("正在核对课表…");
    try { const p=await request("classroom/school/preview",json(data)); setPreview(p); setSnapshot(data); setNotice(""); }
    catch(e) { setNotice((e as Error).message); }
    finally { setBusy(false); }
  }
  useEffect(()=>{
    const code = `(async()=>{const target=window.open(${JSON.stringify(location.origin+'/courses')},'learning-school-import');try{${collector};const data=await learningCollectBupt();const timer=setInterval(()=>{if(target&&!target.closed)target.postMessage({type:'learning-school-import',data},${JSON.stringify(location.origin)});},1000);setTimeout(()=>clearInterval(timer),45000);alert('课表已读取，请切换到学习助手预览并确认导入。');}catch(e){alert(e.message)}})()`;
    bookmark.current?.setAttribute("href", "javascript:"+encodeURIComponent(code));
    let receivedAt=0, signature="";
    const receive=(event:MessageEvent)=>{
      if(event.origin!=="https://webvpn.bupt.edu.cn" || event.data?.type!=="learning-school-import") return;
      const next=JSON.stringify(event.data.data);
      if(next===signature&&Date.now()-receivedAt<45000)return;
      signature=next;receivedAt=Date.now();void inspect(event.data.data);
    };
    window.addEventListener("message",receive);
    return ()=>window.removeEventListener("message",receive);
  },[request]);
  async function files(selected:FileList|null) {
    if(!selected?.length) return;
    try {
      if([...selected].some(f=>f.size>2_000_000)) throw Error("课表文件过大，请只选择课表 HTML 或 JSON");
      const texts=await Promise.all([...selected].map(f=>f.text()));
      if(selected[0].name.endsWith('.json')) { await inspect(JSON.parse(texts[0])); return; }
      const docs=texts.map(t=>new DOMParser().parseFromString(t,'text/html'));
      const semester=docs.find(d=>d.querySelector('.kbcontent'));
      const term=semester?.querySelector<HTMLSelectElement>('#xnxq01id')?.value || texts.join('\n').match(/20\d{2}-20\d{2}-[12]/)?.[0];
      const d=docs.find(d=>d.querySelector('#xkzc'));
      const anchor_date=d?.querySelector('#xzrq')?.getAttribute('value');
      const anchor_week=Number(d?.querySelector('#showzc')?.textContent?.match(/\d+/)?.[0]);
      if(!term||!anchor_date||!anchor_week) throw Error("请同时选择保存的首页 HTML 和配套文件夹中的 xsdPerson.html");
      await inspect({school:'bupt',term,anchor_date,anchor_week,pages:semester ? [{html:semester.querySelector('.kbcontent')!.closest('table')!.outerHTML}] : docs.filter(d=>d.querySelector('.classTable')).map(d=>({html:d.querySelector('.classTable')!.outerHTML})),complete:!!semester && !semester.querySelector<HTMLSelectElement>('#zc')?.value});
    } catch(e) {setNotice((e as Error).message);}
  }
  return <details className="classroom-panel school-import" open={expanded} onToggle={e=>setExpanded(e.currentTarget.open)}>
    <summary>从学校教务系统导入</summary>
    <p>支持北京邮电大学。登录学校后读取整个学期，预览确认后保存；重复导入会跳过已有课次。</p>
    <ol>
      <li>把 <a ref={bookmark} href="#" onClick={e=>{e.preventDefault();setNotice("将这个按钮拖到浏览器书签栏，再到教务页面点击该书签。");}}>导入北邮课表</a> 拖到浏览器书签栏（首次使用）。</li>
      <li><button type="button" className="plain" onClick={()=>{opener.current=window.open(BUPT_URL,"bupt-timetable");}}>打开北邮教务并登录</button>，在教务首页点击刚保存的书签。</li>
      <li>回到此处核对课程，然后确认导入。学校密码只在学校页面输入。</li>
    </ol>
    <label>也可选择已保存的课表网页或 JSON<input type="file" multiple accept=".html,.htm,.json" onChange={e=>void files(e.target.files)} disabled={busy}/></label>
    {notice&&<p role="status">{notice}</p>}
    {preview&&<div className="school-preview">
      <h3>{snapshot.term} · {preview.courses.length} 门课程 / {preview.count} 个课次</h3>
      {!preview.complete&&<p>这是保存页面中可见课程的排课范围，可能不包含其他周才出现的课程。登录抓取可读取所有教学周。</p>}
      <ul>{preview.courses.map((c:string)=><li key={c}>{c}</li>)}</ul>
      <p>{preview.schedules[0]?.starts?.slice(0,10)} 至 {preview.schedules.at(-1)?.starts?.slice(0,10)} · 北京时间</p>
      <button disabled={busy} onClick={async()=>{setBusy(true);try{const r=await request('classroom/school/import',json(snapshot));setNotice(`已导入 ${r.created} 个课次，跳过 ${r.skipped} 个已有课次`);setPreview(null);onImported();}catch(e){setNotice((e as Error).message)}finally{setBusy(false)}}}>确认导入</button>
    </div>}
  </details>;
}
