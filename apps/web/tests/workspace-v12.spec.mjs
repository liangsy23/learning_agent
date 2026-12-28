import {test,expect} from '@playwright/test';
import {readFileSync} from 'node:fs';
import {randomUUID} from 'node:crypto';

test.describe.configure({mode:'parallel'});
const asset=randomUUID(),revision='9'.repeat(64),cid=randomUUID(),quoted=randomUUID();
const file={name:'微积分讲义.pdf',id:asset,size:3584};
const host='/workspace?asset='+asset+'&page=2';
const button=(where,name)=>where.getByRole('button',{name,exact:true});
const reader=page=>page.frameLocator('iframe[title="课件原页"]');

async function prepare(page,{stream=false}={}){
  const errors=[],turns=[],snapshots=[],acks=[];
  const conversation={id:cid,title:'学习对话',active_run:null,messages:[
    {id:quoted,role:'assistant',text:'先想一想，哪条直线是切线？',data:{}}
  ]};
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/api/**',async route=>{
    const req=route.request(),path=new URL(req.url()).pathname.slice(5);
    const json=value=>route.fulfill({json:value});
    if(path==='workspace/methods')return json({items:[]});
    if(path==='me')return json({id:'student',name:'同学'});
    if(path==='files')return json([file]);
    if(path==='agent/current'||path==='agent/conversations/'+cid)return json(conversation);
    if(path==='agent/assessment'||path==='workspace/reading-state')return json(null);
    if(path.endsWith('/revision'))return json({revision});
    if(path.endsWith('/pdf'))return route.fulfill({contentType:'application/pdf',body:readFileSync('tests/reader.pdf')});
    if(path==='workspace/context-snapshots'){
      const snapshot={...req.postDataJSON(),workspace_ref:randomUUID(),title:file.name};
      snapshots.push(snapshot);return json(snapshot);
    }
    if(path.startsWith('workspace/context-snapshots/'))return json(snapshots.find(s=>path.endsWith(s.workspace_ref)));
    if(path.endsWith('/turns')){
      const turn=req.postDataJSON();turns.push(turn);
      const snapshot=snapshots.find(s=>s.workspace_ref===turn.workspace_ref);
      conversation.messages.push({id:randomUUID(),run_id:turn.id,role:'user',text:turn.text,data:{
        context:{method:turn.method,method_state:turn.method_state,source:turn.source,workspace_ref:turn.workspace_ref,workspace:snapshot,quoted_message_id:turn.quoted_message_id}
      }});
      if(stream)conversation.active_run={id:turn.id,state:'running',answer:''};
      return json(conversation.active_run||{id:turn.id,state:'completed',answer:''});
    }
    if(path.endsWith('/events')){
      const snapshot=snapshots.at(-1),run_id=turns.at(-1).id;
      const action={event:'workspace_action',data:{...snapshot,run_id,action_id:randomUUID(),op:'open_page',expected_focus_epoch:snapshot.focus_epoch}};
      conversation.active_run=null;
      return route.fulfill({contentType:'application/x-ndjson',body:[action,action,{event:'snapshot',data:{id:run_id,state:'completed'}}]
        .map(e=>JSON.stringify(e)+'\n').join('')});
    }
    if(path.endsWith('/ack')){acks.push(req.postDataJSON());return json({})}
    if(path.startsWith('workspace/annotation'))return json({content:'',version:0});
    if(path==='agent/study-now')return json({muted:[]});
    return json([]);
  });
  return {errors,turns,snapshots,acks,conversation};
}

test('翻页后快捷讲解保持选段、旧消息、草稿、附件和方法，回看后返回原位',async({page})=>{
  const {errors,turns,snapshots}=await prepare(page);
  await page.goto(host);
  const pdf=reader(page);
  const phrase=pdf.locator('.page[data-page-number="2"] .textLayer span').filter({hasText:'Instantaneous'}).first();
  await phrase.evaluate(el=>{
    const range=document.createRange();range.selectNodeContents(el);
    const selection=window.getSelection();selection.removeAllRanges();selection.addRange(range);
  });
  await button(pdf,'问选段').click();
  const field=page.getByLabel('向阿蓝提问');
  await field.fill('换个角度，解释这句话');
  await button(page,'引用').click();
  await page.getByLabel('学习方法',{exact:true}).selectOption('socratic');
  await page.getByLabel('思考投入').selectOption('high');
  await page.getByLabel('AI 帮助程度').selectOption('只给提示');
  await button(page,'添加').click();
  await button(page,'已有资料').click();
  await page.getByRole('dialog',{name:'已有资料'}).getByText(file.name,{exact:false}).click();
  await button(page,'收起对话').click();
  await pdf.getByLabel('跳到页码').fill('1');
  await pdf.getByLabel('跳到页码').press('Enter');
  await expect(page).toHaveURL(/page=1/);
  await button(page,'问这一页 ↗').click();
  await expect(page.locator('.reader-chip-label')).toContainText('Instantaneous');
  await button(page,'讲解这里').click();
  await expect.poll(()=>turns.length).toBe(1);
  expect(snapshots[0].selection.text).toContain('Instantaneous');
  expect(snapshots[0].selection.rects.length).toBeGreaterThan(0);
  expect(snapshots[0].target).toMatchObject({page:2,id:asset,revision});
  expect(turns[0].source.page).toBe(2);
  expect(turns[0].attachment_ids).toBeUndefined();
  expect(turns[0].quoted_message_id).toBeUndefined();
  expect(turns[0].method).toBeUndefined();
  await expect(field).toHaveValue('换个角度，解释这句话');
  await expect(page.getByLabel('本条消息的附件')).toContainText(file.name);
  await expect(button(page,'移除引用消息')).toBeVisible();
  await page.locator('button.message-source').first().click();
  await expect(pdf.getByLabel('跳到页码')).toHaveValue('2');
  await expect(pdf.locator('.reference-focus span').first()).toBeVisible();
  await button(page,'返回第 1 页').click();
  await expect(pdf.getByLabel('跳到页码')).toHaveValue('1');
  await expect(field).toHaveValue('换个角度，解释这句话');
  await button(page,'发送').click();
  await expect.poll(()=>turns.length).toBe(2);
  expect(turns[1]).toMatchObject({quoted_message_id:quoted,attachment_ids:[asset],help_level:'light',reasoning_effort:'high',method:'socratic',source:{asset_id:asset,page:2}});
  await expect(field).toHaveValue('');
  await page.locator('.message-source').filter({hasText:'先想一想'}).click();
  await button(page,'返回原位置').click();
  expect(errors).toEqual([]);
});

test('四入口和搜索原路返回，保留关键词与分类',async({page})=>{
  const {errors}=await prepare(page);
  await page.goto('/');
  for(const width of [1366,860,390,320]){
    await page.setViewportSize({width,height:820});
    await expect(page.getByRole('navigation',{name:'主导航'}).getByRole('button')).toHaveText(['对话','学习','作业本','跟进']);
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy();
  }
  await button(page,'搜索').click();
  const input=page.getByPlaceholder('搜索对话、资料、笔记或课程');
  await input.fill('微积分');
  await button(page,'资料').click();
  await page.getByText(file.name,{exact:true}).click();
  await expect(reader(page).getByLabel('跳到页码')).toHaveValue('1');
  await page.goBack();
  await expect(input).toHaveValue('微积分');
  await expect(button(page,'资料')).toHaveAttribute('aria-pressed','true');
  await button(page,'关闭').click();
  await expect(input).toBeHidden();
  expect(errors).toEqual([]);
});

test('作业本新建手写、切换、重新载入及 PDF 导出',async({page})=>{
  const {errors}=await prepare(page);
  await page.goto('/workbook');
  const notebook=page.frameLocator('iframe[title="阿蓝作业本"]');
  await notebook.getByRole('button',{name:/新建作业/}).first().click();
  const canvas=notebook.locator('#right');
  await expect(canvas).toBeVisible();
  const box=await canvas.boundingBox();
  await page.mouse.move(box.x+130,box.y+180);await page.mouse.down();
  await page.mouse.move(box.x+200,box.y+250,{steps:15});await page.mouse.up();
  await expect(notebook.locator('#save span')).toHaveText(/已保存|待同步/);
  await button(page,'学习').click();
  await page.goBack();
  await expect(canvas).toBeVisible();
  await page.goBack();
  await expect(notebook.locator('[data-book]')).toHaveCount(1);
  await page.goForward();
  await expect(canvas).toBeVisible();
  await button(page,'作业依据').click();
  await expect(page.getByRole('dialog',{name:'作业依据'})).toBeVisible();
  await page.goBack();
  await expect(page.getByRole('dialog',{name:'作业依据'})).toBeHidden();
  await expect(canvas).toBeVisible();
  await notebook.locator('#export').click();
  const download=page.waitForEvent('download');
  await notebook.locator('#submit').click();
  const file=await download;
  const pdf=readFileSync(await file.path());
  expect(pdf.toString('ascii',0,5)).toBe('%PDF-');
  await page.reload();
  await expect(notebook.locator('#bookName')).toContainText('作业');
  await expect(canvas).toBeVisible();
  await expect.poll(()=>notebook.locator('#page').evaluate(el=>{
    const data=el.getContext('2d').getImageData(0,0,el.width,el.height).data;
    return data.some((v,i)=>i%4===0&&v<90);
  })).toBeTruthy();
  expect(errors).toEqual([]);
});

test('定位动作按运行和动作去重，实际落位后回执原版本',async({page})=>{
  const {acks,errors}=await prepare(page,{stream:true});
  await page.goto(host);
  await expect(reader(page).getByLabel('跳到页码')).toHaveValue('2');
  await button(page,'问这一页 ↗').click();
  await button(page,'讲解这里').click();
  await expect.poll(()=>acks.length).toBe(1);
  expect(acks[0]).toMatchObject({status:'applied',revision});
  expect(errors).toEqual([]);
});

test('作业的关联原声可跳转到课件并逐层原路返回，恢复音频时间且不外放',async({page})=>{
  const {errors}=await prepare(page);
  const recording=randomUUID(),lesson=randomUUID();
  const audio=Buffer.alloc(44+32000*7);
  audio.write('RIFF');audio.writeUInt32LE(audio.length-8,4);audio.write('WAVEfmt ',8);
  audio.writeUInt32LE(16,16);audio.writeUInt16LE(1,20);audio.writeUInt16LE(1,22);
  audio.writeUInt32LE(16000,24);audio.writeUInt32LE(32000,28);audio.writeUInt16LE(2,32);audio.writeUInt16LE(16,34);
  audio.write('data',36);audio.writeUInt32LE(audio.length-44,40);
  await page.route('**/api/classroom/recordings',route=>route.fulfill({json:[{
    id:recording,lesson_id:lesson,status:'ready',segments:[{text:'使用本组记录',start_ms:1500,end_ms:2100}],
    evidence:[{material_id:asset,page:2,segment:0,topic:'更改实验条件'}]
  }]}));
  await page.route('**/api/classroom/recordings/*/audio',route=>route.fulfill({body:audio,contentType:'audio/wav'}));
  const checks=[];
  await page.route('**/api/workbook/ask',route=>{
    checks.push(route.request().postDataJSON());
    return route.fulfill({json:{text:'第一条依据要求使用本组记录。'}});
  });
  await page.goto('/workbook');
  const notebook=page.frameLocator('iframe[title="阿蓝作业本"]');
  await notebook.getByRole('button',{name:/新建作业/}).first().click();
  await button(page,'作业依据').click();
  await page.getByLabel('关联原件').selectOption(recording);
  await button(page,'关联到本作业').click();
  await page.getByLabel('关联原件').selectOption(asset);
  await page.getByLabel('课件页码').fill('2');
  await button(page,'关联到本作业').click();
  await expect(page.locator('.book-source')).toHaveCount(2);
  await button(page,'核对本次作业要求').click();
  await expect(page.getByText('第一条依据要求使用本组记录。')).toBeVisible();
  expect(checks[0].book_id).toBeTruthy();
  expect(checks[0]).toMatchObject({mode:'ask',images:[],sources:[
    {recording_id:recording,segment:0,start_ms:1500},{asset_id:asset,page:2}
  ]});
  await page.locator('.book-source button').first().click();
  const player=page.locator('.workspace-audio audio');
  await expect.poll(()=>player.evaluate(el=>el.currentTime)).toBeGreaterThanOrEqual(1.5);
  const at=await player.evaluate(el=>{el.pause();el.currentTime=3.75;return el.currentTime});
  await page.getByRole('tab',{name:'课堂整理'}).click();
  await button(page,'打开课件').click();
  await expect(reader(page).getByLabel('跳到页码')).toHaveValue('2');
  await button(page,'返回课堂原声').click();
  await expect.poll(()=>player.evaluate(el=>el.currentTime)).toBeCloseTo(at,1);
  expect(await player.evaluate(el=>el.paused)).toBe(true);
  await button(page,'返回作业本').click();
  await expect(notebook.locator('#right')).toBeVisible();
  expect(errors).toEqual([]);
});

