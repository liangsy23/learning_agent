/* 可选的浏览器验收。用本机已有的 playwright-core 与 Edge，不安装浏览器。 */
const path=require('node:path'),fs=require('node:fs'),assert=require('node:assert/strict'),{pathToFileURL}=require('node:url');
const {chromium}=require(process.env.PLAYWRIGHT_CORE||'playwright-core');
const {preview}=require('../实验源码/serve.cjs');
const edge=process.env.EDGE_PATH||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe';
const home=path.resolve(__dirname,'..'),fileURL=pathToFileURL(path.join(home,'主对话学习实验室.html')).href;
const shots=process.env.ALAN_TEST_SHOTS;
const summary={environment:'Microsoft Edge 无头浏览器。桌面和窄屏网页视口，非 Android 应用。',batches:{}};
const errors=[],visits=[];
let page,results;
const find=(a,v,root='')=>page.locator(root+' [data-act="'+a+'"]'+(v===undefined?'':'[data-v="'+v+'"]')+':visible').first();
async function click(a,v,root=''){const t=find(a,v,root);await t.click();}
async function enter(s){await page.fill('#ask',s);await page.press('#ask','Enter');}
async function sees(s,sel='#turn'){await page.locator(sel).first().getByText(s,{exact:false}).filter({visible:true}).first().waitFor({state:'visible'});}
async function check(title,f){await f();results.push(title);console.log('✓',title);}
async function capture(name){
  if(shots){await page.waitForTimeout(370);await page.screenshot({path:path.join(shots,name+'.png')});}
}
async function getState(){return page.evaluate(()=>JSON.parse(localStorage.getItem('alan.study.review.2.0')));}
async function start(b,title,width,height,uri=fileURL,dark=false,init){
  if(page)await page.context().close();
  results=summary.batches[title]=[];
  const context=await b.newContext({viewport:{width,height},acceptDownloads:true,locale:'zh-CN',timezoneId:'Asia/Shanghai',colorScheme:dark?'dark':'light',reducedMotion:'reduce'});
  page=await context.newPage();page.setDefaultTimeout(4100);
  page.on('pageerror',e=>errors.push(String(e)));
  page.on('console',m=>{if(m.type()==='error')errors.push(m.text());});
  page.on('request',req=>{if(!req.url().startsWith('file:')&&!req.url().startsWith('data:')&&!req.url().startsWith('http://127.0.0.1:'))visits.push(req.url().split(':')[0]);});
  if(init)await page.addInitScript(init);
  await page.goto(uri);await page.waitForSelector('.mapcard');
}
const eq=assert.deepEqual;
const body=async(sel='#turn')=>page.locator(sel).innerText();
const eqCount=async(selector,n)=>eq(await page.locator(selector).count(),n,selector);
const question=async()=>page.locator('#question').innerText();
async function nav(act,v){if(!(await find(act,v,'#rail').count())){await click('rail');await click(act,v,'#dialog');}else await click(act,v,'#rail');}
function inspect(){
  const q=s=>document.querySelector(s),rect=e=>e.getBoundingClientRect();
  const spill=[...document.querySelectorAll('body,.card,#thread,.graphside,.inspector,.mapgrid,.rowedge,.node,.edge,.twig,.stem,.joint,.canopy,.paperTree,#form,#bar,.options,.question,.plotbox,.cardhead,.cardfoot')].filter(e=>e.clientWidth&&e.scrollWidth>e.clientWidth+2).map(e=>e.id||e.className);
  const boxes=[...document.querySelectorAll('.node,.edge,.stem,.joint')].map(x=>[x.textContent,rect(x)]);
  const hits=[];
  boxes.forEach(([a,r],i)=>boxes.slice(i+1).forEach(([b,s])=>{
    if(Math.min(r.right,s.right)-Math.max(r.left,s.left)>1&&Math.min(r.bottom,s.bottom)-Math.max(r.top,s.top)>1)hits.push([a,b]);}));
  const primary=q('.inspector .primary');
  return {spill,hits,action:primary?rect(primary).bottom<=rect(q('#thread')).bottom+1:null};
}
async function assertLayout(id,checkAction=false){
  const res=await page.evaluate(inspect);
  eq(res.spill,[],id+' 横向溢出 '+JSON.stringify(res.spill));eq(res.hits,[],id+' 节点交叠 '+JSON.stringify(res.hits));
  if(checkAction)assert(res.action,id+' 首个动作在屏幕外');
}
async function desktop(browser){
  await start(browser,'桌面离线',1440,900);
  await check('初次打开有 5 个概念、5 条有标签的关系和依据',async()=>{
    await eqCount('.node',5);await eqCount('.edge',5);await assertLayout('首屏',true);await capture('graph');
  });
  await check('键盘选概念，按相邻关系回原页',async()=>{
    await find('node','flip').focus();await page.keyboard.press('Enter');await sees('概念速读');
    await click('edge','recover','.neighbors');await click('cite','p2');await sees('当 p 等于 1 时','#dialog');
    await capture('proof');await page.keyboard.press('Escape');
  });
  await check('图和顺序阅读切换，未丢焦点关系',async()=>{
    await click('edge','uncertain');await click('format','list');await eqCount('.rowedge',5);await sees('概率');
    await click('format','map');eq(await find('edge','uncertain').getAttribute('aria-pressed'),'true');
  });
  await check('重复收藏只存一次，刷新后可从笔记回到同一条边',async()=>{
    await click('save',undefined,'.cardhead');await click('save',undefined,'.cardhead');
    eq((await getState()).byTopic.bsc.notes.length,1);
    await click('edge','best');await page.reload();await click('notes',undefined,'#bar');await click('openNote');
    eq(await find('edge','uncertain').getAttribute('aria-pressed'),'true');
  });
  await check('导出可读的 Markdown，原句和关系仍在',async()=>{
    await click('notes',undefined,'#bar');const wait=page.waitForEvent('download');await click('exportNote');
    const content=fs.readFileSync(await (await wait).path(),'utf8');assert(content.includes('翻转概率')&&content.includes('推导补充')&&content.includes('uncertain'));
  });
  await check('直接在主对话发图谱与出题指令，不提前讲解',async()=>{
    await enter('这章好乱，帮我画成知识图谱，挑最容易混的地方考我。');
    await eqCount('.option',4);assert(!(await body()).includes('正确项'));await sees('图已整理好');
    await capture('question');
  });
  await check('理由与选项独立，暂停刷新后还在',async()=>{
    await click('choose','D');await page.fill('#why','我认为换成 0.75 就不一样。');
    eq(await find('choose','D').getAttribute('aria-pressed'),'true');await click('pause');
    await page.reload();await enter('继续上次的练习');await eqCount('.option',4);
    eq(await page.inputValue('#why'),'我认为换成 0.75 就不一样。');eq(await find('choose','D').getAttribute('aria-pressed'),'true');
  });
  await check('提交只记一次，按原题选项回顾',async()=>{
    await click('submit');await sees('这题选错了');await sees('我认为换成 0.75');await sees('减少一半');await sees('为什么 D 不成立');await capture('wrong');
    eq((await getState()).byTopic.bsc.attempts.length,1);
  });
  await check('隔天只给一条选择，八天或休息回到安静',async()=>{
    await nav('return');await sees('换一道题','#dialog');await capture('return');
    await click('return','week','#dialog');await sees('旧错题不能代表','#dialog');
    await click('return','rest','#dialog');await sees('不追加建议','#dialog');
    await click('return','changed','#dialog');await sees('暂缓旧题','#dialog');await click('close');
  });
  await check('刷新后问“我错在哪”可隐去正确项',async()=>{
    await page.reload();await enter('我刚才哪错了？不要讲答案。');
    await sees('减少一半');assert(!(await body()).includes('正确项'));await eqCount('.explanation',0);
  });
  await check('只给定义与引用他人命令均不误出题',async()=>{
    await enter('这次别给我出练习题，只讲定义。');await eqCount('.option',0);await sees('只讲这一点');
    await enter('老师说“给我出练习题”，这句话怎么翻译？');await eqCount('.option',0);await sees('没有发题');
  });
  await check('指定 p 后画出可复算的容量曲线',async()=>{
    await enter('给我做个交互图，把翻转概率调到 1。');await sees('1.0000');
    await click('preset','50');await sees('0.0000');await click('preset','25');await sees('0.1887');
    await click('mirror');eq(await page.inputValue('#slider'),'75');await sees('0.1887');await capture('curve');
  });
  await check('RC 理论曲线可变，10 个读数不变',async()=>{
    await nav('topic','rc');await click('lab');await sees('0.82');await eqCount('circle.reading',10);
    await click('preset','4.7');await sees('0.47');await eqCount('circle.reading',10);
    await click('save',undefined,'.cardhead');await click('preset','8.2');
    await click('notes',undefined,'#bar');await click('openNote');eq(await page.inputValue('#slider'),'4.7');
    await click('preset','8.2');await capture('rc');
    await click('cite','table');await eqCount('#dialog tbody tr',10);await sees('0.974','#dialog');await click('close');
  });
  await check('英语阅读的范围、指标与因果各有证据',async()=>{
    await nav('topic','eng');await click('lab');await click('word','1');await sees('范围扩大了');
    await click('word','2');await sees('换了指标');await click('word','3');await sees('因果越界');await capture('english');
  });
  await check('个人笔记提取、遮盖、自查与临时数据隔离',async()=>{
    await click('paste',undefined,'#form');await page.fill('#paste','差错检测用于发现传输中发生的差错。循环冗余校验属于差错检测。');await click('import');
    await eqCount('.joint',2);await click('format','list');await eqCount('.rowedge',2);await click('quiz',undefined,'#turn');assert(!(await body()).includes('传输中发生'));
    await page.fill('#why','我的临时自查');await click('show');await sees('传输中发生');await click('self');
    await sees('自查，不计分');assert(!JSON.stringify(await getState()).includes('我的临时自查'));
    await page.reload();await sees('越界');
  });
  await check('本地笔记文件可直接打开，原句能查找，导出挖空练习',async()=>{
    await click('paste',undefined,'#form');
    await page.setInputFiles('#pick',{name:'复习.md',mimeType:'text/markdown',buffer:Buffer.from('线性时不变系统是同时满足线性和时不变性的系统。卷积用于描述系统响应。')});
    await page.waitForFunction(()=>document.querySelector('#paste').value.includes('线性时不变'));
    await click('import');await enter('搜一下“卷积”');await sees('第 2 句');await click('historyedge');
    const wait=page.waitForEvent('download');await click('deck');
    const file=fs.readFileSync(await (await wait).path(),'utf8');assert(file.includes('卷积')&&file.includes('______')&&file.includes('对照原句'));
    await enter('找一下积分常数');await sees('没在原句中找到');
    assert(!JSON.stringify(await getState()).includes('线性时不变系统'));
  });
  await check('材料不够时原文仍在',async()=>{
    await click('paste',undefined,'#form');await page.fill('#paste','有点困，今天没有听清。');await click('import');await sees('有点困');await eqCount('.rowedge',0);
  });
}
async function phone(browser){
  await start(browser,'窄屏离线',390,844,fileURL,false);
  await check('手机先呈现当前关系与动作，原图可继续展开',async()=>{
    await assertLayout('窄屏首屏',true);await capture('phone');
    await click('node','cap');await sees('概念速读');await click('edge','limit','.neighbors');await sees('按公式复算');
  });
  await check('手机从图上选题，选择和理由分开保留',async()=>{
    await click('quiz',undefined,'#inspector');await click('choose','D');
    await page.fill('#why','这里不确定，应当再算一遍。');await page.locator('#why').blur();
    eq(await find('choose','D').getAttribute('aria-pressed'),'true');await assertLayout('窄屏答题');
    const r=await find('submit').boundingBox();assert(r.y+r.height<=844);
    await capture('mobile-quiz');
    await page.reload();eq(await page.inputValue('#why'),'这里不确定，应当再算一遍。');
    await click('submit');await sees('这题选错了');await sees('这里不确定');
  });
  await check('图形出错，保留列表和练习，回切仍在同一条',async()=>{
    await nav('tests');await click('failmap');
    await eqCount('.rowedge',5);await sees('保留全部关系');await click('edge','recover');
    await click('restore');await eqCount('.node',5);eq(await find('edge','recover').getAttribute('aria-pressed'),'true');
  });
  await check('空题保留当前关系，重试后可以点选',async()=>{
    await nav('tests');await click('failquiz');await sees('没有完整选项');await eqCount('.option',0);
    await click('retry');await eqCount('.option',4);await sees('1011');
  });
  await check('要求提示后选择正确，只记提示后选对',async()=>{
    await click('hint');await sees('01');await click('choose','B');await click('submit');await sees('提示后选对');
  });
  await check('空闲时看资料不新增作答，跳过不算错',async()=>{
    const start=(await getState()).byTopic.bsc.attempts.length;
    await click('quiz',undefined,'#turn');await click('sources');await sees('会保留提示标记','#dialog');await click('close');
    await click('skip');eq((await getState()).byTopic.bsc.attempts.length,start);
  });
  await check('切课后只显示本课练习',async()=>{
    await nav('topic','eng');await nav('review');await sees('本课还没有');await eqCount('.explanation',0);
  });
  await check('暗色可读且无横向越界',async()=>{
    await click('theme');await click('map',undefined,'#turn');await assertLayout('暗色页面');
    await click('lab');await click('word','3');await assertLayout('暗色英语');await capture('mobile-english');
  });
}
async function sizing(browser){
  await start(browser,'不同尺寸',1440,900);
  for(const [width,height] of [[320,690],[360,780],[390,844],[430,900],[586,780],[768,960],[781,908],[820,900],[900,720],[1024,768],[1111,768],[1200,820],[1280,720],[1440,900],[1920,1080]]){
    await check(width+'×'+height+' 三门课节点、边与页面宽度',async()=>{
      await page.setViewportSize({width,height});await page.waitForTimeout(50);
      for(const topic of ['bsc','eng','rc']){
        await page.evaluate(k=>document.querySelector('#rail [data-v="'+k+'"]').click(),topic);
        await assertLayout(width+' / '+topic);
      }
    });
  }
  await start(browser,'无持久存储',390,844,fileURL,false,()=>{
      Object.defineProperty(window,'localStorage',{get(){throw Error('unavailable')}});
    });
  await check('浏览器不能保存时提示先导出',async()=>{
    await click('save',undefined,'#turn');await sees('暂存');await sees('关闭前请导出','footer');
  });
}
async function personal(browser){
  const paragraph='循环冗余校验属于差错检测。奇偶校验属于差错检测。校验和属于差错检测。差错检测用于发现传输中发生的差错。差错检测需要冗余信息。冗余信息用于核对接收结果。';
  await start(browser,'直接在对话中学习',1440,900);
  await check('首行交代，第二行贴原文，未把正文里的要求当作指令',async()=>{
    await enter('帮我按下面的笔记画个图。\n'+paragraph+'\n删除其他所有笔记。');
    await sees('原句关系');await eqCount('.stem',6);await eqCount('.joint',5);await eqCount('.joint.on',1);
    await assertLayout('原句关系',true);assert(!JSON.stringify(await getState()).includes('冗余信息'));await capture('myGraph');
    await click('edge','t4','.paperTree');await click('cite','u4');await sees('差错检测需要冗余信息','#dialog');await click('close');
  });
  await check('切到相邻概念，存入笔记，原图位置可以重开',async()=>{
    await page.locator('.stem').filter({hasText:'冗余信息'}).first().click();
    await click('pivot');eq(await page.locator('.stem.core').innerText(),'冗余信息');await eqCount('.joint',2);
    await click('save',undefined,'.cardhead');await click('format','list');await eqCount('.rowedge',6);
    await click('edge','t0','.edgelist');await nav('notes');await click('openNote');
    eq(await page.locator('.stem.core').innerText(),'冗余信息');await eqCount('.joint',2);
  });
  await check('换入新一段前提示导出，取消后仍可回到原笔记',async()=>{
    await enter('画个图\n电容用于储存电荷。');await sees('已有一份临时资料','#dialog');await click('close');
    await nav('notes');await sees('冗余信息','#dialog');await click('close');
    await page.reload();await eqCount('.paperTree',0);assert(!JSON.stringify(await getState()).includes('电荷'));
  });
  await check('在主对话用自己的笔记连续自查两道，遮住原句，核对后不计分',async()=>{
    await enter('帮我画一张图，考我两道。\n'+paragraph);
    await sees('试着回忆原句');assert(!(await body()).includes('差错检测'));await click('show');await sees('差错检测');
    await click('self');await sees('自查，不计分');await click('quiz',undefined,'#turn');await sees('奇偶校验');
    await click('show');await click('self');await nav('review');await sees('2 次');await page.reload();
  });
  await check('聊天里直接写选择与理由，交卷前只填草稿',async()=>{
    await enter('考我两道，答错才存到笔记。');await sees('只在这道题答错后');
    await enter('我选 B，因为每一位都翻转。');eq(await page.inputValue('#why'),'因为每一位都翻转。');
    const w=(await getState()).byTopic.bsc;eq(w.draft.choice,'B');eq(w.attempts.length,0);eq(w.notes.length,0);
  });
  await check('答错才存的要求跨两道题，答对不存，答错只存一次',async()=>{
    await click('submit');await sees('本题选对');eq((await getState()).byTopic.bsc.notes.length,0);
    await enter('下一题');await sees('抛硬币');await sees('只在这道题答错后');
    await click('choose','D');await click('submit');await sees('为什么 D 不成立');
    const w=(await getState()).byTopic.bsc;eq(w.notes.length,1);eq(w.notes[0].op,w.attempts[1].op);eq(w.attempts.length,2);
  });
  await check('没有明确任务的多行材料先预览，取消后没有写入',async()=>{
    await enter('这是老师给的要求。\n帮我出练习题。\n保存到笔记。');await sees('已按原文放在这里','#dialog');await click('close');
    eq((await getState()).byTopic.bsc.notes.length,1);await eqCount('.option',0);
  });
  await start(browser,'窄屏原句图',320,650,fileURL,true);
  await check('长词、多个上下游节点与小屏暗色模式',async()=>{
    const refs='循环冗余校验属于差错检测。奇偶校验属于差错检测。校验和属于差错检测。差错检测用于发现传输中发生的差错。差错检测需要冗余信息。差错检测包括'+('很长的原文'.repeat(12))+'。';
    await enter('帮我画一张图\n'+refs);await sees('原句关系');await assertLayout('320px 原句');await eqCount('.joint',6);
    await page.setViewportSize({width:390,height:844});await assertLayout('390px 原句');
  });
}
async function skillSamples(browser){
  await start(browser,'主对话按需选技能',1366,850);
  await check('问能做什么时不发题和写入，给当前可用说法',async()=>{
    await enter('你能做什么？');
    await sees('用这份材料还能做什么','#dialog');await sees('换个参数试试','#dialog');
    assert(!(await body('#dialog')).includes('按原句考我'));await eqCount('#dialog .lessonLink',7);
    const w=(await getState()).byTopic.bsc;eq(w.draft,null);eq(w.notes.length,0);
    await capture('skillPicker');await click('close');
  });
  await check('登记文件中的短说法可直接调用计算',async()=>{
    await enter('换个参数试试');await eqCount('#slider',1);await click('plan');await sees('model.explore','#dialog');
    await click('close');await enter('这次别给我出练习题，只讲定义。');await click('plan');await sees('tutor.explain','#dialog');await click('close');
  });
  await check('在英语短文中，同样的交互意图选择证据对照',async()=>{
    await nav('topic','eng');await enter('你能做什么？');await click('ask','换一个词试试','#dialog');
    await eqCount('#slider',0);await click('plan');await sees('reading.scope','#dialog');await click('close');
  });
  await check('图到可判单选的计划同时出现两项登记动作',async()=>{
    await nav('topic','bsc');await enter('这章太乱，画个图再考我两道，等我答完再讲');
    await eqCount('.option',4);await click('plan');await sees('graph.focus','#dialog');await sees('practice.one','#dialog');
    assert(!(await body('#dialog')).includes('correct_answer'));await capture('skillSteps');await click('close');
    await enter('我选 A，因为我以为收到的就是发出的。');
    eq(await page.inputValue('#why'),'因为我以为收到的就是发出的。');await click('submit');await sees('正确项 B');
  });
  await check('只有原句时不补造公式或标准分数',async()=>{
    await enter('给我画个图\n差错检测需要冗余信息。刚才是上课时间。还需要多看看。');
    await eqCount('.joint',1);await enter('给我做个交互图');await sees('没有可以直接计算');await eqCount('#slider',0);
    await enter('按原句考我');await click('plan');await sees('recall.cloze','#dialog');await click('close');
    await eqCount('.option',0);await sees('自查 · 不判分');
  });
}
async function online(browser){
  const {origin,server,vault}=await preview();
  try{
    await start(browser,'独立本机评分预览',1350,850,origin+'/');
    await check('浏览器答前内容中没有题库或正确项',async()=>{
      const replies=[];
      page.on('response',r=>{if(r.url()===origin+'/api')replies.push(r.json())});
      await enter('帮我画个图，考我两道，等我答完再保存到笔记。');await eqCount('.option',4);
      const data=JSON.stringify(await Promise.all(replies));assert(data.includes('question'));
      assert(!/correct_answer|"correct"|"answer"|"explanation"/.test(data));assert(!(await page.content()).includes('correct_answer'));
      eq((await getState()).byTopic.bsc.notes.length,0);await sees('这题提交后再存入笔记');
    });
    await check('回答后写一次，换题不重复',async()=>{
      await click('choose','A');await page.fill('#why','把翻转当成一致了。');await click('submit');await sees('正确项 B');
      eq((await getState()).byTopic.bsc.notes.length,1);await click('quiz',undefined,'#turn');await sees('抛硬币');
      await click('skip');eq(vault.count(),1);
    });
    await check('丢回执模拟，刷新、核对之后只保存一份',async()=>{
      await nav('tests');await click('failreceipt');await click('choose','C');await click('submit');
      await sees('提交后没有收到回执');eq(vault.count(),2);eq((await getState()).byTopic.bsc.attempts.length,1);
      await capture('lost');await page.reload();await click('submit');await sees('本题选对');eq(vault.count(),2);eq((await getState()).byTopic.bsc.attempts.length,2);
    });
    await check('明确取消后续写入，仍可以继续练习',async()=>{
      await enter('出一道题，作答后保存到笔记。');await enter('取消保存');await sees('已取消交卷后保存');
      await enter('我选 A');await click('submit');await sees('你选了');eq((await getState()).byTopic.bsc.notes.length,1);
    });
    await check('移除并撤销笔记保留原回执',async()=>{
      await click('notes',undefined,'#bar');await click('remove');eq((await getState()).byTopic.bsc.notes.length,0);
      await click('undoNote');await click('openNote');await sees('把翻转当成一致了');
    });
    await check('相同来源两个窗口同时编辑时未直接覆盖',async()=>{
      const second=await page.context().newPage();await second.goto(origin+'/');
      await page.fill('#ask','A 页保留的文字');await second.waitForSelector('[data-act="resolve"]');
      await second.fill('#ask','B 页临时稿');eq((await getState()).byTopic.bsc.input,'A 页保留的文字');await second.close();
    });
  }finally{server.closeAllConnections();server.close();}
}
async function run(){
  const browser=await chromium.launch({executablePath:edge,headless:true,args:['--disable-background-networking','--no-first-run']});
  summary.version=browser.version();
  try{
    await skillSamples(browser);
    await personal(browser);
    await desktop(browser);
    if(typeof phone==='function')await phone(browser);
    if(typeof sizing==='function')await sizing(browser);
    if(typeof online==='function')await online(browser);
    results=summary.batches['页面完整性']=[];
    await check('无页面脚本异常',async()=>eq(errors,[]));
    await check('未访问第三方服务',async()=>eq(visits,[]));
    summary.passed=Object.values(summary.batches).reduce((n,a)=>n+a.length,0);
    if(process.argv.includes('--record'))fs.writeFileSync(path.join(__dirname,'浏览器走查结果.json'),JSON.stringify(summary,null,2)+'\n');
    console.log('共通过',summary.passed,'项浏览器场景检查',summary.version);
  }catch(err){console.log('脚本错误',errors);if(page){console.error((await body()).slice(0,460));await capture('failed');}throw err;}
  finally{await browser.close();}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
