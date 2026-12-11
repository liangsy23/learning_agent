// Review the same optional exercise on desktop and phone-width Web, using an isolated QA account.
import assert from 'node:assert/strict';
import {mkdir, readFile, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {createRequire} from 'node:module';
const {chromium} = createRequire(import.meta.url)(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const [stage, recommendationId] = process.argv.slice(2);
assert.ok(['available', 'history'].includes(stage) && recommendationId, 'Pass available|history and the test recommendation ID');
const config = JSON.parse(await readFile(process.env.ALAN_PARITY_CREDENTIALS, 'utf8'));
const origin = new URL(process.env.JOURNEY_WEB_ORIGIN || 'http://127.0.0.1:18082');
assert.ok(['127.0.0.1','localhost'].includes(origin.hostname));
const dir = process.env.JOURNEY_OUT;
assert.ok(dir, 'Specify a private evidence directory for screenshots and results');
await mkdir(dir, {recursive:true});
const browser = await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_BINARY});
const report = {stage, recommendationId, execution:[], screenshots:[], exceptions:[]};
try {
  for (const [device,width,height] of [['desktop',1440,1000],['phone-web',390,844]]) {
    const ctx = await browser.newContext({viewport:{width,height},extraHTTPHeaders:{'X-Learning-Client':'1'}});
    try {
      const account = config.accounts[Number(process.env.JOURNEY_ACCOUNT_INDEX || 0)];
      assert.ok((await ctx.request.post(origin + 'api/login', {data:account})).ok(), 'Test account login failed');
      async function current() {
        const response = await ctx.request.post(origin + 'api/agent/current', {data:{}});
        assert.ok(response.ok());
        const conversation = await response.json();
        return {id:conversation.id, messages:conversation.messages.map(m=>m.id)};
      }
      const original = await current();
      const response = await ctx.request.get(origin + 'api/advice/recommendations' + (stage === 'history'?'?history=true':''));
      assert.ok(response.ok());
      const item = (await response.json()).find(row=>row.id===recommendationId);
      assert.ok(item, 'The chosen item is absent from the target feed');
      const page = await ctx.newPage();
      page.on('pageerror', error=>report.exceptions.push(error.message));
      const schedulesLoaded = page.waitForResponse(r=>new URL(r.url()).pathname === '/api/agent/schedules' && r.ok());
      await page.goto(origin+'advice');
      const jobs = await (await schedulesLoaded).json();
      if (jobs.length) await page.locator('.agent-tasks .calm-task').first().waitFor();
      await page.getByText('正在加载学习资料', {exact:false}).waitFor({state:'hidden'});
      const list = page.getByRole('region', {name:'为你推荐',exact:true});
      const shot = async label=>{
        const name = device + '-' + label + '.png';
        await page.screenshot({path:path.join(dir,name),animations:'disabled'});
        report.screenshots.push(name);
      };
      if(stage === 'history'){
        await list.getByRole('button',{name:'练习记录'}).click();
        await list.locator('button[data-conversation-id="'+item.conversation_id+'"]').click();
        const grade = page.locator('.follow-practice .agent-grade');
        await grade.waitFor();
        assert.ok((await grade.innerText()).trim().length > 6);
        await page.getByText('你的作答 ·', {exact:false}).waitFor();
        assert.equal(await page.locator('.follow-practice textarea:enabled').count(),0);
        await shot('practice-feedback');
        await page.getByRole('button',{name:'返回跟进',exact:true}).click();
      } else {
        const row = list.locator('[data-recommendation-id="'+item.id+'"] .follow-start');
        await row.waitFor(); await row.scrollIntoViewIfNeeded();
        await shot('optional-review');
        assert.equal(await list.locator('dialog[open]').count(),0);
      }
      assert.deepEqual(await current(), original, 'Looking in Follow changed the primary chat or its messages');
      report.execution.push(device);
    } finally { await ctx.close(); }
  }
  assert.equal(report.exceptions.length,0);
} finally {
  await browser.close();
  await writeFile(path.join(dir,'web-'+stage+'.json'),JSON.stringify(report,null,2));
}