test('旧版中断录音只恢复当前账号的目标分块，成品可导出，其他原件保留',async({page})=>{
  const {errors}=await prepare(page);
  await page.addInitScript(()=>{
    const request=indexedDB.open('learning-audio',1);
    request.onupgradeneeded=()=>{
      const db=request.result;
      const recordings=db.createObjectStore('recordings',{keyPath:'id'}),chunks=db.createObjectStore('chunks',{keyPath:'id'});
      for(const [id,owner] of [['only','student'],['other','peer']]){
        recordings.put({id,owner,state:'recording',created:Date.now()});
        chunks.put({id:id+':00000000',recording:id,pcm:new Int16Array(16000).buffer});
      }
    };
    request.onsuccess=()=>request.result.close();
  });
  await page.goto('/courses');
  await button(page,'课堂录音').click();
  await expect(button(page,'恢复录音')).toHaveCount(1);
  const otherTab=await page.context().newPage();
  await otherTab.goto('/courses');
  await otherTab.evaluate(()=>new Promise(ready=>{
    navigator.locks.request('alan-recording:only',async()=>{
      ready();await new Promise(()=>{});
    });
  }));
  await button(page,'恢复录音').click();
  await expect(page.getByText(/另一页面正在录制/)).toBeVisible();
  await otherTab.close();
  await button(page,'恢复录音').click();
  const player=page.getByLabel('回听本机原声');
  await expect(player).toBeVisible();
  await player.evaluate(el=>el.load());
  await expect.poll(()=>player.evaluate(el=>el.duration)).toBeCloseTo(1,1);
  const download=page.waitForEvent('download');
  await page.getByRole('link',{name:'导出原声'}).click();
  const wav=readFileSync(await (await download).path());
  expect(wav.byteLength).toBe(32044);
  expect(wav.toString('ascii',0,4)).toBe('RIFF');
  const keys=await page.evaluate(()=>new Promise(resolve=>{
    const request=indexedDB.open('learning-audio');
    request.onsuccess=()=>{
      const keys=request.result.transaction('chunks').objectStore('chunks').getAllKeys();
      keys.onsuccess=()=>resolve(keys.result);
    };
  }));
  expect(keys).toEqual(['other:00000000']);
  expect(errors).toEqual([]);
});

