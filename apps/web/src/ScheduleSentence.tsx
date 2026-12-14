import {useRef,useState} from 'react';
import {DesktopDialog} from './DesktopDialog';
import {jsonBody,type Api} from './CalmApp';

export type Intent={kind:'remind'|'delegate'|'clarify';title:string;task:string;run_at:string|null;repeat_days:number|null;question:string};

export function ScheduleSentence({request,close,saved,initial}:{initial?:{text:string;intent:Intent};request:Api;close:()=>void;saved:()=>void}){
  const [text,setText]=useState(initial?.text||'');
  const [intent,setIntent]=useState<Intent|null>(initial?.intent||null);
  const [busy,setBusy]=useState(false),[error,setError]=useState('');
  const id=useRef(crypto.randomUUID());
  async function submit(){
    if(busy||!text.trim())return;
    setBusy(true);setError('');
    try{
      if(!intent||intent.kind==='clarify'){
        setIntent(await request('advice/schedule-intent/preview',jsonBody({text:text.trim()})));
        return;
      }
      let {run}=await request('advice/schedule-intent/confirm',jsonBody({...intent,id:id.current}));
      for(let i=0;run&&['queued','running','recovering'].includes(run.state)&&i<80;i++){
        await new Promise(resolve=>setTimeout(resolve,250));
        run=await request('agent/runs/'+run.id);
      }
      if(run&&run.state!=='completed')throw new Error(run.error||'安排还在确认中，请刷新跟进页。');
      saved();close();
    }catch(e){setError((e as Error).message);}
    finally{setBusy(false);}
  }
  const review=intent&&intent.kind!=='clarify';
  return <DesktopDialog title="交代一件事" close={()=>{if(!busy)close();}}>
    <form onSubmit={event=>{event.preventDefault();void submit();}}>
      {!review?<label>{intent?.question||'你想让我帮你做什么？'}<textarea autoFocus rows={3} maxLength={1000}
        value={text} onChange={e=>setText(e.target.value)} placeholder="例如，明晚七点提醒我交实验报告"/></label>:<>
        <p><strong>{intent.title}</strong></p>
        <p>{intent.kind==='remind'?'提醒我':'阿蓝到时执行'} · {new Date(intent.run_at!).toLocaleString('zh-CN')}{intent.repeat_days?' · 每 '+intent.repeat_days+' 天':''}</p>
        {intent.kind==='delegate'&&<p>{intent.task}</p>}
        <button type="button" className="calm-link" disabled={busy} onClick={()=>{setIntent(null);id.current=crypto.randomUUID();}}>修改原话</button>
      </>}
      {error&&<p role="alert">{error}</p>}
      <button className="calm-primary" disabled={busy||!text.trim()}>{busy?'处理中…':review?'确认安排':'查看安排'}</button>
    </form>
  </DesktopDialog>;
}
