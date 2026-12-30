// Browser contracts only. Suggestions, classroom decisions and jobs are synthetic.
// No NLP, live account, scheduled execution or backend persistence is exercised here.
import {test,expect} from '@playwright/test';
import {readFileSync} from 'node:fs';
import {randomUUID} from 'node:crypto';

test.describe.configure({mode:'parallel'});
const button=(scope,name)=>scope.getByRole('button',{name,exact:true});
const nav=(page,name)=>button(page.getByRole('navigation',{name:'主导航'}),name);
const card=(page,title)=>page.locator('.fq-item').filter({has:page.getByRole('heading',{name:title,exact:true})});
const recording=randomUUID(),asset=randomUUID(),course=randomUUID(),lesson=randomUUID();
const file={id:asset,name:'微波实验记录.pdf',course_id:course,size:3584};
const origin={asset_id:asset,page:2,course_id:course,name:file.name};
const segments=[
  {text:'驻波比为什么会升高？',start_ms:5000,end_ms:12000},
  {text:'这是因为驻波比与阻抗失配程度相关。',start_ms:68000,end_ms:74000},
  {text:'实验报告改用本组实测记录，周五 18 点前交。',start_ms:79000,end_ms:87000},
  {text:'下一次还需要测温度吗？',start_ms:90000,end_ms:96000}
];
const sound=i=>({recording_id:recording,segment:i,start_ms:segments[i].start_ms});

function silentAudio(){
  const body=Buffer.alloc(44+8000*100);
  body.write('RIFF');body.writeUInt32LE(body.length-8,4);body.write('WAVEfmt ',8);
  body.writeUInt32LE(16,16);body.writeUInt16LE(1,20);body.writeUInt16LE(1,22);
  body.writeUInt32LE(8000,24);body.writeUInt32LE(8000,28);body.writeUInt16LE(1,32);
  body.writeUInt16LE(8,34);body.write('data',36);body.writeUInt32LE(body.length-44,40);
  return body.fill(128,44);
}

