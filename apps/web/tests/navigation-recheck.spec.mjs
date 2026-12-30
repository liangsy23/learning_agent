// Real browser interactions. All /api requests stay inside this test's fixtures.
import {test,expect} from '@playwright/test';
import {readFileSync} from 'node:fs';
import {randomUUID} from 'node:crypto';

test.describe.configure({mode:'parallel'});

const button=(parent,name)=>parent.getByRole('button',{name,exact:true});
const nav=(page,name)=>button(page.getByRole('navigation',{name:'主导航'}),name);
const dialog=(page,name)=>page.getByRole('dialog',{name,exact:true});
const noteId=randomUUID(),recording=randomUUID(),asset=randomUUID(),cid=randomUUID(),course=randomUUID(),lesson=randomUUID();
const reader=page=>page.frameLocator('iframe[title="课件原页"]').getByLabel('跳到页码');
const file={id:asset,name:'微波讲义.pdf',course_id:course,size:3584};
const source={asset_id:asset,page:2,course_id:course,name:file.name};
const note={id:noteId,title:'课后笔记',revision:1,source:{course_id:course},
  content:Array.from({length:80},(_,i)=>'观察记录第 '+i+' 条').join('\n\n')};
const messages=Array.from({length:48},(_,i)=>({role:'assistant',text:'驻波实验消息第 '+i+' 条',id:randomUUID(),data:{}}));
const hits=messages.map((_,i)=>({title:'驻波资料第 '+i+' 条',snippet:file.name,source}));
const start=Math.floor(Date.now()/1000);

function silentWav(){
  const body=Buffer.alloc(44+32000*9);
  body.write('RIFF');body.writeUInt32LE(body.length-8,4);body.write('WAVEfmt ',8);
  body.writeUInt32LE(16,16);body.writeUInt16LE(1,20);body.writeUInt16LE(1,22);
  body.writeUInt32LE(16000,24);body.writeUInt32LE(32000,28);body.writeUInt16LE(2,32);
  body.writeUInt16LE(16,34);body.write('data',36);body.writeUInt32LE(body.length-44,40);
  return body;
}

