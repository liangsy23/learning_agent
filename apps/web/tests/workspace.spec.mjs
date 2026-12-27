import {test as base,expect} from '@playwright/test';
import {readFileSync} from 'node:fs';
import {randomUUID} from 'node:crypto';

const headers={'X-Learning-Client':'1'};
const test=base.extend({
  sample:async({page},use)=>{
    const api=page.request;
    const password=readFileSync('../../.local/login-password','utf8').trim();
    const login=await api.post('/api/login',{headers,data:{name:'workspace',password}});
    expect(login.ok()).toBeTruthy();
    const filename=randomUUID()+'.pdf';
    const upload=await api.post('/api/files?name='+filename,{headers,data:readFileSync('tests/reader.pdf')});
    expect(upload.status()).toBe(201);
    const asset=(await upload.json()).id;
    const source={asset_id:asset,page:2};
    const created=[];
    const errors=[];
    page.on('pageerror',error=>errors.push(error.message));
    try{
      for (const title of ['课堂重点','课后复习']){
        const response=await api.post('/api/workspace/notes',{headers,data:{
          id:randomUUID(),source,title,content:'相同内容 段落 '+title+' 相同内容'
        }});
        expect(response.status()).toBe(200);
        created.push(await response.json());
      }
      await use({asset,filename,source,notes:created,reader:'/workspace?asset='+asset+'&page=2'});
      expect(errors).toEqual([]);
    }finally{
      for(const n of created) await api.delete('/api/workspace/notes/'+n.id,{headers});
      await api.delete('/api/files/'+asset,{headers});
      await api.post('/api/logout',{headers});
    }
  }
});
const frame=page=>page.frameLocator('iframe[title="课件原页"]');
const button=(where,name)=>where.getByRole('button',{name,exact:true});
async function openReader(page,sample){
  await page.goto(sample.reader);
  await expect(frame(page).getByLabel('跳到页码')).toHaveValue('2');
  await expect(button(page,'学这一页')).toBeEnabled();
}

test('圈选只发送预览图与文字，缩放刷新保留笔迹，原有选区不会自动发出',async({page,sample})=>{
  const calls=[];
  await page.route('**/api/workspace/vision',r=>r.fulfill({json:{model:'test',local:true}}));
  await page.route('**/visual-question',r=>{
    calls.push(r.request().postDataJSON());
    return r.fulfill({json:{answer:'请把结果代回原式。',model:'test',seconds:1,input:120,output:10}});
  });
  await openReader(page,sample);
  const f=frame(page),canvas=f.locator('[data-page-number="2"] .ink-layer');
  await button(f,'手写与圈选').click();
  await canvas.waitFor();
  const stroke=async(points)=>{
    const rect=await canvas.boundingBox();
    for(const [i,[x,y]] of points.entries()){
      await page.mouse.move(rect.x+x,rect.y+y);
      if(!i)await page.mouse.down();
    }
    await page.mouse.up();
  };
  const pixel=()=>canvas.evaluate(c=>c.getContext('2d').getImageData(0,0,c.width,c.height).data.some(v=>v!==0));
  await stroke([[70,90],[160,135],[186,61]]);
  expect(await pixel()).toBeTruthy();
  await button(f,'撤销').click();expect(await pixel()).toBeFalsy();
  await stroke([[70,90],[160,135],[186,61]]);
  await button(f,'框选').click();await stroke([[45,36],[221,178]]);
  await button(f,'问这里 ↗').click();
  const preview=await page.getByAltText('即将发送的课件与手写选区').getAttribute('src');
  expect(calls).toHaveLength(0);
  const panel=page.getByRole('region',{name:'圈选伴读'});
  await panel.getByText('记录最初思路').click();
  await panel.getByLabel('思考记录').fill('先找边界条件');
  await button(panel,'记下这一步').click();
  await panel.getByLabel('AI 帮助程度',{exact:true}).selectOption('指出疑点');
  await page.getByLabel('选区问题',{exact:true}).fill('这样对吗？');
  await button(page,'发送选区问题').click();
  await expect(page.getByText('请把结果代回原式。')).toBeVisible();
  expect(calls[0]).toMatchObject({image:preview,page:2,level:'指出疑点',question:'这样对吗？'});
  await button(panel,'过程').click();
  await expect(panel.getByText('先找边界条件')).toBeVisible();
  await expect(panel.getByText('学习过程 · 已求助 1 次')).toBeVisible();
  await button(panel,'返回伴读').click();
  await button(panel,'同步现场').click();
  await expect(panel.getByText(/已同步 · 版本 1/)).toBeVisible();
  await button(f,'放大').click();await expect.poll(pixel).toBeTruthy();
  await page.reload();await canvas.waitFor();await expect.poll(pixel).toBeTruthy();
  await page.goto('/advice');await button(page,'回到圈选').click();
  await expect(page.getByText('请把结果代回原式。')).toBeVisible();
  expect(calls).toHaveLength(1);
});

