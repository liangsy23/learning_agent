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
    if(path==='workspace/continuations')return json([]);
    if(path==='workspace/library-search')return json({matches:[
        {title:'实验·03:01',snippet:'定位到原声',source:{recording_id:'audio',segment:2,start_ms:181000}},
        {title:'实验报告',snippet:'继续书写',source:{book_id:'booktest'}}]})
    if(path==='agent/schedules')return json([{id:'a',title:'每周实验',enabled:true,text:'整理',conversation_id:'result',schedule:{}}]);
    if(path==='agent/conversations/result')return json({title:'结果',id:'result',messages:[{id:'b',role:'assistant',text:'完成了本周记录',data:{}}]});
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

for (const width of [1366,860,390]) {
 test('导航、账号与跟进 '+width, async({page})=>{
   const {errors}=await prepare(page);
   await page.setViewportSize({width,height:820});
   await page.goto('/');
   const nav=page.locator('nav[aria-label="主导航"]:visible');
   await expect(nav).toHaveCount(1);
   await expect(nav.getByRole('button')).toHaveText(['对话','学习','作业本','跟进']);
   await expect(button(page,'对话选项')).toHaveCount(0);
   const account=button(page,'账号设置');
   await expect(account).toHaveCount(1);
   await account.click();
   const menu=page.locator('.desktop-dialog:visible').filter({hasText:'退出登录'});
   await expect(menu).toBeVisible();
   const box=await menu.boundingBox();
   if(width>700){expect(box.x).toBeLessThan(58);expect(box.y+box.height).toBeGreaterThan(650)}
   else expect(box.y).toBeLessThan(85);
   await page.keyboard.press('Escape');
   await nav.getByText('跟进').click();
   await expect(page.locator('.alan-sentence')).toHaveCount(0);
   await button(page,'添加跟进').click();
   await expect(page.getByPlaceholder(/明晚八点/)).toBeVisible();
   await button(page,'收起添加').click();
   await page.getByText('每周实验',{exact:true}).click();
   await button(page,'查看对话与结果').click();
   await expect(page.getByText('完成了本周记录')).toBeVisible();
   await button(page,'返回跟进').click();
   await expect(page.getByText('每周实验',{exact:true})).toBeVisible();
   await button(page,'搜索').click();
   await page.locator('.alan-search input').fill('实验');
   await expect(page.getByText(/定位到原声/)).toBeVisible();
   await button(page.locator('.alan-search'),'录音').click();
   await expect(page.getByText(/继续书写/)).toHaveCount(0);
   await button(page.locator('.alan-search'),'作业本').click();
   await expect(page.locator('.alan-result').filter({hasText:'实验报告'})).toBeVisible();
   await expect(page.getByText(/定位到原声/)).toHaveCount(0);
   expect(errors).toEqual([]);
 })
}

