// Synthetic OCR, course extracts and model replies. No course data or model credentials needed.
import {expect,test} from '@playwright/test';
import {readFileSync} from 'node:fs';

const headers={'X-Learning-Client':'1'};
const button=(scope,name)=>scope.getByRole('button',{name,exact:true});
const panel=page=>page.getByRole('region',{name:'教材解题'});
const courses=[{id:'course-a',name:'课程甲'},{id:'course-b',name:'课程乙'}];
const sources=[
  {id:'S1',kind:'book',asset:'asset-a',page:23,title:'示例教材',quote:'等式两边同时做相同的加减运算。'},
  {id:'S2',kind:'recording',recording:'audio-a',start_ms:9560,end_ms:15420,title:'示例课堂',quote:'注意符号。'},
];
const token='a'.repeat(64);
const matrix=String.raw`\begin{pmatrix}1234&4567&9999&123456&98765&3214\\12&34&56&78&123&456\end{pmatrix}`;
const answer={mode:'grounded',model:'测试讲解模型',notice:'仅供复核',focus_line:1,steps:[
  {heading:'利用教材',label:'先对照原文',formula:matrix,emphasis:false,refs:['S1','unknown','S2']},
  {heading:'检查结论',label:'核对每一步',emphasis:true,refs:['S1']},
]};
test.use({viewport:{width:320,height:740},hasTouch:true,isMobile:true});

test.beforeEach(async({page})=>{
  const password=readFileSync('../../.local/login-password','utf8').trim();
  expect((await page.request.post('/api/login',{headers,data:{name:'workspace',password}})).ok()).toBe(true);
  await page.goto('/courses');
  await button(page,'公式验算').waitFor();
});
test.afterEach(async({page})=>{await page.request.post('/api/logout',{headers})});

async function stubSolver(page,{conflict=false,books,focus=1}={}){
  const calls=[];
  await page.route(/\/api\/workspace\/ink-solve(?:\/preview)?$/,route=>{
    const input=route.request().postDataJSON();
    const preview=route.request().url().endsWith('/preview');
    calls.push({preview,input});
    const course=courses.find(c=>c.id===input.course_id)||courses[0];
    if(preview)return route.fulfill({json:{
      course,courses,books,locked:false,terms:['测试关键词'],progress:['课程进度示例'],token,
      provider:{model:answer.model,local:false},sources:course===courses[0]?sources:sources.filter(s=>s.asset&&s.asset===input.asset),
      review:{source:'manual',model:'人工复核',status:'uncertain',message:'未判定',issues:[],
        rows:input.transcript.split('\n').map(text=>({text,box:null}))},
    }});
    if(conflict)return route.fulfill({status:409,json:{detail:'进度已变更'}});
    return route.fulfill({json:input.allow_general?
      {...answer,mode:'general',steps:[{heading:'通用解释',label:'独立说明',refs:[],emphasis:false}]}:{...answer,focus_line:focus}});
  });
  return calls;
}

