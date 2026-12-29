import {useEffect, useLayoutEffect, useRef, useState} from 'react';
import type {StudySource} from './StudyWorkspace';
import {useAgentConversation, type TurnOptions} from './AgentClient';
import {Clarification, MasteryQuestion} from './AgentProducts';
import {CalmIcon} from './CalmIcon';
import {jsonBody, type Api} from './CalmApp';

export type Recommendation = {
  id: string;
  title: string;
  reason: string;
  course: string;
  state: string;
  conversation_id: string | null;
  graded_at?: number | null;
  source?:StudySource;
};

export type Practice = {id: string; title: string; conversationId: string; history?: boolean; source?:StudySource};

export function FollowPractice({practice, request, close, openStudy, onAsk}: {practice: Practice; request: Api; close: () => void; openStudy?:(source:StudySource)=>void; onAsk?:(text:string)=>void}) {
  const client = useAgentConversation(true, practice.conversationId);
  const [retrying, setRetrying] = useState(false);
  const messages = client.conversation?.messages || [];
  const products = messages.flatMap(message => message.data.products || []);
  // Older native replies sometimes combined the grade and an unsolicited new question.
  const submitted = messages.map(message => message.data.mastery_answer).filter(Boolean).at(-1);
  const questions = products.flatMap(product => product.mastery_question ? [product.mastery_question] : []);
  const card = questions.find(question => question.question_id === submitted?.question_id) || questions.at(-1);
  const grade = card && products.filter(product => product.mastery_grade?.question_id === card.question_id).at(-1)?.mastery_grade;
  const skipped = card && client.conversation?.messages.some(message =>
    message.data.completed_skip?.question_id === card.question_id ||
    message.data.products?.some(product => product.mastery_closed?.question_id === card.question_id)
  );
  const busy = client.submitting || Boolean(client.run);
  const waiting = client.run?.waiting;

  async function submit(text: string, options: TurnOptions) {
    try {
      await client.send(text, {engine: 'deeptutor', capability: 'mastery_path', ...options});
    } catch { /* Request errors and retries are presented by the shared client. */ }
  }

  async function retryGeneration() {
    setRetrying(true);
    try {
      await request('advice/recommendations/' + practice.id + '/start', jsonBody({}));
      client.setError('');
      await client.reload();
    } catch (e) {
      client.setError((e as Error).message);
    } finally {
      setRetrying(false);
    }
  }

  return <section className="calm-section follow-practice">
    <header className="calm-head">
      <button type="button" className="calm-icon" aria-label="返回跟进" onClick={close}><CalmIcon name="back"/></button>
      <h1>{practice.title}</h1>
    </header>
    <div className="calm-scroll"><div className="calm-content">
      {client.error && <p role="alert">{client.error}</p>}
      {client.retryable && <button className="calm-link" onClick={() => void client.retry().catch(() => {})}>重试上次提交</button>}
      {waiting && !practice.history && <Clarification questions={waiting.questions} disabled={client.submitting}
        onReply={(text, answers) => void client.command('reply', text, answers).catch(() => {})}/>}
      {(submitted?.text || grade?.learner_answer) && <p className="calm-muted">你的作答 · {submitted?.text || grade?.learner_answer}</p>}
      {card && <MasteryQuestion key={card.question_id} card={card} grade={grade} answered={Boolean(skipped) || Boolean(practice.history)} disabled={busy || Boolean(practice.history)}
        onAnswer={(text, answers) => void submit(text, {mastery_answer: {question_id: card.question_id, text, answers}})}
        onSkip={() => void submit('跳过这题', {mastery_skip: {question_id: card.question_id}})}/>}
      {card && grade && grade.final !== false && <div className="desktop-actions">
        <button className="calm-link" onClick={close}>回到跟进</button>
        {onAsk&&<button className="calm-link" onClick={()=>onAsk(('请接着讲这道题：\n'+card.prompt+'\n\n我的作答：'+(submitted?.text||grade.learner_answer||'')+'\n\n批改：'+(grade.feedback||'')).slice(0,8000))}>带着这题问阿蓝</button>}
        {openStudy&&<button className="calm-link" disabled={retrying} onClick={async()=>{
          setRetrying(true);
          try{
            const value=await request('workspace/notes',jsonBody({id:crypto.randomUUID(),title:(practice.title+' · 练习复盘').slice(0,200),
              source:{course_id:practice.source?.course_id},content:card.prompt+'\n\n我的作答：'+(submitted?.text||grade.learner_answer||'')+'\n\n批改：'+(grade.feedback||'')+'\n\n'+(grade.explanation||'')}));
            close();openStudy({...value.source,note_id:value.id});
          }catch(e){client.setError((e as Error).message);}finally{setRetrying(false);}
        }}>补入笔记</button>}
      </div>}
      {!waiting && busy && <p role="status" className="calm-muted">{card ? '正在批改…' : '正在准备练习…'}</p>}
      {!client.conversation && !busy && !client.error && <p role="status">正在读取练习…</p>}
      {!card && !busy && client.conversation && <p>这次没有可显示的题卡。{!practice.history &&
        <button type="button" className="calm-link" disabled={retrying} onClick={retryGeneration}>重新出题</button>}</p>}
    </div></div>
  </section>;
}