test('伴读切换失败不误写、草稿恢复、保存后刷新、主笔记可点击引用',async({page,sample})=>{
  const [first,second]=sample.notes;
  await openReader(page,sample);
  await button(page,'对照笔记').click();
  const picker=page.getByLabel('选择伴读笔记'),editor=page.getByLabel('伴读笔记正文');
  await picker.selectOption(first.id);
  await expect(editor).toHaveValue(first.content);
  await editor.fill('这是未保存的第一篇');
  let writes=0;
  page.on('request',r=>{if(r.method()==='PUT'&&r.url().includes('/workspace/notes/'))writes++});
  await page.route('**/workspace/notes/'+second.id,r=>r.fulfill({status:503,json:{detail:'模拟断网'}}),{times:1});
  await picker.selectOption(second.id);
  await expect(page.getByText('模拟断网',{exact:false})).toBeVisible();
  await expect(button(page,'保存笔记')).toBeDisabled();
  await expect(editor).toHaveValue('');
  expect(writes).toBe(0);
  await button(page,'重新加载').click();
  await expect(editor).toHaveValue(second.content);
  await picker.selectOption('new');
  await expect(editor).toHaveValue('');
  await picker.selectOption(first.id);
  await expect(editor).toHaveValue('这是未保存的第一篇');
  await expect(editor).toBeEnabled();
  await button(page,'关闭伴读笔记').click();
  await page.reload();
  await button(page,'对照笔记').click();
  await expect(editor).toHaveValue('这是未保存的第一篇');
  await expect(editor).toBeEnabled();
  await button(page,'＋ 引用第 2 页').click();
  const withLink=await editor.inputValue();
  await editor.fill('$$x^2$$\n\n'+withLink);
  await button(page,'预览').click();
  await expect(page.locator('.companion-preview .katex-display')).toBeVisible();
  await expect(page.locator('.companion-preview a')).toHaveAttribute('href',sample.reader);
  await button(page,'编辑').click();
  await expect(editor).toHaveValue('$$x^2$$\n\n'+withLink);
  await button(page,'保存笔记').click();
  await expect(page.getByText('已保存',{exact:true})).toBeVisible();
  expect(writes).toBe(1);
  const other=await page.request.get('/api/workspace/notes/'+second.id);
  expect((await other.json()).content).toBe(second.content);
  await page.goto('/workspace?note='+first.id);
  const citation=page.getByRole('link',{name:/引用 .*第 2 页/});
  await expect(citation).toHaveAttribute('href',sample.reader);
  const newTab=page.waitForEvent('popup');
  await citation.click();
  await expect(frame(await newTab).getByLabel('跳到页码')).toHaveValue('2');
});

test('另一端更新保留草稿，不静默覆盖',async({page,sample})=>{
  const n=sample.notes[0];
  await openReader(page,sample);
  await button(page,'对照笔记').click();
  await page.getByLabel('选择伴读笔记').selectOption(n.id);
  const editor=page.getByLabel('伴读笔记正文');
  await expect(editor).toHaveValue(n.content);
  await editor.fill('本机草稿');
  const path='/api/workspace/notes/'+n.id;
  const remote=await page.request.put(path,{headers,data:{title:n.title,content:'另一端',revision:n.revision}});
  expect(remote.ok()).toBeTruthy();
  await button(page,'保存笔记').click();
  await expect(button(page,'另存副本')).toBeVisible();
  await expect(editor).toHaveValue('本机草稿');
  expect((await (await page.request.get(path)).json()).content).toBe('另一端');
});

