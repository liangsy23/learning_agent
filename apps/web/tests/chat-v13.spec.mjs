import {test,expect} from '@playwright/test';
import {randomUUID} from 'node:crypto';
import {readFileSync} from 'node:fs';

test.use({launchOptions:{executablePath:process.env.ALAN_CHROMIUM_PATH,
  args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream']}});

const button=(p,name)=>p.getByRole('button',{name,exact:true});
const file={id:randomUUID(),name:'TEM 波传输线.pdf',size:3100};
const reply=randomUUID();
async function chat(page, messages=[], stream=false){
  const cid=randomUUID(),id=randomUUID(),revision='8'.repeat(64),ref=randomUUID();
  const turns=[],acks=[],uploads=[],errors=[],conversation={id:cid,title:'消息',active_run:null,messages};
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/api/**',async route=>{
    const req=route.request(),path=new URL(req.url()).pathname.slice(5),json=value=>route.fulfill({json:value});
    if(path==='me')return json({id:'chat-qa',name:'学生'});
    if(path==='files'&&req.method()==='POST'){
      const q=new URL(req.url()).searchParams, name=q.get('name');
      uploads.push(name);
      if(name==='2.txt'&&uploads.filter(x=>x===name).length===1)return route.fulfill({status:503,json:{detail:'上传失败，请重试'}});
      return json({id:q.get('upload_id'),name,size:4});
    }
    if(path==='files')return json([file]);
    if(path==='agent/current'||path==='agent/conversations/'+cid)return json(conversation);
    if(path==='workspace/methods')return json({items:[]});
    if(path==='agent/study-now')return json({muted:[]});
    if(path==='agent/assessment'||path==='workspace/reading-state')return json(null);
    if(path.endsWith('/revision'))return json({revision});
    if(path.endsWith('/pdf'))return route.fulfill({contentType:'application/pdf',body:readFileSync('tests/reader.pdf')});
    if(path.endsWith('/interactive'))return route.fulfill({contentType:'text/html',body:`<button onclick="this.textContent='已选'">试调</button>
      <script>try{parent.document.body.dataset.leak='yes'}catch{};try{document.cookie='bad=1'}catch{};fetch('/api/account').then(()=>document.body.append('不应联网')).catch(()=>document.body.append('已隔离'));</script>`});
    if(path.endsWith('/turns')){
      const body=req.postDataJSON();turns.push(body);
      if(stream==='instant')return json({id:body.id,state:'queued',may_open:true,answer:''});
      if(stream)conversation.active_run={id:body.id,state:'running',answer:''};
      return json(conversation.active_run||{id:body.id,state:'completed',answer:''});
    }
    const turn=turns.at(-1);
    const snapshot={workspace_ref:ref,title:file.name,view_id:turn?.view_id,focus_epoch:turn?.focus_epoch,target:{kind:'material',id:file.id,page:2,revision}};
    if(stream==='instant'&&path==='agent/runs/'+turn?.id)
      return json({id:turn.id,state:'completed',answer:'已定位',workspace_action:{...snapshot,explicit:true,expected_focus_epoch:turn.focus_epoch,run_id:turn.id,action_id:id,op:'open_page'}});
    if(path.endsWith('/events')){
      conversation.active_run=null;
      const action={event:'workspace_action',data:{...snapshot,explicit:true,expected_focus_epoch:turn.focus_epoch,run_id:turn.id,action_id:id,op:'open_page'}};
      return route.fulfill({contentType:'application/x-ndjson',body:[action,action,{event:'snapshot',data:{id:turn.id,state:'completed'}}].map(e=>JSON.stringify(e)+'\n').join('')});
    }
    if(path.endsWith('/ack')){acks.push(req.postDataJSON());return json({})}
    if(path.startsWith('workspace/context-snapshots/'))return json(snapshot);
    if(path.startsWith('workspace/annotation'))return json({content:'',version:0});
    return json([]);
  });
  await page.goto('/');
  await expect(page.getByLabel('向阿蓝提问')).toBeVisible();
  return {turns,acks,uploads,errors,conversation};
}

test('对话横竖屏切换后仍在最新一轮，横屏使用学习方法时保留输入与发送',async({page})=>{
  const portrait={width:390,height:844},landscape={width:844,height:390};
  await page.setViewportSize(portrait);
  const {errors,turns}=await chat(page,Array.from({length:20},(_,i)=>({
    id:randomUUID(),role:'assistant',text:'第 '+i+' 轮。'+'先核对波形与参考方向。'.repeat(14),data:{},
  })));
  const log=page.locator('.chat-log');
  for(const size of [portrait,landscape,portrait,landscape]){
    await page.setViewportSize(size);
    await expect.poll(()=>log.evaluate(el=>el.scrollHeight-el.scrollTop-el.clientHeight)).toBeLessThan(5);
  }
  await log.hover();
  await page.mouse.wheel(0,-1400);
  await expect(button(page,'回到最新消息')).toBeVisible();
  const firstVisible=()=>log.evaluate(el=>[...el.querySelectorAll('article.chat-message')].findIndex(
    m=>m.getBoundingClientRect().bottom>el.getBoundingClientRect().top));
  const earlier=await firstVisible();
  expect(earlier).toBeGreaterThan(0);
  for(const size of [portrait,landscape]){
    await page.setViewportSize(size);
    await expect.poll(firstVisible).toBe(earlier);
  }
  await button(page,'回到最新消息').click();
  await expect.poll(()=>log.evaluate(el=>el.scrollHeight-el.scrollTop-el.clientHeight)).toBeLessThan(5);
  const method=page.getByLabel('学习方法',{exact:true});
  for(const value of ['feynman','research','visual']){
    await method.selectOption(value);
    await expect(button(page,'发送')).toBeInViewport({ratio:1});
    await expect(page.getByLabel('向阿蓝提问')).toBeInViewport({ratio:1});
  }
  await expect(page.locator('.wm-wave')).toHaveCount(0);
  await page.getByLabel('选择实验',{exact:true}).selectOption('wave');
  await expect(page.locator('.wm-wave')).toBeVisible();
  await expect(button(page,'发送')).toBeInViewport({ratio:1});
  await button(page,'添加').click();
  await expect(button(page,'添加图片或文件')).toBeInViewport({ratio:1});
  await button(page,'已有资料').click();
  await page.getByPlaceholder('按文件名查找').fill('无匹配名称');
  await expect(page.getByText(/没有匹配的资料/)).toBeVisible();
  expect(turns).toHaveLength(0);
  expect(errors).toEqual([]);
});

test('偏好、中文口述、已有资料和方法相互独立',async({page})=>{
  const {turns,errors}=await chat(page,[{id:reply,role:'assistant',text:'长回答'.repeat(250),data:{}}]);
  const field=page.getByLabel('向阿蓝提问');
  await field.fill('保留正文');
  await button(page,'引用').click();
  await page.getByLabel('学习方法',{exact:true}).selectOption('research');
  await page.getByLabel('AI 帮助程度').selectOption('只给提示');
  await page.getByLabel('思考投入').selectOption('high');
  await button(page,'添加').click();
  await expect(button(page,'研究')).toHaveCount(0);
  await expect(button(page,'深入解题')).toHaveCount(0);
  await button(page,'语音输入').click();
  await expect(button(page,'开始口述')).toBeVisible();
  await button(page,'取消').click();
  await button(page,'添加').click();
  await button(page,'已有资料').click();
  await page.getByRole('dialog').getByText(file.name).click();
  await button(page,'移除引用消息').click();
  await expect(field).toHaveValue('保留正文');
  await expect(page.getByLabel('学习方法',{exact:true})).toHaveValue('research');
  await page.getByLabel('学习方法',{exact:true}).selectOption('');
  await button(page,'发送').click();
  await expect.poll(()=>turns.length).toBe(1);
  expect(turns[0]).toMatchObject({attachment_ids:[file.id],help_level:'light',reasoning_effort:'high',text:'保留正文'});
  expect(turns[0].quoted_message_id).toBeUndefined();
  expect(errors).toEqual([]);
});

test('窄屏公式、八列表、第二段代码独立复制和 HTML 重开',async({page,context})=>{
  await page.setViewportSize({width:390,height:800});
  await context.grantPermissions(['clipboard-read','clipboard-write']);
  const rich='1. 在 $Z_{in}$ 中 $x>0$，由 $\\Gamma$ 和 $\\lambda$ 计算长传输线的反射变化，核对比例。\n\n$$\\frac{'+('x+1+'.repeat(55))+'1}{2}$$\n\n'+
    '|甲|乙|丙|丁|戊|己|庚|辛|\n|---|---|---|---|---|---|---|---|\n|一|二|三|四|五|六|七|八|\n\n```txt\nfirst\n```\n\n```js\nconst b=2;\nconsole.log(b);\n```';
  const {errors}=await chat(page,[{id:reply,role:'assistant',text:rich,data:{files:[{id:randomUUID(),name:'Smith.html',size:100}]}}]);
  await expect(page.locator('.chat-markdown .katex-display')).toHaveCount(1);
  await expect(page.locator('.chat-table')).toHaveCount(1);
  const metrics=await page.evaluate(()=>['.chat-table','.chat-markdown .katex-display'].map(s=>{
    const node=document.querySelector(s);node.scrollLeft=10000;
    return [node.scrollLeft>0,node.clientWidth<=390,document.documentElement.scrollWidth<=390];
  }));
  expect(metrics).toEqual([[true,true,true],[true,true,true]]);
  await button(page,'复制代码').nth(1).click();
  await expect.poll(()=>page.evaluate(async()=>(await navigator.clipboard.readText()).replace(/\r\n/g,'\n'))).toBe('const b=2;\nconsole.log(b);');
  for(let i=0;i<2;i++){
    await button(page,'Smith.html').click();
    const frame=page.frameLocator('iframe[title="Smith.html"]');
    await button(frame,'试调').click();await expect(button(frame,'已选')).toBeVisible();
    await expect(frame.getByText('已隔离')).toBeVisible();
    expect(await page.evaluate(()=>document.body.dataset.leak)).toBeUndefined();
    const modal=page.getByRole('dialog',{name:'Smith.html'});
    await button(modal,'放大').click();
    await button(modal,'复位').click();
    await expect(button(frame,'试调')).toBeVisible();
    await button(modal,'返回').click();
    await expect(modal).toHaveCount(0);
    if(!i)await page.reload();
  }
  expect(errors).toEqual([]);
});

async function checkMixedBaseline(root) {
  const item=root.locator('li').filter({hasText:'上半平面'}).first()
  await expect(item).toHaveCount(1)
  const [width,height,diff,overflow]=await item.evaluate(async el=>{
    await document.fonts.ready
    const walker=document.createTreeWalker(el,NodeFilter.SHOW_TEXT)
    while(walker.nextNode()){
      const t=walker.currentNode,i=t.data.indexOf('上')
      if(i<0)continue
      const r=new Range();r.setStart(t,i);r.setEnd(t,i+1)
      const han=r.getBoundingClientRect(),eq=el.querySelector('.katex').getBoundingClientRect()
      return [han.width,han.height,Math.abs((han.top+han.bottom-eq.top-eq.bottom)*.5),el.scrollWidth-el.clientWidth]
    }
    throw Error('缺少中文正文')
  })
  expect(width).toBeGreaterThan(14)
  expect(height).toBeGreaterThan(14)
  expect(diff).toBeLessThan(5)
  expect(overflow).toBeLessThanOrEqual(1)
}

test('取回失败问题保护当前关联，移除后仅恢复原始参数和文件',async({page})=>{
  const note=randomUUID(), quoted=randomUUID();
  const messages=[
    {id:quoted,role:'assistant',text:'作为引用的上一段',data:{}},
    {id:randomUUID(),role:'user',text:'根据原笔记继续',data:{can_restore:true,context:{
      note_id:note,help_level:'light',reasoning_effort:'high',method:'research',research_scope:'course'}}},
    {id:randomUUID(),role:'user',text:'不使用当前笔记',data:{can_restore:true,files:[file],context:{
      help_level:'medium',quoted_message_id:quoted}}}
  ];
  const {turns,errors}=await chat(page,messages);
  const restore=button(page,'未完成 · 取回原问题');
  const field=page.getByLabel('向阿蓝提问');
  await restore.first().click();
  await expect(field).toHaveValue(messages[1].text);
  await expect(page.getByLabel('学习方法',{exact:true})).toHaveValue('research');
  await expect(page.getByLabel(/先核对提纲/)).toHaveValue('course');
  await expect(page.getByLabel('AI 帮助程度')).toHaveValue('只给提示');
  await expect(page.getByLabel('思考投入')).toHaveValue('high');
  await field.fill('');
  await restore.last().click();
  await expect(page.getByText(/已保留当前关联/)).toBeVisible();
  await expect(field).toHaveValue('');
  await expect(page.getByLabel('学习方法',{exact:true})).toHaveValue('research');
  await button(page,'移除当前关联').click();
  await restore.last().click();
  await expect(field).toHaveValue(messages[2].text);
  await expect(page.getByLabel('学习方法',{exact:true})).toHaveValue('');
  await expect(page.getByLabel('思考投入')).toHaveValue('auto');
  await expect(page.getByLabel('AI 帮助程度')).toHaveValue('补一步');
  await button(page,'发送').click();
  await expect.poll(()=>turns.length).toBe(1);
  expect(turns[0]).toMatchObject({text:messages[2].text,attachment_ids:[file.id],quoted_message_id:quoted,help_level:'medium'});
  for(const key of ['source','workspace_ref','note_id','method','reasoning_effort'])expect(turns[0][key]).toBeUndefined();
  expect(errors).toEqual([]);
});

test('旧研究问题未保存范围时取回默认只用本课材料',async({page})=>{
  const {turns,errors}=await chat(page,[{id:randomUUID(),role:'user',text:'继续研究这份材料',
    data:{can_restore:true,files:[file],context:{method:'research',reasoning_effort:'high'}}}]);
  await button(page,'未完成 · 取回原问题').click();
  await expect(page.getByLabel(/先核对提纲/)).toHaveValue('course');
  await button(page,'发送').click();
  await expect.poll(()=>turns.length).toBe(1);
  expect(turns[0]).toMatchObject({engine:'deeptutor',capability:'deep_research',method:'research',reasoning_effort:'high',
    config:{research_scope:'course'},attachment_ids:[file.id]});
  expect(errors).toEqual([]);
});

test('长矩阵仅在公式内部滚动，历史重开仍能滑至末列',async({page})=>{
  await page.setViewportSize({width:390,height:800});
  const row=Array.from({length:8},(_,i)=>'Z_{in,'+i+'} + 100').join('&');
  const text='1. 上半平面 $x>0$ 为感性，下半平面为容性，由 $\\Gamma$ 和 $\\lambda$ 计算 $Z_{in}$。\n\n$$\\begin{bmatrix}'+row+'\\\\'+row+'\\end{bmatrix}$$';
  const {errors}=await chat(page,[{id:reply,role:'assistant',text,data:{}}]);
  for(let i=0;i<2;i++){
    if(i)await page.reload();
    const matrix=page.locator('.chat-markdown .katex-display');
    await expect(matrix).toBeVisible();
    await checkMixedBaseline(page)
    const checks=await matrix.evaluate(el=>{
      el.scrollLeft=el.scrollWidth;
      return [el.scrollLeft>0,el.scrollLeft+el.clientWidth>=el.scrollWidth-1,document.documentElement.scrollWidth<=390];
    });
    expect(checks).toEqual([true,true,true]);
  }
  expect(errors).toEqual([]);
});

test('练习选项含等号，求助带上当前选择及理由并显示两句提示',async({page})=>{
  const card={id:randomUUID(),kind:'quiz',source:{},product:{question:'x+1=2，求 x',options:['x=1','x=2','x=3']}};
  const {errors}=await chat(page,[{id:reply,role:'assistant',text:'在题卡上试一试',data:{activities:[card]}}]);
  const hint='先看 x+1=2 里两边有什么。对等式两边做什么相同运算可以去掉常数？';
  let sent;
  await page.route('**/api/workspace/activities/'+card.id+'/**',route=>{
    const draft=route.request().postDataJSON();
    if(route.request().url().endsWith('/help')){
      sent=draft;
      return route.fulfill({json:{...sent,text:hint,received:Date.now(),requested:Date.now()}});
    }
    card.draft={...draft,revision:(draft.revision||0)+1};
    return route.fulfill({json:card});
  });
  const panel=page.locator('.practice-card');
  await panel.getByText('x=2',{exact:true}).click();
  await button(panel,'＋ 写下思路').click();
  await panel.locator('textarea').fill('我先移项');
  await panel.getByText('需要帮助',{exact:true}).click();
  await button(panel,'按所选程度求助').click();
  await expect(panel).toContainText(hint);
  expect(sent).toMatchObject({level:'只给提示',choice:1,reason:'我先移项'});
  expect(errors).toEqual([]);
});

test('超限列明文件名，失败只重传一件',async({page})=>{
  const {turns,uploads}=await chat(page);
  await page.getByLabel('向阿蓝提问').fill('看看附件');
  await page.locator('.composer-card input[type=file][multiple]').setInputFiles(Array.from({length:6},(_,i)=>({name:(i+1)+'.txt',mimeType:'text/plain',buffer:Buffer.from('test')})));
  await expect(page.getByText(/未添加 6.txt/)).toBeVisible();
  await expect.poll(()=>uploads.length).toBe(5);
  await page.locator('.agent-attachment-list').getByRole('button',{name:'重试'}).click();
  await button(page,'发送').click();
  await expect.poll(()=>turns.length).toBe(1);
  expect(uploads.sort()).toEqual(['1.txt','2.txt','2.txt','3.txt','4.txt','5.txt']);
  expect(turns[0].attachment_ids.length).toBe(5);
  expect(turns[0].text).toBe('看看附件');
});

test('主对话打开课件，重复动作只回执一次并可返回',async({page})=>{
  const {turns,acks,errors}=await chat(page,[],true);
  await page.getByLabel('向阿蓝提问').fill('打开 TEM 波传输线 第2页');
  await button(page,'发送').click();
  await expect(page).toHaveURL(/page=2/);
  await expect.poll(()=>acks.length,{timeout:15000}).toBe(1);
  expect(acks[0]).toMatchObject({status:'applied',view_id:turns[0].view_id,revision:'8'.repeat(64)});
  await page.goBack();
  await expect(page.getByLabel('向阿蓝提问')).toBeVisible();
  expect(errors).toEqual([]);
});

test('窄屏阅读助手逐项解除引用、附件、方法和选区，回主对话继续原稿',async({page})=>{
  const {errors}=await chat(page,[
    {id:randomUUID(),role:'user',text:'原页问题',data:{context:{source:{asset_id:file.id,page:2}}}},
    {id:reply,role:'assistant',text:'先讨论这条公式。',data:{}}
  ]);
  const field=page.getByLabel('向阿蓝提问');
  await field.fill('保留这一段原稿');
  await page.locator('button.message-source').first().click();
  const pdf=page.frameLocator('iframe[title="课件原页"]');
  const phrase=pdf.locator('.page[data-page-number="2"] .textLayer span').filter({hasText:'Instantaneous'}).first();
  await phrase.evaluate(el=>{
    const selection=window.getSelection(),range=document.createRange();
    range.selectNodeContents(el);selection.removeAllRanges();selection.addRange(range);
  });
  await button(pdf,'问选段').click();
  await expect(field).toHaveValue('保留这一段原稿');
  await page.setViewportSize({width:390,height:820});
  await button(page,'引用').click();
  await button(page,'提问偏好').click();
  const method=page.getByLabel('学习方法',{exact:true});
  await method.selectOption('socratic');
  await button(page,'添加').click();
  await button(page,'已有资料').click();
  await page.getByRole('dialog',{name:'已有资料'}).getByText(file.name).click();
  await button(page,'移除引用消息').click();
  await expect(page.locator('.reader-chip-label')).toContainText('Instantaneous');
  await expect(method).toHaveValue('socratic');
  await button(page,'从消息移除 '+file.name).click();
  await expect(method).toHaveValue('socratic');
  await method.selectOption('');
  await expect(page.locator('.reader-chip-label')).toContainText('Instantaneous');
  await button(page,'移除当前关联').click();
  await expect(page.locator('.reader-chip-label')).toHaveCount(0);
  await expect(field).toHaveValue('保留这一段原稿');
  await button(page,'收起对话').click();
  await page.goBack();
  await expect(field).toBeVisible();
  await expect(field).toHaveValue('保留这一段原稿');
  expect(errors).toEqual([]);
});

test('对话原文超过六百字，点引文定位并回到问题',async({page})=>{
  const first='定位标记。'+('前面那段解释中的正负号需要结合参考方向，逐一核对。'.repeat(80));
  const {errors}=await chat(page,[{id:reply,role:'assistant',text:first,data:{}},
    ...Array.from({length:12},(_,i)=>({id:randomUUID(),role:'assistant',text:'中间一段解释'+i,data:{}})),
    {id:randomUUID(),role:'user',text:'为什么这里是负号？',data:{context:{quoted_message_id:reply}}}]);
  const log=page.locator('.chat-log');
  const link=page.locator('.message-source').filter({hasText:'定位标记'});
  await link.scrollIntoViewIfNeeded();
  const before=await log.evaluate(n=>n.scrollTop);
  expect(before).toBeGreaterThan(120);
  await link.click();
  await expect(page.locator('.chat-search-match')).toContainText(first);
  await expect.poll(()=>log.evaluate(n=>n.scrollTop)).toBeLessThan(before-100);
  await button(page,'返回原位置').click();
  await expect.poll(()=>log.evaluate(n=>n.scrollTop)).toBeCloseTo(before,0);
  await page.setViewportSize({width:390,height:844});
  await expect.poll(()=>log.evaluate(n=>n.scrollHeight-n.scrollTop-n.clientHeight)).toBeLessThan(5);
  expect(errors).toEqual([]);
});

test('语音输入经 PCM、转写校正和草稿合并，只发送一次普通问题',async({page})=>{
  const {turns,errors}=await chat(page);
  // Chromium supplies a simulated microphone to the real AudioWorklet.
  await page.evaluate(()=>{
    const realFetch=window.fetch.bind(window);
    window.fetch=(url,init)=>{
      if(url==='/api/agent/voice-transcript')window.pcmSize=init.body.size;
      return realFetch(url,init);
    };
  });
  await page.route('**/api/agent/voice-transcript',route=>{
    expect(route.request().headers()['content-type']).toBe('audio/pcm');
    return route.fulfill({json:{text:'这页反射戏数怎么求？'}});
  });
  const field=page.getByLabel('向阿蓝提问');
  await field.fill('补充问一下');
  await button(page,'添加').click();
  await button(page,'语音输入').click();
  await button(page,'开始口述').click();
  await expect(button(page,'我说完了')).toBeVisible();
  await page.waitForTimeout(1250);
  await button(page,'我说完了').click();
  const review=page.getByLabel('核对刚才说的话');
  await expect(review).toHaveValue('这页反射戏数怎么求？');
  expect(await page.evaluate(()=>window.pcmSize)).toBeGreaterThan(0);
  await review.fill('这页反射系数怎么求？');
  await button(page,'放入草稿').click();
  await expect(field).toHaveValue('补充问一下\n这页反射系数怎么求？');
  expect(turns).toHaveLength(0);
  await button(page,'发送').click();
  await expect.poll(()=>turns.length).toBe(1);
  expect(turns[0]).toMatchObject({text:'补充问一下\n这页反射系数怎么求？',capability:'chat'});
  expect(turns[0].config.speaking_practice).toBeUndefined();
  expect(errors).toEqual([]);
});

