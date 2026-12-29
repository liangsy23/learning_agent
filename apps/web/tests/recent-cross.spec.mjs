import {randomUUID} from 'node:crypto';
import {test, expect} from '@playwright/test';
import {readFileSync} from 'node:fs';

// This case pairs with ChatV13FlowTest.recentMaterialAndNoteAcrossClients.
// Requires the private chat fixture, its loopback worker and the debug emulator.
test('C23 C25 浏览器与安卓分开记最近课件和笔记，指令只在发起窗口执行',async({page,baseURL})=>{
  test.skip(!process.env.ALAN_RECENT_CROSS || baseURL!=='http://127.0.0.1:5179','仅本机双端验收');
  test.setTimeout(135000);
  const [name,password]=readFileSync(process.env.ALAN_RECENT_CROSS,'utf8').trim().split(/\r?\n/);
  expect(name.startsWith('qachat-')).toBe(true);
  const headers={'X-Learning-Client':'1'};
  const api=page.request;
  expect((await api.post('/api/login',{data:{name,password},headers})).ok()).toBe(true);
  const material=(await (await api.get('/api/files')).json()).find(row=>row.name==='lesson13.pdf');
  const note=(await (await api.get('/api/workspace/notes')).json()).find(row=>row.title.startsWith('第二篇'));
  expect(material?.id).toBeTruthy();
  expect(note?.id).toBeTruthy();
  const state='/api/workspace/reading-state';
  for(const source of [{asset_id:material.id,page:7},{note_id:note.id}]){
    expect((await api.put(state,{data:{source},headers})).ok()).toBe(true);
  }
  const receipts=[];
  page.on('request',r=>{if(r.url().includes('/workspace-actions/')&&r.url().endsWith('/ack')) receipts.push(r.postDataJSON())});
  await page.goto('/');
  const input=page.getByLabel('向阿蓝提问');
  await expect(input).toBeVisible({timeout:16000});
  await input.fill('网页端保留的提问草稿');
  const here=page.url();
  console.log('RECENT_READY');
  // The second reader must actually update the page and return to the note.
  await expect.poll(async()=>(await (await api.get(state)).json())?.source?.page,{timeout:85000,intervals:[250]}).toBe(16);
  await expect.poll(async()=>(await (await api.get(state)).json())?.source?.note_id,{timeout:26000}).toBe(note.id);
  const current=async()=>(await (await api.get('/api/workspace/notes/'+note.id)).json());
  await expect.poll(async()=>(await current()).revision,{timeout:12000}).toBeGreaterThan(note.revision);
  const updated=(await current()).title;
  expect(updated).toMatch(/^第二篇 · 第16页 [a-f0-9]{8}$/);
  expect(page.url()).toEqual(here);
  await expect(input).toHaveValue('网页端保留的提问草稿');
  expect(receipts).toHaveLength(0);
  await input.fill('打开最近课件');
  await page.getByRole('button',{name:'发送',exact:true}).click();
  await expect(page).toHaveURL(/page=16\b/,{timeout:20000});
  await expect.poll(()=>receipts.length,{timeout:15000}).toBe(1);
  expect(receipts[0].status).toBe('applied');
  await page.goBack();
  await expect(input).toBeVisible();
  expect(receipts).toHaveLength(1);
  await input.fill('打开最近笔记');
  await page.getByRole('button',{name:'发送',exact:true}).click();
  await expect.poll(()=>receipts.length,{timeout:15000}).toBe(2);
  expect(receipts[1].status).toBe('applied');
  await expect(page.getByText(updated,{exact:true}).or(page.locator('input[value="'+updated+'"]')).first()).toBeVisible();
  await page.goBack();
  await expect(input).toBeVisible();
});

test('S31 网页先保存，安卓能对照两稿并保留自己的输入',async({page,baseURL})=>{
  test.skip(!process.env.ALAN_NOTE_CROSS_LOG || !process.env.ALAN_RECENT_CROSS || baseURL!=='http://127.0.0.1:5179','仅本机双端验收');
  test.setTimeout(100000);
  const [name,password]=readFileSync(process.env.ALAN_RECENT_CROSS,'utf8').trim().split(/\r?\n/);
  expect(name.startsWith('qachat-')).toBe(true);
  const headers={'X-Learning-Client':'1'};
  const api=page.request;
  expect((await api.post('/api/login',{data:{name,password},headers})).ok()).toBe(true);
  const id=randomUUID();
  const payload={id,title:'双端对照原稿',content:'原段落'};
  expect((await api.post('/api/workspace/notes',{data:payload,headers})).ok()).toBe(true);
  expect((await api.put('/api/workspace/reading-state',{data:{source:{note_id:id}},headers})).ok()).toBe(true);
  await page.goto('/workspace?note='+id);
  const action=name=>page.getByRole('button',{name,exact:true});
  await action('编辑').click({timeout:15000});
  const body=page.getByLabel('笔记正文');
  await expect(body).toHaveValue('原段落');
  await body.fill('网页保存的正文');
  console.log('SYNC_NOTE_READY');
  await expect.poll(()=>{
    try{return readFileSync(process.env.ALAN_NOTE_CROSS_LOG,'utf8').includes('ANDROID_DRAFT_READY')}
    catch{return false}
  },{timeout:50000}).toBe(true);
  await action('保存').click();
  const fresh=async()=>(await (await api.get('/api/workspace/notes/'+id)).json());
  await expect.poll(async()=>(await fresh()).content).toBe('网页保存的正文');
  await expect.poll(()=>readFileSync(process.env.ALAN_NOTE_CROSS_LOG,'utf8').includes('ANDROID_KEPT_BOTH'),{timeout:25000}).toBe(true);
  await page.reload();
  await action('编辑').click({timeout:12000});
  await expect(body).toHaveValue('网页保存的正文');
  expect((await fresh()).title).toBe(payload.title);
});