test('第 2 页批注和选区高亮跨刷新保留，缩放后能定位，切页不串页',async({page,sample})=>{
  await openReader(page,sample);
  const pdf=frame(page);
  await button(page,'本页批注').click();
  await page.getByLabel('批注内容').fill('从割线到切线');
  await button(page,'保存批注').click();
  await expect(button(page,'查看批注')).toBeVisible();
  const phrase=pdf.locator('.page[data-page-number="2"] .textLayer span').filter({hasText:'Instantaneous'}).first();
  await phrase.evaluate(el=>{
    const range=document.createRange();range.selectNodeContents(el);
    const selection=window.getSelection();selection.removeAllRanges();selection.addRange(range);
  });
  await button(pdf,'高亮选区').click();
  await pdf.getByLabel('附注（选填）').fill('注意区分');
  await button(pdf,'保存高亮').click();
  await expect(pdf.locator('.saved-highlights span').first()).toBeVisible();
  await page.reload();
  await expect(button(page,'查看批注')).toBeVisible();
  await button(pdf,'放大').click();
  await expect(pdf.locator('.page[data-page-number="2"] .saved-highlights')).toBeVisible();
  await button(pdf,'高亮记录 1').click();
  await expect(pdf.getByText('注意区分')).toBeVisible();
  await button(pdf,'关闭').click();
  await pdf.getByLabel('跳到页码').fill('3');
  await pdf.getByLabel('跳到页码').press('Enter');
  await expect(page).toHaveURL(/page=3/);
  await expect(button(page,'本页批注')).toBeEnabled();
  await button(page,'本页批注').click();
  await expect(page.getByLabel('批注内容')).toHaveValue('');
  await button(page.getByRole('dialog'),'关闭').click();
  await button(pdf,'高亮记录 1').click();
  page.once('dialog',dialog=>dialog.accept());
  await button(pdf,'删除').click();
  await expect(pdf.getByText('已删除')).toBeVisible();
});

test('保存回执丢失后刷新，已提交的相同草稿自动回到阅读状态',async({page,sample})=>{
  const n=sample.notes[0],path='/api/workspace/notes/'+n.id;
  await page.goto('/workspace?note='+n.id);
  await button(page,'编辑').click();
  const text=page.getByLabel('笔记正文',{exact:true});
  await text.fill('服务端已保存，标签页还没收到回执。');
  const completed=await page.request.put(path,{headers,data:{
    title:n.title,content:await text.inputValue(),revision:n.revision
  }});
  expect(completed.ok()).toBeTruthy();
  await page.reload();
  await expect(button(page,'历史版本')).toBeVisible();
  await expect(page.locator('article.desktop-paper')).toContainText('服务端已保存');
  await expect(text).toHaveCount(0);
});

test('AI 选区预览、取消、应用、撤销和历史版本。只替换第二处相同文字',async({page,sample})=>{
  const n=sample.notes[0];
  await page.goto('/workspace?note='+n.id);
  await button(page,'编辑').click();
  const text=page.getByLabel('笔记正文',{exact:true});
  const select=async()=>{
    await text.evaluate(el=>{el.focus();el.setSelectionRange(el.value.lastIndexOf('相同内容'),el.value.length)});
    await button(page,'AI 编辑').click();
  };
  await page.route('**/workspace/selection-edit',r=>{
    expect(r.request().postDataJSON()).toEqual({mode:'润色',text:'相同内容'});
    return r.fulfill({json:{replacement:'修改建议'}});
  });
  await select();
  await button(page,'生成建议').click();
  await expect(page.getByText('修改建议',{exact:true})).toBeVisible();
  await button(page.getByRole('dialog'),'取消').click();
  await expect(text).toHaveValue(n.content);
  await select();
  await button(page,'生成建议').click();
  await button(page,'应用到选区').click();
  await expect(text).toHaveValue('相同内容 段落 课堂重点 修改建议');
  await button(page,'撤销 AI 编辑').click();
  await expect(text).toHaveValue(n.content);
  await text.fill('新版本');
  await button(page,'保存').click();
  await button(page,'历史版本').click();
  await expect(page.getByRole('dialog')).toContainText(n.title);
  await button(page.getByRole('dialog'),'预览').click();
  await button(page,'恢复此版本').click();
  await expect(page.locator('article.desktop-paper')).toContainText(n.content);
});

test('从阅读器进入学习工具，沿用原资料和页码',async({page,sample})=>{
  await page.route('**/api/files',async route=>{
    const reply=await route.fetch();
    const assets=await reply.json();
    // Force another file to be the first choice even on a fresh database.
    const current=assets.find(a=>a.id===sample.asset);
    await route.fulfill({response:reply,json:[{...current,id:randomUUID(),name:'另一份资料.pdf'},...assets]});
  });
  await openReader(page,sample);
  await button(page,'学这一页').click();
  await expect(page.getByRole('combobox',{name:'学习资料',exact:true})).toHaveValue(sample.asset);
  await expect(page.getByLabel('学习资料页码')).toHaveValue('2');
  await expect(button(page,'开始练习')).toBeEnabled();
  await button(page,'打开资料').click();
  await expect(frame(page).getByLabel('跳到页码')).toHaveValue('2');
});

