import assert from 'node:assert/strict';
import {readFile, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {createRequire} from 'node:module';

const {chromium} = createRequire(import.meta.url)(process.env.PLAYWRIGHT_CORE || 'playwright-core');
const dir = process.env.JOURNEY_OUT;
const url = new URL(process.env.JOURNEY_WEB_ORIGIN || 'http://127.0.0.1:18082');
assert.ok(['localhost','127.0.0.1'].includes(url.hostname));
const read = async file => JSON.parse(await readFile(path.join(dir,file),'utf8'));
const lesson = await read('lesson.json');
const recording = await read('processed.json');
const [question] = await read('questions.json');
assert.equal(question.recording_id,recording.id);
assert.equal(recording.lesson_id,lesson.id);
const answer = recording.segments[question.segment];
const config = JSON.parse(await readFile(process.env.ALAN_PARITY_CREDENTIALS,'utf8'));
const browser = await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_BINARY});
try {
    const context = await browser.newContext({viewport:{width:1440,height:1000},extraHTTPHeaders:{'X-Learning-Client':'1'}});
    assert.ok((await context.request.post(new URL('/api/login',url).href,{data:config.accounts[0]})).ok());
    const page = await context.newPage();
    await page.goto(new URL('/courses?course='+lesson.course_id,url).href);
    await page.getByRole('tab',{name:'课堂记录',exact:true}).click();
    await page.getByRole('button',{name:'录音与转写',exact:true}).click();
    const marked = page.locator('.desktop-transcript button').filter({hasText:'我的疑点'});
    assert.equal(await marked.count(),1);
    assert.ok((await marked.innerText()).includes(answer.text));
    await page.locator('audio').evaluate(player => {
        window.journeySeeks = [];
        player.addEventListener('seeking',()=>window.journeySeeks.push(player.currentTime));
    });
    await marked.click();
    await page.waitForFunction(()=>{
        const player = document.querySelector('audio');
        return window.journeySeeks.length && !player.paused && player.currentTime > window.journeySeeks[0] + .3;
    });
    const result = await page.evaluate(()=>({seek:window.journeySeeks[0],playedTo:document.querySelector('audio').currentTime}));
    assert.ok(Math.abs(result.seek-answer.start_ms/1000)<.3);
    await page.screenshot({path:path.join(dir,'desktop-replay.png'),animations:'disabled'});
    await writeFile(path.join(dir,'desktop-replay.json'),JSON.stringify({sentence:answer.text,expected:answer.start_ms/1000,...result},null,2));
    console.log('Desktop transcript and replay passed',result);
} finally { await browser.close(); }