async function prepare(page,{visual=false,recordingCount=1}={}){
  const errors=[],writes=[],audio=silentWav();
  page.on('pageerror',e=>errors.push(e.message));
  const conversation={id:cid,title:'学习对话',active_run:null,messages:visual?[
    {id:randomUUID(),role:'assistant',text:'负载电路',data:{products:[
      {visualization:{render_type:'svg',presentation:{title:'电路连线'}}}]}},
    {id:randomUUID(),role:'assistant',text:'改变阻抗',data:{products:[
      {visualization:{render_type:'html',presentation:{title:'负载试算'}}}]}}
  ]:messages};
  const terms=[{id:'autumn',name:'秋季学期',teaching_weeks:18,starts_on:null}];
  const recordings=Array.from({length:recordingCount},(_,i)=>({
    id:i===0?recording:randomUUID(),lesson_id:lesson,status:'ready',size:audio.length,received:audio.length,
    archived_starts:start-i*3600,evidence:[{segment:0,material_id:asset,page:2,topic:'驻波图'}],
    segments:[{text:'原声中的驻波实验第 '+(i+1)+' 次',start_ms:1500,end_ms:6000}]
  }));
  let reading=null;
  await page.route('**/api/**',route=>{
    const req=route.request(),url=new URL(req.url()),path=url.pathname.slice(5);
    const json=value=>route.fulfill({json:value});
    if(path==='me')return json({id:'student',name:'同学'});
    if(path==='agent/current'||path==='agent/conversations/'+cid)return json(conversation);
    if(path==='agent/conversations/'+cid+'/search')return json(messages);
    if(path.endsWith('/visualizations/0')){
      if(path.includes(conversation.messages[0].id))return route.fulfill({contentType:'image/svg+xml',
        body:'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 160 90"><path d="M0 45h50l10 12 10-24 10 24 10-24 10 12h60" fill="none" stroke="blue"/></svg>'});
      return route.fulfill({contentType:'text/html;charset=utf-8',body:'<output>75 Ω</output><input style="width:90%" type="range" step="25" min="25" max="100" value="75" oninput="document.querySelector(\'output\').textContent=value+\' Ω\'">'});
    }
    if(path==='agent/study-now')return json({muted:[]});
    if(path==='agent/assessment')return json(null);
    if(path==='files')return json([file]);
    if(path==='workspace/library-search')return json({matches:hits});
    if(path==='workspace/methods')return json({items:[]});
    if(path==='workspace/continuations')return json([{key:'q',kind:'question',title:'驻波疑问',reason:'回到第 2 页',status:'active',source}]);
    if(path==='workspace/reading-state'){
      if(req.method()==='PUT')reading=req.postDataJSON();
      return json(reading);
    }
    if(path==='workspace/notes')return json([note]);
    if(path==='workspace/notes/'+noteId)return json(note);
    if(path.startsWith('workspace/annotation'))return json({content:'',version:0});
    if(path.endsWith('/revision'))return json({revision:'9'.repeat(64)});
    if(path.endsWith('/pdf'))return route.fulfill({contentType:'application/pdf',body:readFileSync('tests/reader.pdf')});
    if(path==='classroom/courses')return json([{id:course,name:'微波技术',term_id:'autumn',term:'秋季学期'}]);
    if(path==='classroom/lessons')return json([{id:lesson,course_id:course,course:'微波技术',term:'秋季学期',starts:start,ends:start+4800}]);
    if(path==='classroom/recordings')return json(recordings);
    if(path.endsWith('/audio')){
      const range=req.headers().range?.match(/^bytes=(\d+)-(\d*)$/);
      const first=Number(range?.[1]||0),end=range?.[2]?Math.min(Number(range[2])+1,audio.length):audio.length;
      return route.fulfill({status:range?206:200,contentType:'audio/wav',body:audio.subarray(first,end),
        headers:{'accept-ranges':'bytes','content-length':String(end-first),
          ...(range?{'content-range':'bytes '+first+'-'+(end-1)+'/'+audio.length}:{})}});
    }
    if(req.method()==='PUT')writes.push([path,req.postDataJSON()]);
    if(path==='classroom/terms')return json(terms);
    if(path==='classroom/terms/autumn')return json(Object.assign(terms[0],req.postDataJSON()));
    if(path==='advice/settings')return json({android:false,quiet_from:23,quiet_to:7,daily_limit:3});
    if(path==='advice/recommendations'&&!url.search)return json([
      {id:'practice1',title:'驻波比复习',course:'微波技术',state:'available',reason:'再次练习'}]);
    return json([]);
  });
  return {errors,writes};
}

const top=locator=>locator.evaluate(el=>el.scrollTop);
async function middle(area,item){
  await item.evaluate(el=>el.scrollIntoView({block:'center'}));
  await expect(item).toBeInViewport();
  await expect.poll(()=>top(area)).toBeGreaterThan(350);
  return top(area);
}

async function rightEdge(page,panel){
  await expect(panel).toBeVisible();
  const box=await panel.boundingBox();
  expect(box.x+box.width).toBeCloseTo(page.viewportSize().width,0);
  expect(box.height).toBeGreaterThan(page.viewportSize().height*.9);
}

test('N05 最近打开保留笔记滚动和录音位置，不重复当前稿',async({page})=>{
  const {errors}=await prepare(page);
  await page.goto('/workspace?note='+noteId);
  const scroll=page.locator('.desktop-reader-content');
  const pos=await middle(scroll,scroll.getByText('观察记录第 35 条',{exact:true}));
  const recent=page.getByRole('navigation',{name:'最近打开'});
  await expect(recent.getByRole('button',{name:/课后笔记/})).toHaveCount(0);
  await button(page,'账号设置').click();
  await button(dialog(page,'同学'),'课堂录音').click();
  await button(dialog(page,'课堂录音'),'录音与转写').click();
  const player=page.locator('.workspace-audio audio');
  await expect.poll(()=>player.evaluate(el=>el.readyState)).toBeGreaterThan(0);
  await player.evaluate(el=>{el.currentTime=4.25});
  await expect.poll(()=>player.evaluate(el=>el.seeking)).toBe(false);
  expect(await player.evaluate(el=>el.currentTime)).toBeCloseTo(4.25,2);
  await nav(page,'作业本').click();
  const book=page.frameLocator('iframe[title="阿蓝作业本"]');
  await book.getByRole('button',{name:/新建作业/}).first().click();
  await expect(book.locator('#right')).toBeVisible();
  await expect(recent.getByRole('button')).toHaveText(['课堂原声',/课后笔记/]);
  await expect(button(page.getByRole('navigation',{name:'最近课程'}),'微波技术')).toBeVisible();
  await recent.getByRole('button',{name:/课后笔记/}).click();
  await expect.poll(()=>top(scroll)).toBeCloseTo(pos,0);
  await expect(recent.getByRole('button',{name:/课后笔记/})).toHaveCount(0);
  await button(recent,'课堂原声').click();
  await expect.poll(()=>player.evaluate(el=>el.currentTime)).toBeCloseTo(4.25,2);
  expect(await player.evaluate(el=>el.paused)).toBe(true);
  await expect(button(recent,'课堂原声')).toHaveCount(0);
  expect(errors).toEqual([]);
});