test('模拟考试缺答可补，交卷后的反射波沿用本题值',async({page})=>{
  const {errors}=await prepare(page);
  const exam={id:randomUUID(),state:'active',ends_at:Date.now()/1000+600,topic:'传输线',minutes:10,revision:1,
    questions:[{prompt:'求传输线的反射波。Z₀=75 Ω，ZL=37.5 Ω，入射电压=+3 V。',points:4}],answers:['']};
  await page.route('**/api/workspace/exams',route=>route.fulfill({json:route.request().method()==='GET'?[]:exam}));
  await page.route('**/api/workspace/exams/*/submit',route=>route.fulfill({json:{...exam,state:'graded',
    result:{total:0,max_points:4,items:[{points:0,max_points:4,feedback:'核对反射系数',criteria:[]}],next_step:'试算验证'}}}));
  await page.goto('/');
  await page.getByLabel('向阿蓝提问').fill('传输线');
  await page.getByLabel('学习方法',{exact:true}).selectOption('exam');
  await button(page,'开始自测').click();
  await button(page,'学习').click();
  await page.goBack();
  await expect(page.getByLabel('第 1 题答案')).toBeVisible();
  await button(page,'交卷并批改').click();
  await button(page,'去补答').click();
  await expect(page.getByLabel('第 1 题答案')).toBeFocused();
  await button(page,'交卷并批改').click();
  await button(page,'仍然交卷').click();
  await page.getByText('用本题的波形验证').click();
  await expect(page.locator('.wm-result')).toContainText('-1 V');
  expect(errors).toEqual([]);
});