test('按手机端的令牌方式读取 Web 批注和笔记，移动端更新后 Web 刷新可见',async({page,sample,playwright,baseURL})=>{
  const n=sample.notes[0], url='/api/workspace/notes/'+n.id;
  const mobile=await playwright.request.newContext({baseURL,extraHTTPHeaders:headers});
  const password=readFileSync('../../.local/login-password','utf8').trim();
  const {token}=await (await mobile.post('/api/login?mobile=true',{data:{name:'workspace',password}})).json();
  const auth={Authorization:'Bearer '+token};
  try{
    expect((await mobile.get(url)).status()).toBe(401);
    const received=await (await mobile.get(url,{headers:auth})).json();
    expect(received.content).toBe(n.content);
    await openReader(page,sample);
    await button(page,'本页批注').click();
    await page.getByLabel('批注内容').fill('来自电脑端');
    await button(page,'保存批注').click();
    await expect(button(page,'查看批注')).toBeVisible();
    const mark=await mobile.get('/api/workspace/materials/'+sample.asset+'?page=2&annotation_only=true',{headers:auth});
    expect((await mark.json()).annotation).toBe('来自电脑端');
    await page.goto('/workspace?note='+n.id);
    await expect(page.locator('article.desktop-paper')).toContainText(n.content);
    const change=await mobile.put(url,{headers:auth,data:{revision:n.revision,title:n.title,content:'从移动端接着写'}});
    expect(change.ok()).toBeTruthy();
    await page.reload();
    await expect(page.locator('article.desktop-paper')).toContainText('从移动端接着写');
  }finally{
    await mobile.post('/api/logout',{headers:auth});
    await mobile.dispose();
  }
});

test('原文自测在本地完成出题、作答和重开',async({page,sample})=>{
  await openReader(page,sample);
  await button(page,'学这一页').click();
  await button(page,'原文自测').click();
  await expect(page.locator('.practice-question')).toContainText('原文自测');
  await expect(page.locator('.practice-review')).toHaveCount(0);
  await page.locator('.practice-choices button').first().click();
  await button(page,'＋ 写下思路').click();
  await page.getByLabel('我的思路').fill('回忆原文的前后顺序');
  await button(page,'提交 A').click();
  await expect(page.locator('.practice-review')).toContainText('请回到原页核对');
  await expect(page).toHaveURL(/activity=/);
  await page.reload();
  await expect(page.locator('.practice-review')).toContainText('回忆原文的前后顺序');
  await page.locator('.study-location').first().click();
  await expect(frame(page).getByLabel('跳到页码')).toHaveValue('2');
});

test('课堂整理打开原页、刷新后回听到 2.25 秒，未知章节明确提示',async({page,sample})=>{
  const id=randomUUID();
  const row={id,status:'ready',segments:[{start_ms:2250,end_ms:3550,text:'瞬时变化率'}],
    evidence:[{page:2,chapter:'第 3 页',topic:'导数',segment:0,material_id:sample.asset},
      {chapter:'第 7 章',topic:'例题',segment:0,material_id:sample.asset}]};
  await page.route('**/api/classroom/recordings',r=>r.fulfill({json:[row]}));
  // Four seconds of silent mono PCM, decoded and sought by the browser.
  const wav=Buffer.alloc(44+64000);
  wav.write('RIFF');wav.writeUInt32LE(wav.length-8,4);wav.write('WAVEfmt ',8);
  wav.writeUInt32LE(16,16);wav.writeUInt16LE(1,20);wav.writeUInt16LE(1,22);
  wav.writeUInt32LE(8000,24);wav.writeUInt32LE(16000,28);wav.writeUInt16LE(2,32);
  wav.writeUInt16LE(16,34);wav.write('data',36);wav.writeUInt32LE(64000,40);
  await page.route('**/api/classroom/recordings/'+id+'/audio',r=>{
    const start=Number(r.request().headers().range?.match(/bytes=(\d+)-/)?.[1]||0);
    return r.fulfill({status:206,contentType:'audio/wav',body:wav.subarray(start),headers:{
      'Accept-Ranges':'bytes','Content-Range':'bytes '+start+'-'+(wav.length-1)+'/'+wav.length
    }});
  });
  const summary=page.getByRole('tab',{name:'课堂整理'});
  await page.goto('/workspace?recording='+id);
  await page.getByRole('tab',{name:'学习指南'}).click();
  await expect(page.getByText('本节学习指南')).toBeVisible();
  await expect(button(page,'对照课件 第 2 页')).toBeVisible();
  await summary.click();
  await button(page,'打开课件').first().click();
  await expect(frame(page).getByLabel('跳到页码')).toHaveValue('2');
  await page.reload();
  await expect(page).toHaveURL(/start=2250/);
  await button(page,'回听讲解').click();
  await expect(page).toHaveURL(/start=2250/);
  await expect.poll(()=>page.locator('audio').evaluate(a=>a.currentTime)).toBeCloseTo(2.25,2);
  await page.reload();
  await expect.poll(()=>page.locator('audio').evaluate(a=>a.currentTime)).toBeCloseTo(2.25,2);
  await summary.click();
  await button(page,'打开课件').last().click();
  await expect(page.getByText(/未提供准确页码/)).toBeVisible();
  await expect(frame(page).getByLabel('跳到页码')).toHaveValue('1');
});

