import {useEffect,useRef,useState,type RefObject} from 'react';
import './capture.css';
import {createPortal} from 'react-dom';
import {type Api,type CalmLesson,jsonBody} from './CalmApp';
import {CalmIcon} from './CalmIcon';
import {captureTap,withCapture,type Tap,type Capture} from './lessonPath';
export function SkipAudio({player,seconds}:{player:RefObject<HTMLAudioElement|null>;seconds:-5|5}){
 const label=seconds<0?'后退 5 秒':'前进 5 秒';
 return <button type="button" className="skip-audio" aria-label={label} title={label} onClick={()=>{
    const el=player.current;if(el)el.currentTime=Math.max(0,el.currentTime+seconds)
 }}>
  <svg viewBox="0 0 24 24" width="23" height="23" fill="none" aria-hidden="true" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round">
    <path transform={seconds<0?undefined:'translate(24 0) scale(-1 1)'} d="M9 2 5 6l4 3M5 6h8a8 8 0 1 1-8 8"/>
    <path d="M14 10.5h-3.5l-.3 3h2a1.9 1.9 0 0 1 0 3.8 3 3 0 0 1-2-.8"/>
  </svg>
 </button>
}
function CloudAudio({path,marks}:{path:string;marks?:number[]}){
 const [loaded,setLoaded]=useState(false);
 const player=useRef<HTMLAudioElement>(null);
 const pending=useRef<number|undefined>(undefined);
 function cue(ms:number){
   const el=player.current;
   if(!el||el.readyState<1){pending.current=ms;setLoaded(true);return}
   pending.current=undefined;
   el.currentTime=ms/1000;
   void el.play().catch(()=>{});
 }
 return <>{loaded?<audio ref={player} controls autoPlay preload="metadata" aria-label="回听云端原声" src={'/api/'+path+'/audio'} onLoadedMetadata={()=>{if(pending.current!=null)cue(pending.current)}}/>:
   <button className="cloud-audio-play" aria-label="回听云端原声" onClick={()=>setLoaded(true)}>▶ 回听云端原声</button>}
   {!!marks?.length&&<details className="record-manage"><summary>疑点 · {marks.length} 处</summary>
    <div className="playback-points">{marks.map(ms=><button key={ms} onClick={()=>cue(ms)}>▷ {clock(ms)}</button>)}</div></details>}</>
}
type Cloud={id:string;lesson_id:string|null;size:number;received:number;sha256:string;marks_ms?:number[];
 status:string;error?:string;segments?:unknown[];archived?:boolean;archived_course?:string;archived_starts?:number;audio_available?:boolean};
