// Isolated local workspace only. No live or personal image is sent in the browser suite.
import {expect,test} from '@playwright/test';
import {readFileSync} from 'node:fs';

const headers={'X-Learning-Client':'1'};
const button=(scope,name)=>scope.getByRole('button',{name,exact:true});
const sheet=page=>page.getByRole('dialog',{name:'手写批改'});
const endpoint='/api/workspace/ink-practice';
test.use({viewport:{width:390,height:844},hasTouch:true,isMobile:true});

test.beforeEach(async({page})=>{
  const password=readFileSync('../../.local/login-password','utf8').trim();
  expect((await page.request.post('/api/login',{headers,data:{name:'workspace',password}})).ok()).toBe(true);
  await page.goto('/courses');
  await page.getByLabel('选择手写截图').waitFor({state:'attached'});
});
test.afterEach(async({page})=>{await page.request.post('/api/logout',{headers})});

async function pick(page){
  const png=await page.evaluate(()=>{
    const c=document.createElement('canvas');c.width=500;c.height=480;
    const ctx=c.getContext('2d');ctx.fillStyle='white';ctx.fillRect(0,0,500,480);
    ctx.fillStyle='#1f407d';ctx.font='48px sans-serif';
    ['3x + 2 = 14','3x = 16','x = ±5'].forEach((line,i)=>ctx.fillText(line,50,95+i*135));
    return c.toDataURL().split(',')[1];
  });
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
  await button(d,'第 3 行错处').tap();
  await expect(d.getByText('有几个解？')).toBeVisible();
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
    const data='3x+2=14\n3x=16\nx=±5';
    await d.getByLabel('逐行转录').fill(data);
    const manual=page.waitForRequest(req=>req.url().endsWith('/ink-review')&&req.method()==='POST');
    await button(d,'按行复核').tap();
    expect((await manual).postDataJSON()).toEqual({transcript:data});
    await button(d,'手动定位').tap();
    await mark(page);
    await expect(button(d,'第 2 行错处')).toBeVisible();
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
    await card.getByLabel('复习答案').fill('9999');
    await button(card,'核对答案').tap();
    await expect(card.getByRole('status')).toContainText('下次练习已安排');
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

test('损坏的图片不会打开批改页或上传',async({page})=>{
  await page.getByLabel('选择手写截图').setInputFiles({name:'bad.png',mimeType:'image/png',buffer:Buffer.from('invalid')});
  await expect(page.getByText(/图片无法打开/)).toBeVisible();
  await expect(sheet(page)).toHaveCount(0);
});