test('伴读新建丢失回执后重试同一编号，避免重复笔记',async({page,sample})=>{
  await openReader(page,sample);
  await button(page,'对照笔记').click();
  const picker=page.getByLabel('选择伴读笔记'),editor=page.getByLabel('伴读笔记正文');
  await picker.selectOption('new');
  await editor.fill('一次保存');
  const ids=[];
  await page.route('**/api/workspace/notes',async r=>{
    if(r.request().method()!=='POST')return r.continue();
    ids.push(r.request().postDataJSON().id);
    const response=await r.fetch();
    expect(response.ok()).toBeTruthy();
    if(ids.length===1)return r.fulfill({status:503,json:{detail:'回执中断'}});
    await r.fulfill({response});
  });
  try{
    await button(page,'保存笔记').click();
    await expect(page.getByText(/回执中断/)).toBeVisible();
    await expect(editor).toHaveValue('一次保存');
    await page.reload();
    await button(page,'对照笔记').click();
    await expect(editor).toHaveValue('一次保存');
    await button(page,'保存笔记').click();
    await expect(picker).toHaveValue(ids[0]);
    expect(ids).toEqual([ids[0],ids[0]]);
    await expect(editor).toHaveValue('一次保存');
  }finally{
    for(const id of new Set(ids))await page.request.delete('/api/workspace/notes/'+id,{headers});
  }
});

test('主笔记刷新两次仍能检测并发冲突，读回新版本后清掉草稿',async({page,sample})=>{
  const n=sample.notes[0],path='/api/workspace/notes/'+n.id;
  await page.goto('/workspace?note='+n.id);
  await button(page,'编辑').click();
  const editor=page.getByLabel('笔记正文',{exact:true});
  await editor.fill('我的未保存修改');
  const saved=await page.request.put(path,{headers,data:{title:n.title,content:'手机端修改',revision:n.revision}});
  expect(saved.ok()).toBeTruthy();
  for(let i=0;i<2;i++){
    await page.reload();
    await expect(button(page,'读取最新版本')).toBeVisible();
    await expect(button(page,'保存')).toBeDisabled();
    await expect(editor).toHaveValue('我的未保存修改');
  }
  page.once('dialog',d=>d.accept());
  await button(page,'读取最新版本').click();
  await expect(page.locator('article.desktop-paper')).toContainText('手机端修改');
  await page.reload();
  await expect(page.locator('article.desktop-paper')).toContainText('手机端修改');
});

test('快速离开课件仍能同步末页，超出页数时使用真实末页',async({page,sample})=>{
  const synced=page.waitForResponse(r=>r.url().endsWith('/workspace/reading-state')&&
    r.request().method()==='PUT'&&r.request().postDataJSON().source.page===3);
  await page.goto(sample.reader.replace('page=2','page=999'));
  await expect(frame(page).getByLabel('跳到页码')).toHaveValue('3');
  await expect(page).toHaveURL(/page=3/);
  await expect(button(page,'学这一页')).toBeEnabled();
  await button(page,'返回').click();
  expect((await synced).ok()).toBeTruthy();
  const recent=await page.request.get('/api/workspace/reading-state');
  expect((await recent.json()).source).toMatchObject({asset_id:sample.asset,page:3});
});

test('PPTX 原页中文检索、图形渲染和转换失败时的逐页文字',async({page,sample})=>{
  const api=page.request;
  const upload=await api.post('/api/files?name='+randomUUID()+'.pptx',{headers,data:readFileSync('tests/slides.pptx')});
  expect(upload.status()).toBe(201);
  const id=(await upload.json()).id,reader='/workspace?asset='+id+'&page=2';
  try{
    await page.route('**/api/workspace/materials/'+id+'/pdf',
      r=>r.fulfill({status:409,json:{detail:'正在转换'}}),{times:1});
    await page.goto(reader);
    await expect(frame(page).getByRole('status').filter({hasText:'正在转换幻灯片'})).toBeVisible();
    const slide=frame(page).locator('.page[data-page-number="2"]');
    await expect(slide.locator('canvas:not(.ink-layer)')).toBeVisible({timeout:25000});
    await expect(slide.locator('.textLayer')).toContainText('瞬时变化率');
    const [download]=await Promise.all([page.waitForEvent('download'),
      frame(page).getByRole('link',{name:'下载原件'}).click()]);
    expect(download.suggestedFilename()).toMatch(/\.pptx$/);
    expect(readFileSync(await download.path()).equals(readFileSync('tests/slides.pptx'))).toBeTruthy();
    await expect.poll(async()=>{
      const r=await api.get('/api/workspace/library-search',{params:{q:'瞬时变化率'}});
      return (await r.json()).find(hit=>hit.source.asset_id===id)?.source.page;
    },{timeout:15000}).toBe(2);
    await page.route('**/api/workspace/materials/'+id+'/pdf',r=>r.fulfill({status:422,json:{detail:'模拟转换失败'}}));
    await page.reload();
    await expect(page.getByText(/逐页文字/)).toBeVisible();
    await expect(page.locator('article.desktop-paper')).toContainText('瞬时变化率');
    await button(page,'下一页').click();
    await expect(page.locator('article.desktop-paper')).toContainText('严格递增');
  }finally{
    await api.delete('/api/files/'+id,{headers});
  }
});

