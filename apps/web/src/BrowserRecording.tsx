import {useEffect,useRef,useState} from 'react';
import {type Api,type CalmLesson,jsonBody} from './CalmApp';
import {CalmIcon} from './CalmIcon';
import {captureTap,withCapture,type Tap,type Capture} from './lessonPath';
type Saved={id:string;owner:string;lesson:string;created:number;state:string;blob?:Blob;marks?:Tap[];pagesPending?:boolean};
const database=()=>new Promise<IDBDatabase>((ok,no)=>{const r=indexedDB.open('learning-audio',1);r.onupgradeneeded=()=>{r.result.createObjectStore('recordings',{keyPath:'id'});r.result.createObjectStore('chunks',{keyPath:'id'})};r.onsuccess=()=>ok(r.result);r.onerror=()=>no(r.error)});
async function write(store:string,value:any){const db=await database();try{await new Promise<void>((ok,no)=>{const tx=db.transaction(store,'readwrite');tx.objectStore(store).put(value);tx.oncomplete=()=>ok();tx.onerror=()=>no(tx.error)})}finally{db.close()}}
async function all(store:string){const db=await database();try{return await new Promise<any[]>((ok,no)=>{const r=db.transaction(store).objectStore(store).getAll();r.onsuccess=()=>ok(r.result);r.onerror=()=>no(r.error)})}finally{db.close()}}
function wav(pcm:Blob){const h=new ArrayBuffer(44),v=new DataView(h);function str(i:number,s:string){[...s].forEach((c,k)=>v.setUint8(i+k,c.charCodeAt(0)))}str(0,'RIFF');v.setUint32(4,pcm.size+36,true);str(8,'WAVEfmt ');v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,16000,true);v.setUint32(28,32000,true);v.setUint16(32,2,true);v.setUint16(34,16,true);str(36,'data');v.setUint32(40,pcm.size,true);return new Blob([h,pcm],{type:'audio/wav'})}
function RecordingDownload({row}:{row:Saved}){const [url,setUrl]=useState('');useEffect(()=>{if(!row.blob)return;const u=URL.createObjectURL(row.blob);setUrl(u);return()=>URL.revokeObjectURL(u)},[row.blob]);return <a href={url} download={'课堂录音-'+row.id+'.wav'}>保存文件</a>}
export function BrowserRecording({request,lessons,visible=true,owner='',close,marker}:{marker?:{current:Capture|null};request:Api;lessons:CalmLesson[];visible?:boolean;owner?:string;close:()=>void}){
 const [phase,setPhase]=useState('idle'),[seconds,setSeconds]=useState(0),[error,setError]=useState(''),[saved,setSaved]=useState<Saved[]>([]),[uploading,setUploading]=useState(''),[lesson,setLesson]=useState('');
 const engine=useRef<{context:AudioContext;stream:MediaStream;processor:ScriptProcessorNode;id:string;chain:Promise<void>;closing:boolean;writeFailed:boolean;seq:number;frames:number;row:Saved}|null>(null);
 useEffect(()=>{
  if(!marker || phase!=='recording') return;
  const e=engine.current;
  if(!e) return;
  marker.current={lesson:e.row.lesson,save: async (asset,page)=>{
    if(engine.current!==e || e.closing || e.context.state==='closed') throw Error('录音已结束，请在课堂记录中补标。');
    const tap=captureTap(asset,page,e.id,e.frames);
    const task=e.chain.then(async ()=>{
      if(e.writeFailed) throw Error('录音存储失败，无法继续标记。');
      const next=withCapture(e.row,tap);
      await write('recordings',next);
      e.row=next;
    });
    e.chain=task.catch(()=>{});
    await task;
    return tap;
  }};
  return ()=>{marker.current=null};
 },[marker,phase]);
 const mounted=useRef(true),lessonChosen=useRef(false);const now=Date.now()/1000;
 const available=[...lessons].filter(l=>!l.cancelled).sort((a,b)=>Math.abs(a.starts-now)-Math.abs(b.starts-now));
 async function refresh(){setSaved((await all('recordings')).filter(r=>r.owner===owner).sort((a,b)=>b.created-a.created))}
 useEffect(()=>{mounted.current=true;void refresh().catch(()=>setError('浏览器无法保存录音，请检查存储权限。'));return()=>{mounted.current=false;const e=engine.current;if(e){e.processor.disconnect();e.stream.getTracks().forEach(t=>t.stop());void e.context.close()}}},[]);
 useEffect(()=>{if(lessonChosen.current||phase!=='idle')return;const active=lessons.filter(l=>!l.cancelled&&l.starts<=Date.now()/1000&&l.ends>Date.now()/1000);if(active.length===1)setLesson(active[0].id)},[lessons,phase]);
 useEffect(()=>{if(phase!=='recording')return;const t=setInterval(()=>setSeconds(s=>s+1),1000);const warn=(e:BeforeUnloadEvent)=>{e.preventDefault();e.returnValue=''};window.addEventListener('beforeunload',warn);return()=>{clearInterval(t);window.removeEventListener('beforeunload',warn)}},[phase]);
 async function start(){setError('');setPhase('starting');let stream:MediaStream|undefined,context:AudioContext|undefined;try{
  if(!navigator.mediaDevices?.getUserMedia)throw Error('请在 HTTPS 页面使用课堂录音。');stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true},video:false});context=new AudioContext({sampleRate:16000});await context.resume();
  const processor=context.createScriptProcessor(4096,1,1),input=context.createMediaStreamSource(stream),silence=context.createGain();silence.gain.value=0;
  const id=crypto.randomUUID(),row:Saved={id,owner,lesson,created:Date.now(),state:'recording'};await write('recordings',row);
  const e={context,stream,processor,id,chain:Promise.resolve(),closing:false,writeFailed:false,seq:0,frames:0,row};engine.current=e;
  processor.onaudioprocess=event=>{
    if(e.closing || e.writeFailed)return;
    const samples=event.inputBuffer.getChannelData(0),data=new Int16Array(samples.length);
    for(let i=0;i<samples.length;i++)data[i]=Math.round(Math.max(-1,Math.min(1,samples[i]))*32767);
    const seq=e.seq++;
    e.frames+=samples.length;
    e.chain=e.chain.then(async()=>{
      if(!e.writeFailed) await write('chunks',{id:id+':'+String(seq).padStart(8,'0'),recording:id,pcm:data.buffer});
    }).catch(()=>{
      e.writeFailed=true;
      if(mounted.current)setError('录音存储失败，请结束录音并检查浏览器空间。');
    });
  };
  input.connect(processor);processor.connect(silence);silence.connect(context.destination);setSeconds(0);setPhase('recording');
 }catch(err){stream?.getTracks().forEach(t=>t.stop());void context?.close();setError((err as Error).message);setPhase('idle')}}
 async function finish(row?:Saved){setError('');setPhase('saving');try{const e=engine.current;if(e){
    if(e.closing)return;
    e.closing=true;
    e.processor.disconnect();e.stream.getTracks().forEach(t=>t.stop());
    await e.context.close().catch(()=>{});
    await e.chain;row=e.row;engine.current=null;
    if(e.writeFailed){await refresh();throw Error('部分音频未能写入，请检查空间并恢复已录部分。')}
  }
  if(!row)return;const chunks=(await all('chunks')).filter(c=>c.recording===row!.id).sort((a,b)=>a.id.localeCompare(b.id));const blob=wav(new Blob(chunks.map(c=>c.pcm)));if(blob.size<=44)throw Error('尚未录到音频，请重新开始。');const r={...row,blob,state:'saved'};await write('recordings',r);await refresh();if(r.lesson)void upload(r)}catch(err){setError((err as Error).message)}finally{setPhase('idle')}}
 async function upload(row:Saved){setUploading(row.id);setError('');try{if(!row.blob)throw Error('请先恢复并保存这段录音。');const target=row.lesson||lesson;if(!target)throw Error('请选择课次后上传，录音已保存在浏览器。');const bytes=await row.blob.arrayBuffer(),hash=await crypto.subtle.digest('SHA-256',bytes);const sha256=Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,'0')).join('');let m=await request('classroom/recordings/'+row.id,jsonBody({lesson_id:target,size:bytes.byteLength,sha256,marks:row.pagesPending?[]:row.marks||[],marks_ms:row.marks?.map(m=>m.offset_ms)||[]},'PUT'));for(let offset=m.received;offset<bytes.byteLength;){m=await request('classroom/recordings/'+row.id+'/chunk?offset='+offset,{method:'PUT',body:row.blob.slice(offset,offset+1024*1024)});offset=m.received}await write('recordings',{...row,lesson:target,state:'uploaded'});await refresh()}catch(err){setError((err as Error).message)}finally{setUploading('')}}
 if(!visible)return phase==='recording'?<button className="calm-recording-live" onClick={close}>● 正在录音 · {Math.floor(seconds/60)}:{String(seconds%60).padStart(2,'0')} · 查看</button>:null;
 return <div className="calm-overlay"><section className="calm-sheet calm-record-sheet" role="dialog" aria-modal="true" aria-label="课堂录音"><header className="calm-head"><h1>课堂录音</h1><button onClick={close}>收起</button></header><label>关联课次<select value={lesson} disabled={phase!=='idle'} onChange={e=>{lessonChosen.current=true;setLesson(e.target.value)}}><option value="">临时录音，之后关联</option>{available.map(l=><option key={l.id} value={l.id}>{l.course} · {new Date(l.starts*1000).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})}</option>)}</select></label><div className="calm-record-clock">{Math.floor(seconds/60).toString().padStart(2,'0')}:{String(seconds%60).padStart(2,'0')}</div><p className="calm-muted">{phase==='recording'?'正在录音，结束后保存。':'录音会先保存在这台设备。'}</p><button className="calm-primary" disabled={phase==='starting'||phase==='saving'} onClick={()=>phase==='recording'?void finish():void start()}><CalmIcon name={phase==='recording'?'stop':'mic'}/>{phase==='recording'?'结束':phase==='starting'?'启动中…':phase==='saving'?'保存中…':'开始'}</button>{error&&<p role="alert">{error}</p>}<div className="calm-recordings">{saved.map(r=><div key={r.id}><strong>{new Date(r.created).toLocaleString('zh-CN')}</strong><small>{r.state==='uploaded'?'已上传':r.blob?'已在本机保存':'录音中断，可恢复已录部分'}</small>{r.blob?<><RecordingDownload row={r}/>
 {r.pagesPending&&<small>已保留原始时间点，请在课堂记录中补标页码。{r.marks?.map(m=>Math.round((m.offset_ms||0)/1000)+' 秒').join('、')}</small>}
 {r.state!=='uploaded'&&error&&!!r.marks?.length&&!r.pagesPending&&
  <button disabled={!!uploading} onClick={()=>void upload({...r,pagesPending:true})}>先传录音和时间点，稍后补标页码</button>}{r.state!=='uploaded'&&<button disabled={!!uploading} onClick={()=>void upload(r)}>{uploading===r.id?'上传中…':'关联并上传'}</button>}</>:<button disabled={phase!=='idle'} onClick={()=>void finish(r)}>恢复录音</button>}</div>)}</div></section></div>
}
