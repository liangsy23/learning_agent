import assert from 'node:assert/strict';
import {writeFile, readFile, mkdir} from 'node:fs/promises';
import path from 'node:path';
import {createRequire} from 'node:module';
const {chromium}=createRequire(import.meta.url)(process.env.PLAYWRIGHT_CORE||'playwright-core');
const folder=path.resolve(process.argv[2]),out=path.join(folder,'web-'+Date.now());
await mkdir(out,{recursive:true});
const origin=new URL(process.env.JOURNEY_WEB_ORIGIN||'http://127.0.0.1:18082');
assert.ok(['localhost','127.0.0.1'].includes(origin.hostname));
const config=JSON.parse(await readFile(process.env.ALAN_PARITY_CREDENTIALS,'utf8'));
const cid=crypto.randomUUID(), evidence={cid,rounds:[]};
let original;
for(const [i,step] of ['first','second'].entries()) {
  const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_BINARY,args:[
    '--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream','--use-file-for-fake-audio-capture='+path.join(folder,step+'.wav')+'%noloop']});
  const ctx=await browser.newContext({viewport:{width:1280,height:880},permissions:['microphone'],extraHTTPHeaders:{'X-Learning-Client':'1'}});
  const post=async(url,data)=>{const r=await ctx.request.post(origin+'api/'+url,{data});assert.ok(r.ok(),url+': '+r.status());return r.json();};
  try {
    await post('login',config.accounts[Number(process.env.JOURNEY_ACCOUNT_INDEX||0)]);
    if(!i){original=(await post('agent/current',{})).id;await post('agent/conversations',{id:cid,title:'英语实验口述'});await post('agent/current',{id:cid});}
    const page=await ctx.newPage();const sent=[];
    page.on('request',r=>{if(r.url().endsWith('/voice-transcript')||r.url().endsWith('/turns'))sent.push(r.url().split('/').pop());});
    page.on('response',async r=>{if(r.url().endsWith('voice-transcript'))evidence.lastTranscriptStatus=r.status();});
    await page.goto(origin.href);await page.getByRole('button',{name:'添加',exact:true}).click();
    await page.getByRole('button',{name:'英语口语',exact:true}).click();await page.getByRole('button',{name:'开始口述'}).click();
    const end=page.getByRole('button',{name:'我说完了'});await end.waitFor();
    await page.waitForTimeout(i?9100:10800);
    assert.deepEqual(sent,[]);await end.click();
    const words=page.getByRole('textbox',{name:'核对刚才说的话'});
    await words.waitFor({timeout:90000});const transcription=await words.inputValue();
    const row={step,transcription,sentBeforeConfirmation:sent.slice()};evidence.rounds.push(row);
    assert.deepEqual(sent,['voice-transcript']);
    await page.screenshot({path:path.join(out,step+'-transcription.png')});
    assert.match(transcription,/meter/i);assert.match(transcription,/return/i);
    const sending=page.waitForRequest(r=>r.method()==='POST'&&r.url().endsWith(cid+'/turns'));
    await page.getByRole('button',{name:'给我反馈'}).click();const runId=(await sending).postDataJSON().id;
    let run;for(let n=0;n<120;n++){
      run=await (await ctx.request.get(origin+'api/agent/runs/'+runId)).json();
      if(['completed','failed','interrupted'].includes(run.state))break;await page.waitForTimeout(800);
    }
    assert.equal(run.state,'completed');row.feedback=run.answer;row.run=runId;
    await page.getByRole('button',{name:'停止生成'}).waitFor({state:'hidden',timeout:20000});
    await page.screenshot({path:path.join(out,step+'-feedback.png')});
  } catch(e){evidence.error=e.message;process.exitCode=1;}
  finally{
    try{if((i||evidence.error)&&original&&(await post('agent/current',{})).id===cid)await post('agent/current',{id:original});}
    finally{await browser.close();await writeFile(path.join(out,'result.json'),JSON.stringify(evidence,null,2));}
  }
  if(evidence.error)break;
}
console.log(JSON.stringify(evidence));