type Saved={times?:number[];synced?:number;frames?:number;failure?:string;id:string;owner:string;lesson:string;created:number;state:string;blob?:Blob;marks?:Tap[];pagesPending?:boolean};
const database=()=>new Promise<IDBDatabase>((ok,no)=>{const r=indexedDB.open('learning-audio',2);r.onupgradeneeded=()=>{
  const db=r.result;
  if(!db.objectStoreNames.contains('chunks'))db.createObjectStore('chunks',{keyPath:'id'});
  const recordings=db.objectStoreNames.contains('recordings')?r.transaction!.objectStore('recordings'):db.createObjectStore('recordings',{keyPath:'id'});
  if(!recordings.indexNames.contains('owner'))recordings.createIndex('owner','owner');
};r.onsuccess=()=>{r.result.onversionchange=()=>r.result.close();ok(r.result)};r.onblocked=()=>no(Error('请先关闭其他录音页面再试。'));r.onerror=()=>no(r.error)});
async function write(store:string,value:any){const db=await database();try{await new Promise<void>((ok,no)=>{const tx=db.transaction(store,'readwrite');tx.objectStore(store).put(value);tx.oncomplete=()=>ok();tx.onerror=()=>no(tx.error)})}finally{db.close()}}
// Persist sample count with the chunk it describes, including on an unclean shutdown.
async function persistChunk(row:Saved,seq:number,pcm:ArrayBuffer){
 const db=await database();
 try{await new Promise<void>((ok,no)=>{
  const tx=db.transaction(['chunks','recordings'],'readwrite');
  tx.objectStore('chunks').add({id:row.id+':'+String(seq).padStart(8,'0'),recording:row.id,pcm});
  tx.objectStore('recordings').put(row);
  tx.oncomplete=()=>ok();tx.onabort=()=>no(tx.error);
 })}finally{db.close()}
}
// Only remove a local placeholder. Another tab may have restored the original during confirmation.
async function forgetReleased(id:string,owner:string){
 const db=await database();
 try{await new Promise<void>((ok,no)=>{
  const tx=db.transaction('recordings','readwrite'),records=tx.objectStore('recordings'),read=records.get(id);
  read.onsuccess=()=>{
   const row:Saved|undefined=read.result;
   if(row?.owner===owner && row.state==='uploaded' && !row.blob)records.delete(id);
  };
  tx.oncomplete=()=>ok();tx.onabort=()=>no(tx.error);
 })}finally{db.close()}
}
async function listRecordings(owner:string){
 const db=await database();
 try{return await new Promise<Saved[]>((ok,no)=>{
   const r=db.transaction('recordings').objectStore('recordings').index('owner').getAll(owner);
   r.onsuccess=()=>ok(r.result);r.onerror=()=>no(r.error);
 })}finally{db.close()}
}
// A second tab must never consume the chunks of a still-running microphone.
// The browser releases this lock automatically on tab closure or crash.
function holdRecording(id:string):Promise<()=>void>{
 if(!navigator.locks)return Promise.resolve(()=>{});
 return new Promise((ok,no)=>{
   // Closing a tab can resolve before its renderer releases the lock.
   // Wait briefly for ownership. Never steal the lock from an active recorder.
   const pending=new AbortController();
   const timer=setTimeout(()=>pending.abort(),400);
   void navigator.locks.request('alan-recording:'+id,{signal:pending.signal},async lock=>{
     clearTimeout(timer);
     if(!lock)throw Error('暂时无法取得本机录音，请重试。');
     await new Promise<void>(release=>ok(release));
   }).catch(error=>{
     clearTimeout(timer);
     no(pending.signal.aborted?Error('另一页面正在录制或保存这段原声，请先在原页面结束录音。'):error);
   });
 });
}
async function readPcm(id:string,range:IDBKeyRange){
 const db=await database();
 try{return await new Promise<Blob>((ok,no)=>{
   const parts:Blob[]=[];
   let count=0;
   const tx=db.transaction('chunks');
   tx.onabort=()=>no(tx.error);
   function batch(keys:IDBKeyRange){
     // Each read is bounded to roughly two MiB, even for a long lecture.
     const req=tx.objectStore('chunks').getAll(keys,256);
     req.onsuccess=()=>{
       const chunks=req.result;
       if(chunks.some(c=>c.recording!==id||c.id!==id+':'+String(count++).padStart(8,'0')||
           !(c.pcm instanceof ArrayBuffer)||!c.pcm.byteLength||c.pcm.byteLength%2)){
         no(Error('音频分块不完整，已保留原分块。'));return;
       }
       if(chunks.length)parts.push(new Blob(chunks.map(c=>c.pcm)));
       if(chunks.length===256)batch(IDBKeyRange.bound(chunks[255].id,range.upper,true));
       else if(!count)no(Error('尚未录到音频，请重新开始。'));
       else ok(new Blob(parts));
     };
   }
   batch(range);
 })}finally{db.close()}
}
async function consolidate(row:Saved){
 const range=IDBKeyRange.bound(row.id+':',row.id+':\uffff');
 const pcm=await readPcm(row.id,range);
 const blob=wav(pcm);
 if(!pcm.size||blob.size!==pcm.size+44)throw Error('录音长度异常，已保留原分块。');
 if(row.frames!==undefined&&row.frames*2!==pcm.size)throw Error('录音分块与采样时长不一致，已保留原分块。');
 // Validate both the browser decoder and the intended 16 kHz PCM duration before deleting chunks.
 await checkDuration(blob,pcm.size/32000);
 const saved={...row,blob,state:'saved'};
 await write('recordings',saved);
 const db=await database();
 try{
   const copy=await new Promise<Saved>((ok,no)=>{
     const read=db.transaction('recordings').objectStore('recordings').get(row.id);
     read.onsuccess=()=>ok(read.result);read.onerror=()=>no(read.error);
   });
   if(copy?.owner!==row.owner||copy.blob?.size!==blob.size)throw Error('录音尚未安全写入，已保留分块。');
   const header=new DataView(await copy.blob.slice(0,44).arrayBuffer());
   if(header.getUint32(40,true)!==pcm.size||(await copy.blob.slice(-2).arrayBuffer()).byteLength!==2)
     throw Error('录音校验失败，已保留分块。');
   await new Promise<void>((ok,no)=>{
     const tx=db.transaction('chunks','readwrite');
     tx.objectStore('chunks').delete(range);
     tx.oncomplete=()=>ok();tx.onabort=()=>no(tx.error);
   });
   return saved;
 }finally{db.close()}
}
function wav(pcm:Blob){const h=new ArrayBuffer(44),v=new DataView(h);function str(i:number,s:string){[...s].forEach((c,k)=>v.setUint8(i+k,c.charCodeAt(0)))}str(0,'RIFF');v.setUint32(4,pcm.size+36,true);str(8,'WAVEfmt ');v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,16000,true);v.setUint32(28,32000,true);v.setUint16(32,2,true);v.setUint16(34,16,true);str(36,'data');v.setUint32(40,pcm.size,true);return new Blob([h,pcm],{type:'audio/wav'})}
async function checkDuration(blob:Blob,expected:number){
 const url=URL.createObjectURL(blob),audio=new Audio();
 try{
  await new Promise<void>((ok,no)=>{
   const timeout=setTimeout(()=>no(Error('无法核验原声，已保留原分块。')),12000);
   audio.onloadeddata=()=>{clearTimeout(timeout);if(Number.isFinite(audio.duration)&&Math.abs(audio.duration-expected)<.1)ok();else no(Error('录音时长不符，已保留分块。'))};
   audio.onerror=()=>{clearTimeout(timeout);no(Error('录音无法解码，已保留原分块。'))};
   audio.preload='auto';audio.src=url;
  });
 }finally{audio.removeAttribute('src');audio.load();URL.revokeObjectURL(url)}
}
async function hashAudio(blob:Blob){
 const hash=await crypto.subtle.digest('SHA-256',await blob.arrayBuffer());
 return Array.from(new Uint8Array(hash),b=>b.toString(16).padStart(2,'0')).join('');
}
function clock(ms:number){return Math.floor(ms/60000)+':'+String(Math.floor(ms/1000)%60).padStart(2,'0')}
function stage(r?:Cloud){
 if(!r)return '';
 if(r.archived)return '已归档';
 if(r.status==='failed')return r.segments?'转写完成 · 课堂整理失败':'语音转写失败';
 return ({uploading:'上传中',saved:'待转写',queued:'等待转写',transcribed:'转写完成，待整理',ready:'已整理'} as Record<string,string>)[r.status]||'处理中';
}
function RecordingDownload({row,remote,mark}:{row:Saved;remote?:Cloud;mark:(ms:number,remove:boolean)=>void}){
 const [url,setUrl]=useState(''),[prior,setPrior]=useState<number>(),[notice,setNotice]=useState('');
 const ref=useRef<HTMLAudioElement>(null);
 useEffect(()=>{if(!row.blob)return;const u=URL.createObjectURL(row.blob);setUrl(u);return()=>URL.revokeObjectURL(u)},[row.blob]);
 const offsets=Array.from(new Set([...(remote?.marks_ms??row.times??[]),...(row.marks||[]).map(m=>m.offset_ms||0)])).sort((a,b)=>a-b);
 const seek=(ms:number,replay=true)=>{
  const player=ref.current;if(!player)return;
  if(replay)setPrior(Math.round(player.currentTime*1000));else setPrior(undefined);
  player.currentTime=ms/1000;
  if(replay)void player.play().catch(()=>setNotice('已定位，请点击播放。'));else player.pause();
 };
 return <><audio ref={ref} controls preload="metadata" aria-label="回听本机原声" src={url||undefined}/>
 <div className="playback-tools">
  <SkipAudio player={ref} seconds={-5}/><SkipAudio player={ref} seconds={5}/>
  <select aria-label="回听倍速" style={{width:'auto'}} defaultValue="1" onChange={e=>{if(ref.current)ref.current.playbackRate=Number(e.target.value)}}>
   {[.75,1,1.25,1.5,2].map(n=><option value={n} key={n}>{n}×</option>)}</select>
  <button aria-label="标记此刻" title="标记此刻" onClick={()=>mark(Math.round((ref.current?.currentTime||0)*1000),false)}>
    <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round" aria-hidden="true">
      <path d="M5 21V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16l-7-4zM9 10h6m-3-3v6"/>
    </svg>
  </button>
  {prior!==undefined&&<button onClick={()=>seek(prior,false)}>回到 {clock(prior)}</button>}
 </div>
 {!!offsets.length&&<div className="playback-points">{offsets.map(ms=>
   <button key={ms} onClick={()=>seek(ms)} aria-label={'听 '+clock(ms)}>▷ {clock(ms)}</button>)}</div>}
 {notice&&<small>{notice}</small>}</>
}
export function BrowserRecording({requestedLesson,request,lessons,visible=true,owner='',close,marker,openCloud,liveHost}:{requestedLesson?:{id:string}|null;liveHost?:RefObject<HTMLElement|null>;openCloud?:(id:string)=>void;marker?:{current:Capture|null};request:Api;lessons:CalmLesson[];visible?:boolean;owner?:string;close:()=>void}){
 const [phase,setPhase]=useState('idle'),[seconds,setSeconds]=useState(0),[error,setError]=useState(''),[saved,setSaved]=useState<Saved[]>([]),[uploading,setUploading]=useState(''),[lesson,setLesson]=useState('');
 const [cloud,setCloud]=useState<Cloud[]>([]),[online,setOnline]=useState(false),[cap,setCap]=useState<number>(),[filter,setFilter]=useState('');
 const [opened,openRecording]=useState('');
 const [markedAt,markTime]=useState(-10);
 const [working,setWorking]=useState(''),[paused,setPaused]=useState(false),[progress,setProgress]=useState(0);
 const engine=useRef<{paused:boolean;context:AudioContext;stream:MediaStream;processor:ScriptProcessorNode;id:string;release:()=>void;chain:Promise<void>;closing:boolean;writeFailed:boolean;seq:number;frames:number;row:Saved}|null>(null);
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
 async function refreshCloud(){
  try{const rows=await request('classroom/recordings');if(mounted.current){setCloud(rows);setOnline(true)}}
  catch{setOnline(false)}
 }
 async function checkSpace(){
  try{const est=await navigator.storage?.estimate?.();if(est?.quota)setCap(est.quota-(est.usage||0))}catch{}
 }
 useEffect(()=>{if(visible){
  void refreshCloud();void checkSpace();
  void refresh().catch(e=>setError(e?.message||'无法读取本机录音，请检查存储权限。'))
 }},[visible,owner]);
 async function refresh(){setSaved((await listRecordings(owner)).sort((a,b)=>b.created-a.created))}
 useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;const e=engine.current;if(e&&!e.closing){e.closing=true;e.processor.disconnect();e.stream.getTracks().forEach(t=>t.stop());void e.context.close();void e.chain.finally(e.release)}}},[]);
 const requested=useRef<typeof requestedLesson>(null);
 useEffect(()=>{
  if(!visible||!requestedLesson||requested.current===requestedLesson)return;
  requested.current=requestedLesson;
  if(phase==='idle'&&lessons.some(l=>l.id===requestedLesson.id&&!l.cancelled)){
   lessonChosen.current=true;setLesson(requestedLesson.id);
  }
 },[visible,requestedLesson,phase,lessons]);
 useEffect(()=>{if(lessonChosen.current||phase!=='idle')return;const active=lessons.filter(l=>!l.cancelled&&l.starts<=Date.now()/1000&&l.ends>Date.now()/1000);if(active.length===1)setLesson(active[0].id)},[lessons,phase]);
 useEffect(()=>{if(phase!=='recording')return;const t=setInterval(()=>setSeconds(Math.floor((engine.current?.frames||0)/16000)),250);const warn=(e:BeforeUnloadEvent)=>{e.preventDefault();e.returnValue=''};window.addEventListener('beforeunload',warn);return()=>{clearInterval(t);window.removeEventListener('beforeunload',warn)}},[phase]);
 async function start(){setPaused(false);setError('');setPhase('starting');let stream:MediaStream|undefined,context:AudioContext|undefined,release:(()=>void)|undefined;try{
  if(cap!==undefined&&cap<4*1024*1024)throw Error('存储空间不足，请先导出并释放已同步副本。');
  if(!navigator.mediaDevices?.getUserMedia)throw Error('请在 HTTPS 页面使用课堂录音。');stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true},video:false});context=new AudioContext({sampleRate:16000});await context.resume();
  if(!mounted.current){stream.getTracks().forEach(t=>t.stop());void context.close();return;}
  const processor=context.createScriptProcessor(4096,1,1),input=context.createMediaStreamSource(stream),silence=context.createGain();silence.gain.value=0;
  const id=crypto.randomUUID(),row:Saved={id,owner,lesson,created:Date.now(),state:'recording'};
  release=await holdRecording(id);await write('recordings',row);
  if(!mounted.current){release();stream.getTracks().forEach(t=>t.stop());void context.close();return;}
  const e={paused:false,context,stream,processor,id,release,chain:Promise.resolve(),closing:false,writeFailed:false,seq:0,frames:0,row};engine.current=e;
  processor.onaudioprocess=event=>{
    if(e.closing || e.writeFailed||e.paused)return;
    const samples=event.inputBuffer.getChannelData(0),data=new Int16Array(samples.length);
    for(let i=0;i<samples.length;i++)data[i]=Math.round(Math.max(-1,Math.min(1,samples[i]))*32767);
    const seq=e.seq++;
    e.frames+=samples.length;
    if(cap!==undefined&&e.frames*4+4*1024*1024>=cap&&!e.closing){
      setTimeout(()=>{if(engine.current===e&&!e.closing){void finish();setError('空间即将用尽，已提前结束并尝试保存。')}},0);
    }
    e.chain=e.chain.then(async()=>{
      if(!e.writeFailed){
        const next={...e.row,frames:(e.row.frames||0)+samples.length};
        await persistChunk(next,seq,data.buffer);e.row=next;
      }
    }).catch(()=>{
      e.writeFailed=true;
      if(mounted.current)setError('录音存储失败，请结束录音并检查浏览器空间。');
    });
  };
  input.connect(processor);processor.connect(silence);silence.connect(context.destination);setSeconds(0);markTime(-10);openRecording('');setPhase('recording');
 }catch(err){release?.();engine.current=null;stream?.getTracks().forEach(t=>t.stop());void context?.close();setError((err as Error).name==='NotAllowedError'?'未获得麦克风权限。请在浏览器的站点设置中允许麦克风，再点开始。':(err as Error).message);setPhase('idle')}}
 async function finish(row?:Saved){
  const e=engine.current;
  if(e?.closing)return;
  let release=e?.release;
  setError('');setPhase('saving');try{if(e){
    e.closing=true;
    e.processor.disconnect();e.stream.getTracks().forEach(t=>t.stop());
    await e.context.close().catch(()=>{});
    await e.chain;row={...e.row,frames:e.frames};engine.current=null;setPaused(false);
    if(e.writeFailed){await refresh();throw Error('部分音频未能写入，请检查空间并恢复已录部分。')}
  }
  if(!row||row.owner!==owner)return;
  if(!release){
    const key=row.id;
    release=await holdRecording(key);
    if(!mounted.current)return;
    // A different tab may have finished saving while we waited.
    const latest=(await listRecordings(owner)).find(item=>item.id===key);
    if(!latest || latest.blob || latest.state!==row.state){await refresh();return}
    row=latest;
  }
  const r=await consolidate(row);if(!mounted.current)return;
  if(e){setFilter('');openRecording(r.id)}
  await refresh();
  if(e)requestAnimationFrame(()=>document.getElementById('recording-'+r.id)?.scrollIntoView({block:'nearest'}));
  if(r.lesson)void upload(r);
 }catch(err){setError((err as Error).message);await refresh().catch(()=>{})}finally{release?.();setPhase('idle');void checkSpace()}}
 async function upload(row:Saved){
  setUploading(row.id);setError('');setProgress(0);
  try{
   if(!row.blob)throw Error('请先恢复并保存这段录音。');
   const target=row.lesson||lesson;if(!target)throw Error('请选择课次后上传，录音已保存在浏览器。');
   const sha256=await hashAudio(row.blob);
   const path='classroom/recordings/'+row.id;
   let m=await request(path,jsonBody({lesson_id:target,size:row.blob.size,sha256,marks:row.pagesPending?[]:row.marks||[],
     marks_ms:[...new Set([...(row.times||[]),...(row.marks||[]).map(m=>m.offset_ms||0)])]},'PUT'));
   for(let offset=m.received;offset<row.blob.size;){
    m=await request(path+'/chunk?offset='+offset,{method:'PUT',body:row.blob.slice(offset,offset+1024*1024)});
    if(m.received<=offset)throw Error('上传进度未前进，已保留本机原声。');
    offset=m.received;setProgress(Math.round(offset/row.blob.size*100));
   }
   await write('recordings',{...row,lesson:target,state:'uploaded',synced:Date.now(),failure:undefined});
   await refresh();await refreshCloud()
  }catch(err){
   const failure=(err as Error).message;setError(failure);
   await write('recordings',{...row,failure});await refresh();
  }finally{setUploading('')}
 }
 async function perform(id:string,run:()=>Promise<void>){
  setWorking(id);setError('');
  try{await run();await refresh();await refreshCloud();await checkSpace()}
  catch(err){setError((err as Error).message)}finally{setWorking('')}
 }
 function addTap(){
  const e=engine.current;if(!e||e.closing)return;
  const ms=Math.floor(e.frames/16);
  e.chain=e.chain.then(async()=>{
   if((e.row.times?.length||0)+(e.row.marks?.length||0)>=64)throw Error('本次录音已保存 64 个标记。');
   const next={...e.row,times:[...new Set([...(e.row.times||[]),ms])]};
   await write('recordings',next);e.row=next;markTime(seconds);setError('已标记 '+clock(ms));
  }).catch(err=>setError(err.message))
 }
 const rows=new Map(saved.map(row=>[row.id,row]));
 for(const rec of cloud)if(!rows.has(rec.id)){
  const l=lessons.find(l=>l.id===rec.lesson_id);
  rows.set(rec.id,{id:rec.id,owner,lesson:rec.lesson_id||'',state:'uploaded',created:(rec.archived_starts||l?.starts||0)*1000});
 }
 const markIcon=<button type="button" className="capture-mark" onClick={addTap} aria-label="标疑点" title="标疑点">
  <svg width="20" height="20" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.8" fill="none" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
   {seconds>=markedAt&&seconds-markedAt<2?<path d="m4 12 5 5L20 6"/>:<><path d="M5 21V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v16l-7-4z"/><path d="M10 8a2 2 0 1 1 3 1.7Q12 10.2 12 11m0 2.3v.1"/></>}
  </svg></button>;
 const stopIcon=<button type="button" className="capture-stop" onClick={()=>{if(window.confirm('结束并保存本次录音？'))void finish()}} aria-label="结束录音" title="结束录音">
   <svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="5" width="14" height="14" rx="3" fill="currentColor"/></svg></button>;
 if(!visible){
  if(phase!=='recording')return null;
  const live=<div className="capture-strip">
    <button type="button" onClick={close} title="录音详情" aria-label={paused?'录音已暂停，查看详情':'正在录音，查看详情'}>
      <i className={paused?'is-paused':''}/>{paused&&'已暂停 '}{clock(seconds*1000)}
      <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M4 6l4 4 4-4" stroke="currentColor" fill="none" strokeWidth="1.6"/></svg>
    </button>
    {markIcon}{stopIcon}
    {error&&!error.startsWith('已标记')&&<button aria-label={error} title={error} onClick={close}>!</button>}
  </div>;
  return liveHost?.current?createPortal(live,liveHost.current):live;
 }
 const busy=!!working||!!uploading;
 return <div className="calm-overlay"><section className={'calm-sheet calm-record-sheet'+(phase==='recording'?' active-capture':'')} role="dialog" aria-modal="true" aria-label="课堂录音">
 <header className="calm-head"><h1>课堂录音</h1><button aria-label="收起录音" onClick={close}><CalmIcon name="down"/></button></header>
 <div className={'capture-primary '+(phase==='recording'?'is-live':'')}>
 {phase==='recording'?<>
   <div className="capture-course">{lessons.find(l=>l.id===lesson)?.course||'临时录音'}</div>
   <div className="capture-time"><i className={paused?'is-paused':''}/>{clock(seconds*1000)}</div>
   {paused&&<small>已暂停</small>}
 </>:<> <label><select aria-label="关联课次" value={lesson} disabled={phase!=='idle'} onChange={e=>{lessonChosen.current=true;setLesson(e.target.value)}}>
  <option value="">临时录音，之后关联</option>{available.map(l=><option key={l.id} value={l.id}>{l.course} · {new Date(l.starts*1000).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})}</option>)}
 </select></label>