test('看研究报告时打开原页，返回后仍为同一份报告',async({page})=>{
  const {errors,conversation}=await prepare(page);
  const run=randomUUID();
  conversation.messages.push({id:randomUUID(),run_id:run,role:'user',text:'研究变化率',data:{context:{source:{asset_id:asset,page:2}}}},
    {id:randomUUID(),run_id:run,role:'assistant',text:'研究完成',data:{products:[{research_report:{}}]}});
  await page.route('**/api/agent/conversations/*/messages/*/report',r=>r.fulfill({json:{title:'研究变化率',markdown:'## 结论\n\n原文摘录。',references:[]}}));
  await page.goto('/');
  await page.getByText('打开完整报告').click();
  await expect(page.locator('iframe[title="研究报告"]')).toBeVisible();
  await button(page,'查看原始依据').click();
  await expect(reader(page).getByLabel('跳到页码')).toHaveValue('2');
  await button(page,'返回研究报告').click();
  await expect(page.locator('iframe[title="研究报告"]')).toBeVisible();
  await button(page,'返回对话').click();
  await expect(page.locator('iframe[title="研究报告"]')).toBeHidden();
  expect(errors).toEqual([]);
});

test('提交中断后用相同请求重试，仅消费确认送达的原稿',async({page})=>{
  const {errors,turns}=await prepare(page);
  const attempts=[];
  await page.route('**/api/agent/conversations/*/turns',route=>{
    attempts.push(route.request().postDataJSON());
    return attempts.length%2?route.abort('failed'):route.fallback();
  });
  await page.goto('/');
  const field=page.getByLabel('向阿蓝提问');
  for(const edit of [false,true]){
    await field.fill('这个等式为什么成立？');
    await button(page,'发送').click();
    await expect(button(page,'核对并重试')).toBeVisible();
    await expect(field).toHaveValue('这个等式为什么成立？');
    if(edit)await field.fill('继续讨论别的问题');
    await button(page,'核对并重试').click();
    await expect(button(page,'核对并重试')).toBeHidden();
    await expect(field).toHaveValue(edit?'继续讨论别的问题':'');
  }
  expect(attempts[0].id).toBe(attempts[1].id);
  expect(attempts[2].id).toBe(attempts[3].id);
  expect(turns).toHaveLength(2);
  expect(errors).toEqual([]);
});

