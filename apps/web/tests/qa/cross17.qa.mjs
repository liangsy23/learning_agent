// Isolated only. Seed with --reset-cross, run MethodCross17Test, then run
// playwright test --config tests/qa/playwright.methods.mjs --output <independent-dir>
import {test,expect} from '@playwright/test';
import {readFileSync} from 'node:fs';
test('M50 从安卓继续两题手写卷，在网页交卷并重新核对每个题号、原笔、批改与来源',async({page,baseURL})=>{
  expect(baseURL).toBe('http://127.0.0.1:5179');
  const [name,password]=readFileSync(new URL('../../../../../qa13.local',import.meta.url),'utf8').trim().split(/\r?\n/);
  const login=await page.request.post('/api/login',{headers:{'X-Learning-Client':'1'},data:{name,password}});
  expect(login.status()).toBe(200);
  const response=await page.request.get('/api/workspace/exams');
  expect(response.status()).toBe(200);
  const topic='双端手写 QA17',papers=(await response.json()).filter(p=>p.topic===topic);
  expect(papers.length).toBe(1);
  const path='/api/workspace/exams/'+papers[0].id;
  const read=async()=>{const res=await page.request.get(path);expect(res.status()).toBe(200);return res.json()};
  const saved=await read();
  const verifyGradeOnly=process.env.QA17_READ_ONLY==='1';
  expect(saved.state).toBe(verifyGradeOnly?'graded':'active');expect(saved.answers).toEqual(['','']);
  if(!verifyGradeOnly)expect(saved.ends_at-saved.server_now).toBeGreaterThan(60);
  expect(saved.question_data).toHaveLength(2);
  const ids=saved.question_data.map(q=>q.id);
  expect(ids[0]!==ids[1]).toBe(true);
  for(const [i,q] of saved.question_data.entries()){
    expect(q.source.name).toBe('QA15-reflection.pdf');expect(q.source.page).toBe([2,6][i]);
    expect(q.strokes).toHaveLength(1);
    const points=q.strokes[0];
    expect(points.length).toBeGreaterThan(2);
    expect(points.at(-1)[0]>points[0][0]).toBe(i===0);
  }
  let submits=0;
  page.on('request',r=>{if(r.method()==='POST'&&new URL(r.url()).pathname===path+'/submit')submits++});
  const open=async()=>{
    await page.goto('/');
    await page.getByLabel('学习方法',{exact:true}).selectOption('exam');
    await page.getByRole('button',{name:new RegExp(topic)}).click();
    await expect(page.locator('.timed-exam > header h3')).toHaveText(topic);
  };
  const check=async graded=>{
    for(const [i,q] of saved.question_data.entries()){
      const block=page.locator('#exam-q-'+i);
      await expect(block).toContainText('第 '+(i+1)+' 题');
      await expect(block).toContainText('手写步骤 · 1 笔');
      await expect(page.locator('.exam-index button').nth(i)).toHaveText((i+1)+' 已答');
      const line=block.locator('svg[aria-label="本题手写答题纸"] polyline');
      await expect(line).toHaveAttribute('points',q.strokes[0].map(([x,y])=>(840*x)+','+(400*y)).join(' '));
      if(graded){
        await expect(block.locator('svg[aria-label="本题手写答题纸"]')).toBeVisible();
        expect(await line.evaluate(l=>l.getTotalLength())).toBeGreaterThan(300);
        await expect(block).toContainText('手写稿待复核。');
        await expect(block).toContainText(i===0?'原点标记':'极性判断');
      }
    }
  };
  await open();
  if(!verifyGradeOnly){
    await check(false);
    const done=page.waitForResponse(r=>new URL(r.url()).pathname===path+'/submit');
    await page.getByRole('button',{name:'交卷并批改',exact:true}).click();
    expect((await done).status()).toBe(200);
  }
  await expect(page.locator('.timed-exam > header')).toContainText('已批改');
  await check(true);
  const after=await read();
  expect(after.state).toBe('graded');
  expect(after.question_data).toEqual(saved.question_data);
  expect(after.result.items.map(q=>q.question_id)).toEqual(ids);
  expect(after.result.items.map(q=>q.pending)).toEqual([true,true]);
  await open();await check(true);
  // Observe the two draft actions. Never allow a QA turn or attachment upload.
  let sends=0;
  await page.route('**/api/**',route=>{
    const req=route.request(),path=new URL(req.url()).pathname;
    if(req.method()==='POST' && /\/(turns|files|attachments|notes)(\/|$)/.test(path)){
      sends++;return route.abort();
    }
    return route.continue();
  });
  for(const single of [true,false]){
    if(single)await page.locator('#exam-q-1').getByRole('button',{name:'只问这一题'}).click();
    else await page.getByRole('button',{name:'带着试卷问阿蓝'}).click();
    const box=page.getByLabel('向阿蓝提问',{exact:true});
    await expect(box).toHaveValue(/见原卷手写步骤，待复核/);
    const value=await box.inputValue();
    expect(value).toContain('负载 25 Ω');
    expect(value.includes('画入射脉冲')).toBe(!single);
    expect(value).not.toMatch(/未作答|strokes|data:image/);
    expect(value.match(/见原卷手写步骤，待复核/g)).toHaveLength(single?1:2);
    await box.fill('');
    if(single)await open();
  }
  expect(sends).toBe(0);
  expect(submits).toBe(verifyGradeOnly?0:1);
});