test('快速动作在首次刷新前完成仍能还原未确认目标',async({page})=>{
  const {turns,acks,errors}=await chat(page,[],'instant');
  await page.getByLabel('向阿蓝提问').fill('打开最近课件');
  await button(page,'发送').click();
  await expect(page).toHaveURL(/page=2/);
  await expect.poll(()=>acks.length,{timeout:15000}).toBe(1);
  expect(acks[0]).toMatchObject({status:'applied',view_id:turns[0].view_id,revision:'8'.repeat(64)});
  expect(errors).toEqual([]);
});

test('缺页可指定补读且保留原稿，撤权消息无原页入口',async({page})=>{
  const asked=randomUUID();
  const {turns,errors}=await chat(page,[
    {id:randomUUID(),role:'user',text:'旧问题',data:{context:{workspace_unavailable:true,workspace_ref:randomUUID()}}},
    {id:asked,role:'user',text:'全章内容',data:{files:[{...file,coverage:{count:120,missing:'30–47、120',included:'1–29、48–119',first:30}}]}},
  ]);
  const field=page.getByLabel('向阿蓝提问');
  await expect(page.getByText('引用的原件已不可用')).toBeVisible();
  await expect(page.locator('.message-source')).toHaveCount(0);
  await field.fill('要保留的正文');
  await page.getByText('核对第 30–47、120 页').click();
  await expect(page.getByText('已提供正文或页图的页码为',{exact:false})).toBeVisible();
  await page.getByLabel('补读页码').fill('120');
  await button(page,'补读这一页').click();
  await expect.poll(()=>turns.length).toBe(1);
  expect(turns[0]).toMatchObject({quoted_message_id:asked,attachment_ids:[file.id]});
  expect(turns[0].text).toContain('第 120 页');
  await expect(field).toHaveValue('要保留的正文');
  expect(errors).toEqual([]);
});