</>}
 {phase==='recording'?<div className="capture-strip capture-full">
  <button type="button" onClick={()=>{
   const e=engine.current;if(!e)return;e.paused=!e.paused;e.stream.getAudioTracks().forEach(t=>t.enabled=!e.paused);setPaused(e.paused)
  }} aria-label={paused?'继续录音':'暂停录音'} title={paused?'继续录音':'暂停录音'}><svg viewBox="0 0 24 24" width="21" height="21" fill="currentColor" aria-hidden="true"><path d={paused?'M6 4L21 12L6 20Z':'M5 4H10V20H5ZM14 4H19V20H14Z'}/></svg></button>{markIcon}{stopIcon}
 </div>:<button className="calm-primary" disabled={phase==='starting'||phase==='saving'||!!uploading} onClick={()=>void start()}><CalmIcon name="mic"/>{phase==='starting'?'启动中…':phase==='saving'?'保存中…' :'开始录音'}</button>}

 </div>
 {error&&!error.startsWith('已标记')&&<p className="capture-info" role="status">{error}</p>}
 {cap!==undefined&&cap<160*1024*1024&&<p role="alert">空间较少，预计还能录 {Math.max(0,Math.floor((cap-4*1024*1024)/3840000))} 分钟</p>}
 {phase==='recording'?(engine.current?.row.times?.length?<div className="capture-points" role="status"><strong>本次疑点</strong><div>{engine.current.row.times.map(ms=><time key={ms}>{clock(ms)}</time>)}</div></div>:null):<>
 <div className="capture-history"><h2>最近录音</h2><button title="刷新云端" aria-label="刷新云端" onClick={()=>void refreshCloud()}><svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"><path d="M20 10a8 8 0 1 0 -2 8M20 4v6h-6"/></svg></button></div>
 {!online&&<small>云端状态待核对</small>}
 {rows.size>4&&<input aria-label="筛选录音" placeholder="搜索课程或日期" value={filter} onChange={e=>setFilter(e.target.value)}/>}
 {!rows.size&&<p className="capture-info">录完的课堂会保存在这里</p>}
 <div className="calm-recordings">{[...rows.values()].sort((a,b)=>b.created-a.created).map(r=>{
  const rec=cloud.find(c=>c.id===r.id),l=lessons.find(l=>l.id===(rec?rec.lesson_id:r.lesson));
  const label=(rec?.archived_course||l?.course||(r.lesson?'原课次已变动':'临时录音'))+' · '+new Date(r.created).toLocaleString('zh-CN');
  const localDate=new Date(r.created).toLocaleDateString('sv-SE');
  if(!(label+' '+localDate).includes(filter.trim())||r.id===engine.current?.id)return null;
  const path='classroom/recordings/'+r.id,ready=rec&&rec.received===rec.size&&rec.audio_available!==false;
  const active=opened===r.id;
   const updateMark=(ms:number,remove:boolean)=>{if(!busy)void perform(r.id,async()=>{
    if(r.state==='uploaded')await request(path+'/marks'+(remove?'/'+ms:''),remove?{method:'DELETE'}:jsonBody({offset_ms:ms}));
    const times=new Set(rec?.marks_ms||r.times||[]);if(remove)times.delete(ms);else times.add(ms);
    if(times.size+(r.marks?.length||0)>64&&r.state!=='uploaded')throw Error('本次录音已保存 64 个标记。');
    await write('recordings',{...r,times:[...times]});
   })};
  const status=r.failure?'上传失败':r.state==='recording'?'可恢复':rec?stage(rec):r.blob?'待上传':'本机无副本';
  return <div className="study-recording" key={r.id} id={'recording-'+r.id}>
   <button className="record-row" aria-expanded={active} onClick={()=>openRecording(active?'':r.id)}>
     <span><strong>{rec?.archived_course||l?.course||(r.lesson?'原课次已变动':'临时录音')}</strong>
     <small>{new Date(r.created).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})} · {status}</small></span>
     <CalmIcon name="down"/>
   </button>
   {active&&<div className="record-content">
   {online&&!ready&&r.state==='uploaded'&&<small>{r.blob?'云端原声缺失，请保留本机副本。':'本机和云端均无可用原声，请查找原设备或导出副本。'}</small>}
   {r.blob?<><RecordingDownload row={r} remote={rec} mark={updateMark}/>
   {r.pagesPending&&<small>已保留原始时间点，请在课堂记录中补标页码。</small>}
   {r.state!=='uploaded'&&r.failure&&!!r.marks?.length&&!r.pagesPending&&<button disabled={busy} onClick={()=>void upload({...r,pagesPending:true})}>先传时间点，稍后补标页码</button>}
   {r.state!=='uploaded'&&<button disabled={busy||phase!=='idle'} onClick={()=>void upload(r)}>{uploading===r.id?'上传中 '+progress+'%':r.failure?'重试上传':'关联并上传'}</button>}
   </>:r.state==='recording'?<button disabled={phase!=='idle'} onClick={()=>void finish(r)}>恢复录音</button>:ready&&<><CloudAudio path={path} marks={rec.marks_ms}/></>}
   {ready&&openCloud&&<button className="study-cloud-open" onClick={()=>openCloud(r.id)}>录音与转写</button>}
   {ready&&!rec.archived&&['failed','saved'].includes(rec.status)&&<button disabled={busy} onClick={()=>void perform(r.id,async()=>{await request(path+'/process',{method:'POST'})})}>{rec.segments?'重试整理':'重试转写'}</button>}
    <details className="record-manage"><summary>更多操作</summary>
   {r.blob&&<>
    <button onClick={()=>{
       if(!r.blob)return;
       const link=document.createElement('a'),url=URL.createObjectURL(r.blob);
       link.download='课堂录音-'+r.id+'.wav';link.href=url;link.click();setTimeout(()=>URL.revokeObjectURL(url),30000)
    }}>导出原声</button>
    {(rec?.marks_ms??r.times)?.map(ms=><button key={ms} disabled={busy} onClick={()=>updateMark(ms,true)}>移除 {clock(ms)} 标记</button>)}
   </>}
   <small>{r.blob?'本机 '+(r.blob.size/1048576).toFixed(1)+' MB':r.state==='recording'?'录音中断，可恢复已录部分':ready?'仅云端':'本机无副本'}
    {r.state==='uploaded'?' · 已上传':r.failure?' · 上传失败 · '+r.failure:r.blob?' · 待上传':''}
    {r.synced?' · 上次同步 '+new Date(r.synced).toLocaleString('zh-CN'):''}
    {rec&&' · '+(rec.error?.startsWith(stage(rec))?rec.error:stage(rec)+(rec.error?' · '+rec.error:''))}</small>
   {r.blob&&r.state==='uploaded'&&ready&&online&&<button disabled={busy} onClick={()=>{
    if(confirm('只释放当前浏览器的 WAV 副本？核验一致后移除，再次回听需从云端下载。'))void perform(r.id,async()=>{
     const hash=await hashAudio(r.blob!),server=await request(path+'/verify');
     if(hash!==server.sha256||r.blob?.size!==server.size)throw Error('本机和云端原声不符，已保留本机副本。');
     await write('recordings',{...r,blob:undefined});
    })
   }}>释放本机副本</button>}
   {!r.blob&&ready&&<>   <button disabled={busy} onClick={()=>void perform(r.id,async()=>{
    const rep=await fetch('/api/'+path+'/audio');if(!rep.ok)throw Error('云端原声下载失败，请检查原设备。');
    const blob=await rep.blob();if(blob.size!==rec.size||await hashAudio(blob)!==rec.sha256)throw Error('原声校验失败，未保存。');
    await write('recordings',{...r,blob,synced:Date.now(),times:rec.marks_ms})
   })}>下载原声到本机</button></>}
   {ready&&!rec.archived&&<button className="study-archive" disabled={busy} onClick={()=>{if(confirm('解除课程关联并保留原声和转写？关联的课堂整理将停止。'))void perform(r.id,async()=>{await request(path+'/archive',{method:'POST'})})}}>归档原声</button>}
   {rec?.archived&&<button disabled={busy} onClick={()=>{if(confirm('永久删除这条云端原声和转写？此操作无法撤销，请先导出备份。本机副本保留。'))void perform(r.id,async()=>{await request(path+'?confirm='+r.id,{method:'DELETE'});await forgetReleased(r.id,owner)})}}>永久删除云端原声</button>}
    </details>
   </div>}
  </div>
 })}</div>
 <details className="record-manage"><summary>本机存储</summary>
 <p>本机与云端录音 · 本机占用 {(saved.reduce((sum,r)=>sum+(r.blob?.size||0),0)/1048576).toFixed(1)} MB</p>
 <p>清除浏览器数据前，请先导出或上传本机录音。</p></details>
 </>}</section></div>
}