test('N18 N21 从长对话经账号进入录音和笔记，逐层返回列表、账号和原消息',async({page})=>{
  const {errors}=await prepare(page,{recordingCount:14});
  await page.goto('/');
  const log=page.locator('.chat-log');
  const message=log.getByText(messages[22].text,{exact:true});
  const pos=await middle(log,message);
  const menu=dialog(page,'同学'),list=dialog(page,'课堂录音');
  for(const name of ['课堂录音','我的笔记']){
    await button(page,'账号设置').click();
    await button(menu,name).click();
    if(name==='课堂录音'){
      await rightEdge(page,list);
      await list.getByPlaceholder('按课程或日期筛选录音').fill('微波');
      const recordingButton=button(list,'录音与转写').nth(7);
      const offset=await middle(list,recordingButton);
      await recordingButton.click();
      await expect(page.getByText('原声中的驻波实验第 8 次')).toBeVisible();
      await expect(button(page,'返回录音列表')).toBeVisible();
      await page.goBack();
      await expect(list).toBeVisible();
      await expect(list.getByPlaceholder('按课程或日期筛选录音')).toHaveValue('微波');
      await expect.poll(()=>top(list)).toBeCloseTo(offset,0);
      await expect(recordingButton).toBeInViewport();
    }else await expect(page.locator('.library-toolbar')).toBeVisible();
    await page.goBack();
    await expect(menu).toBeVisible();
    await page.goBack();
    await expect(menu).toBeHidden();
    await expect(message).toBeInViewport();
    await expect.poll(()=>top(log)).toBeCloseTo(pos,0);
  }
  expect(errors).toEqual([]);
});

test('N19 N21 跟进提醒与学期编辑贴边，课表点入后原路返回',async({page})=>{
  const {errors,writes}=await prepare(page);
  await page.goto('/advice');
  await button(page,'提醒设置').click();
  const settings=page.locator('.calm-settings-overlay');
  await rightEdge(page,settings);
  await settings.getByLabel('每日建议上限').fill('5');
  await button(settings,'保存设置').click();
  await expect.poll(()=>writes).toContainEqual(['advice/settings',expect.objectContaining({daily_limit:5})]);
  await button(settings,'关闭提醒设置').click();
  await nav(page,'学习').click();
  await button(page,'课表与课程管理').click();
  const week=dialog(page,'周课表');
  await rightEdge(page,week);
  await week.getByText('微波技术').click();
  await expect(week).toBeHidden();
  await page.goBack();
  await expect(week).toBeVisible();
  await button(week,'管理课程与课表').click();
  await button(page,'管理学期').click();
  await rightEdge(page,dialog(page,'管理学期'));
  await button(dialog(page,'管理学期'),'编辑').click();
  const term=dialog(page,'编辑学期');
  await rightEdge(page,term);
  await term.getByLabel('教学周数').fill('19');
  await button(term,'保存学期').click();
  await expect.poll(()=>writes).toContainEqual(['classroom/terms/autumn',expect.objectContaining({teaching_weeks:19})]);
  expect(errors).toEqual([]);
});

