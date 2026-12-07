import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {DeepTutorClient, QwenPawClient} from './native-clients.mjs';
import {checkReply,nativeToolNames} from './evaluate.mjs';

const here = path.dirname(fileURLToPath(import.meta.url));
const out = path.resolve(process.env.PARITY_OUT || path.join(here, '../../.local/upstream-parity'));
fs.mkdirSync(out, {recursive: true});
const scenarios=JSON.parse(fs.readFileSync(path.join(here, 'scenarios.json'))).cases;
const scenario=scenarios.find(c=>c.id===(process.env.PARITY_CASE || 'J01-S0'));
if(!scenario)throw new Error('Unknown PARITY_CASE');
if(scenario.material && (!process.env.DT_MATERIAL_ID || !process.env.QP_MATERIAL_PATH))throw new Error('Prepare both native material copies first');
const targets = process.argv.slice(2);
const runId = 'baseline-' + scenario.id + '-' + new Date().toISOString().replace(/[:.]/g, '-');

async function run(name, client, model) {
  const report = {runId, case: scenario.id, scope: scenario.scope, native: name, model, turns: [], status: 'running', comparisonEligible: false};
  const file = path.join(out, runId + '-' + name + '.json');
  let session = name === 'qwenpaw' ? 'alan-parity-' + crypto.randomUUID() : null;
  for (let index = 0; index < scenario.turns.length; index++) {
    const test = scenario.turns[index], started = Date.now(), events = [];
    const eventFile = path.join(out, `${runId}-${name}-turn${index+1}.ndjson`);
    try {
      let text=test.text,options={};
      if(index===0 && scenario.material){
        if(name==='qwenpaw')text+='\n指定材料文件：'+process.env.QP_MATERIAL_PATH+'。必须先用工具读取，不能猜测内容。';
        else options.reading_references=[{material_id:process.env.DT_MATERIAL_ID,revision:1,locators:JSON.parse(process.env.DT_MATERIAL_LOCATORS || '[]')}];
      }
      const result = await client.turn({session, user: 'default', text,options,
        onEvent: event => { events.push(event); fs.appendFileSync(eventFile, JSON.stringify(event)+'\n'); },
      });
      session = result.session;
      // Necessary arithmetic checks only. Full semantic and visual judgment is separate.
      const checks=checkReply(test,result.answer),toolNames=nativeToolNames(events);
      report.turns.push({index:index+1, input:text, ...result, elapsedMs:Date.now()-started, eventCount:events.length, toolNames, checks, automatedChecksPassed:checks.every(c=>c.found), semanticReview:'pending', frontendReview:'pending'});
      console.log(JSON.stringify({native:name,turn:index+1,completed:true,automatedChecksPassed:checks.every(c=>c.found),elapsedMs:Date.now()-started,answerPreview:result.answer.slice(0,280)}));
    } catch(error) {
      report.turns.push({index:index+1,input:test.text,elapsedMs:Date.now()-started,error:error.message,eventCount:events.length});
      report.status='failed'; fs.writeFileSync(file,JSON.stringify(report,null,2));
      console.log(JSON.stringify({native:name,turn:index+1,error:error.message,elapsedMs:Date.now()-started}));return report;
    }
    fs.writeFileSync(file,JSON.stringify(report,null,2));
  }
  report.status=report.turns.every(t=>t.automatedChecksPassed)?'checks-passed-review-pending':'checks-failed';
  fs.writeFileSync(file,JSON.stringify(report,null,2));return report;
}

if(targets.some(name=>!['deeptutor','qwenpaw'].includes(name)))throw new Error('Targets must be deeptutor or qwenpaw');
const jobs=[];
if(!targets.length||targets.includes('deeptutor')){
 const origin=process.env.DT_ORIGIN || 'http://127.0.0.1:18801';
 const inventory=await fetch(origin+'/api/settings/llm-options').then(r=>r.json());
 jobs.push(run('deeptutor',new DeepTutorClient(origin),inventory.options?.find(m=>m.is_active_default)?.model));
}
if(!targets.length||targets.includes('qwenpaw')){
 const origin=process.env.QP_ORIGIN || 'http://127.0.0.1:64813';
 const inventory=await fetch(origin+'/api/models/active').then(r=>r.json());
 jobs.push(run('qwenpaw',new QwenPawClient(origin),inventory.active_llm));
}
const reports=await Promise.all(jobs);
if(reports.some(r=>r.status==='failed'||r.status==='checks-failed'))process.exitCode=1;