// Only the model-backed activity calls below are fixtures. The browser still handles
// real routing, course selection, source links, discussion state and note payloads.
test('结构化结果展示三层、连续追问和图谱单条关系，切换后刷新不串活动',async({page,sample})=>{
  const products={
    layers:{intuition:'速度表读数',principle:'差商的极限',summary:'导数表示瞬时变化率。',transfer:'联系瞬时功率'},
    socratic:{question:'平均变化率描述什么？'},
    graph:{focus:'导数',edges:[
      {start:'导数',relation:'表示',end:'瞬时变化率',evidence:'导数表示瞬时变化率。'},
      {start:'导数',relation:'等于',end:'切线斜率',evidence:'导数等于切线斜率。'}
    ]}
  };
  const activities=new Map();
  await page.route('**/api/workspace/activities',r=>{
    if(r.request().method()!=='POST')return r.continue();
    const {id,source,kind}=r.request().postDataJSON();
    expect(source).toMatchObject({asset_id:sample.asset,page:2});
    const card={id,source:{...source,name:'示例.pdf'},kind,product:products[kind],answer:null};
    activities.set(id,card);
    return r.fulfill({json:card});
  });
  await page.route('**/api/workspace/activities/**',r=>{
    const [id,action]=r.request().url().split('/activities/')[1].split('/');
    const card=activities.get(id);
    if(!card)return r.continue();
    if(action==='reply'){
      const {turn,text}=r.request().postDataJSON();
      const answers=card.answer||[];
      expect(turn).toBe(answers.length);
      card.answer=[...answers,{text,feedback:turn===0?'注意平均和瞬时的区别。':'已经找到了割线。',
        question:turn===0?'割线斜率对应哪一个？':'两点趋近时会怎样？'}];
    }
    return r.fulfill({json:card});
  });
  await page.goto('/tools?kind=layers&asset='+sample.asset+'&page=2');
  await button(page,'分层讲解').click();
  await expect(page.getByText('速度表读数',{exact:true})).toBeVisible();
  for(const [heading,text] of [['概念原理','差商的极限'],['一句话总结','导数表示瞬时变化率。'],['迁移应用','联系瞬时功率']]){
    await page.locator('summary').filter({hasText:heading}).click();
    await expect(page.getByText(text,{exact:true})).toBeVisible();
  }
  const tools=page.getByRole('navigation',{name:'选择学习工具'});
  await tools.getByRole('button',{name:/启发式提问/}).click();
  await expect(page).toHaveURL(/kind=socratic/);
  await page.reload();
  await button(page,'开始讨论').click();
  for(const answer of ['瞬时的速度','两点的割线斜率']){
    await page.getByLabel('你的想法').fill(answer);
    await button(page,'继续讨论').click();
    await expect(page.getByText(answer,{exact:true})).toBeVisible();
  }
  let releaseFiles;
  const filesReady=new Promise(resolve=>releaseFiles=resolve);
  await page.route('**/api/files',async r=>{await filesReady;await r.continue()},{times:1});
  try{
    await page.reload({waitUntil:'domcontentloaded'});
    await expect(page.getByText('两点趋近时会怎样？')).toBeVisible();
    await tools.getByRole('button',{name:/知识图谱/}).click();
    await expect(page.getByLabel('学习资料页码')).toHaveValue('2');
  }finally{releaseFiles()}
  await button(page,'梳理概念关系').click();
  await button(page,'下一条关系').click();
  await page.getByText('核对原句').click();
  await expect(page.locator('.concept-evidence blockquote')).toHaveText('导数等于切线斜率。');
  let saved;
  await page.route('**/api/workspace/notes',r=>{
    if(r.request().method()!=='POST')return r.continue();
    saved=r.request().postDataJSON();
    return r.fulfill({status:409,json:{detail:'模拟写入冲突'}});
  });
  await button(page,'记入笔记').click();
  await expect(page.getByText('模拟写入冲突')).toBeVisible();
  expect(saved.edge_index).toBe(1);
  expect(saved.content).toContain('切线斜率');
  expect(saved.content).not.toContain('瞬时变化率');
  expect(saved.content).toContain(sample.reader);
  expect(saved.activity_id).toBe(new URL(page.url()).searchParams.get('activity'));
  await page.locator('.study-location').click();
  await expect(frame(page).getByLabel('跳到页码')).toHaveValue('2');
});