test('N03 N06 N15–18 N44 C44 C46 N47 · 折叠、快捷键、独立偏好、未发草稿、离线恢复',async({page,context})=>{
 const {errors}=await prepare(page)
 await page.goto('/')
 await expect(page.locator('.desktop-rail button').filter({hasText:/资料库|学习工具/})).toHaveCount(0)
 await button(page,'收起侧栏').click()
 await button(page,'账号设置').click()
 const menu=page.locator('.desktop-dialog:visible').filter({hasText:'退出登录'})
 await expect(menu).toBeVisible()
 expect((await menu.boundingBox()).x).toBeGreaterThan(800)
 const level=menu.getByLabel('帮助程度'),think=menu.getByLabel('思考投入')
 await level.selectOption('补一步')
 await think.selectOption('high')
 await expect(level).toHaveValue('补一步')
 await button(menu,'我的笔记').click()
 await expect(menu).toHaveCount(0)
 await page.goBack()
 await expect(menu).toBeVisible()
 await expect(think).toHaveValue('high')
 await page.keyboard.press('Escape')
 await page.keyboard.press('Control+\\')
 await expect(button(page,'收起侧栏')).toBeVisible()
 await page.keyboard.press('Control+k')
 await expect(page.locator('.alan-search input')).toBeVisible()
 await page.keyboard.press('Escape')
 const draft=page.locator('textarea:visible').last()
 await draft.fill('先放在这里，暂时不要发送。')
 const nav=page.locator('nav[aria-label="主导航"]:visible')
 await nav.getByText('跟进').click()
 await page.getByText('每周实验',{exact:true}).click()
 await button(page,'查看对话与结果').click()
 await expect(page.getByText('完成了本周记录')).toBeVisible()
 await button(page,'返回跟进').click()
 await nav.getByText('对话').click()
 await expect(draft).toHaveValue('先放在这里，暂时不要发送。')
 await context.setOffline(true)
 await expect(page.getByText(/离线中/)).toBeVisible()
 await context.setOffline(false)
 await expect(page.getByText(/离线中/)).toHaveCount(0)
 await expect(draft).toHaveValue('先放在这里，暂时不要发送。')
 await page.emulateMedia({reducedMotion:'reduce',colorScheme:'dark',forcedColors:'active'})
 await expect(button(page,'搜索')).toBeVisible()
 await expect(draft).toBeVisible()
 expect(errors).toEqual([])
})
test('N33 N34 N39–43 N45 N48–50 · 隔离服务器复练与重开',async({page,baseURL})=>{
 test.skip(!process.env.ALAN_NAV_ACCOUNT||!/^http:\/\/127\.0\.0\.1:5179$/.test(baseURL||''),'仅隔离账号')
 const [name,password]=readFileSync(process.env.ALAN_NAV_ACCOUNT,'utf8').trim().split(/\r?\n/)
 const login=await page.request.post('/api/login',{data:{name,password},headers:{'X-Learning-Client':'1'}})
 expect(login.status()).toBe(200)
 await page.goto('/')
 const nav=page.locator('nav[aria-label="主导航"]:visible')
 await nav.getByText('跟进').click()
 await expect(button(page,'回到考试')).toBeVisible()
 await button(page,'回到考试').click()
 await expect(page.locator('.workspace-exam')).toContainText('负载 75 Ω')
 await page.locator('.workspace-back:visible').click()
 await expect(button(page,'添加跟进')).toBeVisible()
 await expect(page.getByText('已安排',{exact:true})).toHaveCount(0)
 const check=page.locator('.fq-item').filter({hasText:'核对记录'})
 await expect(check).toHaveCount(1)
 if(await button(check,'撤销').count()){
    await page.locator('.follow-queue > details > summary').click()
    await button(check,'撤销').click()
 }
 for(const action of ['明天再看','完成','忽略']){
   if(action!=='完成')await button(check,'更多操作').click()
   await button(check,action).click()
   await expect(button(check,'忽略')).not.toBeVisible()
   await page.locator('.follow-queue [role=status] button').click()
   await expect(button(check,'完成')).toBeVisible()
   await expect(button(check,'更多操作')).toBeVisible()
 }
 const review=page.locator('.fq-item').filter({hasText:'微波实验 · 试两道变式'})
 await expect(review).toHaveCount(1)
 if(await review.locator('button').filter({hasText:'查看作答'}).count()===0){
   await review.getByRole('button',{name:/试两道新题|继续作答/}).click()
   await expect(button(review,'核对两题')).toBeDisabled()
   for(let i=0;i<2;i++){
     const group=review.locator('fieldset').nth(i)
     await group.getByRole('radio').first().check()
     await expect(button(review,'核对两题')).toBeDisabled()
     await group.getByRole('textbox').fill('比较电阻大小，第'+(i+1)+'题')
   }
   await button(review,'核对两题').click()
   await expect(review.getByText(/你的理由/)).toHaveCount(2)
   await page.reload()
   await nav.getByText('跟进').click()
 }
 const summary=page.locator('.follow-queue > details > summary')
 if(!await button(review,'查看作答').isVisible())await summary.click()
 await button(review,'查看作答').click()
 await expect(review.getByText(/你的理由/)).toHaveCount(2)
 await expect(button(review,'回到原稿')).toBeVisible()
 await button(review,'回到原稿').click()
 await expect.poll(async()=>page.frames().some(f=>f.url().includes('ink')) || await page.locator('iframe:visible').count()>0).toBeTruthy()
 const book=page.frameLocator('iframe:visible').first()
 await expect(book.locator('body')).toContainText('微波实验')
})