async function prepare(page,{items=[],handle}={}){
  const errors=[],writes=[],audio=silentAudio();
  const current={id:randomUUID(),title:'原对话',messages:[],active_run:null};
  const start=Math.floor(Date.now()/1000);
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/api/**',async route=>{
    const req=route.request(),url=new URL(req.url()),path=url.pathname.slice(5);
    const json=value=>route.fulfill({json:value});
    const body=req.postData()?req.postDataJSON():undefined;
    if(req.method()!=='GET')writes.push({path,body});
    if(handle){
      const result=handle(path,body,url.searchParams);
      if(result!==undefined)return json(result);
    }
    if(path==='me')return json({id:'student',name:'同学'});
    if(path==='agent/current'||path==='agent/conversations/'+current.id)return json(current);
    if(path==='agent/study-now')return json({muted:[]});
    if(path==='agent/assessment'||path==='workspace/reading-state')return json(null);
    if(path==='files')return json([file]);
    if(path==='workspace/methods')return json({items:[]});
    if(path==='workspace/continuations')return json(items);
    if(path.startsWith('workspace/continuations/')){
      const item=items.find(c=>path==='workspace/continuations/'+c.key);
      return json(Object.assign(item,{status:body.op}));
    }
    if(path==='workspace/notes'&&body)return json({...body,revision:1});
    if(path.startsWith('workspace/annotation'))return json({content:'',version:0});
    if(path.endsWith('/revision'))return json({revision:'9'.repeat(64)});
    if(path.endsWith('/pdf'))return route.fulfill({contentType:'application/pdf',body:readFileSync('tests/reader.pdf')});
    if(path==='classroom/terms')return json([{id:'autumn',name:'秋季学期',teaching_weeks:18,starts_on:null}]);
    if(path==='classroom/courses')return json([{id:course,name:'微波技术',term_id:'autumn',term:'秋季学期'}]);
    if(path==='classroom/lessons')return json([{id:lesson,course_id:course,course:'微波技术',term:'秋季学期',starts:start,ends:start+4800}]);
    if(path==='classroom/recordings')return json([{id:recording,lesson_id:lesson,status:'ready',size:audio.length,
      received:audio.length,archived_starts:start,segments,evidence:[{segment:2,material_id:asset,page:2,topic:'报告要求'}]}]);
    if(path==='classroom/recordings/'+recording+'/audio'){
      const range=req.headers().range?.match(/^bytes=(\d+)-(\d*)$/);
      const first=Number(range?.[1]||0),end=range?.[2]?Math.min(Number(range[2])+1,audio.length):audio.length;
      return route.fulfill({status:range?206:200,contentType:'audio/wav',body:audio.subarray(first,end),
        headers:{'accept-ranges':'bytes','content-length':String(end-first),
          ...(range?{'content-range':'bytes '+first+'-'+(end-1)+'/'+audio.length}:{})}});
    }
    return json([]);
  });
  return {errors,writes};
}

async function listen(page,article,index,action='回听原声'){
  await button(article,action).click();
  const player=page.locator('.workspace-audio audio');
  const from=segments[index].start_ms/1000;
  await expect(player).toBeAttached();
  await expect.poll(()=>player.evaluate(el=>el.currentTime)).toBeGreaterThanOrEqual(from);
  await expect.poll(()=>player.evaluate(el=>el.paused)).toBe(false);
  const playedAt=await player.evaluate(el=>{el.pause();return el.currentTime});
  expect(playedAt).toBeLessThan(from+3);
  await expect(page.locator('.desktop-transcript-row[aria-current="true"]')).toContainText(segments[index].text);
  await button(page,'返回跟进').click();
  await expect(article).toBeVisible();
}

test('N40 同一条已确认更正既有课件又有录音时，回听原声应到老师改题的第 79 秒',async({page})=>{
  const change={key:'change',kind:'change',status:'active',title:'实验报告 · 要求已确认',
    reason:'原要求「使用讲义示例」\n'+segments[2].text,source:{...sound(2),asset_id:asset,page:2,course_id:course}};
  const {errors}=await prepare(page,{items:[change]});
  await page.goto('/advice');
  const article=card(page,change.title);
  await expect(article).toContainText('原要求「使用讲义示例」');
  await expect(article).toContainText(segments[2].text);
  await listen(page,article,2);
  await button(article,'打开课件').click();
  await expect(page.frameLocator('iframe[title="课件原页"]').getByLabel('跳到页码')).toHaveValue('2');
  expect(new URL(page.url()).searchParams.get('asset')).toBe(asset);
  await button(page,'返回跟进').click();
  await expect(article).toBeVisible();
  expect(errors).toEqual([]);
});

test('N41 后一分钟有解释时回听解释、保存对应段落、忽略并撤销，缺解释时只回听原问题',async({page})=>{
  const related={key:'later',kind:'question',title:'疑问后有相关讲解',status:'active',source:sound(1),
    reason:segments[0].text+'\n可能相关 · '+segments[1].text};
  const pending={key:'pending',kind:'question',title:'回听标记的疑问',status:'active',source:sound(3),reason:segments[3].text};
  const {errors,writes}=await prepare(page,{items:[related,pending]});
  await page.goto('/advice');
  const article=card(page,segments[0].text),unanswered=card(page,segments[3].text);
  await expect(article).toContainText(segments[0].text);
  await expect(article).toContainText('可能相关的讲解'+segments[1].text);
  await listen(page,article,1);
  await button(article,'更多操作').click();
  await button(article,'存为笔记').click();
  await button(article,'更多操作').click();
  await expect(button(article,'已存入笔记')).toBeDisabled();
  expect(writes.filter(w=>w.path==='workspace/notes')).toMatchObject([{body:{
    title:segments[0].text,content:related.reason,source:{recording_id:recording,segment:1}
  }}]);
  await button(article,'忽略').click();
  await expect(article).toBeHidden();
  await expect(unanswered).toBeVisible();
  await button(page.locator('.follow-queue [role=status]'),'撤销').click();
  await expect(article).toBeVisible();
  expect(writes.filter(w=>w.path.startsWith('workspace/continuations/'))).toEqual([
    {path:'workspace/continuations/later',body:{op:'ignored'}},
    {path:'workspace/continuations/later',body:{op:'active'}}
  ]);
  await expect(unanswered).toContainText(segments[3].text);
  await expect(unanswered).not.toContainText(/可能相关|已解释|有相关讲解/);
  await listen(page,unanswered,3);
  expect(errors).toEqual([]);
});

test('N39 续读说明触发原因并打开原页，复习建议先查来源再启动对应练习',async({page})=>{
  const item={id:randomUUID(),kind:'reading',title:'接着看驻波实验',reason:'你上次读到实验记录的第 2 页。',
    minutes:5,course:'微波技术',course_id:course,action:'继续阅读',location:file.name+' · 第 2 页',
    source:origin,expires:Math.floor(Date.now()/1000)+3600};
  const recommendation={id:randomUUID(),title:'驻波比复习',reason:'上次练到这里时有一道题没做对，可以换个条件再试一下。',
    source:origin,course:item.course,state:'available',conversation_id:null};
  const practice=randomUUID(),start='advice/recommendations/'+recommendation.id+'/start';
  const question={question_id:randomUUID(),prompt:'阻抗完全匹配时驻波比是多少？',options:[{label:'A',body:'1'},{label:'B',body:'2'}]};
  const {errors,writes}=await prepare(page,{handle(path,body,query){
    if(path==='agent/study-now')return {item,muted:[],restricted:false};
    if(path==='agent/study-now/'+item.id)return body.action==='open'?{source:item.source}:{};
    if(path==='advice/recommendations'&&!query.has('history'))return [recommendation,
      {...recommendation,id:'speech',title:'回看课堂解释',source:sound(1)},
      {...recommendation,id:'missing',title:'原资料已删除',source:{...origin,unavailable:true}}];
    if(path===start)return {conversation_id:practice};
    if(path==='agent/conversations/'+practice)return {id:practice,title:recommendation.title,active_run:null,
      messages:[{role:'assistant',id:randomUUID(),text:'',data:{products:[{mastery_question:question}]}}]};
  }});
  await page.goto('/advice');
  const next=page.locator('.next-step');
  await expect(next).toContainText(item.course);
  await expect(next).toContainText(item.location);
  await expect(next).toContainText(item.reason);
  const checkSource=async()=>{
    await expect(page.frameLocator('iframe[title="课件原页"]').getByLabel('跳到页码')).toHaveValue('2');
    expect(new URL(page.url()).searchParams.get('asset')).toBe(asset);
    await button(page,'返回跟进').click();
  };
  await button(next,item.action).click();
  await checkSource();
  expect(writes.filter(w=>w.path==='agent/study-now/'+item.id&&w.body.action==='open')).toHaveLength(1);
  const recommendations=page.locator('.follow-recommendation');
  const review=recommendations.filter({hasText:recommendation.title});
  await expect(review).toContainText(recommendation.reason);
  await expect(review).toContainText(recommendation.course);
  await expect(button(recommendations.filter({hasText:'原资料已删除'}),'查看来源')).toHaveCount(0);
  await listen(page,recommendations.filter({hasText:'回看课堂解释'}),1,'查看来源');
  await button(review,'查看来源').click();
  await checkSource();
  expect(writes.filter(w=>w.path.endsWith('/start'))).toHaveLength(0);
  await review.locator('.follow-start').click();
  await expect(page.locator('.follow-practice')).toContainText(question.prompt);
  expect(writes.filter(w=>w.path===start)).toHaveLength(1);
  await button(page,'返回跟进').click();
  await expect(review).toBeVisible();
  expect(errors).toEqual([]);
});

test('N46 预览并确认委托，详情随轮询完成，跨页找本任务结果，缺失时不借用其他结果',async({page})=>{
  const cid=randomUUID(),title='实验报告整理',other='另一份作业的结果';
  const job={id:randomUUID(),title:'整理实验数据',text:'整理今天的驻波实验记录',enabled:true,
    conversation_id:cid,schedule:{run_at:new Date(Date.now()+60000).toISOString()},state:{last_status:'running'}};
  const intent={kind:'delegate',title:job.title,task:job.text,run_at:job.schedule.run_at,repeat_days:null,question:''};
  const sentence='一分钟后帮我整理今天的驻波实验记录',creation=randomUUID();
  const absent={...job,id:randomUUID(),title:'整理温度变化',state:{last_status:'success'}};
  const result=(id,text)=>({id:randomUUID(),text,role:'assistant',data:{kind:'scheduled_result',schedule_id:id,state:'success'}});
  const unrelated=result(randomUUID(),other),own=result(job.id,'本次驻波比为 1.6。');
  const latest=Array.from({length:59},(_,n)=>({id:randomUUID(),text:'无关对话 '+n,role:'user',data:{}})).concat(unrelated);
  const pages=[];
  let scheduled=false;
  const {errors,writes}=await prepare(page,{handle(path,body,query){
    if(path==='advice/schedule-intent/preview')return intent;
    if(path==='advice/schedule-intent/confirm')return {run:{id:creation,state:'queued'}};
    if(path==='agent/runs/'+creation){
      scheduled=true;
      return {id:creation,state:'completed'};
    }
    if(path==='agent/schedules')return scheduled?[job,absent]:[absent];
    if(path==='agent/conversations/'+cid){
      const before=query.get('before');pages.push(before);
      const older=before==='3';
      return {id:cid,title,active_run:null,messages:older?[own,result(unrelated.data.schedule_id,other)]:latest,before:older?null:3};
    }
  }});
  await page.goto('/advice');
  const row=page.locator('.agent-tasks .calm-task').filter({hasText:job.title});
  await button(page,'添加跟进').click();
  const input=page.getByLabel('一句话创建任务');
  await input.fill(sentence);
  await input.press('Enter');
  const preview=page.getByRole('dialog',{name:'交代一件事'});
  await expect(preview).toContainText('阿蓝到时执行');
  await expect(preview).toContainText(job.text);
  await expect(row).toHaveCount(0);
  expect(writes.filter(w=>w.path==='advice/schedule-intent/confirm')).toHaveLength(0);
  await button(preview,'确认安排').click();
  await expect(row).toContainText('正在处理');
  expect(writes.filter(w=>w.path.startsWith('advice/schedule-intent/'))).toMatchObject([
    {path:'advice/schedule-intent/preview',body:{text:sentence}},
    {path:'advice/schedule-intent/confirm',body:{...intent,id:expect.any(String)}}
  ]);
  await row.click();
  const detail=page.getByRole('dialog',{name:job.title});
  await expect(detail).toContainText('正在处理');
  job.state.last_status='success';
  await expect(row).toContainText('已运行，查看结果',{timeout:15000});
  await expect(detail).toContainText('已运行，查看结果');
  const dialog=page.getByRole('dialog',{name:title});
  await button(detail,'查看对话与结果').click();
  await expect(dialog).toContainText(own.text);
  await expect(dialog.locator('article')).toHaveCount(1);
  await expect(dialog).not.toContainText(other);
  await expect(dialog).not.toContainText('无关对话');
  await button(dialog,'返回跟进').click();
  await page.locator('.agent-tasks .calm-task').filter({hasText:absent.title}).click();
  await button(page,'查看对话与结果').click();
  await expect(dialog).toContainText('尚无执行结果');
  await expect(dialog.locator('article')).toHaveCount(0);
  expect(pages).toEqual([null,'3',null,'3']);
  await button(dialog,'返回跟进').click();
  await expect(row).toBeVisible();
  expect(errors).toEqual([]);
});

test('N46 每周委托的暂停、恢复均作用于原任务，刷新后状态与模拟服务一致',async({page})=>{
  const next=new Date(Date.now()+86400000).toISOString();
  const job={id:randomUUID(),title:'每周梳理实验课',text:'每周梳理课堂笔记',enabled:true,
    conversation_id:randomUUID(),schedule:{run_at:next,repeat_every_days:7},state:{last_status:'success',next_run_at:next}};
  const operation='agent/schedules/'+job.id+'/action',commands=[],finished=[];
  const {errors}=await prepare(page,{handle(path,body){
    if(path==='agent/schedules')return [job];
    if(path===operation){
      commands.push(body);
      return {id:body.id,state:'queued'};
    }
    const command=commands.find(c=>path==='agent/runs/'+c.id);
    if(command){
      finished.push(command.action);
      job.enabled=command.action==='resume';
      return {id:command.id,state:'completed'};
    }
  }});
  await page.goto('/advice');
  const row=page.locator('.agent-tasks .calm-task').filter({hasText:job.title});
  const dialog=page.getByRole('dialog',{name:job.title});
  await expect(row).toContainText('每周 · 下次');
  for(const [label,status] of [['暂停后续执行','已暂停'],['继续任务','每周 · 下次']]){
    await row.click();
    await button(dialog,label).click();
    await expect(dialog).toBeHidden();
    await expect(row).toContainText(status);
    await page.reload();
    await expect(row).toContainText(status);
  }
  expect(commands).toMatchObject(['pause','resume'].map(action=>({action,conversation_id:job.conversation_id})));
  expect(commands[0].id).not.toBe(commands[1].id);
  expect(finished).toEqual(['pause','resume']);
  expect(errors).toEqual([]);
});

test('N40 先核对缺本组数据，回听并回到原稿续写，补关联第 2 页后展示新核对记录',async({page})=>{
  const items=[],checks=[];
  const missing='老师要求周五 18 点前交，缺本组实测记录。';
  const resolved='已经补齐本组实测记录，报告按周五 18 点前的要求提交。';
  const {errors}=await prepare(page,{items,handle(path,body){
    if(path!=='workbook/ask')return;
    checks.push(body);
    const supplied=body.sources.some(s=>s.asset_id===asset&&s.page===2);
    const text=supplied?resolved:missing;
    items[1]={key:'check'+checks.length,kind:'check',status:'active',title:'实验报告 · 作业核对',reason:text,
      book:body.book_id,source:body.sources[0]};
    return {text};
  }});
  await page.goto('/workbook');
  const frame=page.frameLocator('iframe[title="阿蓝作业本"]');
  await frame.getByRole('button',{name:/新建作业/}).first().click();
  const paper=frame.locator('#right');
  const snapshot=()=>paper.evaluate(()=>({book:book.id,page:book.pages[book.at].id,ink:book.pages[book.at].strokes.map(s=>s.id)}));
  const write=async offset=>{
    await expect(paper).toBeVisible();
    const box=await paper.boundingBox();
    await page.mouse.move(box.x+125,box.y+180+offset);
    await page.mouse.down();
    await page.mouse.move(box.x+230,box.y+220+offset,{steps:12});
    await page.mouse.up();
  };
  await write(0);
  await expect.poll(async()=>(await snapshot()).ink.length).toBe(1);
  const original=await snapshot();
  expect(original.book).toBeTruthy();
  expect(original.page).toBeTruthy();
  expect(original.ink[0]).toBeTruthy();
  items.push({key:'revision',kind:'change',status:'active',title:'实验报告 · 要求已确认',
    reason:'原要求「使用讲义示例」\n'+segments[2].text,book:original.book,source:sound(2)});
  const dialog=page.getByRole('dialog',{name:'作业依据'});
  const check=card(page,'实验报告 · 作业核对');
  const change=card(page,'实验报告 · 要求已确认');
  for(const [id,text] of [[recording,missing],[asset,resolved]]){
    await button(page.frameLocator('iframe.workspace-workbook'),'作业依据').click();
    await dialog.getByLabel('关联原件').selectOption(id);
    if(id===recording)await dialog.getByLabel('老师的原话').selectOption('2');
    else await dialog.getByLabel('课件页码').fill('2');
    await button(dialog,'关联到本作业').click();
    await expect(dialog.locator('.book-source')).toHaveCount(id===recording?1:2);
    await button(dialog,'核对本次作业要求').click();
    await expect(dialog.getByText(text,{exact:true})).toBeVisible();
    await button(dialog,'关闭').click();
    await nav(page,'跟进').click();
    await expect(change).toContainText(segments[2].text);
    await check.locator('summary').click();
    await expect(check.getByText(text,{exact:true})).toBeVisible();
    if(id===recording){
      await listen(page,check,2);
      await button(change,'回到原稿').click();
      await expect(paper).toBeVisible();
      await expect.poll(snapshot).toEqual(original);
      await write(100);
      await expect.poll(async()=>(await snapshot()).ink.length).toBe(2);
    }else{
      await expect(check).not.toContainText(missing);
      await button(check,'回到原稿').click();
      await expect(paper).toBeVisible();
      const final=await snapshot();
      expect(final).toMatchObject({book:original.book,page:original.page});
      expect(final.ink).toHaveLength(2);
      expect(final.ink[0]).toBe(original.ink[0]);
    }
  }
  expect(checks).toMatchObject([
    {book_id:original.book,mode:'ask',sources:[sound(2)]},
    {book_id:original.book,mode:'ask',sources:[sound(2),{asset_id:asset,page:2}]}
  ]);
  expect(errors).toEqual([]);
});