test('先识图再预览和生成，保留原红圈，只有识图请求含图，步骤链接可追溯',async({page})=>{
  const calls=await stubSolver(page);
  let ocr=0;
  await page.route('**/api/workspace/ink-review',route=>{
    if(route.request().method()==='GET')return route.fulfill({json:{model:'测试识图',local:true}});
    ocr++;
    expect(route.request().postDataJSON().image).toMatch(/^data:image\/png;base64,/);
    return route.fulfill({json:{
      source:'vision',model:'测试识图',status:'issues',message:'请复核',
      rows:[{text:'3x+2=14',box:[.05,.1,.7,.25]},{text:'3x=16',box:[.05,.55,.6,.25]}],
      issues:[{line:2,kind:'transpose',title:'移项',hint:'检查符号',explanation:'两边应同时减去 2。'}],
    }});
  });
  const png=await page.evaluate(()=>{
    const c=document.createElement('canvas');c.width=400;c.height=240;
    const ctx=c.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,400,240);
    ctx.fillStyle='black';ctx.font='40px sans-serif';
    ctx.fillText('3x+2=14',30,74);ctx.fillText('3x=16',30,180);
    return c.toDataURL().split(',')[1];
  });
  await page.getByLabel('选择手写截图').setInputFiles({name:'test.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});
  const d=page.getByRole('dialog',{name:'手写批改'}),p=panel(page);
  await button(d,'识别原稿').tap();
  await expect(button(d,'第 2 行错处')).toBeVisible();
  await expect(d.getByLabel('逐行转录')).toBeHidden();
  expect(calls).toHaveLength(0);
  await button(d,'按教材解题').tap();
  await expect(p.locator('.is-progress')).toContainText('课程进度示例');
  await expect(p.locator('.is-consent')).toContainText(answer.model);
  const query={transcript:'3x+2=14\n3x=16'};
  expect(calls).toEqual([{preview:true,input:query}]);
  const book='/workspace?asset=asset-a&page=23&course=course-a';
  const recording='/workspace?recording=audio-a&start=9560&course=course-a';
  const links=p.locator('.is-sources a');
  await expect(links.nth(0)).toHaveAttribute('href',book);
  await expect(links.nth(1)).toHaveAttribute('href',recording);
  await expect(links.nth(1)).toHaveAttribute('target','_blank');
  await expect(links.nth(1)).toHaveAttribute('rel',/noopener/);
  await button(p,'生成讲解').tap();
  await expect(p.locator('.is-answer .katex')).toBeVisible();
  expect(calls).toHaveLength(2);
  expect(calls[1]).toEqual({preview:false,input:{...query,token,allow_general:false}});
  expect(ocr).toBe(1);
  await expect(button(d,'第 2 行错处')).toBeVisible();
  expect(await p.locator('.is-refs a').evaluateAll(els=>els.map(a=>a.getAttribute('href')))).toEqual([book,recording,book]);
  await page.evaluate(()=>document.fonts.ready);
  expect(await p.locator('.math-display').first().evaluate(el=>{
    el.scrollLeft=10000;
    return el.scrollLeft>0&&el.clientHeight>=el.scrollHeight-1;
  })).toBe(true);
  expect(await d.evaluate(el=>el.scrollWidth-el.clientWidth)).toBeLessThanOrEqual(1);
});

test('单行跨学科题直接检索，切课清空旧讲解，无依据必须单独授权通用知识',async({page})=>{
  const calls=await stubSolver(page);
  await button(page,'公式验算').tap();
  const d=page.getByRole('dialog',{name:'公式验算'}),p=panel(page);
  const transcript='气体交换的效率受哪些因素影响？';
  await d.getByLabel('逐行转录').fill(transcript);
  expect(calls).toHaveLength(0);
  await button(d,'按教材解题').tap();
  await button(p,'生成讲解').tap();
  await expect(p.locator('.is-answer')).toBeVisible();
  await p.getByLabel('解题课程').selectOption('course-b');
  await expect(p.locator('.is-missing')).toBeVisible();
  await expect(p.locator('.is-answer,.is-sources')).toHaveCount(0);
  await expect(button(p,'生成讲解')).toHaveCount(0);
  expect(calls.filter(c=>!c.preview)).toHaveLength(1);
  await button(p,'使用通用知识讲解').tap();
  await expect(p.locator('.is-answer')).toContainText('通用知识');
  await expect(p.locator('.is-answer a')).toHaveCount(0);
  expect(calls.at(-1).input).toEqual({transcript,course_id:'course-b',token,allow_general:true});
  await p.getByLabel('知识点关键词').fill('肺泡');
  await expect(p.locator('.is-answer,.is-consent')).toHaveCount(0);
  await button(p,'重新查找').tap();
  await expect(p.locator('.is-missing')).toBeVisible();
  expect(calls.at(-1)).toEqual({preview:true,input:{transcript,course_id:'course-b',keyword:'肺泡'}});
  await button(d,'收起解题').tap();
  await expect(p).toHaveCount(0);
});

test('未归课资料仅在选中后加入检索与生成，取消选择保留课程并清空旧讲解',async({page})=>{
  const calls=await stubSolver(page,{books:[{id:'asset-a',name:'未归课的示例教材.pdf'}]});
  await button(page,'公式验算').tap();
  const d=page.getByRole('dialog',{name:'公式验算'}),p=panel(page);
  const transcript='等式两边能同时减去同一个数吗？';
  await d.getByLabel('逐行转录').fill(transcript);
  await button(d,'按教材解题').tap();
  const book=p.getByLabel('未归课资料'),course=p.getByLabel('解题课程');
  await expect(book).toHaveValue('');
  await course.selectOption('course-b');
  await expect(p.locator('.is-missing')).toBeVisible();
  const base={transcript,course_id:'course-b'},selected={...base,asset:'asset-a'};
  expect(calls).toEqual([{preview:true,input:{transcript}},{preview:true,input:base}]);
  await book.selectOption('asset-a');
  await expect(p.locator('.is-sources')).toContainText('示例教材');
  expect(calls.at(-1)).toEqual({preview:true,input:selected});
  await button(p,'生成讲解').tap();
  await expect(p.locator('.is-answer')).toBeVisible();
  expect(calls.at(-1)).toEqual({preview:false,input:{...selected,token,allow_general:false}});
  await book.selectOption('');
  await expect(p.locator('.is-missing')).toBeVisible();
  await expect(p.locator('.is-answer,.is-sources')).toHaveCount(0);
  await expect(course).toHaveValue('course-b');
  expect(calls.at(-1)).toEqual({preview:true,input:base});
  expect(calls).toHaveLength(5);
});

test('预览过期后需重新查找，编辑题目中止正在生成的旧请求',async({page})=>{
  await stubSolver(page,{conflict:true});
  await button(page,'公式验算').tap();
  const d=page.getByRole('dialog',{name:'公式验算'}),p=panel(page);
  const editor=d.getByLabel('逐行转录');
  await editor.fill('请解释光的折射。');
  await button(d,'按教材解题').tap();
  await button(p,'生成讲解').tap();
  await expect(p.getByRole('alert')).toContainText('重新查找');
  await expect(p.locator('.is-consent,.is-sources,.is-answer')).toHaveCount(0);
  await button(p,'重新查找').tap();
  // A response can arrive after cancellation. Deliver it deterministically, without a timer.
  await page.evaluate(value=>{
    const original=window.fetch;
    window.fetch=(url,init)=>{
      if(url!=='/api/workspace/ink-solve')return original(url,init);
      window.solveSignal=init.signal;
      return new Promise(resolve=>{window.finishSolve=()=>resolve(Response.json(value))});
    };
  },answer);
  await button(p,'生成讲解').tap();
  await page.waitForFunction(()=>!!window.finishSolve);
  await editor.fill('换一道题。');
  expect(await page.evaluate(()=>window.solveSignal.aborted)).toBe(true);
  await page.evaluate(()=>{window.finishSolve();return new Promise(requestAnimationFrame)});
  await expect(p).toHaveCount(0);
  await button(d,'按教材解题').tap();
  await expect(p.locator('.is-sources')).toBeVisible();
  await expect(p.locator('.is-answer')).toHaveCount(0);
});

test('未经独立验算的手写行只标问号，不计入错题，改题即撤销',async({page})=>{
  await stubSolver(page,{focus:2});
  await page.route('**/api/workspace/ink-review',route=>route.fulfill({json:route.request().method()==='GET'
    ?{model:'测试识图',local:true}
    :{source:'vision',model:'测试识图',status:'uncertain',message:'请核对',issues:[],
      rows:[{text:'根据欧姆定律求电流',box:[.05,.12,.7,.2]},{text:'I=U×R',box:[.08,.52,.5,.23]}]}}));
  const png=await page.evaluate(()=>{
    const c=document.createElement('canvas');
    c.getContext('2d').fillText('I=U×R',30,95);
    return c.toDataURL().split(',')[1];
  });
  await page.getByLabel('选择手写截图').setInputFiles({name:'sample.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});
  const d=page.getByRole('dialog',{name:'手写批改'});
  await button(d,'识别原稿').tap();
  await button(d,'按教材解题').tap();
  await button(d,'生成讲解').tap();
  const mark=button(d,'模型建议复核第 2 行');
  await expect(mark).toHaveText('?');
  await expect(button(d,'保存错因并安排复习')).toHaveCount(0);
  await mark.tap();
  await expect(d.locator('.is-answer .is-focus')).toContainText('I=U×R');
  await d.getByLabel('知识点关键词').fill('电流');
  await expect(mark).toHaveCount(0);
});