for(const width of [1366,320]){
  test('N20 方法选择及复习更多操作紧贴触发按钮 '+width,async({page})=>{
    const {errors}=await prepare(page);
    await page.setViewportSize({width,height:720});
    await page.goto('/');
    const method=page.getByLabel('学习方法',{exact:true});
    await method.selectOption('socratic');
    await expect(method).toHaveValue('socratic');
    await nav(page,'跟进').click();
    const trigger=button(page,'驻波比复习，更多操作');
    await trigger.click();
    const menu=dialog(page,'推荐操作');
    await expect(menu).toBeVisible();
    const a=await trigger.boundingBox(),b=await menu.boundingBox();
    expect(Math.min(Math.abs(a.y+a.height-b.y),Math.abs(a.y-b.y-b.height))).toBeLessThan(14);
    expect(b.x).toBeGreaterThanOrEqual(0);
    expect(b.x+b.width).toBeLessThanOrEqual(width);
    expect(b.y+b.height).toBeLessThanOrEqual(720);
    expect(Math.abs(a.x+a.width-b.x-b.width)).toBeLessThan(25);
    for(const text of ['安排提醒','忽略这条推荐','关闭']){
      const action=button(menu,text);
      await expect(action).toBeInViewport({ratio:1});
      expect((await action.boundingBox()).height).toBeGreaterThanOrEqual(40);
    }
    await button(menu,'安排提醒').click();
    await expect(menu.getByLabel('什么时候提醒')).toBeInViewport();
    await page.keyboard.press('Escape');
    await expect(menu).toBeHidden();
    await expect(trigger).toBeFocused();
    expect(errors).toEqual([]);
  });
}

test('N27 N28 从跟进或搜索进入同一页，点返回和浏览器后退均能复原长列表',async({page})=>{
  const {errors}=await prepare(page);
  await page.goto('/advice');
  const fromFollow=button(page,'打开课件');
  for(const ui of [true,false]){
    await fromFollow.click();
    await expect(reader(page)).toHaveValue('2');
    const back=button(page,'返回跟进');
    await expect(back).toBeVisible();
    if(ui)await back.click();else await page.goBack();
    await expect(fromFollow).toBeVisible();
  }
  await button(page,'搜索').click();
  const search=dialog(page,'搜索'),field=search.getByRole('searchbox');
  await field.fill('驻波');
  for(const kind of ['资料','对话']){
    const filter=button(search,kind);
    await filter.click();
    const item=search.locator('.alan-result').filter({hasText:kind==='资料'?hits[22].title:messages[22].text});
    const pos=await middle(search,item);
    for(const ui of [true,false]){
      await item.click();
      await expect(search).toBeHidden();
      if(kind==='资料')await expect(reader(page)).toHaveValue('2');
      else{
        const match=page.locator('.chat-search-match');
        await expect(match).toContainText(messages[22].text);
        await expect(match).toBeInViewport();
      }
      const back=button(page,'返回搜索结果');
      await expect(back).toBeVisible();
      if(ui)await back.click();else await page.goBack();
      await expect(field).toHaveValue('驻波');
      await expect(filter).toHaveAttribute('aria-pressed','true');
      await expect(item).toBeInViewport();
      await expect.poll(()=>top(search)).toBeCloseTo(pos,0);
    }
    await field.scrollIntoViewIfNeeded();
  }
  expect(errors).toEqual([]);
});

test('N29 阅读中先退附件、再退对话、最后退课件，未发草稿仍在',async({page})=>{
  const {errors}=await prepare(page);
  await page.goto('/advice');
  await button(page,'打开课件').click();
  await expect(reader(page)).toHaveValue('2');
  const ask=page.getByRole('button',{name:/问这一页/});
  const original=await page.locator('iframe[title="课件原页"]').elementHandle();
  await ask.click();
  const draft=page.getByLabel('向阿蓝提问');
  await draft.fill('稍后补充实验数据');
  await button(page,'添加').click();
  await expect(dialog(page,'添加')).toBeVisible();
  await page.goBack();
  await expect(dialog(page,'添加')).toBeHidden();
  await expect(draft).toBeVisible();
  await expect(draft).toHaveValue('稍后补充实验数据');
  await expect(reader(page)).toHaveValue('2');
  await page.goBack();
  await expect(draft).toBeHidden();
  await page.goForward();
  await expect(draft).toHaveValue('稍后补充实验数据');
  await expect(draft).toBeVisible();
  await button(page,'收起对话').click();
  await expect(draft).toBeHidden();
  await expect(reader(page)).toHaveValue('2');
  await expect(ask).toBeVisible();
  expect(await original.evaluate(el=>el.isConnected)).toBe(true);
  await page.goBack();
  await expect(button(page,'打开课件')).toBeVisible();
  expect(errors).toEqual([]);
});