test('跨课图谱只展示可回看的同名概念',async({page,sample})=>{
  const a=randomUUID(),b=randomUUID(),id=randomUUID();
  const item={id,kind:'graph',source:{...sample.source,course_id:a},product:{focus:'导数',edges:[
    {start:'导数',end:'瞬时变化率',relation:'表示',evidence:'导数表示瞬时变化率。'}
  ]}};
  const other={...item,id:randomUUID(),source:{...sample.source,page:1,course_id:b}};
  await page.route('**/api/classroom/courses',r=>r.fulfill({json:[{name:'数学',id:a},{name:'物理',id:b}]}));
  await page.route('**/api/workspace/activities/'+id,r=>r.fulfill({json:item}));
  await page.route('**/api/workspace/activities',r=>r.fulfill({json:[item,other,
    {...other,id:randomUUID(),source:{...other.source,unavailable:true}}]}));
  await page.goto('/tools?activity='+id);
  await page.getByText('其他课程也提到的概念 · 1 条').click();
  await expect(page.getByText('物理 · 导数 → 表示 → 瞬时变化率')).toBeVisible();
  await button(page,'查看出处 · 第 1 页').click();
  await expect(frame(page).getByLabel('跳到页码')).toHaveValue('1');
});

test('文件夹与标签可搜索，笔记双向可达，旧客户端归类保留关联',async({page,sample})=>{
  const [first,second]=sample.notes;
  const path='/api/workspace/notes/'+first.id;
  const folder='微分学-'+randomUUID().slice(0,8);
  await page.goto('/workspace?note='+first.id);
  await button(page,'管理笔记').click();
  const dialog=page.getByRole('dialog',{name:'管理笔记'});
  await dialog.getByLabel('文件夹').fill(folder);
  await dialog.getByLabel('标签').fill('导数，例题,导数');
  await dialog.getByLabel('关联笔记').selectOption(second.id);
  await button(dialog,'保存分类').click();
  const links=page.getByRole('navigation',{name:'关联笔记'});
  await expect(page.locator('article.desktop-paper .note-labels')).toHaveText(folder+' · #导数 · #例题');
  await button(links,second.title).click();
  await expect(page).toHaveURL(new RegExp('note='+second.id));
  await button(links,first.title).click();
  await expect(page).toHaveURL(new RegExp('note='+first.id));
  const stale=await page.request.patch(path+'/assignment',{headers,data:{organization_version:0,folder:'旧记录'}});
  expect(stale.status()).toBe(409);
  const legacy=await page.request.patch(path+'/assignment',{headers,data:{course_id:null}});
  expect((await legacy.json()).source).toMatchObject({folder,tags:['导数','例题'],related_notes:[second.id],page:2});
  await page.goto('/library');
  await page.getByLabel('搜索资料与笔记').fill(folder);
  await expect(page.getByRole('button',{name:'管理笔记 '+first.title})).toHaveCount(1);
  await expect(page.getByRole('button',{name:'管理笔记 '+second.title})).toHaveCount(0);
});

async function drawOnReader(page,x,y,w,h){
  const layer=frame(page).locator('[data-page-number="2"] .ink-layer');
  await expect(layer).toBeVisible();
  const box=await layer.boundingBox();
  await page.mouse.move(box.x+x,box.y+y);
  await page.mouse.down();
  await page.mouse.move(box.x+x+w,box.y+y+h,{steps:5});
  await page.mouse.up();
}

async function selectPart(page,x){
  await button(frame(page),'框选').click();
  await drawOnReader(page,x,45,185,132);
  await button(frame(page),'问这里 ↗').click();
  await expect(page.getByAltText('即将发送的课件与手写选区')).toBeVisible();
}