test('同一浏览器切换账号，旧标签退出，原账号重登后可续写',async({page,context})=>{
  const {errors}=await prepare(page);
  let signed={id:'student',name:'同学'};
  const scopes=[];
  async function session(tab){
    await tab.route('**/api/me',route=>signed?route.fulfill({json:signed}):route.fulfill({status:401,json:{}}));
    await tab.route('**/api/logout',route=>{signed=null;return route.fulfill({json:{}})});
    await tab.route('**/api/login',route=>{
      const id=route.request().postDataJSON().name;
      signed={id,name:id};return route.fulfill({json:signed});
    });
    await tab.route('**/api/workbook/books',route=>{
      scopes.push(route.request().headers()['x-alan-account-scope']);
      return route.fulfill({json:[]});
    });
  }
  async function enter(id){
    await page.getByPlaceholder('输入你的学习账号').fill(id);
    await page.getByPlaceholder('输入登录密码').fill('offline');
    await button(page,'登录').click();
    await button(page,'作业本').click();
  }
  async function leave(){
    await button(page,'账号设置').click();
    await button(page,'退出登录').click();
    await expect(button(page,'登录')).toBeVisible();
  }
  await session(page);
  await page.goto('/workbook');
  const notebook=page.frameLocator('iframe[title="阿蓝作业本"]');
  await notebook.getByRole('button',{name:/新建作业/}).first().click();
  const canvas=notebook.locator('#right');
  const box=await canvas.boundingBox();
  await page.mouse.move(box.x+100,box.y+130);await page.mouse.down();
  await page.mouse.move(box.x+280,box.y+190,{steps:15});await page.mouse.up();
  await expect(notebook.locator('#save span')).toHaveText(/已保存|待同步/);
  const first=await canvas.evaluate(()=>book.pages[0].strokes[0].id);
  expect(first).toBeTruthy();
  const other=await context.newPage();
  await prepare(other);await session(other);await other.goto('/workbook');
  await expect(other.frameLocator('iframe[title="阿蓝作业本"]').locator('#right')).toBeVisible();
  await leave();
  await expect(button(other,'登录')).toBeVisible();
  await enter('peer');
  await expect(notebook.getByRole('button',{name:/新建作业/}).first()).toBeVisible();
  await expect(notebook.locator('[data-book]')).toHaveCount(0);
  await leave();await enter('student');
  await expect(canvas).toBeVisible();
  expect(await canvas.evaluate(()=>book.pages[0].strokes[0].id)).toEqual(first);
  expect(scopes.every(s=>/^[0-9a-f]{64}$/.test(s))).toBeTruthy();
  expect(new Set(scopes).size).toBe(2);
  expect(errors).toEqual([]);
});

