/** Necessary checks only; these never declare semantic or frontend acceptance. */
export function checkReply(test,answer){
  const numbers=[...answer.matchAll(/(?<![\d.])-?\d+(?:\.\d+)?(?![\d.])/g)].map(m=>Number(m[0]));
  const checks=(test.requiredNumbers||[]).map(expected=>({expected,found:numbers.some(n=>Math.abs(n-expected)<1e-9)}));
  for(const expected of test.requiredStrings||[]){
    const escaped=expected.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
    checks.push({expected,found:new RegExp('(?<![A-Za-z0-9_-])'+escaped+'(?![A-Za-z0-9_-])').test(answer)});
  }
  return checks;
}
export function nativeToolNames(events){
  return [...new Set(events.flatMap(e=>[
    ...(e.type==='tool_call'&&typeof e.content==='string'?[e.content]:[]),
    ...(e.type==='tool_result'&&e.metadata?.tool?[e.metadata.tool]:[]),
    ...(e.type==='data'&&e.data?.name?[e.data.name]:[]),
    ...(e.output||[]).filter(m=>['function_call','plugin_call'].includes(m.type)).flatMap(m=>(m.content||[]).map(c=>c.name)).filter(Boolean),
  ]))];
}
export function deepTutorAnswer(previous,event){
  if(event.type==='content'&&typeof event.content==='string')return previous+event.content;
  if(event.type==='result'){
    const text=event.metadata?.response||event.content;
    if(typeof text==='string'&&text)return text;
  }
  return previous;
}