test('独立笔记消息回开同一篇，保存原回复不创建副本',async({page})=>{
  const id=randomUUID(), note={id,title:'笔记十三',content:'来源说明正文',revision:1,source:{}};
  const {errors}=await chat(page,[
    {id:randomUUID(),role:'user',text:'从笔记问一句',data:{context:{note_id:id}}},
    {id:reply,role:'assistant',text:'解释这条笔记。',data:{}}]);
  let saves=0;
  await page.route('**/api/workspace/notes/**',route=>route.fulfill({json:note}));
  await page.route('**/api/workspace/notes',route=>route.fulfill({json:[note]}));
  await page.route('**/api/agent/conversations/*/messages/*/collect',route=>{
    expect(route.request().url()).toContain('/messages/'+reply+'/collect');
    saves++;
    return route.fulfill({json:{...note,created:false}});
  });
  for(const command of ['查看笔记','存入笔记','存入笔记']){
    await button(page,command).click();
    await expect(page).toHaveURL(new RegExp('note='+id));
    await page.goBack();
    await expect(page.getByLabel('向阿蓝提问')).toBeVisible();
  }
  expect(saves).toBe(2);
  expect(errors).toEqual([]);
});

test('服务超时沿用原请求，忙碌拒绝后两个草稿都能切回，不显示底层错误',async({page})=>{
  const {errors}=await chat(page);
  const field=page.getByLabel('向阿蓝提问');
  const attempts=[];
  await page.route('**/api/agent/conversations/*/turns',route=>{
    attempts.push(route.request().postDataJSON());
    if(attempts.length===1)return route.fulfill({status:504,json:{detail:'连接超时 provider_error: https://hidden.invalid'}});
    return route.fulfill({status:409,json:{detail:'这段对话还有正在处理的事项，请继续或结束后再发送'}});
  });
  await field.fill('原问题');
  await button(page,'发送').click();
  await expect(page.getByRole('alert')).toContainText('请求未完成');
  await expect(page.locator('body')).not.toContainText('hidden.invalid');
  await field.fill('新草稿');
  await button(page,'核对并重试').click();
  await expect(page.getByRole('alert')).toContainText('正在处理的事项');
  expect(attempts).toHaveLength(2);
  expect(attempts[1]).toEqual(attempts[0]);
  await expect(field).toHaveValue('新草稿');
  await button(page,'切换草稿').click();
  await expect(field).toHaveValue('原问题');
  await button(page,'切换草稿').click();
  await expect(field).toHaveValue('新草稿');
  await button(page,'移除未发送的草稿').click();
  await expect(button(page,'切换草稿')).toHaveCount(0);
  expect(errors).toEqual([]);
});