test('核对记录中的旧来源可追溯，失效原件显示不可用，查看完能回到当时结论',async({page})=>{
  const {errors}=await prepare(page);
  let scope;
  await page.route('**/api/workbook/requirements/*',route=>{
    scope=route.request().headers()['x-alan-account-scope'];
    return route.fulfill({json:[{id:'record',created:'2026-12-19T10:00:00+08:00',text:'历史条件采用当时的讲义。',sources:[
      {asset_id:asset,name:file.name,page:2},{asset_id:randomUUID(),name:'撤回的作业.pdf',page:1}
    ]}]});
  });
  await page.goto('/workbook');
  const notebook=page.frameLocator('iframe[title="阿蓝作业本"]');
  await notebook.getByRole('button',{name:/新建作业/}).first().click();
  await button(page,'作业依据').click();
  await page.getByText('历次核对',{exact:true}).click();
  await page.getByRole('button',{name:/2 条依据/}).click();
  await expect(page.getByRole('button',{name:/撤回的作业.*已不可用/})).toBeDisabled();
  expect(scope).toMatch(/^[0-9a-f]{64}$/);
  await page.getByRole('button',{name:/微积分讲义.*第 2 页/}).click();
  await expect(reader(page).getByLabel('跳到页码')).toHaveValue('2');
  await button(page,'返回历次核对').click();
  await expect(page.getByText('历史条件采用当时的讲义。')).toBeVisible();
  await page.goBack();
  await expect(notebook.locator('#right')).toBeVisible();
  await expect(page.getByRole('dialog',{name:'作业依据'})).toBeHidden();
  expect(errors).toEqual([]);
});
