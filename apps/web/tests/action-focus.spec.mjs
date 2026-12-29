import {test,expect} from '@playwright/test';
import {readFileSync} from 'node:fs';
import {randomUUID} from 'node:crypto';

test.describe.configure({mode:'parallel'});
const button=(parent,name)=>parent.getByRole('button',{name,exact:true});
const nav=(page,name)=>button(page.getByRole('navigation',{name:'主导航'}),name);
const reader=page=>page.frameLocator('iframe[title="课件原页"]').getByLabel('跳到页码');
const manual=page=>button(page.locator('.chat-message--agent'),'第 2 页 · 查看原页');
const revision='d'.repeat(64);
const chat=randomUUID(),other=randomUUID(),ref=randomUUID(),actionId=randomUUID();
const file={id:randomUUID(),name:'课程实验.pdf',size:3584};

async function setup(page,{holdPdf=false}={}){
  const counts={resolution:0,pdf:0,streams:0,foreignStreams:0},acks=[],errors=[];
  const gate=Promise.withResolvers();
  const source={asset_id:file.id,page:2};
  const pending=new Set();
  let turn,snapshot;
  const original={id:chat,title:'课程讨论',messages:[],active_run:null};
  const separate={id:other,title:'另一门课',messages:[{id:randomUUID(),role:'assistant',text:'另一个对话的内容',data:{}}],active_run:null};

  async function attach(tab,foreign=false){
    tab.on('pageerror',e=>errors.push(e.message));
    await tab.route('**/api/**',async route=>{
      const req=route.request(),path=new URL(req.url()).pathname.slice(5);
      const json=value=>route.fulfill({json:value});
      if(path==='me')return json({name:'同学',id:'student'});
      if(path==='files')return json([file]);
      if(path==='workspace/methods')return json({items:[]});
      if(path==='agent/study-now')return json({muted:[]});
      if(path==='agent/assessment'||path==='workspace/reading-state')return json(null);
      if(path.startsWith('workspace/annotation'))return json({content:'',version:0});
      if(path.endsWith('/revision'))return json({revision});
      if(path==='agent/conversations')return json([original,separate]);
      if(path==='agent/conversations/'+other)return json(separate);
      if(path==='agent/current'||path==='agent/conversations/'+chat){
        if(req.postDataJSON()?.id===other)return json(separate);
        return json({...original,active_run:pending.has(tab)?{id:turn.id,state:'running',answer:''}:null});
      }
      if(path.endsWith('/turns')){
        turn=req.postDataJSON();
        snapshot={workspace_ref:ref,title:file.name,view_id:turn.view_id,focus_epoch:turn.focus_epoch,
          target:{kind:'material',id:file.id,page:2,revision}};
        original.messages=[
          {id:randomUUID(),role:'user',run_id:turn.id,text:turn.text,data:{}},
          {id:randomUUID(),role:'assistant',run_id:turn.id,text:'已定位到实验课件。',data:{
            context:{source,explicit:true,workspace_ref:ref,workspace:snapshot}}}];
        pending.add(tab);
        return json({id:turn.id,state:'running',answer:''});
      }
      if(path.endsWith('/events')){
        pending.delete(tab);
        if(foreign)counts.foreignStreams++;else counts.streams++;
        const data={run_id:turn.id,action_id:actionId,view_id:turn.view_id,expected_focus_epoch:turn.focus_epoch,
          workspace_ref:ref,target:snapshot.target,op:'open_page',explicit:true};
        // Same action under two distinct event cursors exercises action deduplication.
        const events=[{id:1,event:'workspace_action',data},{id:2,event:'workspace_action',data},
          {id:3,event:'snapshot',data:{id:turn.id,state:'completed'}}];
        return route.fulfill({contentType:'application/x-ndjson',body:events.map(e=>JSON.stringify(e)+'\n').join('')});
      }
      if(path==='workspace/context-snapshots/'+ref){
        counts.resolution++;
        if(!holdPdf&&!foreign)await gate.promise;
        return json(snapshot);
      }
      if(path.endsWith('/pdf')){
        counts.pdf++;
        if(holdPdf&&!foreign)await gate.promise;
        return route.fulfill({contentType:'application/pdf',body:readFileSync('tests/reader.pdf')});
      }
      if(path.endsWith('/ack')){
        acks.push({foreign,path,...req.postDataJSON()});
        return json({});
      }
      return json([]);
    });
    await tab.goto('/');
    await expect(tab.getByLabel('向阿蓝提问')).toBeVisible();
  }
  await attach(page);
  async function send(){
    await page.getByLabel('向阿蓝提问').fill('打开最近课件第 2 页');
    await button(page,'发送').click();
    await expect.poll(()=>holdPdf?counts.pdf:counts.resolution).toBe(1);
  }
  async function verify(status){
    await expect.poll(()=>acks.length).toBe(1);
    expect(acks[0]).toEqual({foreign:false,path:'agent/runs/'+turn.id+'/workspace-actions/'+actionId+'/ack',
      status,view_id:turn.view_id,revision});
    expect(errors).toEqual([]);
  }
  async function openManually(){
    const resolutions=counts.resolution;
    await manual(page).click();
    await expect(reader(page)).toHaveValue('2');
    expect(counts.resolution).toBe(resolutions+1);
    await verify('deferred');
  }
  return {send,attach,verify,acks,counts,openManually,release:gate.resolve,replay:tab=>pending.add(tab)};
}