test('纯题卡和文件回复均能复制、引用和收录到各自笔记',async({page,context})=>{
  await context.grantPermissions(['clipboard-read','clipboard-write']);
  const card={question_id:'one',prompt:'哪一个等式正确？',options:[{label:'A',body:'x=1'},{label:'B',body:'x=2'}]};
  const content=['哪一个等式正确？\nA. x=1\nB. x=2','Smith.html'];
  const ids=[randomUUID(),randomUUID()];
  const {errors}=await chat(page,[
    {id:ids[0],role:'assistant',text:'',data:{products:[{mastery_question:card}],action_text:content[0]}},
    {id:ids[1],role:'assistant',text:'',data:{files:[{id:randomUUID(),name:content[1],size:120}]}}
  ]);
  const notes=ids.map((id,i)=>({id:randomUUID(),title:'我的笔记'+i,content:content[i],revision:0,source:{}}));
  await page.route('**/api/workspace/notes/**',r=>r.fulfill({json:notes.find(n=>r.request().url().includes(n.id))}));
  await page.route('**/api/workspace/notes',r=>r.fulfill({json:notes}));
  await page.route('**/api/agent/conversations/*/messages/*/collect',r=>{
    const i=ids.findIndex(id=>r.request().url().includes(id));
    return r.fulfill({json:{...notes[i],created:false}});
  });
  for(const i of [0,1]){
    const actions=page.locator('.alan-actions').nth(i);
    await button(actions,'复制').click();
    await expect.poll(()=>page.evaluate(async()=>(await navigator.clipboard.readText()).replace(/\r\n/g,'\n'))).toBe(content[i]);
    await button(actions,'引用').click();
    await expect(page.locator('button.context-chip')).toContainText(content[i].split('\n')[0]);
    await button(page,'移除引用消息').click();
    await button(actions,'存入笔记').click();
    await expect(page).toHaveURL(new RegExp('note='+notes[i].id));
    await page.goBack();
    await expect(page.getByLabel('向阿蓝提问')).toBeVisible();
  }
  expect(errors).toEqual([]);
});

