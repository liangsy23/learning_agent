import {useEffect,useRef,useState,type RefObject} from 'react';
import {type Api,jsonBody} from './CalmApp';
import {DesktopDialog} from './DesktopDialog';

type Props={
  editor:RefObject<HTMLTextAreaElement|null>;request:Api;text:string;
  disabled:boolean;change:(text:string)=>void;
};
type Selection={start:number;end:number;before:string};
type Undo=Selection&{after:string};

export function SelectionEdit({editor,request,text,disabled,change}:Props){
  const [selection,setSelection]=useState<Selection|null>(null);
  const [undo,setUndo]=useState<Undo|null>(null);
  const [mode,setMode]=useState('润色');
  const [result,setResult]=useState(''),[error,setError]=useState(''),[busy,setBusy]=useState(false);
  const task=useRef<AbortController|null>(null);
  useEffect(()=>()=>task.current?.abort(),[]);
  useEffect(()=>{if(undo&&undo.after!==text)setUndo(null)},[text,undo]);
  const original=selection?selection.before.slice(selection.start,selection.end):'';
  const stale=disabled||text!==selection?.before;
  function begin(){
    const el=editor.current;
    if(!el||disabled)return;
    const start=el.selectionStart,end=el.selectionEnd;
    setError('');setResult('');setSelection({start,end,before:text});
  }
  function close(){
    task.current?.abort();setSelection(null);setResult('');setBusy(false);setError('');
  }
  async function generate(){
    if(stale||busy||!original.trim()||original.length>4000)return;
    const c=new AbortController();task.current=c;setBusy(true);setError('');setResult('');
    try{
      const answer=await request('workspace/selection-edit',{...jsonBody({mode,text:original}),signal:c.signal});
      if(c.signal.aborted)return;
      if(!answer.replacement?.trim())throw Error('没有收到可用的修改建议，请重试。');
      if(text.length-original.length+answer.replacement.length>64000)throw Error('应用后会超过笔记长度上限，请选择精简。');
      setResult(answer.replacement);
    }catch(e){if(!c.signal.aborted)setError((e as Error).message)}
    finally{if(!c.signal.aborted)setBusy(false)}
  }
  function replace(next:string,start:number,end:number){
    change(next);
    requestAnimationFrame(()=>{editor.current?.focus();editor.current?.setSelectionRange(start,end)});
  }
  function apply(){
    if(stale||!selection||!result)return;
    const {start,end}=selection;
    const after=text.slice(0,start)+result+text.slice(end);
    setUndo({...selection,after});close();replace(after,start,start+result.length);
  }
  return <div className="selection-edit">
    <button type="button" disabled={disabled} onClick={begin}>AI 编辑</button>
    {undo&&text===undo.after&&<button type="button" disabled={disabled} onClick={()=>{
      replace(undo.before,undo.start,undo.end);setUndo(null)
    }}>撤销 AI 编辑</button>}
    {selection&&<DesktopDialog title="AI 编辑选中文字" close={close}>
      {!original.trim()||original.length>4000?<p>请先在笔记正文中选中 1 至 4000 个字符，再点击 AI 编辑。</p>:<>
        <label>修改方式 <select data-initial-focus disabled={busy} value={mode} onChange={e=>{
          setMode(e.target.value);setResult('');setError('')
        }}>{['润色','精简','扩写','通俗解释','纠错'].map(item=><option key={item}>{item}</option>)}</select></label>
        <h3>原文</h3><pre>{original}</pre>
        {result&&<><h3>建议替换为</h3><pre>{result}</pre></>}
        {stale&&<p role="alert">笔记已发生变化，请重新选择原文。</p>}
        {error&&<p role="alert">{error}</p>}
        <div className="desktop-actions">
          <button type="button" onClick={close}>取消</button>
          <button type="button" disabled={busy||stale} onClick={()=>void generate()}>
            {busy?'正在生成…':result?'重新生成':'生成建议'}
          </button>
          {result&&<button type="button" className="desktop-primary" disabled={stale||result===original}
            onClick={apply}>应用到选区</button>}
        </div>
      </>}
    </DesktopDialog>}
  </div>;
}