test('N36 · 回执只打开原提醒，失效时不选同名事项',async({page})=>{
 const {conversation}=await prepare(page)
 conversation.messages[0].data.reminders=[{goal_id:'second',title:'实验报告',delivery:'paused'},{goal_id:'missing',title:'实验报告',delivery:'waiting'}]
 await page.route('**/api/advice/goals?for_android=true',r=>r.fulfill({json:[{id:'first',title:'实验报告',paused:false},{id:'second',title:'实验报告',paused:true}]}))
 await page.goto('/')
 await page.locator('.chat-reminder button').first().click()
 const dialog=page.locator('.calm-sheet:visible')
 await expect(button(dialog,'继续提醒')).toBeVisible()
 await button(dialog,'关闭').click()
 await page.locator('nav[aria-label="主导航"]:visible').getByText('对话').click()
 await page.locator('.chat-reminder button').last().click()
 await expect(page.getByText('原事项已移除或不再可用。',{exact:false})).toBeVisible()
 await expect(dialog).toHaveCount(0)
})

test('N37 · 手机通知回执在列表及详情更新，取消移除不删除',async({page})=>{
  await prepare(page)
  const goal={id:'goal37',title:'课堂练习回执',delivery:'waiting',remind_at:1916134200,notify_at:1916137800}
  let removed=false
  await page.route('**/api/advice/goals?for_android=true',r=>r.fulfill({json:removed?[]:[goal]}))
  await page.route('**/api/advice/goals/goal37',r=>{
    expect(r.request().method()).toBe('DELETE')
    removed=true
    return r.fulfill({status:204})
  })
  await page.goto('/')
  await page.locator('nav[aria-label="主导航"]:visible').getByText('跟进').click()
  const row=page.locator('.calm-task').filter({hasText:goal.title})
  await expect(row).toContainText('已保存，等待手机同步')
  await expect(row).toContainText('安静时段结束后提醒')
  await row.click()
  const detail=page.getByRole('dialog',{name:goal.title})
  for(const [delivery,label] of [['blocked','手机通知未开启'],['approximate','系统可能延迟通知'],['exact','提醒时需联网'],['posted','安卓系统已发出通知']]){
    Object.assign(goal,{delivery,notify_at:delivery==='posted'?0:goal.remind_at})
    await page.evaluate(()=>document.dispatchEvent(new Event('visibilitychange')))
    await expect(row).toContainText(label)
    await expect(detail).toContainText(label)
    await expect(detail).not.toContainText('安静时段结束后提醒')
  }
  await button(detail,'结束跟进').click()
  await button(detail,'取消').click()
  expect(removed).toBe(false)
  await button(detail,'结束跟进').click()
  await button(detail,'确认删除').click()
  await expect(row).toHaveCount(0)
  expect(removed).toBe(true)
})

test('N35 N38 提交前预览、修改、暂停、恢复、完成和撤销',async({page})=>{
 await prepare(page)
 let goals=[],confirmed=[],previews=0
 await page.route('**/api/advice/**',async r=>{
  const req=r.request(),path=new URL(req.url()).pathname.split('/advice/')[1],json=value=>r.fulfill({json:value})
  if(path==='goals')return json(goals)
  if(path==='schedule-intent/preview'){
    previews++
    return json({kind:'remind',title:req.postDataJSON().text,run_at:'2030-09-20T11:30:00Z',task:'',repeat_days:null})
  }
  if(path==='schedule-intent/confirm'){
   confirmed.push(req.postDataJSON())
   goals=[{id:'one',title:confirmed[0].title,remind_at:1916134200,completed:false,paused:false}]
   return json({goal:goals[0]})
  }
  if(path==='goals/one'&&req.method()==='PATCH'){Object.assign(goals[0],req.postDataJSON());return json(goals[0])}
  return r.fallback()
 })
 await page.goto('/')
 await page.locator('nav[aria-label="主导航"]:visible').getByText('跟进').click()
 await button(page,'添加跟进').click()
 const input=page.getByLabel('一句话创建任务')
 await input.fill('明晚八点检查报告')
 await input.press('Enter')
 await expect(button(page,'确认安排')).toBeVisible()
 await expect(page.getByText(/提醒我 · .*2030/)).toBeVisible()
 expect(confirmed).toHaveLength(0)
 await page.keyboard.press('Escape')
 await expect(button(page,'确认安排')).toHaveCount(0)
 expect(confirmed).toHaveLength(0)
 await input.press('Enter')
 await button(page,'修改原话').click()
 await page.locator('[role=dialog] textarea').fill('明晚八点再检查实验报告')
 await button(page.getByRole('dialog'),'查看安排').click()
 await button(page,'确认安排').click()
 const card=page.locator('button.calm-task').filter({hasText:'再检查实验报告'})
 await expect(card).toBeVisible()
 expect(confirmed).toHaveLength(1)
 expect(previews).toBe(3)
 for(const [label,field,value] of [['暂停提醒','paused',true],['继续提醒','paused',false],['完成事项','completed',true],['撤销完成','completed',false]]){
   await card.click()
   await button(page,label).click()
   await expect(button(page,label)).toHaveCount(0)
   expect(goals[0][field]).toBe(value)
 }
})

