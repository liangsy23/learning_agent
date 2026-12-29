'use strict';
// Run: node apps/tablet/tests/offline.cjs
// Uses apps/web's Playwright and an installed Chromium-family browser.
// ALAN_BROWSER_PATH may override Edge discovery. No emulator or API key required.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {chromium} = require('../../web/node_modules/playwright');

const assets = path.resolve(__dirname, '../src/main/assets');
const origin = 'https://appassets.androidplatform.net';
const types = {'.js':'application/javascript','.css':'text/css','.html':'text/html; charset=utf-8','.woff2':'font/woff2'};
const csp = "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'none'; frame-src 'none'; base-uri 'none'; form-action 'none'";

async function createPage(browser, failures) {
  const context = await browser.newContext({
    viewport: {width:1368, height:912}, deviceScaleFactor:1, hasTouch:true,
    isMobile:true, serviceWorkers:'block', offline:true
  });
  await context.route('**/*', route => {
    const url = new URL(route.request().url());
    // Seed a version-one database on the same origin before loading any app code.
    if (url.href === origin + '/seed') return route.fulfill({contentType:'text/html',body:'<!doctype html>'});
    const file = path.resolve(assets, '.' + url.pathname.slice('/assets'.length));
    const contentType = types[path.extname(file)];
    if (url.origin !== origin || !url.pathname.startsWith('/assets/') ||
        !file.startsWith(assets + path.sep) || !contentType || !fs.existsSync(file)) {
      failures.push('Blocked unexpected request: ' + url.origin + url.pathname);
      return route.abort();
    }
    return route.fulfill({path:file, contentType, headers:{'Content-Security-Policy':csp}});
  });
  await context.exposeFunction('unexpectedNative', method => failures.push('Unexpected Android request: ' + method));
  await context.addInitScript(() => {
    window.AlanNative = {call(raw) {
      const {id,method} = JSON.parse(raw);
      const ok = method === 'config';
      if (!ok) window.unexpectedNative(method);
      queueMicrotask(() => window.alanResult(id,ok,ok ? {connected:false,enabled:false} : '离线测试'));
    }};
  });
  const p = await context.newPage();
  p.setDefaultTimeout(8000);
  p.on('pageerror', e => failures.push(e.message));
  return p;
}

async function seed(p) {
  await p.goto(origin + '/seed');
  return p.evaluate(async () => {
    const stamp = Date.now() - 10000;
    const data = {
      books:{id:'old',name:'高数练习',at:0,pageIds:['p1'],docs:[],active:'sample',locations:{},updated:stamp,split:45},
      prefs:{id:'current',key:'old',stylus:false,width:3.6,color:'#245bd5'},
      notes:{id:'p1',paper:'grid',strokes:[
        {id:'before',mark:false,color:'#182c4a',width:3.6,points:[[110,100],[135,120],[155,90]]}
      ]},
      chats:{id:'old-chat',book:'old',pageId:'p1',number:1,stamp,draft:'',images:[],
        turns:[{me:true,text:'分部积分公式是什么？'},{me:false,text:'先选择需要求导的部分。'}]}
    };
    await new Promise((resolve,reject) => {
      const req = indexedDB.open('alan-exercise',1);
      req.onupgradeneeded = () => {
        for (const [store,row] of Object.entries(data)) req.result.createObjectStore(store,{keyPath:'id'}).put(row);
      };
      req.onerror = () => reject(req.error);
      req.onsuccess = () => {req.result.close();resolve()};
    });
    return data;
  });
}

