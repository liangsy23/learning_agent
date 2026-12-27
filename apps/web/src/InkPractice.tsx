import {useEffect,useRef,useState} from 'react';
import {jsonBody,type Api} from './CalmApp';
import {CalmIcon} from './CalmIcon';
import {deleteInkDraft} from './InkReview';
import {type InkOriginal,type InkEntry,listOriginals,readOriginal,prepareOriginal} from './inkArchive';
import './InkPractice.css';

type Exercise={
  id:string;title:string;titles:string[];question:string;
  revision:number;passed:number;due_at:string;due:boolean;
};
type Receipt={verdict:'correct'|'incorrect';feedback:string;item:Exercise};
const endpoint='workspace/ink-practice';
const when=(date:string|number)=>new Date(date).toLocaleString('zh-CN',{
  month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'
});

function PracticeItem({item,request,reload}:{item:Exercise;request:Api;reload:()=>void}){
  const [answer,setAnswer]=useState(''),[error,fail]=useState('');
  const [busy,lock]=useState(false),[open,toggle]=useState(false);
  const [result,setResult]=useState<Receipt>();
  const path=endpoint+'/'+item.id;
  async function attempt(){
    if(busy||!answer.trim())return;
    lock(true);fail('');
    try{
      const receipt:Receipt=await request(path+'/attempt',jsonBody({revision:item.revision,answer:answer.trim()}));
      setResult(receipt);setAnswer('');toggle(false);reload();
    }catch(e){fail((e as Error).message)}
    finally{lock(false)}
  }
  async function remove(){
    if(!confirm('移除这份错因记录及后续练习？本机原稿和订正将保留。'))return;
    lock(true);fail('');
    try{await request(path,{method:'DELETE'});reload()}
    catch(e){fail((e as Error).message)}
    finally{lock(false)}
  }
  const current=result&&result.item.revision>item.revision?result.item:item;
  return <li data-practice={item.id}>
    <div className="ip-row">
      <div><strong>{current.title}</strong>
        <small>{current.due?'现在可练':'下次复习 '+when(current.due_at)} · 连续答对 {current.passed} 次</small>
      </div>
      <button disabled={busy} onClick={()=>{toggle(!open);setResult(undefined);fail('')}}>
        {open?'收起':current.due?'开始练习':'提前练习'}
      </button>
      <button className="ip-muted" onClick={remove} disabled={busy}>移除</button>
    </div>
    {current.titles.length>1&&<small>本稿易错点 · {current.titles.join('、')}</small>}
    {result&&<p role="status">{result.feedback} {current.due?'还可以练下一类。':'下次练习已安排。'}</p>}
    {open&&<form onSubmit={e=>{e.preventDefault();void attempt()}}>
      <label>{current.question}<input aria-label="复习答案" value={answer} placeholder="填写数值或 x = …" maxLength={64}
        onChange={e=>setAnswer(e.target.value)} disabled={busy} autoComplete="off"/></label>
      <button disabled={busy||!answer.trim()}>核对答案</button>
    </form>}
    {error&&<p role="alert">{error} <button onClick={reload}>刷新</button></p>}
  </li>;
}

export function InkPractice({user,request,edit,revision}:{
  user:string;request:Api;edit:(original:InkOriginal)=>void;revision:number;
}){
  const picker=useRef<HTMLInputElement>(null);
  const [entries,setEntries]=useState<InkEntry[]>([]);
  const [items,setItems]=useState<Exercise[]>([]);
  const [error,fail]=useState(''),[storageError,setStorageError]=useState(''),[loading,lock]=useState(false);
  const [fileError,invalidFile]=useState('');
  const [version,change]=useState(0),[count,show]=useState(5);
  const reload=()=>change(n=>n+1);
  useEffect(()=>{
    const c=new AbortController();
    request(endpoint,{signal:c.signal}).then(rows=>{
      if(!c.signal.aborted){setItems(rows);fail('')}
    }).catch(()=>{if(!c.signal.aborted)fail('暂时无法读取复习安排。')});
    listOriginals(user).then(rows=>{
      if(!c.signal.aborted){setEntries(rows);setStorageError('')}
    }).catch(()=>{if(!c.signal.aborted)setStorageError('无法打开本机原稿记录。')});
    return ()=>c.abort();
  },[user,request,version,revision]);
  useEffect(()=>{
    const wake=()=>{if(!document.hidden)reload()};
    const first=items.find(i=>!i.due);
    const timer=first?window.setTimeout(wake,Math.min(2147483647,Math.max(5000,Date.parse(first.due_at)-Date.now()+250))):undefined;
    document.addEventListener('visibilitychange',wake);
    return ()=>{window.clearTimeout(timer);document.removeEventListener('visibilitychange',wake)};
  },[items]);
  async function pick(file:File){
    lock(true);invalidFile('');
    try{edit(await prepareOriginal(file))}
    catch(e){invalidFile((e as Error).message)}
    finally{lock(false)}
  }
  async function access(entry:InkEntry,remove=false){
    if(remove&&!confirm('删除此设备上的原稿、订正和批改结果？已安排的复习会保留。'))return;
    try{
      const value=await readOriginal(user,entry.key,remove);
      if(!value){reload();return}
      if(remove){await deleteInkDraft(user,value.image);reload()}
      else edit(value);
    }catch{setStorageError('本机记录操作失败，请检查浏览器存储权限。')}
  }
  const due=items.filter(x=>x.due).length;
  return <section className="ink-practice" aria-label="手写与复习">
    <div className="ip-top">
      <button className="ip-open" disabled={loading} onClick={()=>picker.current?.click()}>
        <CalmIcon name="edit"/>{loading?'读取中…':'手写批改'}
      </button>
      <input type="file" hidden ref={picker} aria-label="选择手写截图" accept="image/png,image/jpeg,image/webp" onChange={e=>{
        const file=e.target.files?.[0];e.target.value='';if(file)void pick(file);
      }}/>
      <details className="ip-fold">
        <summary>本机原稿 {entries.length}</summary>
        <div className="ip-content">
          <small>开始批改后，原稿与订正按账号保留在当前浏览器。退出登录不会清空，公用设备请及时删除。</small>
          <ul>{entries.slice(0,count).map(entry=><li className="ip-row" key={entry.key}>
            <button onClick={()=>void access(entry)}>{entry.page?'课件第 '+entry.page+' 页':'手写截图'} · {when(entry.updated)}</button>
            <button className="ip-muted" onClick={()=>void access(entry,true)}>删除本机稿</button>
          </li>)}</ul>
          {entries.length>count&&<button onClick={()=>show(n=>n+5)}>更多原稿</button>}
        </div>
      </details>
      <details className="ip-fold" onToggle={e=>{if(e.currentTarget.open)reload()}}>
        <summary>错题复习{due>0&&<b>{due}</b>}</summary>
        <div className="ip-content">
          <small>{items.length?'答错后 10 分钟再练。完成一轮后，下次间隔逐步延长。':'核对手写批改中的错因并保存后，这里会自动安排同类题。'}</small>
          <ul>{items.map(item=><PracticeItem key={item.id} item={item} request={request} reload={reload}/>)}</ul>
        </div>
      </details>
    </div>
    {error&&<p role="alert">{error} <button onClick={reload}>重试</button></p>}
    {fileError&&<p role="alert">{fileError} <button onClick={()=>picker.current?.click()}>重新选图</button></p>}
    {storageError&&<p role="alert">{storageError}</p>}
  </section>;
}