export function Recommendations({request, open, onScheduled, openStudy}: {
  openStudy?: (source: StudySource) => void;
  request: Api; open: (value: Practice) => void; onScheduled: () => void;
}) {
  const [items, setItems] = useState<Recommendation[]>([]);
  const [history, setHistory] = useState<Recommendation[]>([]);
  const [showHistory, setShowHistory] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [menu, setMenu] = useState<Recommendation | null>(null);
  const [scheduling, setScheduling] = useState(false);
  const [at, setAt] = useState('');
  const dialog = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const revision = useRef(0);

  async function reload() {
    const version = ++revision.current;
    try {
      const [available, completed] = await Promise.all([
        request('advice/recommendations'), request('advice/recommendations?history=true')
      ]);
      if (version === revision.current) {
        setItems(available);
        setHistory(completed);
      }
    } catch (e) {
      if (version !== revision.current) return;
      if ((e as {status?:number}).status === 404) {
        setItems([]);
        setHistory([]);
      } else {
        setError((e as Error).message);
      }
    }
  }

  useEffect(() => {
    void reload();
    const refresh = () => { if (document.visibilityState === 'visible') void reload(); };
    document.addEventListener('visibilitychange', refresh);
    const timer = window.setInterval(refresh, 30000);
    return () => { revision.current++; clearInterval(timer); document.removeEventListener('visibilitychange', refresh); };
  }, [request]);

  useLayoutEffect(() => {
    const panel=dialog.current, button=trigger.current;
    if (!menu || !panel || !button) return;
    panel.showPopover();
    const place=()=>{
      const rect=button.getBoundingClientRect(), gap=6, edge=8;
      const above=rect.top-gap-edge, below=innerHeight-rect.bottom-gap-edge;
      panel.style.maxHeight=Math.max(0,above,below)+'px';
      const height=panel.offsetHeight;
      const top=below>=height||below>=above?rect.bottom+gap:rect.top-gap-height;
      panel.style.top=Math.max(edge,top)+'px';
      panel.style.left=Math.max(edge,Math.min(rect.right,innerWidth-edge)-panel.offsetWidth)+'px';
    };
    place();
    const observer=new ResizeObserver(place);
    observer.observe(panel);
    window.addEventListener('resize',place);
    window.addEventListener('scroll',place,true);
    panel.querySelector('button')?.focus({preventScroll:true});
    return ()=>{
      observer.disconnect();
      window.removeEventListener('resize',place);
      window.removeEventListener('scroll',place,true);
    };
  }, [menu]);

  async function act(item: Recommendation, action: 'start' | 'schedule' | 'ignore') {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      const body = action === 'schedule' ? {remind_at: Math.floor(new Date(at).getTime() / 1000)} : {};
      const result = await request('advice/recommendations/' + item.id + '/' + action, jsonBody(body));
      setMenu(null);
      if (action === 'start') {
        open({id: item.id, title: item.title, source:item.source, conversationId: result.conversation_id});
      } else {
        await reload();
        if (action === 'schedule') onScheduled();
      }
    } catch (e) {
      setError((e as Error).message);
    } finally { setBusy(false); }
  }

  return <section className="follow-recommendations" aria-label="为你推荐">
    {(items.length > 0 || history.length > 0) && <header>
      <h2>复习练习</h2>
      {history.length > 0 && <button type="button" aria-expanded={showHistory} onClick={() => setShowHistory(!showHistory)}>练习记录</button>}
    </header>}
    {items.map(item => <div className="follow-recommendation" key={item.id} data-recommendation-id={item.id}>
      <button type="button" className="follow-start" disabled={busy} onClick={() => void act(item, 'start')}>
        <strong>{item.title}</strong>
        <small>{[item.course, item.reason, item.state === 'practicing' ? '继续练习' : ''].filter(Boolean).join(' · ')}</small>
      </button>
      {openStudy && item.source && !item.source.unavailable &&
        (item.source.note_id || item.source.asset_id || item.source.recording_id) &&
        <button type="button" className="calm-link" disabled={busy} onClick={()=>openStudy(item.source!)}>查看来源</button>}
      {['available','practicing'].includes(item.state) && <button type="button" className="calm-icon" disabled={busy} aria-label={item.title + '，更多操作'}
        aria-expanded={menu?.id===item.id} aria-haspopup="dialog"
        onClick={event => {trigger.current=event.currentTarget;setMenu(item); setScheduling(false); setAt(''); setError('');}}><CalmIcon name="more"/></button>}
    </div>)}
    {showHistory && history.filter(item => item.conversation_id).map(item =>
      <button type="button" className="calm-task" key={item.conversation_id}
        data-conversation-id={item.conversation_id} data-recommendation-id={item.id}
        onClick={() => open({id: item.id, title: item.title, source:item.source, conversationId: item.conversation_id!, history: true})}>
        <strong>{item.title}</strong><small>{item.course} · {item.graded_at && new Date(item.graded_at * 1000).toLocaleString(
          'zh-CN', {month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}) + ' · '}查看批改</small>
      </button>)}
    {error && !menu && <p role="alert">{error} <button className="calm-link" onClick={() => {setError(''); void reload();}}>重新读取</button></p>}
    {menu && <div className="follow-options" ref={dialog} role="dialog" popover="auto" aria-label="推荐操作"
      onToggle={event=>{
        if(event.newState!=='closed')return;
        setMenu(null);
        if(document.activeElement===document.body)trigger.current?.focus({preventScroll:true});
      }}>
        <h2>{menu.title}</h2>
        {scheduling ? <form onSubmit={e => {e.preventDefault(); void act(menu, 'schedule');}}>
          <label>什么时候提醒<input autoFocus required type="datetime-local" value={at} onChange={e => setAt(e.target.value)}/></label>
          <button className="calm-primary" disabled={busy || !at || new Date(at).getTime() <= Date.now()}>保存提醒</button>
        </form> : <>
          <button type="button" disabled={busy} onClick={() => setScheduling(true)}>安排提醒</button>
          <button type="button" disabled={busy} onClick={() => void act(menu, 'ignore')}>忽略这条推荐</button>
        </>}
        {error && <p role="alert">{error}</p>}
        <button type="button" disabled={busy} onClick={() => {setMenu(null);trigger.current?.focus()}}>关闭</button>
    </div>}
  </section>;
}