test('N03 N04 N05 最近作业可回原页，学习和跟进不再重复工具',async({page})=>{
 const {errors}=await prepare(page)
 await page.setViewportSize({width:1366,height:820})
 await page.goto('/workbook')
 const book=page.frameLocator('iframe[title="阿蓝作业本"]')
 await book.getByRole('button',{name:/新建作业/}).first().click()
 await expect(book.locator('#right')).toBeVisible()
 const recent=page.getByRole('navigation',{name:'最近打开'})
 await expect(recent).toHaveCount(0)
 const nav=page.getByRole('navigation',{name:'主导航'})
 await button(nav,'学习').click()
 await expect(button(page,'课表与课程管理')).toBeVisible()
 await expect(page.getByText('手写批改',{exact:true})).toHaveCount(0)
 await expect(recent.getByRole('button').first()).toContainText('第 1 页')
 await button(nav,'跟进').click()
 await expect(page.locator('.remote-study,.ip-actions,.ink-return')).toHaveCount(0)
 await recent.getByRole('button').first().click()
 await expect(book.locator('#right')).toBeVisible()
 await expect(recent).toHaveCount(0)
 expect(errors).toEqual([])
})
test('N07 N08 N11 N12 N13 N23 N30 跨尺寸阅读、导航、搜索及焦点',async({page})=>{
 const {errors}=await prepare(page)
 await page.goto('/library')
 await expect(page.locator('.library-toolbar')).toBeVisible()
 await page.goto(host)
 const pdf=reader(page),number=pdf.getByLabel('跳到页码')
 const sheet=pdf.locator('.page[data-page-number="2"]')
 const settle=()=>number.evaluate(()=>new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(()=>ok())))))
 await expect(number).toHaveValue('2')
 const checkWidths=async selected=>{
   const screens=[[1366,812],[860,812],[390,812],[820,812],[1370,812]]
   if(selected)screens.splice(3,0,[390,560],[390,812],[844,390],[390,812])
   for(const [width,height] of screens){
    await page.setViewportSize({width,height})
    await settle()
    await expect(number,'width '+width).toHaveValue('2')
    await expect(sheet).toBeInViewport()
    await expect(page.getByRole('navigation',{name:'主导航'})).toHaveCount(width===390?0:1)
    if(width===820)await expect(page.locator('.desktop-brand img').first()).toBeVisible()
    if(selected)await expect(pdf.locator('#ink-ask')).toBeEnabled()
   }
 }
 await checkWidths(false)
 await button(pdf,'手写与圈选').click()
 await button(pdf,'框选').click()
 const canvas=sheet.locator('.ink-layer')
 await expect(canvas).toBeVisible()
 const rect=await canvas.boundingBox()
 await page.mouse.move(rect.x+rect.width*.20,rect.y+rect.height*.22)
 await page.mouse.down()
 await page.mouse.move(rect.x+rect.width*.51,rect.y+rect.height*.34,{steps:8})
 await page.mouse.up()
 await expect(pdf.locator('#ink-ask')).toBeEnabled()
 await checkWidths(true)
 await expect(canvas).toBeVisible()
 const crop=page.evaluate(()=>new Promise(resolve=>{
   const receive=({data})=>{
     if(data?.type!=='course-crop')return
     window.removeEventListener('message',receive)
     resolve({page:data.page,points:data.selection.points})
   }
   window.addEventListener('message',receive)
 }))
 await pdf.locator('#ink-ask').click()
 await expect(page.getByAltText('即将发送的课件与手写选区')).toBeVisible()
 const selection=await crop
 expect(selection.page).toBe(2)
 for(const [point,x,y] of [[selection.points[0],.20,.22],[selection.points.at(-1),.51,.34]]){
    expect(point[0]).toBeCloseTo(x,2)
    expect(point[1]).toBeCloseTo(y,2)
 }
 await button(page,'返回整页').click()
 const historySize=await page.evaluate(()=>history.length)
 for(const target of ['1','2','3','2','1','2','3','2','1','2']){
   await number.fill(target);await number.press('Enter')
   await expect(page).toHaveURL(new RegExp('page='+target))
 }
 await expect(pdf.locator('#ink-ask')).toBeDisabled()
 expect(await page.evaluate(()=>history.length)).toBe(historySize)
 await page.goBack()
 await expect(page.locator('.library-toolbar')).toBeVisible()
 await page.setViewportSize({width:390,height:812})
 await page.goto('/')
 for(const label of ['学习','跟进','作业本','对话']){
   const nav=page.locator('.desktop-mobile-nav')
   await button(nav,label).click()
   const search=button(page,'搜索')
   await expect(search).toBeVisible()
   const rect=await search.boundingBox()
   expect(Math.min(rect.width,rect.height)).toBeGreaterThanOrEqual(40)
   await search.focus()
   await page.keyboard.press('Enter')
   await expect(page.locator('.alan-search input')).toBeFocused()
   await page.keyboard.press('Escape')
   await expect(page.locator('.alan-search input')).toBeHidden()
   await expect(button(nav,label)).toHaveAttribute('aria-current','page')
 }
 expect(errors).toEqual([])
})
test('N14 保留旧入口、带活动与分享标识的路由',async({page})=>{
 const {errors}=await prepare(page)
 await page.goto('/courses')
 await expect(button(page,'课表与课程管理')).toBeVisible()
 await page.goto('/library')
 await expect(page.locator('.library-toolbar')).toBeVisible()
 await page.goto(host)
 await expect(reader(page).getByLabel('跳到页码')).toHaveValue('2')
 const id=randomUUID()
 await page.route('**/workspace/activities/'+id,r=>r.fulfill({json:{id,title:'旧版练习',kind:'outline',source:{asset_id:asset,page:2},content:'旧版练习',product:{text:'旧版练习',title:'旧版练习'},data:{}}}))
 const action=page.waitForRequest(req=>req.url().endsWith('/workspace/activities/'+id))
 await page.goto('/tools?activity='+id)
 await action
 await expect.poll(async()=>{if(errors.length)throw new Error(errors.join(' '));return page.locator('.desktop-tools-source').isVisible()}).toBe(true)
 await page.goto('/advice')
 await expect(button(page,'添加跟进')).toBeVisible()
 const grant=randomUUID()
 const report=page.waitForRequest(req=>req.url().endsWith('/shared-reports/'+grant))
 await page.route('**/shared-reports/*',r=>r.fulfill({status:403,json:{detail:'分享权限已撤回'}}))
 await page.goto('/?sharedReport='+grant)
 await report
 await expect(page.getByRole('link',{name:'返回阿蓝'})).toBeVisible()
 expect(errors).toEqual([])
})

