/** Offline paired rendering benchmark. Neither build nor any mock response is deployed. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {build} from 'vite';

const {chromium} = createRequire(import.meta.url)(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const origin = 'http://127.0.0.1:18082';
const id = '537570a7-371f-49e3-91af-8c27b50e1e04';
const phrase = '这一步怎么推导';
const messages = Array.from({length:60}, (_,i) => {
  const assistant = i === 0 || i % 2 === 1;
  const math = Array.from({length:[0,1,3].includes(i) ? 17 : 18}, (_,n) =>
    '第 '+(n+1)+' 项可得 $x_{'+(n+1)+'} = '+(i+1)+' \\cdot y + '+n+'$。').join(' ');
  return {id:'msg-'+i,ordinal:i+1,role:assistant?'assistant':'user',created:i+1,
    text:assistant ? '### 展开式 '+i+'\n\n'+math : '解释这一步的含义。',data:{}};
});
const conversation = {id, active_run:null, messages, before:null, title:'合成的长公式对话', updated:Date.now()};
const mock = {
  '/api/me':{id,name:'student'}, '/api/agent/current':conversation,
  ['/api/agent/conversations/'+id]:conversation, '/api/agent/assessment':{},
  '/api/workspace/reading-state':null,
};
const mime = {html:'text/html',css:'text/css',js:'text/javascript',woff2:'font/woff2',woff:'font/woff'};

async function compile(plain) {
  let transformed = false;
  const result = await build({
    root:fileURLToPath(new URL('..', import.meta.url)), logLevel:'error',
    build:{write:false,copyPublicDir:false},
    plugins:plain ? [{
      name:'plain-markdown-for-benchmark', enforce:'pre',
      transform(code,path) {
        if (!path.endsWith('/ChatMarkdown.tsx')) return;
        const plainCode = code.replace('export default memo(ChatMarkdown);','export default ChatMarkdown;');
        transformed = plainCode !== code;
        return plainCode;
      },
    }] : [],
  });
  assert.equal(transformed, plain, 'Benchmark needs the current ChatMarkdown export');
  return new Map(result.output.map(asset=>['/'+asset.fileName,asset.type==='chunk'?asset.code:asset.source]));
}

async function measure(browser, group, files) {
  const context = await browser.newContext({locale:'zh-CN',viewport:{width:1366,height:890},serviceWorkers:'block'});
  // Everything, including login, is answered from memory. No student account required.
  await context.route('**/*',route=>{
    const url=new URL(route.request().url());
    if(url.origin!==origin) return route.abort();
    const path=url.pathname==='/'?'/index.html':url.pathname;
    if(path.startsWith('/api/')) return route.fulfill({json:Object.hasOwn(mock,path)?mock[path]:[]});
    if(!files.has(path)) return route.abort();
    return route.fulfill({body:Buffer.from(files.get(path)),contentType:mime[path.split('.').pop()]||'application/octet-stream'});
  });
  const page=await context.newPage();
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.goto(origin);
  const field=page.locator('.chat-footer textarea:visible').last();
  await field.waitFor({timeout:15000});
  await page.waitForFunction(()=>document.querySelectorAll('.chat-log .katex').length===555,null,{timeout:17000});
  const stats=await page.evaluate(async()=>{
    await document.fonts.ready;
    await new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done)));
    const list=document.querySelector('.chat-log');
    return {count:list.querySelectorAll('article').length,formula:list.querySelectorAll('.katex').length,
      nodes:list.querySelectorAll('*').length,text:list.innerText};
  });
  assert.equal(stats.count,60);
  const textHash=createHash('sha256').update(stats.text).digest('hex').slice(0,12);
  delete stats.text;
  await field.focus();
  const durations=[];
  for (const ch of phrase) {
    await field.evaluate(el=>{
      window.nextPaint = new Promise(done=>el.addEventListener('input',()=>{
        const t=performance.now();
        requestAnimationFrame(()=>requestAnimationFrame(()=>done(+(performance.now()-t).toFixed(2))));
      },{once:true,capture:true}));
    });
    await page.keyboard.insertText(ch);
    durations.push(await page.evaluate(()=>window.nextPaint));
    await new Promise(done=>setTimeout(done,48));
  }
  assert.equal(await field.inputValue(),phrase);
  assert.deepEqual(errors,[]);
  await context.close();
  return {group,...stats,textHash,durations};
}

const builds = {plain:await compile(true), memo:await compile(false)};
const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_BINARY,args:['--disable-gpu']});
try {
  const runs=[];
  for (const key of ['plain','memo','memo','plain']) runs.push(await measure(browser,key,builds[key]));
  assert.equal(new Set(runs.map(r=>r.textHash)).size,1);
  const results={};
  for (const key of Object.keys(builds)) {
    const a=runs.filter(r=>r.group===key).flatMap(r=>r.durations).sort((a,b)=>a-b);
    const mid=a.length/2;
    results[key]={count:a.length,medianMs:+((a[mid-1]+a[mid])/2).toFixed(2),min:a[0],max:a.at(-1)};
  }
  console.log(JSON.stringify({browser:browser.version(),results,runs},null,2));
} finally {
  await browser.close();
}