test('回复流中断后按游标重连，补充和停止沿用原轮并保留已有正文',async({page})=>{
  const {turns,errors,conversation}=await chat(page,[],true);
  const requests=[],cursors=[];
  let resume,stop;
  const replied=new Promise(resolve=>{resume=resolve});
  const cancelled=new Promise(resolve=>{stop=resolve});
  const first='第一步，先画出等效电路。',second=first+'已知电阻为 12 Ω。';
  await page.route('**/api/agent/runs/**',async route=>{
    const url=new URL(route.request().url()),action=url.pathname.split('/').at(-1);
    const id=turns[0].id;
    const result=(...events)=>route.fulfill({contentType:'application/x-ndjson',body:events.map(x=>JSON.stringify(x)+'\n').join('')});
    if(action===id)return route.fulfill({json:conversation.active_run});
    if(action==='events'){
      const cursor=Number(url.searchParams.get('after'));cursors.push(cursor);
      if(cursor===0){
        conversation.active_run.answer=first;
        return result({event:'answer',id:1,data:{text:first}});
      }
      if(cursor===1){
        const waiting={questions:[{id:'q1',prompt:'电阻是多少？'}]};
        conversation.active_run={id,state:'waiting_input',waiting,answer:''};
        return result({event:'answer',id:1,data:{text:'不应展示的旧分片'}},{event:'waiting',id:2,data:waiting});
      }
      if(cursor===2){
        await replied;
        return result({event:'command_ack',id:3,data:{kind:'reply',accepted:true}},
            {event:'answer',id:4,data:{text:second}});
      }
      await cancelled;
      return result({event:'terminal',id:5,data:{state:'cancelled',answer:second}});
    }
    requests.push({action,run:url.pathname.split('/').at(-2),body:route.request().postDataJSON()});
    if(action==='reply'){
      conversation.active_run={id,state:'running',answer:second};resume();
    }else if(action==='cancel'){
      conversation.active_run=null;
      conversation.messages=[{id:reply,run_id:id,role:'assistant',text:second,data:{}}];
      stop();
    }
    return route.fulfill({json:{accepted:true}});
  });
  await page.getByLabel('向阿蓝提问').fill('请推导电流');
  await button(page,'发送').click();
  await expect(page.locator('.chat-message--streaming')).toContainText(first);
  await page.getByLabel('电阻是多少？').fill('12 Ω');
  await button(page,'继续').click();
  await expect(page.locator('.chat-message--streaming')).toContainText(second);
  await button(page,'停止生成').click();
  await expect(page.locator('.chat-message--streaming')).toHaveCount(0);
  await expect(page.locator('.chat-message--agent')).toContainText(second);
  expect(turns).toHaveLength(1);
  expect(cursors.slice(0,2)).toEqual([0,1]);
  expect(requests.map(item=>[item.action,item.run])).toEqual([['reply',turns[0].id],['cancel',turns[0].id]]);
  expect(requests[0].body.answers).toEqual([{questionId:'q1',text:'12 Ω'}]);
  expect(errors).toEqual([]);
});