test('N25 N26 N27 隔离账号按时间找原声及打开搜索命中的真实作业',async({page,baseURL})=>{
  test.skip(!process.env.ALAN_SEARCH_ACCOUNT||baseURL!=='http://127.0.0.1:5179','仅本机隔离账号')
  const [name,password]=readFileSync(process.env.ALAN_SEARCH_ACCOUNT,'utf8').trim().split(/\r?\n/)
  expect((await page.request.post('/api/login',{data:{name,password},headers:{'X-Learning-Client':'1'}})).ok()).toBe(true)
  await page.goto('/')
  await button(page,'搜索').click()
  const menu=page.locator('.alan-search'),q=menu.locator('input')
  await q.fill('分子')
  await button(menu,'录音').click()
  await menu.locator('.alan-result').filter({hasText:'反射系数的分子'}).first().click()
  const audio=page.locator('audio:visible').first()
  await expect(audio).toBeVisible()
  await expect.poll(()=>audio.evaluate(a=>a.currentTime)).toBeCloseTo(61.001,1)
  await audio.evaluate(a=>a.play())
  await expect.poll(()=>audio.evaluate(a=>a.currentTime)).toBeGreaterThan(61.2)
  await page.goBack()
  await expect(q).toHaveValue('分子')
  await q.fill('微波')
  await button(menu,'作业本').click()
  await menu.locator('.alan-result').getByText('微波实验',{exact:true}).click()
  const notebook=page.frameLocator('iframe[title="阿蓝作业本"]')
  await expect.poll(()=>notebook.locator('body').evaluate(()=>window.AlanHub&&!AlanHub.visible()&&book?.name)).toBe('微波实验')
  await page.goBack()
  await expect(q).toHaveValue('微波')
})

