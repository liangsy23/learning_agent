import {useEffect, useRef, useState} from 'react';

export function SpeechPractice({onSend,onClose,dictate=false,available=16000}:{dictate?:boolean;available?:number;onSend:(text:string)=>void;onClose:()=>void}) {
  const [phase,setPhase]=useState<'idle'|'starting'|'recording'|'working'|'review'|'retry'>('idle');
  const [error,setError]=useState(''), [text,setText]=useState('');
  const capture=useRef<{context:AudioContext;stream:MediaStream;node:AudioWorkletNode;parts:ArrayBuffer[]}|null>(null);
  const recording=useRef<Blob|null>(null), upload=useRef<AbortController|null>(null);
  const active=useRef(true);
  function release() {
    const mic=capture.current;capture.current=null;
    if(!mic)return;mic.stream.getTracks().forEach(t=>t.stop());mic.node.disconnect();void mic.context.close();
  }
  useEffect(()=>{active.current=true;return()=>{active.current=false;upload.current?.abort();release();};},[]);
  async function start() {
    setError('');setPhase('starting');setText('');recording.current=null;
    let stream:MediaStream|undefined,context:AudioContext|undefined;
    try {
      if(!navigator.mediaDevices?.getUserMedia)throw Error('请在 HTTPS 或本机页面开启麦克风');
      stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1},video:false});
      context=new AudioContext({sampleRate:16000});
      await context.audioWorklet.addModule('/voice-pcm.js');await context.resume();
      if(!active.current){stream.getTracks().forEach(t=>t.stop());await context.close();return;}
      const node=new AudioWorkletNode(context,'student-speech'), parts:ArrayBuffer[]=[];
      const input=context.createMediaStreamSource(stream), mute=context.createGain();mute.gain.value=0;
      node.port.onmessage=e=>{if(e.data instanceof ArrayBuffer)parts.push(e.data);};
      input.connect(node).connect(mute).connect(context.destination);
      capture.current={context,stream,node,parts};setPhase('recording');
    }catch(e){
      stream?.getTracks().forEach(t=>t.stop());if(context&&context.state!=='closed')void context.close();
      if(active.current){setError((e as Error).message);setPhase('idle');}
    }
  }
  async function recognize() {
    if(!recording.current)return;
    setError('');setPhase('working');
    const controller=new AbortController();upload.current=controller;
    try{
      const r=await fetch('/api/agent/voice-transcript',{method:'POST',body:recording.current,
        headers:{'Content-Type':'audio/pcm','X-Learning-Client':'1'},signal:controller.signal});
      const result=await r.json();if(!r.ok)throw Error(result.detail||'语音转写失败');
      if(active.current){setText(result.text);setPhase('review');}
    }catch(e){if(active.current){setError((e as Error).message);setPhase('retry');}}
  }
  function finish(){
    const mic=capture.current;if(!mic)return;setPhase('working');
    mic.node.port.onmessage=e=>{
      if(e.data instanceof ArrayBuffer)mic.parts.push(e.data);
      else if(e.data==='finished'&&active.current){
        recording.current=new Blob(mic.parts,{type:'audio/pcm'});release();void recognize();
      }
    };
    mic.node.port.postMessage('finish');
  }
  return <section className="speech-practice">
    {phase==='idle'&&<><p>{dictate?'转写后可以核对，再放入草稿。':'用英语说一段话，核对转写后再提交反馈。'}</p>
      <button type="button" className="chat-speech-start" onClick={()=>void start()}>开始口述</button></>}
    {phase==='starting'&&<p role="status">正在打开麦克风…</p>}
    {phase==='recording'&&<><p role="status">正在听，你说完再点结束。</p><button type="button" onClick={finish}>我说完了</button></>}
    {phase==='working'&&<p role="status">正在整理这次口述…</p>}
    {phase==='review'&&<><label>核对刚才说的话<textarea rows={4} value={text} onChange={e=>setText(e.target.value)}/></label>
      <button type="button" disabled={!text.trim()||text.length>available} onClick={()=>onSend(text.trim())}>{dictate?'放入草稿':'给我反馈'}</button>{text.length>available&&<small role="alert">超过消息上限，请缩短后继续。</small>}</>}
    {error&&<p role="alert">{error}</p>}
    {phase==='retry'&&<button type="button" onClick={()=>void recognize()}>重试转写</button>}
    {(phase==='retry'||phase==='review')&&<button type="button" onClick={()=>void start()}>重新口述</button>}
    <button type="button" onClick={onClose}>取消</button>
  </section>;
}