test('圈选之后另一页签落笔，同步仍保存圈选时的颜色、粗细与笔迹；恢复前确认覆盖',async({page,sample})=>{
  await openReader(page,sample);
  const second=await page.context().newPage();
  await openReader(second,sample);
  await button(frame(second),'手写与圈选').click();
  await page.bringToFront();
  await button(frame(page),'手写与圈选').click();
  await button(frame(page),'红色').click();
  await frame(page).getByLabel('笔迹粗细').selectOption({label:'粗'});
  await drawOnReader(page,65,68,80,56);
  await selectPart(page,36);
  const user=(await (await page.request.get('/api/me')).json()).id;
  const inkKey='alan-ink:'+user+':'+sample.asset+':2';
  const read=()=>page.evaluate(k=>JSON.parse(localStorage.getItem(k)||'[]'),inkKey);
  await expect.poll(async()=>(await read()).length).toBe(1);
  const original=await read();
  expect(original[0]).toMatchObject({color:'#cf392d',width:0.006});
  await second.bringToFront();
  await drawOnReader(second,77,125,92,-35);
  await expect.poll(async()=>(await read()).length).toBe(2);
  await second.close();
  const put=page.waitForResponse(r=>r.url().includes('/checkpoints/')&&r.request().method()==='PUT');
  await button(page,'同步现场').click();
  const saved=await put;
  expect(saved.status()).toBe(200);
  const restored=await (await page.request.get(saved.url())).json();
  expect(restored.strokes).toEqual(original);
  await page.goto('/advice');
  const remote=page.locator('.remote-study');
  await remote.locator('summary').click();
  const restore=button(remote.locator('article').filter({hasText:sample.filename}),'恢复学习现场');
  page.once('dialog',d=>d.dismiss());
  const dialog=page.waitForEvent('dialog');
  await restore.click();
  await dialog;
  await expect.poll(async()=>(await read()).length).toBe(2);
  page.once('dialog',d=>d.accept());
  await restore.click();
  await expect(page.getByAltText('即将发送的课件与手写选区')).toBeVisible();
  expect(await read()).toEqual(original);
});

test('迟到的旧回答与立即返回都不会清掉新选区草稿',async({page,sample})=>{
  await page.route('**/api/workspace/vision',r=>r.fulfill({json:{model:'test',local:false}}));
  let respond;
  const waiting=new Promise(resolve=>{respond=resolve});
  await page.route('**/visual-question',async route=>{
    await waiting;
    await route.fulfill({json:{answer:'旧选区的答复',model:'test',seconds:1}});
  });
  await openReader(page,sample);
  await button(frame(page),'手写与圈选').click();
  await selectPart(page,25);
  const draft=page.getByLabel('选区问题',{exact:true});
  await draft.fill('第一个问题');
  const sent=page.waitForRequest('**/visual-question');
  await button(page,'发送选区问题').click();
  await sent;
  await selectPart(page,220);
  await draft.fill('另一个问题');
  const reply=page.waitForResponse('**/visual-question');
  respond();
  await reply;
  await expect(draft).toHaveValue('另一个问题');
  await draft.fill('快速返回前的草稿');
  await button(page,'返回整页').click();
  await page.goto('/advice');
  await button(page,'回到圈选').click();
  await expect(draft).toHaveValue('快速返回前的草稿');
  await expect(page.getByText('旧选区的答复')).toHaveCount(0);
});

test('平板整页快照可离线记思路并恢复，返回整页会关闭侧栏',async({page,sample})=>{
  await page.setViewportSize({width:820,height:1024});
  let questions=0;
  await page.route('**/api/workspace/vision',r=>r.fulfill({status:503,json:{detail:'尚未配置识图模型。'}}));
  await page.route('**/visual-question',r=>{questions++;return r.abort()});
  await openReader(page,sample);
  const f=frame(page);
  await button(f,'手写与圈选').click();
  await drawOnReader(page,58,74,64,29);
  await button(f,'整页快照').click();
  const panel=page.getByRole('region',{name:'圈选伴读'});
  await expect(panel.getByText('第 2 页 · 整页')).toBeVisible();
  await button(panel,'手写批改').click();
  const review=page.getByRole('dialog',{name:'手写批改'});
  await expect(review.getByText('第 2 页',{exact:true})).toBeVisible();
  await expect(review.locator('img')).toHaveAttribute('src',await panel.locator('figure img').getAttribute('src'));
  await button(review,'关闭').click();
  await expect(button(panel,'发送选区问题')).toBeDisabled();
  await panel.getByText('记录最初思路').click();
  await panel.getByLabel('思考记录').fill('先求割线斜率，再取极限。');
  await button(panel,'返回整页').click();
  await expect(page.getByLabel('学习助手对话')).toBeHidden();
  await button(page,'回到圈选').click();
  await expect(panel.getByLabel('思考记录')).toHaveValue('先求割线斜率，再取极限。');
  expect(questions).toBe(0);
});