test('N31 实际画线并关联原声及课件，两次浏览器后退恢复暂停的 3.75 秒和末笔',async({page})=>{
  const {errors}=await prepare(page);
  await page.goto('/workbook');
  const notebook=page.frameLocator('iframe[title="阿蓝作业本"]');
  await notebook.getByRole('button',{name:/新建作业/}).first().click();
  const canvas=notebook.locator('#right');
  await expect(canvas).toBeVisible();
  const box=await canvas.boundingBox();
  await page.mouse.move(box.x+150,box.y+180);
  await page.mouse.down();
  await page.mouse.move(box.x+260,box.y+270,{steps:16});
  await page.mouse.up();
  const lastStroke=()=>canvas.evaluate(()=>book.pages[book.at].strokes.at(-1));
  await expect.poll(lastStroke).toBeTruthy();
  const stroke=await lastStroke();
  await button(page.frameLocator('iframe.workspace-workbook'),'作业依据').click();
  await page.getByLabel('关联原件').selectOption(recording);
  await button(page,'关联到本作业').click();
  await page.getByLabel('关联原件').selectOption(asset);
  await page.getByLabel('课件页码').fill('2');
  await button(page,'关联到本作业').click();
  await expect(page.locator('.book-source')).toHaveCount(2);
  await page.locator('.book-source button').first().click();
  const player=page.locator('.workspace-audio audio');
  const time=()=>player.evaluate(el=>el.currentTime);
  await expect.poll(time).toBeGreaterThanOrEqual(1.5);
  await player.evaluate(el=>{el.pause();el.currentTime=3.75});
  await expect.poll(()=>player.evaluate(el=>el.seeking)).toBe(false);
  expect(await time()).toBeCloseTo(3.75,2);
  await page.getByRole('tab',{name:'课堂整理'}).click();
  await button(page,'打开课件').click();
  await expect(reader(page)).toHaveValue('2');
  await page.evaluate(()=>{
    window.resumedAudio=false;
    document.addEventListener('play',event=>{
      if(event.target instanceof HTMLAudioElement)window.resumedAudio=true;
    },true);
  });
  await page.goBack();
  await expect.poll(time).toBeCloseTo(3.75,2);
  expect(await player.evaluate(el=>el.paused)).toBe(true);
  await page.goBack();
  await expect(canvas).toBeVisible();
  expect(await page.evaluate(()=>window.resumedAudio)).toBe(false);
  expect(await lastStroke()).toEqual(stroke);
  expect(errors).toEqual([]);
});

test('M36 两条消息同屏辨认静态图和交互图，放大后能读路径并操作滑杆',async({page})=>{
  const {errors}=await prepare(page,{visual:true});
  await page.goto('/');
  const svg=button(page,'打开静态示意图'),html=button(page,'打开交互图');
  await expect(svg).toBeInViewport();
  await expect(html).toBeInViewport();
  await expect(svg).toContainText('打开静态示意图');
  await expect(html).toContainText('打开交互图');
  const thumb=page.locator('iframe[title="静态示意图预览"]');
  await expect(thumb.contentFrame().locator('path')).toBeVisible();
  await expect(page.frameLocator('iframe[title="交互图预览"]').getByRole('slider')).toBeVisible();
  await svg.click();
  const enlarged=page.locator('iframe[title="电路连线"]');
  await expect(enlarged.contentFrame().locator('path')).toBeVisible();
  expect((await enlarged.boundingBox()).width).toBeGreaterThan((await thumb.boundingBox()).width*3);
  await button(page.getByRole('dialog'),'关闭').click();
  await html.click();
  const interactive=page.frameLocator('iframe[title="负载试算"]');
  await expect(interactive.locator('output')).toHaveText('75 Ω');
  await interactive.getByRole('slider').press('Home');
  await expect(interactive.locator('output')).toHaveText('25 Ω');
  await button(page.getByRole('dialog'),'关闭').click();
  await expect(page.getByRole('dialog')).toBeHidden();
  expect(errors).toEqual([]);
});