async function ready(p, view) {
  await p.locator('.hubView[data-view="' + view + '"]:not([aria-busy])').waitFor();
  assert.equal(await p.locator('.hubError').count(),0);
}
async function nav(p, view) {
  await p.click('#hubSide [data-hub="' + view + '"]');
  await ready(p,view);
}
async function submit(p) {
  await p.click('#submit');
  await p.locator('#modal').waitFor({state:'hidden'});
}
async function write(p) {
  await nav(p,'tasks');
  await p.click('[data-book=old] .sh-open');
  await p.waitForFunction(() => AlanHub.is('write') && !busy && !openBusy);
  await p.locator('#tools').waitFor();
}
async function draw(p,x,y) {
  const b = await p.locator('#page').boundingBox();
  const px = b.x + b.width*x, py = b.y + b.width*y;
  await p.mouse.move(px,py);
  await p.mouse.down();
  await p.mouse.move(px+23,py+21,{steps:6});
  await p.mouse.move(px+67,py-16,{steps:7});
  await p.mouse.up();
}
const ink = p => p.evaluate(() => page().strokes);
async function writer(p, old) {
  await write(p);
  const grip = await p.locator('#penGrip').boundingBox();
  await p.mouse.move(grip.x+10,grip.y+16);
  await p.mouse.down();
  await p.mouse.move(40,190,{steps:10});
  await p.mouse.up();
  assert.ok((await p.locator('#tools').boundingBox()).x < 60,'pen tray did not move');
  await p.click('#layout');
  await p.locator('#content .grid button',{hasText:'点阵'}).click();
  assert.equal(await p.evaluate(() => page().paper),'dots');
  assert.deepEqual(await ink(p),old.notes.strokes);
  await p.click('#width');
  await p.click('.weightOpt[data-w="5"]');
  await p.click('#colors .swatch[data-color="#10806c"]');
  const modes = ['pen','pencil','highlighter','red'];
  for (const [i,mode] of modes.entries()) {
    await p.click('[data-tool="'+mode+'"]');
    await draw(p,.34,.23+.08*i);
    const strokes = await ink(p);
    assert.equal(strokes.length,i+2,mode);
    assert.ok(strokes.at(-1).points.length>2);
    assert.equal(strokes.at(-1).mark,i>=2);
  }
  const saved = await ink(p);
  assert.equal(saved[1].width,5);
  assert.equal(saved[1].color,'#10806c');
  assert.ok(saved[2].width<saved[1].width);
  assert.match(saved[3].color,/^#[\da-f]{8}$/i);
  await p.click('#undo');
  assert.deepEqual(await ink(p),saved.slice(0,-1));
  await p.click('#redo');
  assert.deepEqual(await ink(p),saved);
  await p.click('[data-tool=erase]');
  await draw(p,.34,.23);
  assert.deepEqual(await ink(p),saved.filter((_,i)=>i!==1));
  await p.click('#undo');
  assert.deepEqual(await ink(p),saved);
  await p.click('#paperPane .widePane');
  assert.equal(await p.isVisible('#left'),false);
  await p.click('#paperPane .widePane');
  assert.equal(await p.isVisible('#left'),true);
  await p.waitForFunction(() => document.querySelector('#save span').textContent==='已保存');
  await p.reload();
  await ready(p,'chat');
  await write(p);
  assert.deepEqual(await ink(p),saved);
  assert.deepEqual(await p.evaluate(() => [page().paper,width,color]),['dots',5,'#10806c']);
  assert.ok((await p.locator('#tools').boundingBox()).x < 60,'tray location lost after reload');
  await p.click('#books');
  await ready(p,'tasks');
  return saved;
}

async function shelves(p,saved) {
  await nav(p,'courses');
  await p.locator('[data-sh=create]').first().click();
  await p.fill('#shCourseName','高等数学');
  await submit(p);
  await p.locator('.sh-textbook strong',{hasText:'高等数学'}).waitFor();
  const course = await p.evaluate(()=>AlanHub.courses[0].id);
  await nav(p,'tasks');
  await p.click('[data-book=old] .sh-state');
  await p.selectOption('#shSubject',course);
  await p.check('#shDone');
  await submit(p);
  await p.locator('[data-book=old] [data-state="已完成"]').waitFor();
  assert.deepEqual(await ink(p),saved);
  await nav(p,'growth');
  await p.locator('.growthPanel .growthHero').waitFor();
  assert.match(await p.locator('.growthPanel').innerText(),/分部积分公式/);
  await p.reload();
  await ready(p,'chat');
  assert.deepEqual(await p.evaluate(()=>[book.courseId,book.done,AlanHub.courses[0].name]),[course,true,'高等数学']);
  assert.deepEqual(await ink(p),saved);
}

async function embeddedWorkbook(browser,failures) {
  const p=await createPage(browser,failures);
  await p.setViewportSize({width:360,height:720});
  await p.addInitScript(()=>{
    window.AlanNative={call(raw){
      const {id,method,params}=JSON.parse(raw);
      let value;
      if(method==='config')value={enabled:true};
      else if(method==='listBooks')value=[];
      else if(method==='bookCourses')value=location.search.endsWith('student1')?
        [{id:'unplanned',name:window.renamedCourse||'未排课选修'}]:[];
      else if(method==='availableSources')value={files:[{asset_id:'course-18',name:'讲义.pdf'}],recordings:[]};
      else if(method==='saveBook'){window.lastSave=params;value={revision:params.revision+1}}
      else if(method==='ask'&&params.book_id){window.verify=params;value={text:'离线核对测试'}}
      else if(method==='listRequirements')value=[{id:'a',created:new Date().toISOString(),text:'离线核对测试',sources:window.verify.sources}];
      else window.unexpectedNative(method);
      queueMicrotask(()=>window.alanResult(id,value!==undefined,value||'离线测试'));
    }};
  });
  const entry=origin+'/assets/index.html?embedded=1&client=android&scope=';
  await p.goto(entry+'student1');await ready(p,'tasks');
  assert.equal(await p.locator('#hubSide').isVisible(),false);
  assert.equal(await p.locator('[data-book]').count(),0);
  await p.selectOption('#taskCourse','unplanned');
  await p.click('[data-sh=new]');
  await p.waitForFunction(()=>AlanHub.is('write')&&!openBusy);
  assert.equal(await p.evaluate(()=>book.courseId),'unplanned');
  assert.ok((await p.locator('#right').boundingBox()).height>400);
  await draw(p,.3,.5);
  assert.equal((await ink(p)).length,1);
  await p.click('#bookSources button');
  await p.fill('#pageNumber','18');
  await p.click('#bindSource');
  await p.waitForFunction(()=>window.lastSave?.book.sources[0]?.page===18);
  assert.equal(await p.evaluate(()=>lastSave.book.pages[0].strokes.length),1);
  await p.click('#verifySources');
  await p.waitForFunction(()=>document.querySelector('#requirementResult').textContent==='离线核对测试');
  assert.equal(await p.evaluate(()=>window.verify.sources[0].page),18);
  await p.click('#requirementArchive summary');
  await p.click('#requirementRows summary');
  assert.match(await p.locator('#requirementRows button').innerText(),/第 18 页/);
  assert.equal(await p.evaluate(()=>window.alanBack()),true);
  await p.reload();
  await p.waitForFunction(()=>window.AlanHub?.is('write')&&typeof book!=='undefined'&&book?.pages[0].strokes.length===1&&!openBusy);
  assert.equal(await p.evaluate(()=>book.sources[0].page),18);
  await p.click('#assignmentTitle');
  assert.equal(await p.locator('#assignCourse option:checked').innerText(),'未排课选修');
  await p.fill('#taskNo','第 2 题');
  await p.evaluate(()=>{window.renamedCourse='选修课新名';Assignment.refreshCourses()});
  await p.waitForFunction(()=>document.querySelector('#assignCourse option:checked')?.text==='选修课新名');
  assert.equal(await p.locator('#assignCourse').inputValue(),'unplanned');
  assert.equal(await p.locator('#taskNo').inputValue(),'第 2 题');
  await p.click('#cancel');
  assert.equal(await p.evaluate(()=>window.alanBack()),true);
  await ready(p,'tasks');
  assert.equal(await p.evaluate(()=>window.alanBack()),false);
  await p.goto(entry+'student2');await ready(p,'tasks');
  assert.equal(await p.locator('[data-book]').count(),0);
  assert.equal(await p.locator('#taskCourse').count(),0);
  await p.goto(entry+'student1');await ready(p,'tasks');
  assert.equal(await p.locator('[data-book]').count(),1);
  await p.close();
}

async function main() {
  const edge = ['ProgramFiles(x86)','ProgramFiles','LOCALAPPDATA'].map(key=>process.env[key])
    .filter(Boolean).map(root=>path.join(root,'Microsoft','Edge','Application','msedge.exe'));
  const executablePath = process.env.ALAN_BROWSER_PATH || edge.find(f=>fs.existsSync(f));
  const browser = await chromium.launch({headless:true,executablePath});
  try {
    const failures = [];
    const p = await createPage(browser,failures);
    const old = await seed(p);
    await p.goto(origin + '/assets/index.html');
    await ready(p,'chat');
    assert.deepEqual(await p.evaluate(()=>[db.version,book.id,page().id,page().paper,color]),[2,'old','p1','grid','#245bd5']);
    assert.deepEqual(await ink(p),old.notes.strokes);
    assert.deepEqual(await p.evaluate(()=>cache.read('chats','old-chat')),old.chats);
    console.log('PASS v1 IndexedDB upgrade retains workbook, ink, preferences and chat');
    const saved = await writer(p,old);
    console.log('PASS drawing tools, undo/redo, eraser, paper, focus, tray and persisted ink');
    await shelves(p,saved);
    console.log('PASS course form, assignment status, growth and reload');
    const chatPage = await createPage(browser,failures);
    await chatPage.goto(origin + '/assets/index.html');
    await require('./single-chat.cjs')(chatPage);
    await embeddedWorkbook(browser,failures);
    console.log('PASS embedded phone writing, scoped storage, source binding, synchronization request and back');
    assert.deepEqual(failures,[]);
    console.log('PASS no external requests, unexpected native calls or page errors');
  } finally {
    await browser.close();
  }
}
main().catch(e=>{console.error(e);process.exitCode=1});
