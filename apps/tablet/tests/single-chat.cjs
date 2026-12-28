'use strict';
const assert = require('node:assert/strict');
// Fixed synthetic data in a disposable browser context. Native calls are intercepted.
module.exports = async function testChat(p) {
  const drag=async points=>{
    for(let i=0;i<points.length;i++){
      await p.mouse.move(...points[i],{steps:i?6:1});
      if(!i)await p.mouse.down();
    }
    await p.mouse.up();
  };
  const click = s => p.locator(s).click();
  const waitChat = () => p.waitForFunction(() => $('#scInput') && !$('#scInput').disabled);
  await waitChat();
  await p.evaluate(async () => {
    const t = window.scTest = {pending: [], sent: [], online: true};
    window.AlanNative.call = raw => {
      const {method, params, id} = JSON.parse(raw);
      if (method === 'config') return queueMicrotask(() => alanResult(id, true, {enabled:t.online,connected:true}));
      if (method !== 'ask') throw Error('Unexpected ' + method);
      t.sent.push(params); t.pending.push(id);
    };
    const past = Date.now() - 86400000;
    await cache.write('courses', {id:'math',name:'高等数学'});
    await cache.write('courses', {id:'signals',name:'信号与系统'});
    const first = book.id, a = page().id;
    await AlanHub.patchBook(first,{courseId:'math', name:'积分练习'});
    const note = page();
    note.strokes.push({id:'ink1',width:4,color:'#182c4a',points:[[100,120],[155,167]]});
    const ref = {id:'mistake',box:[100,120,155,167],ids:['ink1'],wrong:'I=e+2',correct:'I=e-2',reason:'注意减号',solution:'分部积分两次'};
    note.corrections = [ref]; save();
    const second = blank('傅里叶分析');
    second.courseId='signals';
    const {pages,...meta}=second;meta.pageIds=pages.map(s=>s.id);
    await cache.write('notes',pages[0]); await cache.write('books',meta); books.push(meta);
    for(let i=0;i<20;i++){
      await cache.write('chats',{id:'legacy'+i,book:first,stamp:past+i,images:[],turns:[
        {me:true,text:i===0?'旧问题含有 $x^2$':'旧课第'+i+'题',online:true},
        {me:false,text:i===0?'历史答案 $x^2$':'旧回复'+i,online:true}
      ]});
    }
    t.ref='ex:'+first+':'+a+':mistake';
    await cache.write('chats',{id:t.ref,kind:'explain',book:first,pageId:a,stamp:past+200,ref,images:[],turns:[
      {me:true,text:'看看我改得对不对',online:true,recheck:true},
      {me:false,text:'改对了，分部积分结果是 $I=e-2$。',review:{ids:['ink1'],observed:'I=e-2',reason:'分部积分结果正确',status:'correct'},online:true}
    ]});
    await cache.write('chats',{id:'old-work',book:second.id,pageId:meta.pageIds[0],stamp:Date.now()-50,images:[],
      turns:[{me:true,text:'信号的卷积公式是什么',online:true},{me:false,text:'要先将其中一个信号反转。',online:true}]});
    await cache.write('chats',{id:'draft',book:first,pageId:a,stamp:past-1,draft:'私有草稿禁止发送',images:[],turns:[]});
    await AlanHub.go('chat');
  });
  const askCount = () => p.evaluate(()=>scTest.sent.length);
  const send = async text => {
    const before = await askCount();
    await p.fill('#scInput',text);
    await click('#scSend');
    await p.evaluate(()=>$('#scSend').click());
    await p.waitForFunction(n => scTest.sent.length > n, before);
    assert.equal(await askCount(),before+1);
    const req=await p.evaluate(()=>scTest.sent.at(-1));
    assert.equal(req.mainChat,true);
    assert.deepEqual(req.images,[]);
    assert.ok(req.prompt.includes(text)&&req.prompt.length<5000);
    assert.ok(!req.prompt.includes('私有草稿禁止发送'));
    return req.prompt;
  };
  const reply = async (text,ok=true) => {
    await p.evaluate(({text,ok})=>alanResult(scTest.pending.shift(),ok,ok?{text,input:18,output:20}:text),{text,ok});
    await p.waitForFunction(()=>!sending);
  };
  assert.equal(await p.locator('.scPair').count(),14);
  await click('.scEarlier');
  assert.equal(await p.locator('.scPair').count(),23);
  await click('#scSearch');
  await p.fill('#scQuery','旧问题含有');
  assert.equal(await p.locator('.scPair').count(),1);
  assert.ok(await p.locator('.scResponse .katex').count());
  await click('#scClear');
  assert.ok(await p.evaluate(()=>AlanChat.reveal('legacy0')));
  assert.ok(await p.locator('[data-record=legacy0]').isVisible());
  await p.fill('#scInput','上次分部积分为什么有个减号？');
  await click('#scContext');
  const parts=await p.locator('.scExcerpt').allTextContents();
  assert.ok(parts.join(' ').includes('信号的卷积'));
  assert.ok(parts.join(' ').includes('分部积分'));
  await click('#scDone');
  assert.equal(await askCount(),0);
  const prompt=await send('上次分部积分为什么有个减号？');
  assert.ok(prompt.includes('分部积分')&&prompt.includes('信号的卷积')&&prompt.includes('高等数学'));
  await reply('上次的结果是 $I=e-2$。');
  assert.ok((await p.innerText('.scList')).includes('上次的结果'));
  assert.ok(await p.evaluate(async()=> (await cache.read('chats')).find(s=>s.kind==='main').turns.every(t=>t.stamp)));
  console.log('PASS legacy timeline, paging/search, cross-subject references and native text-only request');

  await click('#scPick');
  await p.locator('#scRefTabs button').nth(2).click();
  await p.locator('.scRefRow button').filter({hasText:'写笔记'}).first().click();
  await p.fill('#scNote','只引用本条笔记的边界项');
  await click('#scUseNote');
  assert.ok((await send('公式如何整理？')).includes('只引用本条笔记'));
  await reply('连接中断',false);
  assert.equal(await p.inputValue('#scInput'),'公式如何整理？');
  await click('#scContext'); await click('#scPlain');
  const plain=await send('只回答我的问题');
  assert.ok(!plain.includes('只引用本条笔记')&&!plain.includes('【参考'));
  await reply('新的回复');
  await p.evaluate(()=>AlanHub.go('chat'));
  await click('#scPick');
  await p.locator('#scRefTabs button').nth(1).click();
  await click('#scResults .scRefItem');
  assert.ok((await send('检查上一步')).includes('注意减号'));
  await reply('再检查一次正负号。');
  console.log('PASS persisted note, opt-out, draft recovery, manual correction reference');

  await click('.scPair:last-child .scOrigin');
  await p.locator('#explain').waitFor();
  assert.ok((await p.textContent('#correctionReason')).includes('注意减号'));
  await p.fill('#exQuestion','跟进原来的错误');
  await click('#exSend');
  await p.waitForFunction(()=>scTest.pending.length===1);
  await reply('悬浮窗的独立后续回答。');
  await click('#history');await waitChat();
  assert.ok((await p.innerText('.scList')).includes('悬浮窗的独立后续回答'));
  await click('#scCircle');
  await p.waitForFunction(()=>tool==='select');
  const b=await p.locator('#right').boundingBox();
  await drag([[b.x+80,b.y+220],[b.x+240,b.y+270],[b.x+120,b.y+350],[b.x+80,b.y+220]]);
  await p.locator('#tutor').waitFor();
  await p.fill('#prompt','纸上圈选了这里');
  await click('#ask');
  await p.waitForFunction(()=>scTest.pending.length===1);
  await reply('来自纸上的回答。');
  await click('#history');await waitChat();
  assert.ok((await p.innerText('.scList')).includes('来自纸上的回答'));
  await click('.scPair:last-child .scOrigin');
  await p.locator('#tutor').waitFor();
  assert.ok((await p.innerText('#talk')).includes('来自纸上的回答'));
  await click('#history'); await waitChat();
  console.log('PASS correction and screenshot origins, preserved local threads and round trips');
  await p.evaluate(()=>AlanChat.reveal('legacy1'));
  for(const [width,height] of [[1368,912],[980,650],[420,850],[390,820]]){
    await p.setViewportSize({width,height});
    assert.ok(await p.evaluate(()=>{
      const send=$('#scSend').getBoundingClientRect(),feed=$('.scFeed');
      return send.right<=innerWidth+1&&send.bottom<=innerHeight+1&&feed.scrollWidth<=feed.clientWidth+1;
    }), 'layout '+width);
  }
  const total=await askCount();
  await p.fill('#scInput','本机待发文字'); await p.locator('#scInput').blur();
  await p.evaluate(()=>cache.read('prefs','learning-input'));
  await p.reload();await waitChat();
  assert.equal(await p.inputValue('#scInput'),'本机待发文字');
  // The harness treats any native ask during reload as a test failure.
  assert.equal(total,6);
  console.log('PASS four layout sizes, reload, no automatic sends');
};
