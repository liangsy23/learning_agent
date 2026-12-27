// Isolated local workspace only. No live or personal image is sent in the browser suite.
import {expect,test} from '@playwright/test';
import {readFileSync} from 'node:fs';

const headers={'X-Learning-Client':'1'};
const button=(scope,name)=>scope.getByRole('button',{name,exact:true});
const sheet=page=>page.getByRole('dialog',{name:'手写批改'});
const endpoint='/api/workspace/ink-practice';
const transcript='3x+2=14\n3x=16\nx=±5';
test.use({viewport:{width:390,height:844},hasTouch:true,isMobile:true});

test.beforeEach(async({page})=>{
  const password=readFileSync('../../.local/login-password','utf8').trim();
  expect((await page.request.post('/api/login',{headers,data:{name:'workspace',password}})).ok()).toBe(true);
  await page.goto('/courses');
  await page.getByLabel('选择手写截图').waitFor({state:'attached'});
});
test.afterEach(async({page})=>{await page.request.post('/api/logout',{headers})});

async function pick(page,alignRight=false){
  const png=await page.evaluate(right=>{
    const c=document.createElement('canvas');c.width=500;c.height=480;
    const ctx=c.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,500,480);
    ctx.fillStyle='#1f407d';ctx.font='48px sans-serif';
    if(right)ctx.textAlign='right';
    ['3x + 2 = 14','3x = 16','x = ±5'].forEach((line,i)=>ctx.fillText(line,right?495:50,95+i*135));
    return c.toDataURL().split(',')[1];
  },alignRight);
  await page.getByLabel('选择手写截图').setInputFiles({name:'example.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});
  await expect(sheet(page)).toBeVisible();
}
async function mark(page){
  const canvas=sheet(page).locator('canvas');
  await canvas.scrollIntoViewIfNeeded();
  const r=await canvas.boundingBox();
  const cdp=await page.context().newCDPSession(page);
  for(let i=0;i<9;i++){
    await cdp.send('Input.dispatchTouchEvent',{type:i?'touchMove':'touchStart',
      touchPoints:[{x:r.x+r.width*(.1+i*.06),y:r.y+r.height*(.32+i*.023)}]});
  }
  await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
  await cdp.detach();
}
async function expectStepsToFit(scope){
  await expect(scope.locator('.ink-steps .katex').first()).toBeVisible();
  await expect.poll(()=>scope.evaluate(root=>{
    const blocks=[root,...root.querySelectorAll('.ir-body,.ir-side,.ink-steps,.ink-steps .katex-display')];
    return Math.max(...blocks.map(el=>el.scrollWidth-el.clientWidth));
  })).toBeLessThanOrEqual(1);
}
async function expectPaperAboveExplanation(d){
  await expect(d.locator('.ink-explain').first()).toBeVisible();
  expect(await d.evaluate(root=>{
    const image=root.querySelector('.ir-paper img').getBoundingClientRect();
    const viewport=root.querySelector('.ir-scroll').getBoundingClientRect();
    const explanation=root.querySelector('.ink-explain').getBoundingClientRect();
    // Tall originals can scroll inside the paper viewport.
    return Math.min(image.bottom,viewport.bottom)<=explanation.top+1 &&
      image.right>explanation.left && image.left<explanation.right;
  })).toBe(true);
}
async function expectFirstReduction(d){
  const equations=d.locator('.ink-steps > li').first().locator('.math-display');
  await expect(equations).toHaveCount(2);
  const visible=await equations.locator('.katex-html').allTextContents();
  expect(visible.map(s=>s.replace(/−/g,'-').replace(/[\s()]/g,''))).toEqual([
    expect.stringContaining('3x+2-2=14-2'),expect.stringContaining('3x=14-2=12'),
  ]);
}
test('手机导入后可查看红圈、提示、订正对比和本机历史，不自动发图',async({page})=>{
  let sent=0;
  await page.route('**/api/workspace/ink-review',async route=>{
    if(route.request().method()==='GET')return route.fulfill({json:{model:'fixture',local:true}});
    sent++;
    expect(route.request().postDataJSON().image).toMatch(/^data:image\/png;base64,/);
    await route.fulfill({json:{
      model:'fixture',source:'vision',status:'issues',message:'请核对两处。',
      rows:[{text:'3x+2=14',box:[.08,.05,.7,.18]},{text:'3x=16',box:[.08,.34,.45,.17]},{text:'x=±5',box:[.08,.64,.44,.15]}],
      issues:[{line:2,kind:'transpose',title:'移项',hint:'检查符号',explanation:'等号两边应同时减去 2。'},
        {line:3,kind:'extra_roots',title:'正负号',hint:'有几个解？',explanation:'只有一个解。'}],
    }});
  });
  await pick(page);
  const d=sheet(page);
  expect(sent).toBe(0);
  await button(d,'识别原稿').tap();
  await expect(d.locator('.ir-circle .ir-number')).toHaveText(['1','2']);
  await expectPaperAboveExplanation(d);
  await expect(d.locator('.ink-explain .ir-number')).toHaveText('1');
  await button(d,'第 3 行错处').tap();
  await expect(d.locator('.ink-explain .ir-number')).toHaveText('2');
  await expect(d.getByText('有几个解？')).toBeVisible();
  await expect(d.getByText('只有一个解。')).toBeHidden();
  await d.getByText('详细讲解').tap();
  await expect(d.getByText('只有一个解。')).toBeVisible();
  await button(d,'手写订正').tap();await mark(page);
  const pixels=()=>d.locator('canvas').evaluate(c=>c.getContext('2d').getImageData(0,0,c.width,c.height).data.some(n=>n));
  expect(await pixels()).toBe(true);
  await button(d,'查看原稿').tap();
  await expect(d.locator('canvas')).toBeHidden();await expect(d.locator('.ir-circle')).toHaveCount(0);
  await button(d,'返回订正').tap();
  expect(await pixels()).toBe(true);
  const pic=await d.locator('img').getAttribute('src');
  const download=page.waitForEvent('download');
  await button(d,'下载订正版').click();
  expect((await download).suggestedFilename()).toContain('订正版');
  await button(d,'关闭').tap();
  await page.reload();
  await page.getByText('本机原稿 1',{exact:true}).tap();
  await page.getByRole('button',{name:/手写截图 ·/}).tap();
  await expect(button(d,'撤销')).toBeEnabled();
  await expect(d.locator('img')).toHaveAttribute('src',pic);
  expect(await pixels()).toBe(true);
  await button(d,'撤销').tap();
  expect(await pixels()).toBe(false);
  await button(d,'关闭').tap();
  page.once('dialog',d=>d.accept());
  await button(page,'删除本机稿').tap();
  await expect(page.getByText('本机原稿 0',{exact:true})).toBeVisible();
  expect(sent).toBe(1);
});

test('人工核对不发图，保存两类错因后可在跟进作答和移除',async({page})=>{
  const d=sheet(page);
  let savedId;
  try{
    await pick(page);
    await d.getByLabel('逐行转录').fill(transcript);
    const manual=page.waitForRequest(req=>req.url().endsWith('/ink-review')&&req.method()==='POST');
    await button(d,'按行复核').tap();
    expect((await manual).postDataJSON()).toEqual({transcript});
    const details=d.getByText('详细讲解');
    await expect(details).toBeVisible();
    await expect(d.locator('.ink-steps').first()).toBeHidden();
    await details.tap();
    await expectStepsToFit(d);
    await expectFirstReduction(d);
    await expect(d.locator('.ink-steps .katex .mfrac').first()).toBeVisible();
    const conclusion=d.locator('.ink-key').first();
    await expect(conclusion).toBeVisible();
    expect(await conclusion.evaluate(el=>Number(getComputedStyle(el).fontWeight))).toBeGreaterThanOrEqual(600);
    await button(d,'手动定位').tap();
    await mark(page);
    await expect(button(d,'第 2 行错处')).toBeVisible();
    await expect(button(d,'第 2 行错处').locator('.ir-number')).toHaveText('1');
    const save=button(d,'保存错因并安排复习');
    await expect(save).toBeDisabled();
    await d.getByLabel('已核对转录和错因').check();
    const resp=page.waitForResponse(r=>r.url().endsWith(endpoint)&&r.request().method()==='POST');
    await save.tap();
    const item=await (await resp).json();
    savedId=item.id;expect(item.kinds).toEqual(['transpose','extra_roots']);
    await expect(d.getByText(/已保存错因/)).toBeVisible();
    await button(d,'关闭').tap();
    await page.goto('/advice');
    await page.getByText('错题复习',{exact:false}).first().tap();
    const card=page.locator('[data-practice="'+savedId+'"]');
    await button(card,'开始练习').tap();
    await expect(card.locator('.katex').first()).toBeVisible();
    await expect(card.locator('.ink-steps').first()).toBeHidden();
    await card.getByLabel('复习答案').fill('9999');
    await button(card,'核对答案').tap();
    await expect(card.getByRole('status')).toContainText('下次练习已安排');
    await expectStepsToFit(card);
    await expect(button(card,'提前练习')).toBeVisible();
    page.once('dialog',d=>d.accept());
    await button(card,'移除').tap();
    await expect(card).toHaveCount(0);
    await page.getByText('本机原稿 1',{exact:true}).tap();
    await page.getByRole('button',{name:/手写截图 ·/}).tap();
    await expect(button(d,'保存错因并安排复习')).toBeDisabled();
    await expect(button(d,'第 2 行错处')).toBeVisible();
  }finally{
    if(savedId)await page.request.delete(endpoint+'/'+savedId,{headers});
  }
});

test('320 像素手机可按行切换讲解，修改转录复核后移除旧错因',async({page})=>{
  await page.setViewportSize({width:320,height:740});
  await pick(page);
  const d=sheet(page),editor=d.getByLabel('逐行转录');
  const toolbar=d.locator('.ir-tools button');
  expect(await toolbar.evaluateAll(items=>new Set(items.map(item=>item.offsetTop)).size)).toBe(1);
  await editor.fill(transcript);
  await button(d,'按行复核').tap();
  const tabs=d.locator('.ir-lines button');
  await expect(tabs).toHaveText([/^1\s*第\s*2\s*行$/,/^2\s*第\s*3\s*行$/]);
  await expectPaperAboveExplanation(d);
  await expect(editor).toBeHidden();
  for(const index of [1,0]){
    await tabs.nth(index).tap();
    await expect(tabs.nth(index)).toHaveAttribute('aria-pressed','true');
    await expect(tabs.nth(1-index)).toHaveAttribute('aria-pressed','false');
    await expect(d.locator('.ink-explain .ir-number')).toHaveText(String(index+1));
    await expect(d.locator('.ink-steps').first()).toBeHidden();
    await d.getByText('详细讲解').tap();
    await expectStepsToFit(d);
  }
  await d.getByText(/^核对转录/).tap();
  await expect(editor).toHaveValue(transcript);
  const corrected='3x+2=14\n3x=12\nx=4';
  await editor.fill(corrected);
  const response=page.waitForResponse(r=>r.url().endsWith('/ink-review')&&r.request().method()==='POST');
  await button(d,'按行复核').tap();
  const result=await response;
  expect(result.request().postDataJSON()).toEqual({transcript:corrected});
  const report=await result.json();
  expect(report.status).toBe('consistent');
  await expect(d.locator('.ir-report')).toContainText(report.message);
  await expect(tabs).toHaveCount(0);
  await expect(d.locator('.ink-steps')).toHaveCount(0);
  await expect(d.getByText('详细讲解')).toHaveCount(0);
  await expect(button(d,'保存错因并安排复习')).toHaveCount(0);
});

test.describe('宽屏批改',()=>{
  test.use({viewport:{width:1366,height:900},hasTouch:false,isMobile:false});
  test('原图右边缘编号完整可见，点击红圈后在下方展开对应推导',async({page})=>{
    await page.route('**/api/workspace/ink-review',route=>{
      if(route.request().method()==='GET')return route.fulfill({json:{model:'fixture',local:true}});
      return route.fulfill({json:{
        model:'fixture',source:'vision',status:'issues',message:'请核对两处。',
        rows:[{text:'3x+2=14',box:[.42,.05,.58,.18]},{text:'3x=16',box:[.64,.34,.36,.17]},{text:'x=±5',box:[.66,.64,.34,.15]}],
        issues:[
          {line:2,kind:'transpose',title:'移项',hint:'检查符号',explanation:'两边同减。',steps:[
            {label:'等号两边同时减去 2',working:'3x+2-2=14-2',formula:'3x=14-2=12'},
            {label:'解得',formula:'x=4',emphasis:true},
          ]},
          {line:3,kind:'extra_roots',title:'正负号',hint:'有几个解？',explanation:'只有一个解。'},
        ],
      }});
    });
    await pick(page,true);
    const d=sheet(page);
    await button(d,'识别原稿').click();
    const numbers=d.locator('.ir-circle .ir-number');
    await expect(numbers).toHaveText(['1','2']);
    await expectPaperAboveExplanation(d);
    for(const index of [1,0]){
      const badge=numbers.nth(index);
      await badge.scrollIntoViewIfNeeded();
      await expect(badge).toBeInViewport({ratio:.99});
      expect(await badge.evaluate(el=>{
        const viewport=el.closest('.ir-scroll');
        const right=viewport.getBoundingClientRect().left+viewport.clientWidth;
        return viewport.scrollLeft===0 && el.getBoundingClientRect().right<=right+1;
      })).toBe(true);
      await badge.click();
      await expect(d.locator('.ink-explain .ir-number')).toHaveText(String(index+1));
    }
    await expect(d.getByText('检查符号')).toBeVisible();
    await expect(d.locator('.ink-steps')).toBeHidden();
    await d.getByText('详细讲解').click();
    await expectFirstReduction(d);
    await expectStepsToFit(d);
  });
});

test('损坏的图片不会打开批改页或上传',async({page})=>{
  await page.getByLabel('选择手写截图').setInputFiles({name:'bad.png',mimeType:'image/png',buffer:Buffer.from('invalid')});
  await expect(page.getByText(/图片无法打开/)).toBeVisible();
  await expect(sheet(page)).toHaveCount(0);
});

test('320 像素公式验算只在确认时发送文字，求导可从错题切换到正确及待核对',async({page})=>{
  await page.setViewportSize({width:320,height:740});
  const calls=[];
  page.on('request',req=>{
    if(req.url().endsWith('/ink-review'))calls.push([req.method(),req.postDataJSON()]);
  });
  await button(page,'公式验算').tap();
  const d=page.getByRole('dialog',{name:'公式验算'}),editor=d.getByLabel('逐行转录');
  await expect(d.locator('img,canvas')).toHaveCount(0);
  await expect(button(d,'识别原稿')).toHaveCount(0);
  await button(d,'大学数学示例').tap();
  await button(d,'求导').tap();
  await button(d,'填入示例').tap();
  const question='求导：x^2*sin(x)',wrong=question+"\ny'=2*x*cos(x)";
  await expect(editor).toHaveValue(wrong);
  await button(d,'大学数学示例').tap();
  await button(d,'极限').tap();
  await expect(button(d,'填入示例')).toBeDisabled();
  await expect(editor).toHaveValue(wrong);
  await button(d,'大学数学示例').tap();
  expect(calls).toEqual([]);

  await button(d,'按行复核').tap();
  await expect(d.locator('.ir-issues .ir-problem .katex')).toBeVisible();
  await expect(d.locator('.ink-steps')).toBeHidden();
  await d.getByText('详细讲解').tap();
  await expectStepsToFit(d);
  const keyFormula=d.locator('.ink-steps .ink-key .math-display').last();
  await page.evaluate(()=>document.fonts.ready);
  expect(await keyFormula.evaluate(el=>el.scrollWidth-el.clientWidth)).toBeLessThanOrEqual(1);
  await button(d,'核对转录').tap();
  const correct=question+"\ny'=2*x*sin(x)+x^2*cos(x)";
  await editor.fill(correct);
  await button(d,'按行复核').tap();
  await expect(d.locator('.ir-consistent')).toContainText('求导');
  await expect(d.locator('.ink-steps')).toBeHidden();
  await d.getByText('完整解析').tap();
  await expectStepsToFit(d);

  await button(d,'核对转录').tap();
  await editor.fill(question);
  await button(d,'按行复核').tap();
  await expect(d.locator('.ir-uncertain')).toContainText('待核对');
  await expect(d.locator('.ink-steps,.ir-practice')).toHaveCount(0);
  await expect(editor).toBeVisible();
  expect(calls).toEqual([wrong,correct,question].map(transcript=>['POST',{transcript}]));
  await button(d,'关闭').tap();
  await expect(page.getByText('本机原稿 0',{exact:true})).toBeVisible();
});

test('320 像素线代错题可保存到复习，题目、作答和讲解均显示公式',async({page})=>{
  await page.setViewportSize({width:320,height:740});
  let savedId;
  try{
    await button(page,'公式验算').tap();
    const d=page.getByRole('dialog',{name:'公式验算'});
    await button(d,'大学数学示例').tap();
    await button(d,'线代').tap();
    await button(d,'行列式').tap();
    await button(d,'填入示例').tap();
    await button(d,'按行复核').tap();
    await expect(d.locator('.ir-issues .ir-problem .katex')).toBeVisible();
    await d.getByText('详细讲解').tap();
    await expectStepsToFit(d);
    const save=button(d,'保存错因并安排复习');
    await expect(save).toBeDisabled();
    await d.getByLabel('已核对转录和错因').check();
    const response=page.waitForResponse(r=>r.url().endsWith(endpoint)&&r.request().method()==='POST');
    await save.tap();
    const result=await response;
    savedId=result.request().postDataJSON().id;
    const item=await result.json();
    expect(item).toMatchObject({id:savedId,topic:'行列式'});
    await expect(d.getByText(/已保存错因/)).toBeVisible();
    await button(d,'关闭').tap();
    await page.goto('/advice');
    await page.getByText('错题复习',{exact:false}).first().tap();
    const card=page.locator('[data-practice="'+savedId+'"]');
    await button(card,'开始练习').tap();
    await expect(card.locator('.ip-question')).toContainText(item.topic);
    await expect(card.locator('.ip-question .katex')).toBeVisible();
    await expect(card.locator('.ip-hint')).toHaveText(item.answer_hint);
    await card.getByLabel('复习答案').fill('999');
    await button(card,'核对答案').tap();
    await expect(card.locator('.ip-checked .katex')).toBeVisible();
    await expectStepsToFit(card);
    await expect(card.getByRole('status')).toContainText('下次练习已安排');
    expect(await page.evaluate(()=>document.documentElement.scrollWidth)).toBeLessThanOrEqual(321);
  }finally{
    if(savedId)await page.request.delete(endpoint+'/'+savedId,{headers});
  }
});