test('M09 M10 Web 与安卓在同一底稿上各写一笔',async({page,baseURL})=>{
  test.skip(!process.env.ALAN_CROSS_INK||!process.env.ALAN_SEARCH_ACCOUNT||baseURL!=='http://127.0.0.1:5179','仅本机跨端专用账号')
  test.setTimeout(210000)
  const [name,password]=readFileSync(process.env.ALAN_SEARCH_ACCOUNT,'utf8').trim().split(/\r?\n/)
  expect((await page.request.post('/api/login',{data:{name,password},headers:{'X-Learning-Client':'1'}})).ok()).toBe(true)
  await page.goto('/')
  await button(page,'搜索').click()
  await page.locator('.alan-search input').fill('微波')
  await page.locator('.alan-search .alan-result').getByText('微波实验',{exact:true}).click()
  const body=page.frameLocator('iframe[title="阿蓝作业本"]').locator('body')
  await expect.poll(()=>body.evaluate(()=>window.AlanHub&&!AlanHub.visible()&&book?.name)).toBe('微波实验')
  const id=await body.evaluate(()=>book.id)
  const cloud=async()=> (await (await page.request.get('/api/workbook/books/'+id)).json()).book.pages[0].strokes
  const insert=async key=>body.evaluate((_,key)=>{
    const p=book.pages[0]
    if(key==='probeweb') p.strokes=p.strokes.filter(s=>!['probeweb','probeandroid','probelate'].includes(s.id))
    p.strokes.push({id:key,color:'#315688',width:2,points:[[10,10,0.1],[30,40,0.6]],mark:false})
    save()
  },key)
  await insert('probeweb')
  const probes=async()=> (await cloud()).map(s=>s.id).filter(id=>id.startsWith('probe')).sort()
  await expect.poll(probes,{timeout:10000}).toEqual(['probeweb'])
  console.log('WEB_INK_READY')
  await expect.poll(probes,{timeout:160000,intervals:[1000]}).toEqual(['probeandroid','probeweb'])
  await insert('probelate')
  await expect.poll(probes,{timeout:12000}).toEqual(['probeandroid','probelate','probeweb'])
  await page.reload()
  const ink=await cloud()
  expect(ink.find(s=>s.id==='probeandroid').points).toEqual([[10,30,0.2],[80,90,0.7]])
  expect(ink.filter(s=>s.id.startsWith('probe')).map(s=>s.id)).toEqual(['probeweb','probeandroid','probelate'])
})

