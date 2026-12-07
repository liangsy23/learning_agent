/** Native execution clients used by the parity harness; no simulated provider. */
import {deepTutorAnswer} from './evaluate.mjs';
export class QwenPawClient {
  constructor(origin, agent = 'default') { this.origin = origin; this.agent = agent; }
  async turn({session, user, text, onEvent = () => {}, timeoutMs = 180000, options = {}}) {
    const response = await fetch(this.origin + '/api/console/chat', {
      method: 'POST', headers: {'Content-Type': 'application/json', 'X-Agent-Id': this.agent},
      body: JSON.stringify({...options, session_id: session, user_id: user, channel: 'console', input: [
        {type: 'message', role: 'user', content: [{type: 'text', text}]},
      ]}), signal: AbortSignal.timeout(timeoutMs),
    });
    if (!response.ok) throw new Error('QwenPaw HTTP ' + response.status);
    let buffer = '', answer = '', completed = false;
    const decoder = new TextDecoder();
    const handleLine = line => {
      if (!line.startsWith('data:')) return;
      const data = line.slice(5).trim(); if (!data || data === '[DONE]') return;
      const event = JSON.parse(data); onEvent(event);
      if (event.status === 'failed' || event.type === 'error') throw new Error('QwenPaw execution failed');
      if (event.status === 'completed' && Array.isArray(event.output)) {
        for (const message of event.output) if (message.role === 'assistant' && message.type === 'message') {
          const text = (message.content || []).filter(p => p.type === 'text').map(p => p.text || '').join('');
          if (text) answer = text;
        }
        completed = true;
      }
    };
    for await (const bytes of response.body) {
      buffer += decoder.decode(bytes, {stream: true});
      const lines = buffer.split('\n'); buffer = lines.pop();
      for (const line of lines) handleLine(line.replace(/\r$/, ''));
    }
    buffer += decoder.decode(); if (buffer.trim()) handleLine(buffer);
    if (!completed || !answer) throw new Error('QwenPaw stream ended without a completed answer');
    return {session, answer, completed};
  }
}

export class DeepTutorClient {
  constructor(origin) { this.origin = origin; }
  async waitIdle(session, onEvent, timeoutMs = 15000) {
    return new Promise((resolve,reject)=>{
      const socket=new WebSocket(this.origin.replace(/^http/,'ws')+'/ws');
      let terminal=false,poll;
      const finish=error=>{if(terminal)return;terminal=true;clearTimeout(timer);clearTimeout(poll);socket.close();error?reject(error):resolve()};
      const timer=setTimeout(()=>finish(new Error('DeepTutor session did not become idle')),timeoutMs);
      const check=()=>socket.send(JSON.stringify({type:'check_active_turn',protocol_version:'2.0',session_id:session}));
      socket.onopen=check;
      socket.onmessage=({data})=>{try{
        const event=JSON.parse(data);onEvent(event);
        if(event.type==='protocol_error')return finish(new Error('DeepTutor '+event.error_code));
        if(event.type==='active_turn_info') {
          if(event.status==='none')finish();else poll=setTimeout(check,200);
        }
      }catch(error){finish(error)}};
      socket.onerror=()=>finish(new Error('DeepTutor readiness connection failed'));
      socket.onclose=()=>{if(!terminal)finish(new Error('DeepTutor readiness stream closed'))};
    });
  }
  async turn({session, text, capability = 'chat', onEvent = () => {}, onWait, timeoutMs = 180000, options = {}}) {
    if(session)await this.waitIdle(session,onEvent);
    return new Promise((resolve, reject) => {
      const socket = new WebSocket(this.origin.replace(/^http/, 'ws') + '/ws');
      let answer = '', sessionId = session, turnId = '', terminal = false, executionError = false, retryTimer, waitingKey = '';
      const products=[];
      const admittedBy=Date.now()+15000;
      const command={
        type: 'start_turn', protocol_version: '2.0', content: text, capability,
        client_submission_id: crypto.randomUUID(), ...(session ? {session_id: session} : {}), ...options,
      };
      const finish = (error, result) => {
        if (terminal) return; terminal = true; clearTimeout(timer); clearTimeout(retryTimer); socket.close();
        error ? reject(error) : resolve(result);
      };
      const timer = setTimeout(() => {
        if (turnId && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({
          type: 'cancel_turn', protocol_version: '2.0', turn_id: turnId, command_id: crypto.randomUUID(),
        }));
        finish(new Error('DeepTutor turn timed out; cancellation requested for ' + (turnId || 'unadmitted turn')));
      }, timeoutMs);
      const start=()=>socket.send(JSON.stringify(command));
      socket.onopen = start;
      socket.onmessage = ({data}) => {
        try {
          const event = JSON.parse(data); onEvent(event);
          sessionId = event.session_id || sessionId; turnId = event.turn_id || turnId;
          if (event.type === 'protocol_error') {
            // Native 1.7.4 publishes DONE before post-turn title generation
            // releases its admission lease; check_active_turn can already say
            // "none". Retry only that explicit pre-admission conflict, retaining
            // the same submission identity. Record every rejection for review.
            if(event.error_code==='start_turn_rejected' && event.retryable &&
              event.message==='Session already has an active or recovering turn' && Date.now()<admittedBy) {
              retryTimer=setTimeout(start,250);return;
            }
            return finish(new Error('DeepTutor ' + event.error_code));
          }
          if (event.type === 'error') executionError = true;
          const metadata=event.metadata?.tool_metadata||event.metadata||{};
          for(const key of ['mastery_question','mastery_grade'])if(metadata[key])products.push({[key]:metadata[key]});
          if(metadata.outline_preview===true)products.push({research_outline:{topic:metadata.topic,sub_topics:metadata.sub_topics,research_config:metadata.research_config}});
          if(metadata.schema_version==='deeptutor.visualization/v1')products.push({visualization:Object.fromEntries(['schema_version','render_type','renderer','payload','presentation','interaction','fallback'].filter(k=>k in metadata).map(k=>[k,metadata[k]]))});
          if(onWait&&(event.type==='wait_for_input'||(event.type==='tool_result'&&metadata.ask_user?.questions?.length))){
            const questions=metadata.ask_user?.questions||metadata.questions||[];
            const key=JSON.stringify(questions);
            if(key!==waitingKey){
              waitingKey=key;
              Promise.resolve(onWait({...event,metadata:{...event.metadata,ask_user:{...metadata.ask_user,questions}}})).then(reply=>{
                if(reply&&!terminal)socket.send(JSON.stringify({type:'submit_user_reply',protocol_version:'2.0',turn_id:turnId,command_id:crypto.randomUUID(),...reply}));
              }).catch(error=>finish(error));
            }
          }
          answer=deepTutorAnswer(answer,event);
          if (event.type === 'done') {
            if (executionError || event.metadata?.status!=='completed') return finish(new Error('DeepTutor execution failed'));
            if(!answer&&!products.length) return finish(new Error('DeepTutor completed without a visible answer or learning card'));
            finish(null, {session: sessionId, turnId, answer, products, completed: true});
          }
        } catch (error) { finish(error); }
      };
      socket.onerror = () => finish(new Error('DeepTutor WebSocket connection failed'));
      socket.onclose = () => { if (!terminal) finish(new Error('DeepTutor stream closed before completion')); };
    });
  }
}
