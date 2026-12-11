import assert from 'node:assert/strict';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
import path from 'node:path';
import {createRequire} from 'node:module';
const {chromium}=createRequire(import.meta.url)(process.env.PLAYWRIGHT_CORE||'playwright-core');
const [test, directory] = process.argv.slice(2);
assert.ok(['pdf','photo','exam','schedule','remove-course'].includes(test) && directory);
const cfg=JSON.parse(await readFile(process.env.ALAN_PARITY_CREDENTIALS,'utf8'));
const origin=new URL(process.env.JOURNEY_WEB_ORIGIN||'http://127.0.0.1:18082');
assert.ok(['localhost','127.0.0.1'].includes(origin.hostname));
const dir=path.join(directory,'ui-'+test+'-'+Date.now());
await mkdir(dir,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_BINARY});
const report={checks:[],exceptions:[]};
let restore;
try {
  const ctx=await browser.newContext({viewport:{width:1440,height:960},extraHTTPHeaders:{'X-Learning-Client':'1'}});
  assert.ok((await ctx.request.post(origin+'api/login',{data:cfg.accounts[Number(process.env.JOURNEY_ACCOUNT_INDEX||0)]})).ok());
  const page=await ctx.newPage();page.on('pageerror',e=>report.exceptions.push(e.message));
  page.on('console',msg=>{if(msg.type()==='error')report.exceptions.push(msg.text().slice(0,600));});
  if(test==='remove-course'){
    const request=ctx.request;
    const marker='课堂归档验收 '+Date.now();
    const response=await request.post(origin+'api/classroom/schedule',{data:{
      term:marker,course:marker,starts:'2027-05-18T10:00:00+08:00',ends:'2027-05-18T11:00:00+08:00',
      timezone:'Asia/Shanghai',weeks:1,week_pattern:'all',first_week:1
    }});
    assert.ok(response.ok());
    const lessons=async()=>(await (await request.get(origin+'api/classroom/lessons')).json()).filter(l=>l.course===marker);
    const [lesson]=await lessons();assert.ok(lesson);
    const note=crypto.randomUUID(), text='仅用于验收的原始笔记。';
    assert.ok((await request.post(origin+'api/workspace/notes',{data:{
      id:note,title:marker,content:text,source:{course_id:lesson.course_id}
    }})).ok());
    const doc=await request.post(origin+'api/files?name=keep.txt&course_id='+lesson.course_id,{data:Buffer.from(text)});
    assert.ok(doc.ok());const asset=(await doc.json()).id;
    await page.goto(origin+'courses?course='+lesson.course_id);
    const remove=page.getByRole('button',{name:'删除课程',exact:true});
    await remove.click();
    const dialog=page.getByRole('dialog');
    const detail=await dialog.innerText();
    for(const term of ['1 个课次','课堂录音','错题提醒','归档','课件','笔记'])assert.ok(detail.includes(term),term);
    await page.screenshot({path:path.join(dir,'course-impact.png')});
    await dialog.getByRole('button',{name:'取消',exact:true}).click();
    assert.equal((await lessons()).length,1);
    await remove.click();
    await dialog.getByRole('button',{name:'删除课程',exact:true}).click();
    await dialog.waitFor({state:'hidden'});
    assert.equal((await lessons()).length,0);
    const retained=await (await request.get(origin+'api/workspace/notes/'+note)).json();
    assert.equal(retained.content,text);assert.ok(!retained.source.course_id);
    assert.equal(await (await request.get(origin+'api/files/'+asset)).text(),text);
    report.checks.push('confirmed impacts before deleting','cancel preserved course',
                       'confirmed deletion removed lesson','note detached with original text','file contents retained');
  } else if(test==='pdf' || test==='photo') {
    const select=async id=>{
      const result=await ctx.request.post(origin+'api/agent/current',{data:id?{id}:{}});
      assert.ok(result.ok());return (await result.json()).id;
    };
    const original=await select(), cid=crypto.randomUUID();
    assert.ok((await ctx.request.post(origin+'api/agent/conversations',{data:{id:cid,title:test==='photo'?'照片提问验收':'课件选段提问验收'}})).ok());
    await select(cid);restore=async()=>{if(await select()===cid)await select(original);};
    if(test==='photo'){
      await page.goto(origin+'library');
      const name='实验笔记-'+Date.now()+'.jpg';
      const bytes=await readFile(path.join(directory,'camera-01.jpg'));
      const chooser=page.waitForEvent('filechooser');
      await page.getByRole('button',{name:'上传资料',exact:true}).click();
      await (await chooser).setFiles({name,mimeType:'image/jpeg',buffer:bytes});
      const picture=page.getByRole('img',{name,exact:true});
      await picture.waitFor();
      await page.waitForFunction(img=>img.complete && img.naturalWidth>0,await picture.elementHandle());
      const id=new URL(page.url()).searchParams.get('asset');
      assert.ok(id);report.checks.push('uploaded JPEG opened as an image');
      await page.getByRole('button',{name:/问这一页/}).click();
      const draft=page.locator('.desktop-assistant textarea').last();
      await page.waitForFunction(()=>[...document.querySelectorAll('.desktop-assistant textarea')].some(t=>t.value.trim()));
      const question='按照片题面和老师批注计算时间常数，草稿要改哪里？请简短说。';
      await draft.fill(question);
      const posting=page.waitForRequest(r=>r.url().endsWith('/'+cid+'/turns')&&r.method()==='POST');
      await page.getByRole('button',{name:'发送',exact:true}).click();
      const body=(await posting).postDataJSON();assert.equal(body.source.asset_id,id);assert.equal(body.text,question);
      await page.waitForFunction(()=>document.querySelector('.desktop-assistant')?.innerText.match(/0[.．]93|930/),null,{timeout:180000});
      await page.getByRole('button',{name:'停止生成'}).waitFor({state:'hidden',timeout:90000});
      const run=await (await ctx.request.get(origin+'api/agent/runs/'+body.id)).json();
      assert.equal(run.state,'completed');assert.match(run.answer,/0[.．]93|930/);assert.match(run.answer,/6200|6[.．]2/);assert.match(run.answer,/2000|2\s*k/i);
      report.run=run.id;report.checks.push('sidebar submitted the uploaded asset','corrected the draft and gave 0.93 ms');
      await page.screenshot({path:path.join(dir,'answered.png')});
    } else {
    const pdf=await readFile(path.join(directory,'lab-booklet.pdf'));
    const response=await ctx.request.post(origin+'api/files?name=classwork-qa.pdf',{data:pdf});
    assert.ok(response.ok());const {id}=await response.json();
    await page.goto(origin+'workspace?asset='+id+'&page=46');
    const frame=page.frameLocator('iframe[title="课件原页"]');
    const jump=frame.getByRole('spinbutton',{name:'跳到页码'});
    await frame.getByText('60',{exact:true}).waitFor();
    assert.equal(await jump.inputValue(),'46');
    await jump.fill('47');await jump.press('Enter');
    await page.waitForURL(url=>url.searchParams.get('page')==='47');
    const line=frame.locator('.page[data-page-number="47"] .textLayer span').filter({hasText:'Only for bench B after calibration'}).first();
    await line.waitFor();
    await line.evaluate(node=>{const range=document.createRange();range.selectNodeContents(node);
      const selection=getSelection();selection.removeAllRanges();selection.addRange(range);});
    await page.getByRole('button',{name:/问这一页/}).click();
    const draft=page.locator('.desktop-assistant textarea').last();
    await page.waitForFunction(()=>[...document.querySelectorAll('.desktop-assistant textarea')].some(t=>t.value.includes('Only for bench B')));
    assert.match(await draft.inputValue(),/A_B = 1.8/);
    report.checks.push('viewer page matched parent','selected actual PDF words reached question composer');
    await page.screenshot({path:path.join(dir,'selected-page.png')});
    await frame.locator('.page[data-page-number="48"]').evaluate(el=>el.scrollIntoView({block:'start'}));
    await page.waitForURL(url=>url.searchParams.get('page')==='48');
    report.checks.push('scrolling the PDF also updated the app page');
    await draft.fill((await draft.inputValue())+' 请按这一段计算输出电压。');
    const posting=page.waitForRequest(r=>r.url().endsWith('/'+cid+'/turns')&&r.method()==='POST');
    await page.getByRole('button',{name:'发送',exact:true}).click();
    const body=(await posting).postDataJSON();assert.equal(body.source.asset_id,id);assert.equal(body.source.page,47);
    assert.match(body.text,/A_B = 1.8/);report.checks.push('sent quote kept page 47 after browsing page 48');
    await page.waitForFunction(()=>[...document.querySelectorAll('.desktop-assistant')].some(el=>el.innerText.includes('2.25')),null,{timeout:140000});
    await page.getByRole('button',{name:'停止生成'}).waitFor({state:'hidden',timeout:90000});
    const run=await (await ctx.request.get(origin+'api/agent/runs/'+body.id)).json();
    assert.equal(run.state,'completed');assert.match(run.answer,/2\.25/);
    report.checks.push('model answered the submitted passage with 2.25 V');
    report.run=run.id;await page.screenshot({path:path.join(dir,'answered.png')});
    }
  } else if(test==='schedule'){
    const title='每周复习 '+Date.now();
    await page.goto(origin+'advice');
    const jobs=page.locator('.agent-tasks');
    await jobs.getByRole('button',{name:'安排任务',exact:true}).click();
    const sheet=jobs.getByRole('dialog');
    await sheet.getByLabel('任务名称').fill(title);
    await sheet.getByLabel('让阿蓝做什么').fill('复查这周的一道错题。');
    const future=await page.evaluate(()=>{
      const date=new Date(Date.now()+2*86400000);
      return new Date(date.getTime()-date.getTimezoneOffset()*60000).toISOString().slice(0,16);
    });
    await sheet.getByLabel('执行时间').fill(future);
    await sheet.getByLabel('重复').selectOption('7');
    const posting=page.waitForRequest(r=>r.url().endsWith('/api/agent/schedules')&&r.method()==='POST');
    await sheet.getByRole('button',{name:'保存任务'}).click();
    const body=(await posting).postDataJSON();assert.equal(body.repeat_every_days,7);
    report.jobId=body.id;
    await sheet.waitFor({state:'hidden',timeout:45000});
    const row=jobs.getByRole('button').filter({hasText:title});
    assert.match(await row.innerText(),/每周/);
    await row.click();
    await sheet.getByRole('button',{name:'修改任务与时间'}).click();
    assert.equal(await sheet.getByLabel('重复').inputValue(),'7');
    await page.screenshot({path:path.join(dir,'weekly-task.png')});
    await sheet.getByRole('button',{name:'关闭'}).click();await row.click();
    await sheet.getByRole('button',{name:'取消后续执行'}).click();
    await row.waitFor({state:'hidden',timeout:45000});
    report.checks.push('created through normal follow-up screen','weekly rule retained on edit','cancelled via the same student screen');
  } else {
    await page.goto(origin+'tools');
    await page.getByRole('button',{name:/限时自测/}).click();
    const exam=page.locator('.timed-exam'),title='欧姆定律练习 '+Date.now();
    // Use a self-contained question, independent of whatever course appears first.
    await page.getByRole('combobox',{name:'学习资料',exact:true}).selectOption('');
    await exam.getByLabel('考什么').fill(title+'。只出一题：R=2 kΩ，I=3 mA，求 U。按列式、换算和结果各给 1 分。');
    await exam.getByLabel('时长（分钟）').fill('3');
    await exam.getByRole('button',{name:'开始自测'}).click();
    const field=exam.getByRole('textbox',{name:'第 1 题答案'});
    await field.waitFor({timeout:120000});
    const answer='U=IR，I=0.003 A，R=2000 Ω，所以 U=6 V。';
    await field.fill(answer);await exam.getByText('草稿已保存',{exact:true}).waitFor();
    await page.screenshot({path:path.join(dir,'timed-paper.png')});
    await exam.getByRole('button',{name:'返回自测列表'}).click();
    await exam.getByText('最近的自测',{exact:true}).click();
    await exam.getByRole('button').filter({hasText:title}).click();
    assert.equal(await field.inputValue(),answer);
    report.checks.push('ordinary learning tools start','saved draft reopened');
    await exam.getByRole('button',{name:'交卷并批改'}).click();
    await exam.getByText('3 / 3 分',{exact:true}).first().waitFor({timeout:120000});
    assert.equal(await exam.getByRole('textbox',{name:'第 1 题答案'}).count(),0);
    await page.screenshot({path:path.join(dir,'graded.png')});
    report.checks.push('reopened response earned full three points','graded input sealed');
  }
} catch(e){report.error=e.message;process.exitCode=1;}
finally{try{await restore?.();}finally{await browser.close();await writeFile(path.join(dir,'result.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report));}}