test('M09 M10 跨浏览器十页增量、异页合并及同笔冲突双稿',async({browser,baseURL})=>{
  test.skip(!process.env.ALAN_CROSS_INK||!process.env.ALAN_SEARCH_ACCOUNT||baseURL!=='http://127.0.0.1:5179','仅本机跨端专用账号')
  test.setTimeout(100000)
  const [name,password]=readFileSync(process.env.ALAN_SEARCH_ACCOUNT,'utf8').trim().split(/\r?\n/)
  const contexts=[]
  const open=async()=>{
    const ctx=await browser.newContext({baseURL})
    contexts.push(ctx)
    const page=await ctx.newPage()
    expect((await page.request.post('/api/login',{data:{name,password},headers:{'X-Learning-Client':'1'}})).ok()).toBe(true)
    await page.goto('/')
    await button(page,'搜索').click()
    await page.locator('.alan-search input').fill('微波')
    await page.locator('.alan-search .alan-result').getByText('微波实验',{exact:true}).click()
    const b=page.frameLocator('iframe[title="阿蓝作业本"]').locator('body')
    await expect.poll(()=>b.evaluate(()=>window.AlanHub&&!AlanHub.visible()&&book?.name)).toBe('微波实验')
    return {b,page}
  }
  try{
    const a=await open()
    const id=await a.b.evaluate(()=>book.id)
    const cloud=async(bookId=id)=>(await (await a.page.request.get('/api/workbook/books/'+bookId)).json()).book
    const pages=async()=> (await cloud()).pages
    await a.b.evaluate(()=>{
      const stroke=id=>({id,color:'#345678',width:3,points:[[1,2,0.5],[8,9,0.9]],mark:false})
      while(book.pages.length<10){book.at=book.pages.length;book.pages.push({id:crypto.randomUUID(),paper:'grid',strokes:[]});save()}
      book.at=9
      const p=book.pages[9]
      p.strokes=p.strokes.filter(s=>!s.id.startsWith('mtest')).concat([stroke('mtest1'),stroke('mtest2')])
      save()
    })
    // The retained second stroke may already exist from an earlier conflict test.
    await expect.poll(async()=> (await pages())[9]?.strokes
      .filter(s=>['mtest1','mtest2'].includes(s.id)).map(s=>[s.id,s.color]),{timeout:8000})
      .toEqual([['mtest1','#345678'],['mtest2','#345678']])
    const request=a.page.waitForRequest(r=>r.method()==='PATCH'&&r.url().endsWith('/workbook/books/'+id))
    await a.b.evaluate(()=>{const p=book.pages[9];p.strokes=p.strokes.filter(s=>s.id!=='mtest1');save()})
    const delta=(await request).postDataJSON()
    expect(delta.edits).toHaveLength(1)
    expect(delta.edits[0].remove).toEqual(['mtest1'])
    expect(delta.edits[0].put).toEqual([])
    expect(delta.book).toBeUndefined()
    await expect.poll(async()=> (await pages())[9].strokes.some(s=>s.id==='mtest1')).toBe(false)
    const c=await open()
    const add=(b,index)=>b.evaluate((_,index)=>{
      book.at=index;const p=book.pages[index]
      p.strokes=[...p.strokes,{id:crypto.randomUUID(),color:'#523413',width:2,points:[[12,30,0.5],[20,40,0.4]],mark:false}]
      save();return p.strokes.at(-1).id
    },index)
    const l=await add(a.b,2)
    await expect.poll(async()=> (await pages())[2].strokes.at(-1)?.id).toBe(l)
    const r=await add(c.b,7)
    await expect.poll(async()=> (await pages())[7].strokes.at(-1)?.id,{timeout:12000}).toBe(r)
    expect((await pages())[2].strokes.at(-1).id).toBe(l)
    const recolor=(b,color)=>b.evaluate((_,color)=>{book.at=9;book.pages[9].strokes.find(s=>s.id==='mtest2').color=color;save()},color)
    await recolor(c.b,'#237609')
    const color=async bookId=>(await cloud(bookId)).pages[9].strokes.find(s=>s.id==='mtest2').color
    await expect.poll(()=>color(id)).toBe('#237609')
    await recolor(a.b,'#987609')
    await expect.poll(()=>a.b.evaluate(()=>book.id),{timeout:10000}).not.toBe(id)
    const fork=await a.b.evaluate(()=>book.id)
    await expect.poll(()=>color(fork).catch(()=>null),{timeout:10000}).toBe('#987609')
    expect(await color(id)).toBe('#237609')
  }finally{for(const ctx of contexts)await ctx.close()}
})

test('N10 键盘遮住视口后四行输入、发送和底栏恢复',async({page})=>{
  await prepare(page)
  await page.setViewportSize({width:390,height:844})
  await page.goto('/')
  const nav=page.locator('.desktop-mobile-nav'), draft=page.locator('textarea:visible').last()
  await expect(nav).toBeVisible()
  await draft.fill('第一行\n第二行\n第三行\n为什么同一个系数为负')
  const viewport=async(height,top=0)=>page.evaluate(([height,top])=>{
    Object.defineProperty(visualViewport,'height',{value:height,configurable:true})
    Object.defineProperty(visualViewport,'offsetTop',{value:top,configurable:true})
    visualViewport.dispatchEvent(new Event('resize'))
  },[height,top])
  await viewport(476,18)
  await expect(nav).toBeHidden()
  const send=page.getByRole('button',{name:'发送',exact:true}).last()
  await expect(send).toBeVisible()
  for(const element of [draft,send]) {
    const box=await element.boundingBox()
    expect(box.y).toBeGreaterThanOrEqual(18)
    expect(box.y+box.height).toBeLessThanOrEqual(494)
  }
  await viewport(844)
  await expect(nav).toBeVisible()
  await expect(draft).toHaveValue(/第三行\n为什么同一个系数为负/)
})
