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
  await button(page,'提问偏好').click();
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
  await button(page,'问这一页').click();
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
  const input=page.locator('.alan-search input[type=search]');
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
  await button(page.frameLocator('iframe.workspace-workbook'),'作业依据').click();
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
  await button(page,'问这一页').click();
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
  const canvas=notebook.locator('#right');await expect(canvas).toBeVisible();
  const box=await canvas.boundingBox();
  await page.mouse.move(box.x+130,box.y+180);await page.mouse.down();
  await page.mouse.move(box.x+200,box.y+250,{steps:15});await page.mouse.up();
  const ink=()=>canvas.evaluate(()=>JSON.stringify(book.pages[book.at].strokes.at(-1)));
  await expect.poll(()=>ink()).toBeTruthy();const stroke=await ink();
  await button(page.frameLocator('iframe.workspace-workbook'),'作业依据').click();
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
  await expect.poll(()=>ink()).toBe(stroke);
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
  const params=page.locator('.exam-options');
  await params.getByLabel('题型').selectOption('计算');
  await params.getByLabel('题量').selectOption('1');
  await expect(page.locator('.timed-exam')).toContainText('1 题 · 计算');
  const post=page.waitForRequest(req=>req.url().endsWith('/workspace/exams')&&req.method()==='POST');
  await button(page,'开始考试').click();
  expect((await post).postDataJSON().topic).toBe('传输线，1 道计算题');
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