test('C25 解析原页时离开对话，两窗口重放同一动作均不跳，原答可手动进入',async({page,browser,baseURL})=>{
  const state=await setup(page),side=await browser.newContext({baseURL});
  try{
    const second=await side.newPage();
    await state.attach(second,true);
    const windows=await Promise.all([page,second].map(async tab=>{
      const cdp=await tab.context().newCDPSession(tab);
      return (await cdp.send('Browser.getWindowForTarget')).windowId;
    }));
    expect(windows[0]).not.toBe(windows[1]);
    await page.bringToFront();
    await state.send();
    await nav(page,'学习').click();
    await expect(button(page,'课表与课程管理')).toBeVisible();
    state.replay(second);
    await second.reload();
    await expect.poll(()=>state.counts.foreignStreams).toBe(1);
    await expect(manual(second)).toBeVisible();
    state.release();
    await state.verify('deferred');
    await expect(button(page,'课表与课程管理')).toBeVisible();
    await expect(second).toHaveURL(baseURL+'/');
    expect(state.counts.resolution).toBe(1);
    expect(state.counts.pdf).toBe(0);
    state.replay(page);
    await nav(page,'对话').click();
    await expect.poll(()=>state.counts.streams).toBe(2);
    await expect(manual(page)).toBeVisible();
    await expect(page).toHaveURL(baseURL+'/');
    expect(state.counts.resolution).toBe(1);
    await state.openManually();
    await expect(second).toHaveURL(baseURL+'/');
  }finally{state.release();await side.close()}
});

for(const refocus of [false,true])test('C25 '+(refocus?'失焦后先切回原窗口':'仍可见但已失焦')+'，动作到达时不强跳，保留手动入口',async({page,context,baseURL})=>{
  const state=await setup(page);
  // Chromium Playwright forces every page to report focus unless explicitly disabled.
  const session=await context.newCDPSession(page);
  await session.send('Emulation.setFocusEmulationEnabled',{enabled:false});
  await page.bringToFront();
  await expect.poll(()=>page.evaluate(()=>document.hasFocus())).toBe(true);
  await state.send();
  const otherTab=await context.newPage();
  const otherSession=await context.newCDPSession(otherTab);
  await otherSession.send('Emulation.setFocusEmulationEnabled',{enabled:false});
  await otherTab.bringToFront();
  await expect.poll(()=>page.evaluate(()=>[document.visibilityState,document.hasFocus()])).toEqual(['visible',false]);
  if(refocus){
    await page.bringToFront();
    await expect.poll(()=>page.evaluate(()=>document.hasFocus())).toBe(true);
  }
  state.release();
  await state.verify('deferred');
  await page.bringToFront();
  await expect.poll(()=>page.evaluate(()=>document.hasFocus())).toBe(true);
  await expect(page).toHaveURL(baseURL+'/');
  expect(state.counts.pdf).toBe(0);
  await state.openManually();
});

test('C25 切换到另一个对话后不抢走当前页面，回原对话手动打开原答',async({page,baseURL})=>{
  const state=await setup(page);
  await state.send();
  const choose=async title=>{
    await button(page,'对话记录').click();
    await page.locator('.agent-history-row').getByRole('button',{name:new RegExp(title)}).click();
  };
  await choose('另一门课');
  await expect(page.getByText('另一个对话的内容')).toBeVisible();
  state.release();
  await state.verify('deferred');
  await expect(page).toHaveURL(baseURL+'/');
  await expect(page.getByText('另一个对话的内容')).toBeVisible();
  expect(state.counts.pdf).toBe(0);
  await choose('课程讨论');
  await state.openManually();
});

test('C25 延迟 PDF 数据，实际第 2 页就绪后只回执一次 applied',async({page})=>{
  const state=await setup(page,{holdPdf:true});
  await state.send();
  await expect(page).toHaveURL(/page=2/);
  expect(state.acks).toEqual([]);
  state.release();
  await expect(reader(page)).toHaveValue('2');
  await expect(page.frameLocator('iframe[title="课件原页"]').locator('.page[data-page-number="2"] .textLayer')).toContainText('Instantaneous');
  await state.verify('applied');
  expect(state.counts.resolution).toBe(1);
});