test('流式公式闭合后才显示，上翻不抢滚动并能回最新',async({page})=>{
  const {errors}=await chat(page,[],true);
  await page.evaluate(()=>{
    const request=window.fetch.bind(window);
    window.fetch=(url,init)=>{
      if(typeof url==='string' && url.includes('/events?follow=true')){
        let id=0;
        const stream=new ReadableStream({start(controller){
          window.emitAnswer=text=>controller.enqueue(new TextEncoder().encode(JSON.stringify({
            id:++id,event:'answer',data:{text}
          })+'\n'));
        }});
        return Promise.resolve(new Response(stream,{headers:{'Content-Type':'application/x-ndjson'}}));
      }
      return request(url,init);
    }
  });
  const text='- 上半平面 $x>0$ 为感性，下半平面为容性，由 $\\Gamma$ 和 $\\lambda$ 计算 $Z_{in}$。\n\n'+Array.from({length:43},(_,i)=>'第 '+(i+1)+' 步，保留符号。').join('\n\n');
  const log=page.locator('.chat-log');
  const live=page.locator('.chat-message--streaming');
  await page.getByLabel('向阿蓝提问').fill('请帮我推导');
  await button(page,'发送').click();
  await page.waitForFunction(()=>!!window.emitAnswer);
  await page.evaluate(t=>window.emitAnswer(t),text+'\n\n$$\\frac{X}{');
  await expect(live).toContainText('第 43 步');
  await checkMixedBaseline(live);
  await expect(live).not.toContainText('frac{X}');
  await expect.poll(()=>log.evaluate(n=>n.scrollTop)).toBeGreaterThan(100);
  await log.hover();
  await page.mouse.wheel(0,-400);
  await expect(button(page,'回到最新消息')).toBeVisible();
  const before=await log.evaluate(n=>n.scrollTop);
  await page.evaluate(t=>window.emitAnswer(t),text+'\n\n$$\\frac{X}{Y}$$\n\n推导完成。');
  await expect(live.locator('.katex-display')).toHaveCount(1);
  expect(await log.evaluate(n=>n.scrollTop)).toBeCloseTo(before,0);
  await button(page,'回到最新消息').click();
  await expect.poll(()=>log.evaluate(n=>n.scrollHeight-n.scrollTop-n.clientHeight)).toBeLessThan(3);
  expect(errors).toEqual([]);
});

test('回复只显示服务端给出的单个动作，失效材料与寒暄无多余按钮',async({page})=>{
  const {errors}=await chat(page,[
    {id:randomUUID(),role:'assistant',text:'你好',data:{}},
    {id:randomUUID(),role:'assistant',text:'旧资料已撤回',data:{context:{workspace_unavailable:true}}},
    {id:reply,role:'assistant',text:'可以打开刚才的文件。',data:{next_action:{source:{asset_id:randomUUID(),name:'graph.html'},label:'查看原图'}}}]);
  for(const name of ['复制','存入笔记','引用'])await expect(button(page,name)).toHaveCount(3);
  for(const [i,count] of [3,3,4].entries())await expect(page.locator('.alan-actions').nth(i).getByRole('button')).toHaveCount(count);
  await button(page,'查看原图').click();
  const frame=page.frameLocator('iframe[title="graph.html"]');
  await expect(button(frame,'试调')).toBeVisible();
  await button(page,'返回').click();
  expect(errors).toEqual([]);
});