test('M11 · 同一浏览器切换账号，题图隔离、旧标签退出，原账号重登后可续写',async({page,context})=>{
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
  const png=await page.evaluate(()=>{
    const cv=document.createElement('canvas');cv.width=160;cv.height=96;
    const ctx=cv.getContext('2d');ctx.fillStyle='#2791b5';ctx.fillRect(0,0,160,96);
    return cv.toDataURL().split(',')[1]
  });
  await notebook.locator('#assignmentTitle').click();
  const pick=page.waitForEvent('filechooser');
  await notebook.locator('#taskLoad').click();
  await (await pick).setFiles({name:'owner-question.png',mimeType:'image/png',buffer:Buffer.from(png,'base64')});
  const pixel=()=>canvas.evaluate(()=>[...left.canvas.getContext('2d').getImageData(20,20,1,1).data]);
  await expect.poll(pixel).toEqual([39,145,181,255]);
  const doc=await canvas.evaluate(()=>source().id);
  expect(doc).toBeTruthy();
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
  const outcome=await notebook.locator('#hub').evaluate(async(_,id)=>{
    try{await native('page',{id,page:1,width:160});return 'opened'}catch(e){return String(e)}
  },doc);
  expect(outcome).toContain('没有找到本机题目');
  await leave();await enter('student');
  await expect(canvas).toBeVisible();
  expect(await canvas.evaluate(()=>book.pages[0].strokes[0].id)).toEqual(first);
  await expect.poll(pixel).toEqual([39,145,181,255]);
  expect(await canvas.evaluate(()=>source().id)).toBe(doc);
  const restored=await canvas.boundingBox();
  await page.mouse.move(restored.x+90,restored.y+185);await page.mouse.down();
  await page.mouse.move(restored.x+210,restored.y+225,{steps:8});await page.mouse.up();
  await expect.poll(()=>canvas.evaluate(()=>book.pages[0].strokes.length)).toBe(2);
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
  await button(page.frameLocator('iframe.workspace-workbook'),'作业依据').click();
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


test('M02 M03 M07 M09 M10 M12 M17 · 派生稿、课程筛选、压感、增量与双稿',async({page})=>{
  const {errors}=await prepare(page);
  const requests=[];
  await page.route('**/api/classroom/courses',r=>r.fulfill({json:[{id:'course',name:'传输线',term:'秋'}]}));
  await page.route('**/api/workbook/books/*',r=>{
    const req=r.request();requests.push({verb:req.method(),...req.postDataJSON()});
    return r.fulfill({json:{revision:requests.length}});
  });
  await page.goto('/workbook');
  const n=page.frameLocator('iframe[title="阿蓝作业本"]');
  await n.getByRole('button',{name:/新建作业/}).first().click();
  await n.locator('#assignmentTitle').click();
  await n.locator('#assignCourse').selectOption('course');
  await n.locator('#taskNo').fill('第 2 题');await n.locator('#taskChange').fill('负载改为 75 Ω');
  await n.locator('#submit').click();
  const paper=n.locator('#right');
  await paper.evaluate(el=>{
    const rect=el.getBoundingClientRect();
    for(const [type,d,p] of [['pointerdown',0,.2],['pointermove',25,.7],['pointerup',30,0]]){
      const e=new PointerEvent(type,{pointerType:'pen',pointerId:20,clientX:rect.x+140+d,clientY:rect.y+200+d,pressure:p,button:0});
      const capture=el.setPointerCapture;el.setPointerCapture=()=>{};el.dispatchEvent(e);el.setPointerCapture=capture;
    }
  });
  await expect.poll(()=>requests.length).toBeGreaterThan(0);
  expect(requests[0].verb).toBe('PUT');
  const initial=requests[0].book;
  expect(initial.assignment.requirement).toBe('负载改为 75 Ω');
  expect(initial.pages[0].strokes[0].points[0][2]).toBe(.2);
  await n.locator('#undo').click();
  await expect.poll(()=>requests.length).toBeGreaterThan(1);
  expect(requests[1].verb).toBe('PATCH');
  expect(requests[1].book).toBeUndefined();
  expect(requests[1].edits[0].remove).toEqual([initial.pages[0].strokes[0].id]);
  await n.locator('#redo').click();
  const merged=await paper.evaluate(()=>{
    const base={id:'t',updated:1,pages:[{id:'p',strokes:[{id:'a',color:'blue'}]}],at:0};
    const mine=structuredClone(base),other=structuredClone(base);
    mine.pages[0].strokes.push({id:'b'});other.pages[0].strokes.push({id:'c'});
    const merged=InkSync.merge(base,mine,other);
    mine.pages[0].strokes[0].color='red';other.pages[0].strokes[0].color='orange';
    return [merged.pages[0].strokes.map(s=>s.id),InkSync.merge(base,mine,other)]
  });
  expect(merged).toEqual([['a','c','b'],null]);
  await n.locator('#rightPager .viewMore').click();await n.locator('#rightPager .plus').click();
  const zoom=await n.locator('#rightPager .zoom').textContent();
  await n.locator('#books').click();await n.locator('#taskCourse').selectOption('course');
  await expect(n.locator('[data-book]')).toHaveCount(1);
  await n.getByRole('button',{name:/新建作业/}).first().click();await n.locator('#copyBook').click();
  await expect(n.locator('#assignmentTitle')).toContainText('75 Ω');
  await expect(n.locator('#undo')).toBeDisabled();
  await n.locator('#books').click();await expect(n.locator('[data-book]')).toHaveCount(2);
  await n.locator('[data-book]').last().click();await expect(n.locator('#rightPager .zoom')).toHaveText(zoom);
  await expect(n.locator('#undo')).toBeEnabled();
  expect(errors).toEqual([]);
});

test('M14 M15 M16 M19 M22 M29 M30 · 一次送审、取消、保留旧稿与题面波形',async({page})=>{
  const {errors}=await prepare(page);
  let checks=0;
  await page.route('**/api/workbook/ask',async r=>{
    checks++;
    if(checks===1)await new Promise(resolve=>setTimeout(resolve,800));
    await r.fulfill({json:{text:JSON.stringify({status:'correct',summary:'原稿检查完毕',mistakes:[]})}}).catch(()=>{});
  });
  await page.goto('/workbook');
  const n=page.frameLocator('iframe[title="阿蓝作业本"]');
  await n.getByRole('button',{name:/新建作业/}).first().click();
  const box=await n.locator('#right').boundingBox();
  await page.mouse.move(box.x+135,box.y+205);await page.mouse.down();
  await page.mouse.move(box.x+260,box.y+250,{steps:10});await page.mouse.up();
  await expect(n.locator('#range')).toHaveText('第 1 页');
  await n.locator('#review').click();await expect.poll(()=>checks).toBe(1);
  await n.locator('#actions').getByRole('button',{name:'停止'}).click();
  await expect(n.locator('#ask')).toBeEnabled();
  await n.locator('#bye').click();await n.locator('#review').click();
  await expect(n.locator('#talk')).toContainText('原稿检查完毕');
  await n.locator('#bye').click();await n.locator('#assignmentTitle').click();await n.locator('#taskPast').click();
  await expect(n.locator('[data-attempt]')).toHaveCount(2);
  await n.locator('#close').click();await n.locator('#assignmentTitle').click();
  await n.locator('#taskText').fill('传输线 Z0=50 Ω，负载 100 Ω，入射电压 +3 V');
  await n.locator('#taskChange').fill('负载改为 75 Ω');
  await n.locator('#taskPlot').click();
  await expect(page.locator('.wm-result')).toContainText('+0.6 V');
  await button(page,'返回原稿').click();
  await expect(n.locator('#assignmentTitle')).toContainText('75 Ω');
  expect(checks).toBe(2);expect(errors).toEqual([]);
});

test('M30 M31 M32 M33 M34 M35 · 不填默认条件，按本题复位并冻结发送快照',async({page})=>{
  const {errors,turns}=await prepare(page);
  await page.goto('/');
  const draft=page.getByLabel('向阿蓝提问');
  await draft.fill('传输线，负载 75 Ω');
  await page.getByLabel('学习方法',{exact:true}).selectOption('visual');
  const inputs=page.locator('.wm-inputs input');
  await expect(inputs.nth(0)).toHaveValue('');
  await expect(inputs.nth(1)).toHaveValue('75');
  await inputs.nth(0).fill('50');await inputs.nth(2).fill('3');
  await button(page,'开始试算').click();
  const result=page.locator('.wm-result');
  for(const [zl,v] of [[100,'+1 V'],[75,'+0.6 V'],[50,'0 V'],[25,'-1 V']]){
    await inputs.nth(1).fill(String(zl));await expect(result).toContainText(v);
  }
  await button(page,'播放').click();await button(page,'暂停').click();await button(page,'复位').click();
  await expect(inputs.nth(1)).toHaveValue('75');
  await draft.fill('把负载改成 25 Ω');await draft.press('Enter');
  await expect(result).toContainText('-1 V');
  await expect.poll(()=>turns[0]?.method_state?.zl).toBe(25);
  await draft.fill('把负载改成 3000 Ω');await draft.press('Enter');
  await expect(page.getByText('参数缺失或超出范围，仍使用上一次数值。')).toBeVisible();
  await expect(inputs.nth(1)).toHaveValue('25');
  expect(turns).toHaveLength(1);expect(errors).toEqual([]);
});

test('M40 M42 · 研究期间普通答复独立，停止后从原提纲和两条材料继续',async({page})=>{
  const {errors,conversation,turns}=await prepare(page);
  const plan=randomUUID(),topics=[{title:'核对极性',overview:'对照两份讲义'}],cancelled=[];
  const progress={scope:'course',stage:'核对材料',materials:['讲义甲','讲义乙'],
    tools:['first.invalid','second.invalid'].map(host=>({host,status:'成功'}))};
  const add=(role,run_id,text,data={})=>conversation.messages.push({id:randomUUID(),role,run_id,text,data});
  const finish=(state,text)=>{
    const run=conversation.research_run.id;
    conversation.research_run=null;
    add('assistant',run,text,{research_from:plan,research_state:state,research_progress:progress,research_outline_items:topics});
  };
  conversation.messages.push({id:plan,role:'assistant',text:'提纲',data:{products:[{research_outline:{
    topic:'传输线',sub_topics:topics,progress:{scope:'course',stage:'提纲',tools:[]}}}]}});
  await page.route('**/api/agent/conversations/*/turns',r=>{
    const turn=r.request().postDataJSON();
    turns.push(turn);add('user',turn.id,turn.text);
    if(turn.config?.background_research){
      conversation.research_run={id:turn.id,background_research:true,state:'running',research_progress:progress};
      return r.fulfill({json:conversation.research_run});
    }
    add('assistant',turn.id,'普通问题的独立回答');
    return r.fulfill({json:{id:turn.id,state:'completed',answer:''}});
  });
  await page.route('**/api/agent/runs/*',r=>r.fulfill({json:conversation.research_run||{state:'completed'}}));
  await page.route('**/api/agent/runs/*/cancel',r=>{
    cancelled.push(r.request().url().split('/').at(-2));
    finish('cancelled','已核对第一段，第二段待核实');
    return r.fulfill({json:{accepted:true}});
  });
  await page.goto('/');
  await button(page,'开始研究').click();
  await expect(button(page,'停止研究')).toBeEnabled();
  await page.getByLabel('向阿蓝提问').fill('另问一句，驻波是什么？');
  await button(page,'发送').click();
  const answers=page.locator('article.chat-message--agent');
  await expect(answers.filter({hasText:'普通问题的独立回答'})).toHaveCount(1);
  expect(turns[0]).toMatchObject({research_from:plan,config:{background_research:true,research_scope:'course',confirmed_outline:topics}});
  expect(turns[1].capability).toBe('chat');
  expect(turns[1].id).not.toBe(turns[0].id);
  await page.reload();
  await button(page,'停止研究').click();
  const partial=answers.filter({hasText:'已核对第一段，第二段待核实'});
  await partial.locator('.research-progress summary').click();
  await expect(partial).toContainText('讲义甲、讲义乙');
  for(const item of progress.tools)await expect(partial).toContainText(item.host+' · 成功');
  expect(cancelled).toEqual([turns[0].id]);
  await page.reload();
  const supplement='第二段沿用讲义乙的方向';
  await page.getByLabel('补充研究材料与要求').fill(supplement);
  await button(page,'按原提纲继续研究').click();
  await expect(button(page,'停止研究')).toBeEnabled();
  expect(turns[2]).toMatchObject({research_from:plan,config:{background_research:true,confirmed_outline:topics,
    research_scope:'course',research_resume:turns[0].id,research_supplement:supplement}});
  expect(turns[2].id).not.toBe(turns[0].id);
  finish('completed','已按补充条件核对第二段');
  await expect(button(page,'停止研究')).toHaveCount(0,{timeout:8000});
  await page.reload();
  for(const answer of ['普通问题的独立回答','已核对第一段，第二段待核实','已按补充条件核对第二段'])
    await expect(answers.filter({hasText:answer})).toHaveCount(1);
  expect(turns).toHaveLength(3);
  expect(errors).toEqual([]);
});


test('M37 M38 M39 M41 M44 M45 · 提纲未确认、材料范围和报告试算',async({page})=>{
  const {errors,conversation,turns}=await prepare(page);
  const id=randomUUID(),run=randomUUID();
  const progress={scope:'course',materials:['课件第 18 页'],stage:'检索',effort:'high',tools:[{name:'web_fetch',status:'失败',host:'study.test'}]};
  conversation.messages.push({id,role:'assistant',run_id:run,text:'提纲',data:{products:[{research_outline:{
    topic:'传输线',sub_topics:[{title:'方向'}],progress}}]}},
    {id:randomUUID(),role:'assistant',run_id:randomUUID(),text:'报告',data:{research_from:id,research_progress:progress,
     research_state:'completed',products:[{research_report:{}}]}});
  await page.route('**/api/agent/conversations/*/messages/*/report',r=>r.fulfill({json:{title:'验证',markdown:'Z0=50 Ω，负载 75 Ω，入射电压 +3 V。',references:[]}}));
  await page.goto('/');
  await expect(page.getByLabel('检索范围')).toHaveValue('course');
  await button(page,'调整范围').click();await page.getByLabel('研究方向 1').fill('极性');
  expect(turns).toHaveLength(0);
  await page.getByText('打开完整报告').click();
  await button(page,'用报告参数开波形').click();await expect(page.locator('.wm-result')).toContainText('+0.6 V');
  await button(page,'返回报告').click();await button(page,'调整研究范围').click();await button(page,'取消').click();
  await expect(page.locator('iframe[title="研究报告"]')).toBeVisible();
  await button(page,'返回对话').click();
  await button(page,'开始研究').click();await expect.poll(()=>turns.length).toBe(1);
  expect(turns[0].config.research_scope).toBe('course');expect(turns[0].config.confirmed_outline[0].title).toBe('极性');
  expect(errors).toEqual([]);
});


test('M47 M49 M50 M51 M52 M53 M55 M57 · 题型、手写、单题求助和末题回图',async({page})=>{
  const {errors}=await prepare(page);
  const topic='期末第九章，只考两道计算，15 分钟';
  let paper={id:randomUUID(),minutes:15,topic,revision:0,ends_at:Date.now()/1000+900,state:'active',
    questions:[{prompt:'勾选正项',points:2},{prompt:'特性阻抗 100 Ω，负载 50 Ω，入射电压 +3 V',points:6}],
    answers:['',''],question_data:[{id:'Q1',options:['1','2','−3'],multiple:true},{id:'Q2',options:[],multiple:false}]
      .map(q=>({...q,help:{},ink_revision:0,strokes:[]}))};
  let submitted=0;
  await page.route('**/api/workspace/exams',r=>r.fulfill({json:r.request().method()==='GET'?[]:paper}));
  await page.route('**/api/workspace/exams/*/draft',r=>{
    const b=r.request().postDataJSON();
    expect(b.revision).toBe(paper.revision);
    paper={...paper,answers:b.answers,revision:b.revision+1};
    return r.fulfill({json:paper});
  });
  await page.route('**/api/workspace/exams/*/questions/*/*',async r=>{
    const b=r.request().postDataJSON(),url=r.request().url(),q=paper.question_data[1];
    expect(url).toContain('/questions/Q2/');
    if(url.endsWith('/help')){
      expect(b.kind).toBe('hint');q.help.hint='注意分子次序';
    }else{
      expect(b.revision).toBe(0);
      expect(b.strokes[0].length).toBeGreaterThan(2);
      await new Promise(resolve=>setTimeout(resolve,240));
      q.ink_revision=1;q.strokes=b.strokes;
    }
    await r.fulfill({json:q});
  });
  await page.route('**/api/workspace/exams/*/submit',r=>{
    submitted++;
    expect(paper.answers[0]).toBe('A、B');
    expect(paper.question_data[1].strokes).toHaveLength(1);
    return r.fulfill({json:{...paper,state:'graded',result:{total:2,max_points:8,next_step:'核对符号',
      items:[{points:2,max_points:2,feedback:'正确',criteria:[]},
        {points:0,max_points:6,feedback:'手写待核',assisted:true,pending:true,explanation:'反射电压为 −1 V',
          criteria:[{description:'分子次序',points:3,earned:false}]}]}}});
  });
  await page.goto('/');
  await page.getByLabel('向阿蓝提问').fill(topic);
  await page.getByLabel('学习方法',{exact:true}).selectOption('exam');
  await expect(page.getByLabel('考什么',{exact:true})).toHaveValue(topic);
  await expect(page.getByLabel('时长（分钟）')).toHaveValue('15');
  await expect(page.getByText('题量计划 · 2 题 · 计算 · 15 分钟')).toBeVisible();
  await button(page,'开始考试').click();
  await page.getByRole('checkbox',{name:'A · 1'}).check();
  await page.getByRole('checkbox',{name:'B · 2'}).check();
  await expect(button(page,'1 已答')).toBeVisible();
  await button(page,'2 未答').click();
  await button(page,'提示本题').last().click();
  await expect(page.getByText('提示 · 注意分子次序')).toBeVisible();
  await page.locator('#exam-q-1 summary').first().click();
  const svg=page.getByLabel('本题手写答题纸').last();
  await svg.scrollIntoViewIfNeeded();
  const rect=await svg.boundingBox();
  await page.mouse.move(rect.x+12,rect.y+20);
  await page.mouse.down();await page.mouse.move(rect.x+110,rect.y+75,{steps:7});await page.mouse.up();
  await expect(button(page,'交卷并批改')).toBeDisabled();
  await expect(button(page,'2 已答')).toBeVisible();
  await button(page,'交卷并批改').click();
  await expect(page.getByText('独立作答')).toBeVisible();
  await expect(page.getByText('受助完成 · 待复核，分数暂定')).toBeVisible();
  await page.getByText('用本题的波形验证').click();
  await expect(page.locator('.wm-result')).toContainText('-1 V');
  await button(page,'返回第 2 题').click();
  await expect(page.locator('.wm-result')).toBeHidden();
  expect(submitted).toBe(1);expect(errors).toEqual([]);
});

test('M62 M63 · 费曼只比较本人两轮，逐一核对来源，撤权后停在原讨论',async({page})=>{
  const {conversation,errors,turns}=await prepare(page);
  const session_id=randomUUID(),first='向左就表示负电压。',latest='纵轴是电压，传播方向看横轴。';
  const rows=[first,latest].map((text,i)=>({
    id:randomUUID(),role:'user',run_id:randomUUID(),text,data:{context:{
      method:'feynman',source:{asset_id:asset,page:i+1,name:file.name},
      method_state:{kind:'feynman',step:i+1,session_id}
    }}
  }));
  conversation.messages.push(rows[0],{id:randomUUID(),role:'assistant',text:'请分别看 100 Ω 和 25 Ω。',data:{}},rows[1]);
  const read=[];
  let revoked=false;
  await page.route('**/api/agent/conversations/*/messages/*/context',r=>{
    const id=new URL(r.request().url()).pathname.split('/').at(-2);read.push(id);
    const row=rows.find(m=>m.id===id);
    return r.fulfill({json:{messages:revoked?[]:[row]}});
  });
  await page.goto('/');
  await page.locator('.wm-reopen').filter({hasText:'第 2 轮'}).click();
  const summary=page.getByText('比较我的两次讲解');
  await summary.click();
  const panel=page.locator('.wm-compare');
  await expect(panel.locator('article p')).toHaveText([first,latest]);
  await expect(panel).not.toContainText('请分别看');
  for(const [i,row] of rows.entries()){
    await button(panel,'回看本轮依据').nth(i).click();
    await expect(reader(page).getByLabel('跳到页码')).toHaveValue(String(i+1));
    expect(read.at(-1)).toBe(row.id);
    await page.goBack();
    await expect(summary).toBeVisible();
    if(!await panel.isVisible())await summary.click();
    await expect(panel.locator('article p')).toHaveText([first,latest]);
  }
  revoked=true;
  await button(panel,'回看本轮依据').first().click();
  await expect(page.locator('.wm-teach [role=alert]')).toContainText('本轮依据暂时无法打开');
  await expect(panel.locator('article p')).toHaveText([first,latest]);
  expect(read).toEqual([rows[0].id,rows[1].id,rows[0].id]);
  expect(turns).toHaveLength(0);expect(errors).toEqual([]);
});

test('M14 M16 M17 M19 M29 · 轻度提示后改写和分层，不将旧批注覆盖到新稿',async({page})=>{
  const {errors}=await prepare(page);
  let started=0,release;
  const hold=new Promise(r=>release=r);
  await page.route('**/api/workbook/ask',async r=>{
    const b=r.request().postDataJSON();
    started++;
    if(started===1){
      expect(b.prompt).toContain('只给线索');expect(b.grade).toBeFalsy();
      expect(b.prompt).toContain('先问纵轴表示什么');
      return r.fulfill({json:{text:'纵轴表示什么？'}});
    }
    await hold;
    return r.fulfill({json:{text:JSON.stringify({status:'mistakes',summary:'核对符号',
      mistakes:[{region:1,wrong:'负号',reason:'负载大于特性阻抗',correct:'正号',solution:'验证符号'}]})}});
  });
  await page.goto('/workbook');
  const frame=page.frameLocator('iframe[title="阿蓝作业本"]');
  await frame.getByRole('button',{name:/新建作业/}).first().click();
  const paper=frame.locator('#right'),box=await paper.boundingBox();
  async function line(x){
    await page.mouse.move(box.x+x,box.y+155);await page.mouse.down();
    await page.mouse.move(box.x+x+90,box.y+180,{steps:6});await page.mouse.up();
  }
  await line(120);
  await frame.locator('#assignmentTitle').click();
  await frame.locator('#taskText').fill('反射脉冲，特性阻抗 50 Ω，负载 75 Ω，入射电压 3 V');
  await frame.locator('#submit').click();
  await paper.evaluate(()=>Assignment.select([[0,0],[.85,.56]],'box'));
  await expect(frame.locator('#range')).toContainText('选区');
  await frame.locator('#assignmentTitle').click();await frame.locator('#taskGuide').click();
  await expect(frame.getByText('纵轴表示什么？')).toBeVisible();
  const before=await paper.evaluate(()=>[book.id,page().id,page().strokes[0].id]);
  await frame.getByLabel('更多作业操作').selectOption('波形试算');
  const preview=page.getByAltText('本次作答选区');
  await expect(preview).toBeVisible();
  expect(await preview.evaluate(image=>{
    const canvas=document.createElement('canvas');canvas.width=image.naturalWidth;canvas.height=image.naturalHeight;
    const ctx=canvas.getContext('2d');ctx.drawImage(image,0,0);
    const rgba=ctx.getImageData(0,0,canvas.width,canvas.height).data;
    return rgba.some((value,i)=>i%4===0&&value<120);
  })).toBe(true);
  await expect(page.locator('.wm-result')).toContainText('+0.6 V');
  await button(page,'返回原稿').click();
  await expect(frame.locator('#range')).toContainText('选区');
  expect(await paper.evaluate(()=>[book.id,page().id,page().strokes[0].id])).toEqual(before);
  await expect(frame.getByText('纵轴表示什么？')).toBeVisible();
  await frame.locator('#bye').click();
  await frame.locator('#review').click();
  await expect.poll(()=>started).toBe(2);
  await frame.locator('#bye').click();
  await line(125);
  release();
  await expect.poll(()=>paper.evaluate(()=>page().help?.length)).toBe(2);
  expect(await paper.evaluate(()=>page().help[1].kind)).toBe('受助后检查');
  expect(await paper.evaluate(()=>page().help[1].text)).toContain('笔迹已改变');
  await expect(frame.locator('.correction-layer')).toHaveCount(0);
  await frame.locator('#assignmentTitle').click();await frame.locator('#reviewLayers').click();
  await expect(frame.locator('#layerAnswers details')).toHaveCount(2);
  await frame.locator('#layer-ai').uncheck();await expect(frame.locator('#layerAnswers')).toBeEmpty();
  await frame.locator('#close').click();
  await frame.locator('#undo').click();
  expect(await paper.evaluate(()=>page().strokes.length)).toBe(1);
  expect(errors).toEqual([]);
});


test('M43 · 报告段落仅打开已登记来源，返回保留阅读位置',async({page})=>{
  const {errors,conversation}=await prepare(page);
  const run=randomUUID();
  conversation.messages.push({id:randomUUID(),run_id:run,role:'user',text:'研究变化率',data:{}},
    {id:randomUUID(),run_id:run,role:'assistant',text:'完成',data:{products:[{research_report:{}}]}});
  const doc={title:'研究变化率',markdown:'## 结论\n\n'+('阅读材料\n\n'.repeat(30))+
    '请核对。【本课依据1】\n\n课堂原声【本课依据2】\n\n第 2 组实验记录【本课依据3】\n\n不存在的材料【本课依据9】\n\n'+'末尾\n\n'.repeat(20),
    references:[],private_materials:[
      {source:{asset_id:asset,page:2},label:'课件第 2 页',marker:'【本课依据1】'},
      {source:{recording_id:randomUUID(),segment:2},label:'课堂第 3 段',marker:'【本课依据2】'},
      {source:{asset_id:randomUUID(),page:1},label:'实验记录.xlsx',marker:'【本课依据3】'}]};
  await page.route('**/api/agent/conversations/*/messages/*/report',r=>r.fulfill({json:doc}));
  await page.goto('/');
  await page.getByText('打开完整报告').click();
  const frame=page.frameLocator('iframe[title="研究报告"]');
  await expect(frame.locator('.course-reference')).toHaveCount(3);
  const link=frame.getByText('查看 · 课件第 2 页');
  await link.scrollIntoViewIfNeeded();
  const pos=()=>link.evaluate(el=>el.ownerDocument.defaultView.scrollY);
  const before=await pos();expect(before).toBeGreaterThan(100);
  await link.click();
  await expect(reader(page).getByLabel('跳到页码')).toHaveValue('2');
  await button(page,'返回研究报告').click();
  await expect(link).toBeVisible();
  await expect.poll(pos).toBe(before);
  expect(errors).toEqual([]);
});


test('M13 · 12 份矢量旧稿和 1 份图稿逐本迁入，不覆盖原件',async({page})=>{
  const {errors}=await prepare(page);
  await page.goto('/');
  await page.evaluate(async asset=>{
    for(let i=1;i<=12;i++){
      localStorage.setItem('alan-ink:student:'+asset+':'+i,JSON.stringify([
        {tool:'pen',id:'p-'+i,color:'#12345670',width:.004,points:[[0,.12],[.45,.28]]},
        {tool:'arrow',id:'a-'+i,points:[[.1,.1],[.2,.2]]},
        {tool:'erase',id:1,points:[[.01,.25],[.03,.25]]}
      ]))
    }
    localStorage.setItem('alan-ink:other:'+asset+':1','[{"tool":"pen","points":[[0,0]]}]');
    localStorage.setItem('alan-ink:student:'+asset+':20','{');
    const cv=document.createElement('canvas');cv.width=300;cv.height=250;
    const ctx=cv.getContext('2d');ctx.fillStyle='#a02942';ctx.fillRect(0,0,240,180);
    await new Promise((resolve,reject)=>{
      const req=indexedDB.open('alan-handwriting',1);
      req.onupgradeneeded=()=>req.result.createObjectStore('originals',{keyPath:'key'}).createIndex('byOwner',['user','updated']);
      req.onerror=()=>reject(req.error);req.onsuccess=()=>{
        const tx=req.result.transaction('originals','readwrite');
        tx.objectStore('originals').put({key:'old-img',user:'student',image:cv.toDataURL(),asset,page:2,updated:Date.now()});
        tx.oncomplete=()=>{req.result.close();resolve(true)}
      }
    })
  },asset);
  await page.goto('/workbook');
  const f=page.frameLocator('iframe[title="阿蓝作业本"]');
  for(let i=0;i<13;i++){
    await f.getByText('导入旧稿 · 13').click();
    await f.locator('[data-old="'+i+'"]').click();
    const paper=f.locator('#right');
    await expect(paper).toBeVisible();
    if(i<12){
      const state=await paper.evaluate(()=>page().strokes);
      expect(state).toHaveLength(3);
      expect(state[0].color).toBe('#70123456');
      expect(state[0].points[1][0]).toBe(378);
      expect(state[1].tool).toBe('arrow');
      expect(state[2].width).toBeCloseTo(.026*840);
    }else{
      await expect.poll(()=>paper.evaluate(()=>right.canvas.getContext('2d').getImageData(20,20,1,1).data[0])).toBe(160);
      const r=await paper.boundingBox();
      await page.mouse.move(r.x+120,r.y+170);await page.mouse.down();
      await page.mouse.move(r.x+195,r.y+220,{steps:5});await page.mouse.up();
      expect(await paper.evaluate(()=>page().strokes.length)).toBe(1);
    }
    await f.locator('#books').click();
  }
  await expect(f.locator('[data-book]')).toHaveCount(13);
  await page.reload();
  await expect(f.locator('[data-book]')).toHaveCount(13);
  await f.getByText('导入旧稿 · 13').click();
  await f.locator('[data-old="12"]').click();
  await expect(f.locator('#right')).toBeVisible();
  expect(await f.locator('#right').evaluate(()=>page().strokes.length)).toBe(1);
  expect(errors).toEqual([]);
});


test('M03 · 空课表的两门课程跨浏览器存取，目录迟到和离线重开保留归属',async({page,browser,baseURL})=>{
  const courses=[{id:randomUUID(),name:'光学'},{id:randomUUID(),name:'电路'}],saved=[];
  const {errors}=await prepare(page);
  await page.route('**/api/classroom/courses',r=>r.fulfill({json:courses}));
  await page.route('**/api/workbook/books/*',r=>{
    saved.push(r.request().postDataJSON().book);
    return r.fulfill({json:{revision:1}});
  });
  await page.goto('/workbook');
  const shelf=page.frameLocator('iframe[title="阿蓝作业本"]');
  for(const [index,course] of courses.entries()){
    await shelf.locator('#taskCourse').selectOption(course.id);
    await shelf.locator('[data-sh=new]').click();
    await expect(shelf.locator('#right')).toBeVisible();
    await expect(shelf.locator('#emptyBook')).toHaveCount(0);
    await expect(shelf.locator('#save span')).toHaveText('已同步');
    expect(saved[index].courseId).toBe(course.id);
    await shelf.locator('#books').click();
  }
  const second=await browser.newContext({baseURL});
  let release;
  const pending=new Promise(resolve=>{release=resolve});
  try{
    const other=await second.newPage();
    const checked=await prepare(other);
    let offline=false;
    await other.route('**/api/classroom/courses',async r=>{
      await pending;
      return offline?r.abort():r.fulfill({json:courses});
    });
    await other.route('**/api/workbook/books',r=>r.fulfill({json:saved.map(({id})=>({id,revision:1}))}));
    await other.route('**/api/workbook/books/*',r=>{
      const book=saved.find(row=>r.request().url().endsWith('/'+row.id));
      return r.fulfill({json:{book,revision:1}});
    });
    await other.goto('/workbook');
    const f=other.frameLocator('iframe[title="阿蓝作业本"]'),rows=f.locator('[data-book]');
    await expect(rows).toHaveCount(2);
    await expect(rows.first()).toHaveAttribute('data-book',saved[1].id);
    await rows.first().locator('[data-sh=edit]').click();
    await expect(f.locator('#shSubject')).toHaveValue(courses[1].id);
    await f.locator('#shWorkName').fill('保留正在填写的名称');
    release();
    await expect(f.locator('#shSubject option:checked')).toHaveText('电路');
    await expect(f.locator('#shWorkName')).toHaveValue('保留正在填写的名称');
    await f.locator('#cancel').click();
    for(const [index,course] of courses.entries()){
      await f.locator('#taskCourse').selectOption(course.id);
      await expect(rows).toHaveCount(1);
      await expect(rows).toHaveAttribute('data-book',saved[index].id);
      await expect(rows).toContainText(course.name);
    }
    await rows.locator('.sh-open').click();
    await expect(f.locator('#assignmentTitle')).toBeVisible();
    offline=true;
    await other.reload();
    await f.locator('#assignmentTitle').click();
    await expect(f.locator('#assignCourse option:checked')).toHaveText('电路');
    await f.locator('#taskNo').fill('第二题');
    await f.locator('#submit').click();
    await f.locator('#books').click();
    await f.locator('#taskCourse').selectOption(courses[1].id);
    await expect(rows).toHaveAttribute('data-book',saved[1].id);
    expect([...errors,...checked.errors]).toEqual([]);
  }finally{
    release();
    await second.close();
  }
});


test('M01 M03 M08 M12 · 两本两页离线落笔，重开恢复圈选和断网期间的原笔',async({page})=>{
  const {errors}=await prepare(page);
  const saved=new Map();
  let offline=true;
  await page.route('**/api/classroom/courses',r=>r.fulfill({json:[{id:'a',name:'微波'},{id:'b',name:'光学'}]}));
  await page.route('**/api/workbook/books/*',r=>{
    if(offline)return r.abort();
    const req=r.request(),b=req.postDataJSON();
    saved.set(b.id,b.book);
    return r.fulfill({json:{revision:1}});
  });
  await page.goto('/workbook');
  const f=page.frameLocator('iframe[title="阿蓝作业本"]'),paper=f.locator('#right');
  const writeLine=async()=>{
    const r=await paper.boundingBox();
    await page.mouse.move(r.x+128,r.y+200);await page.mouse.down();
    await page.mouse.move(r.x+190,r.y+235,{steps:4});await page.mouse.up()
  };
  const ids=[];
  for(const course of ['a','b']){
    await f.getByRole('button',{name:/新建作业/}).first().click();
    await expect(f.locator('#right')).toBeVisible();
    await expect(f.locator('#emptyBook')).toHaveCount(0);
    await f.locator('#assignmentTitle').click();
    await f.locator('#assignCourse').selectOption(course);
    await f.locator('#submit').click();
    await writeLine();await f.locator('#add').click();await writeLine();
    await paper.evaluate(()=>Assignment.select([[.15,.1],[.72,.4]],'box'));
    ids.push(await paper.evaluate(()=>book.pages.map(p=>p.strokes[0].id)));
    await expect(f.locator('#save')).toContainText('已存本机');
    await f.locator('#books').click()
  }
  expect(new Set(ids.flat()).size).toBe(4);
  await expect(f.locator('[data-book]').first()).toContainText('光学');
  await page.reload();
  for(const [index,course] of ['a','b'].entries()){
    await f.locator('#taskCourse').selectOption(course);
    await expect(f.locator('[data-book]')).toHaveCount(1);
    await f.locator('[data-book] .sh-open').click();
    await expect(f.locator('#range')).toContainText('选区');
    expect(await paper.evaluate(()=>book.at)).toBe(1);
    expect(await paper.evaluate(()=>book.pages.map(p=>p.strokes[0].id))).toEqual(ids[index]);
    await f.locator('#range').click();await writeLine();
    await expect(f.locator('#save')).toContainText('已存本机');
    await f.locator('#books').click()
  }
  offline=false;
  await f.locator('body').evaluate(()=>window.dispatchEvent(new Event('online')));
  await expect.poll(()=>saved.size).toBe(2);
  for(const b of saved.values())expect(b.pages.map(p=>p.strokes.length)).toEqual([1,2]);
  expect(errors).toEqual([])
});

test('M04 M22 · 拍题与相册分别导入并保留刚填写的题号',async({page})=>{
  const {errors}=await prepare(page);
  await page.goto('/workbook');
  const f=page.frameLocator('iframe[title="阿蓝作业本"]');
  await f.getByRole('button',{name:/新建作业/}).first().click();
  const paper=f.locator('#right');
  for(const [i,action] of ['#taskPhoto','#taskLoad'].entries()){
    const name='title-'+i+'.png';
    const png=await page.evaluate(i=>{
      const cv=document.createElement('canvas');cv.width=320;cv.height=180;
      const ctx=cv.getContext('2d');ctx.fillStyle=i?'#405680':'#a12340';ctx.fillRect(0,0,320,180);
      return cv.toDataURL().split(',')[1]
    },i);
    await f.locator('#assignmentTitle').click();
    await f.locator('#taskNo').fill('第 '+(i+1)+' 题');
    const selection=page.waitForEvent('filechooser');
    await f.locator(action).click();
    const picker=await selection;
    expect(await picker.element().getAttribute('capture')).toBe(i?null:'environment');
    await picker.setFiles({name,mimeType:'image/png',buffer:Buffer.from(png,'base64')});
    await expect(f.locator('#assignmentTitle')).toContainText('第 '+(i+1)+' 题');
    await expect.poll(()=>paper.evaluate(()=>left.canvas.getContext('2d').getImageData(20,20,1,1).data[0])).toBe(i?64:161);
    const r=await paper.boundingBox();
    await page.mouse.move(r.x+124,r.y+180);await page.mouse.down();
    await page.mouse.move(r.x+190,r.y+226,{steps:5});await page.mouse.up();
    expect(await paper.evaluate(()=>page().strokes.length)).toBe(i+1)
  }
  await expect(f.locator('#assignmentTitle')).toContainText('有旧条件下的步骤');
  expect(errors).toEqual([]);
});

test('M32 M35 · 另存两道题的来源和不同相位并分别打开',async({page})=>{
  const {errors}=await prepare(page);
  const saves=[];
  await page.route('**/api/workspace/methods?*',r=>r.fulfill({json:{items:saves}}));
  await page.route('**/api/workspace/methods/waves',r=>{
    const entry=r.request().postDataJSON();saves.push(entry);return r.fulfill({json:entry})
  });
  await page.goto('/workbook');
  const f=page.frameLocator('iframe[title="阿蓝作业本"]');
  await f.getByRole('button',{name:/新建作业/}).first().click();
  for(const [i,phase] of [.23,.62].entries()){
    await f.locator('#assignmentTitle').click();
    await f.locator('#taskNo').fill('第 '+(i+1)+' 题');
    await f.locator('#taskText').fill('特性阻抗 50 Ω，负载 75 Ω，V⁺ 3 V');
    await f.locator('#taskPlot').click();
    await expect(page.locator('.wm-result')).toContainText('+0.6 V');
    await page.getByRole('slider',{name:'负载'}).fill(i?'25':'100');
    await page.getByRole('slider',{name:'传播进度'}).fill(String(phase));
    await button(page,'保存试算').click();
    await expect(page.getByRole('status').filter({hasText:'已保存到跟进'})).toBeVisible();
    expect(saves[i].state.phase).toBeCloseTo(phase,3);
    expect(saves[i].state.origin).toContain('第 '+(i+1)+' 题');
    if(!i){
      await button(page,'返回原稿').click();
      await f.locator('#assignmentTitle').click();
      await f.locator('#taskCopy').click();
      await expect.poll(()=>f.locator('#right').evaluate(()=>!!book.derivedFrom&&!AlanHub.switching)).toBe(true)
    }
  }
  for(const [i,saved] of saves.entries()){
    await page.getByLabel('打开试算',{exact:true}).selectOption(saved.id);
    await expect(page.locator('.wm-result')).toContainText(i?'-1 V':'+1 V');
    await expect(page.getByRole('slider',{name:'传播进度'})).toHaveValue(String(saved.state.phase));
    await page.getByRole('slider',{name:'负载'}).fill('50');
    await button(page,'复位').click();
    await expect(page.locator('.wm-result')).toContainText(i?'-1 V':'+1 V')
  }
  await button(page,'返回原稿').click();
  expect(await f.locator('#right').evaluate(()=>book.assignment.question)).toContain('75 Ω');
  expect(errors).toEqual([])
});

test('M46 M47 M54 · 作业本进入模拟考试，混合题量及到时自动交卷',async({page})=>{
  const {errors}=await prepare(page);
  const topic='期末第九章，参考第 8 题，单选 2 题，三道计算';
  const exam={id:randomUUID(),state:'active',server_now:1000,ends_at:1001.5,topic,minutes:1,revision:0,
    questions:[{prompt:'简述反射系数。',points:4}],answers:['']};
  let submitted=0;
  await page.route('**/api/workspace/exams',route=>route.fulfill({json:route.request().method()==='GET'?[]:exam}));
  await page.route('**/api/workspace/exams/*/submit',route=>{
    submitted++;
    return route.fulfill({json:{...exam,state:'graded',result:{total:0,max_points:4,
      items:[{points:0,max_points:4,feedback:'本题到时未答',criteria:[]}],next_step:'试算验证'}}})
  });
  await page.goto('/workbook');
  await button(page,'模拟考试').click();
  await page.getByLabel('考什么').fill(topic);
  await expect(page.getByText(/5 题 · 单选 2 题、计算 3 题/)).toBeVisible();
  await expect(page.getByLabel('第 1 题答案')).toHaveCount(0);
  await page.getByLabel('考什么').fill('简答一道，反射系数');
  await page.getByLabel('时长（分钟）').fill('1');
  await button(page,'开始考试').click();
  await expect(page.getByLabel('第 1 题答案')).toBeVisible();
  await expect(page.getByText('本题到时未答')).toBeVisible({timeout:8000});
  await expect(page.getByLabel('第 1 题答案')).toHaveCount(0);
  expect(submitted).toBe(1);expect(errors).toEqual([])
});

for (const [width,height] of [[390,844],[834,1112],[1366,820]]) {
  test('M22 长题收起后题号和修改条件在缩放及滚动时保持可读 '+width,async({page})=>{
    await page.setViewportSize({width,height});
    const {errors}=await prepare(page);
    await page.goto('/workbook');
    const f=page.frameLocator('iframe[title="阿蓝作业本"]');
    await f.getByRole('button',{name:/新建作业/}).first().click();
    const header=f.locator('#assignmentTitle');
    await header.click();
    const question='原负载50 Ω，求反射。'.repeat(180);
    await f.locator('#taskNo').fill('第8题');
    await f.locator('#taskText').fill(question);
    await f.locator('#taskChange').fill('改为75 Ω');
    await f.locator('#submit').click();
    await expect(header).toHaveText('第8题 · 改为75 Ω');
    await header.click();
    await expect(f.locator('#taskText')).toHaveValue(question);
    await f.locator('#close').click();
    const measure=()=>header.evaluate(el=>{
      const r=el.getBoundingClientRect(),range=document.createRange();
      range.selectNodeContents(el);
      const visible=r.left>=0&&r.right<=innerWidth&&r.top>=0&&r.bottom<=innerHeight&&
        range.getBoundingClientRect().right<=r.right+1&&el.scrollWidth<=el.clientWidth+1&&
        document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)?.closest('button')===el;
      return {visible,y:r.top};
    });
    const start=await measure();
    expect(start.visible).toBe(true);
    for(const [ctrlKey,deltaY] of [[true,-550],[false,112]]){
      await f.locator('#right').evaluate((el,{ctrlKey,deltaY})=>{
        const r=el.getBoundingClientRect();
        el.dispatchEvent(new WheelEvent('wheel',{ctrlKey,deltaY,clientX:r.left+r.width/2,clientY:r.top+r.height/2,cancelable:true}));
      },{ctrlKey,deltaY});
    }
    await expect(header).toHaveText('第8题 · 改为75 Ω');
    expect(await measure()).toEqual(start);
    expect(errors).toEqual([]);
  });
}
