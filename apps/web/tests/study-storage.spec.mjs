import {test,expect} from '@playwright/test';
import {createHash, randomUUID} from 'node:crypto';
import {readFileSync} from 'node:fs';
const button=(where,name)=>where.getByRole('button',{name,exact:true});
const room=page=>page.getByRole('dialog',{name:'课堂录音'});
const pdf=page=>page.frameLocator('iframe[title="课件原页"]');

async function prepare(page,{scheduled=true,cloud=true}={}){
 const errors=[],uploads=[],snapshots=[],marks=[],calls=[],course=randomUUID(),other=randomUUID(),asset=randomUUID(),term=randomUUID(),cid=randomUUID();
 const file={id:asset,course_id:course,name:'微积分讲义.pdf',course:'理科导论',size:3584};
 const courses=[{id:course,term_id:term,term:'春季',name:file.course},{id:other,term_id:term,term:'春季',name:'艺术史'}];
 const now=Math.floor(Date.now()/1000);
 const lesson=(n,starts,location)=>({id:randomUUID(),course:courses[n].name,course_id:courses[n].id,location,starts,ends:starts+1800,material_id:n?null:file.id});
 const lessons=scheduled?[lesson(0,now-100,'甲101'),lesson(1,now+1800,'乙202'),lesson(1,now+604800,'丙303')]:[];
 const rec=randomUUID(),second=randomUUID();
 const audio=Buffer.alloc(32044);
 audio.write('RIFF');audio.writeUInt32LE(32036,4);audio.write('WAVEfmt ',8);audio.writeUInt32LE(16,16);
 audio.writeUInt16LE(1,20);audio.writeUInt16LE(1,22);audio.writeUInt32LE(16000,24);audio.writeUInt32LE(32000,28);
 audio.writeUInt16LE(2,32);audio.writeUInt16LE(16,34);audio.write('data',36);audio.writeUInt32LE(32000,40);
 const sha256=createHash('sha256').update(audio).digest('hex');
 const recordings=cloud?[{id:rec,lesson_id:lessons[0].id,status:'failed',error:'转写超时',size:audio.length,received:audio.length,sha256,
   marks_ms:[400],audio_available:true},{id:second,lesson_id:lessons[1].id,status:'failed',audio_available:false,size:44,received:44}]:[];
 const state={cid,turns:[],messages:[],course,file,courses,lessons,asset,rec,recordings,errors,uploads,snapshots,marks,calls,notes:[],current:null,validHash:false};
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/api/**',async route=>{
  const req=route.request(),url=new URL(req.url()),path=url.pathname.slice(5),method=req.method();
  const json=value=>route.fulfill({json:value});
  calls.push(method+' '+path);
  if(path==='me')return json({id:'student',name:'同学'});
  if(path==='files'&&method==='POST'){
   uploads.push(Object.fromEntries(url.searchParams));
   if(uploads.length===1)return route.abort('connectionfailed');
   return json(file);
  }
  if(path==='files')return json(state.files||[file]);
  if(path==='files/'+asset+'/assignment'){
   const assigned=req.postDataJSON().course_id;
   file.course_id=assigned;file.course=courses.find(c=>c.id===assigned)?.name||null;
   return json(file);
  }
  if(path==='workspace/library-search'){
   state.searches=(state.searches||0)+1;
   if(state.searches===1)return json({matches:[],pending:1,incomplete:0});
   return json({pending:0,incomplete:0,matches:[{source:{asset_id:asset,page:18,course_id:course,name:file.name},
      title:file.name,snippet:'LOAD_18'}]});
  }
  if(path==='classroom/courses')return json(courses);
  if(path==='classroom/terms')return json([{id:term,name:'春季'}]);
  if(path==='classroom/lessons')return json(lessons);
  if(path==='classroom/recordings')return json(recordings);
  if(path==='classroom/courses/'+course)return json(courses[0]);
  if(path.endsWith('/style'))return json(Object.assign(courses[0],req.postDataJSON()));
  if(path.endsWith('/products'))return json([
    {id:'book',kind:'book',title:'第7题 透射波'},
    {id:'trial',conversation:cid,kind:'wave',title:'第8题 反射',state:{kind:'wave',z0:50,zl:25,voltage:3,phase:.1}}
  ]);
  if(path.endsWith('/audio')){
    const bytes=state.audio||audio;
    // Keep the 43-minute WAV seekable without sending all 20 MB through the
    // browser automation protocol on each metadata request or seek.
    const range=req.headers().range?.match(/^bytes=(\d+)-(\d*)$/);
    const first=Number(range?.[1]||0);
    if(first>=bytes.length)return route.fulfill({status:416,headers:{'content-range':'bytes */'+bytes.length}});
    const end=range?Math.min(bytes.length,first+256*1024,range[2]?Number(range[2])+1:bytes.length):bytes.length;
    return route.fulfill({contentType:'audio/wav',status:range?206:200,headers:{
      'accept-ranges':'bytes','content-length':String(end-first),
      ...(range?{'content-range':'bytes '+first+'-'+(end-1)+'/'+bytes.length}:{}),
    },body:bytes.subarray(first,end)});
  }
  if(path.endsWith('/verify'))return json({sha256:state.validHash?sha256:'broken',size:audio.length});
  if(path.endsWith('/archive'))return json(Object.assign(recordings[0],{archived:true,archived_course:file.course,lesson_id:null}));
  if(path==='classroom/recordings/'+rec&&method==='DELETE'){recordings.shift();return json({})}
  if(path.endsWith('/turns')){
   const turn=req.postDataJSON();
   state.turn=turn;state.turns.push(turn);
   const workspace=snapshots.find(s=>s.workspace_ref===turn.workspace_ref);
   state.messages.push({id:randomUUID(),run_id:turn.id,role:'user',text:turn.text,
     data:{context:{source:turn.source,workspace_ref:turn.workspace_ref,workspace}}});
   return json({id:turn.id,state:'completed',answer:''});
  }
  if(path==='workspace/methods')return json({items:[]});
  if(path==='agent/current'||path==='agent/conversations/'+cid)return json({id:cid,title:'学习对话',active_run:null,messages:state.messages});
  if(path==='agent/assessment')return json(null);
  if(path==='workspace/reading-state'){
   if(method==='PUT')state.current=req.postDataJSON();
   return json(state.current);
  }
  if(path.endsWith('/revision'))return json({revision:'9'.repeat(64)});
  if(path.endsWith('/pdf'))return route.fulfill({contentType:'application/pdf',body:state.pdf||readFileSync('tests/reader.pdf')});
  if(path==='workspace/context-snapshots'){
    const snapshot={...req.postDataJSON(),workspace_ref:randomUUID(),title:file.name};
    snapshots.push(snapshot);return json(snapshot);
  }
  if(path.startsWith('workspace/context-snapshots/'))return json(snapshots.find(s=>path.endsWith(s.workspace_ref)));
  if(path==='workspace/notes'&&method==='POST'){
    const body=req.postDataJSON(),note={...body,id:body.id||randomUUID(),revision:1};
    if(body.snapshot_id)note.source.snapshot_id=body.snapshot_id;
    state.notes.push(note);return json(note);
  }
  if(path==='workspace/notes')return json(state.notes);
  if(path==='workspace/selection-edit')return json({replacement:'替换后的建议'});
  if(path.startsWith('workspace/notes/')&&method==='DELETE'){
    state.deleted=state.notes.find(n=>path.endsWith(n.id));state.notes=state.notes.filter(n=>n!==state.deleted);
    return route.fulfill({status:204});
  }
  if(path.endsWith('/undelete')){state.notes.push(state.deleted);return json(state.deleted)}
  if(path.endsWith('/history'))return json([{revision:1,title:'第一版',created:Date.now()}]);
  if(path.endsWith('/history/1'))return json({revision:1,title:'第一版',content:'较早的版本'});
  if(path.endsWith('/restore')){
    state.restore=req.postDataJSON();Object.assign(state.notes[0],{revision:3,title:'第一版',content:'较早的版本'});return json(state.notes[0]);
  }
  if(path.startsWith('workspace/notes/')&&method==='PUT'){
   const payload=req.postDataJSON(),note=state.notes.find(n=>path.endsWith(n.id));state.lastWrite={path,payload};
   if(payload.revision!==note.revision)return route.fulfill({status:409,json:{detail:'检测到另一稿'}});
   return json(Object.assign(note,payload,{revision:note.revision+1}));
  }
  if(path==='workspace/annotation'&&method==='PUT'){
   const body=req.postDataJSON(),mark=state.annotation;
   if(mark.annotation_version!==body.version)return route.fulfill({status:409,json:{detail:'原页有更新'}});
   const answer={asset_id:body.asset_id,page:body.page,annotation:body.content,previous_annotation:mark.annotation,
     annotation_version:createHash('sha256').update(body.content).digest('hex')};
   state.annotation=answer;return json(answer);
  }
  if(path==='workspace/materials/'+asset && url.searchParams.get('annotation_only')){
   state.annotation??={asset_id:asset,page:Number(url.searchParams.get('page')),annotation:'原来的批注',annotation_version:'7'.repeat(64)};
   return json(state.annotation);
  }
  if(path.startsWith('workspace/notes/'))return json(state.notes.find(n=>path.endsWith(n.id))||[]);
  if(path.startsWith('workspace/annotation'))return json({content:'',version:0});
  if(path==='agent/study-now')return json({muted:[]});
  return json([]);
 });
 return state;
}

test('课次状态随刷新切换，取消后不再显示上课，多份资料只开明确绑定的课件',async({page})=>{
 const state=await prepare(page,{cloud:false});
 const now=Date.parse('2026-12-16T12:00:00+08:00')/1000;
 await page.clock.setFixedTime(now*1000);
 const lesson={...state.lessons[0],starts:now-300,ends:now+600};
 const earlier={...lesson,id:randomUUID(),starts:now-2400,ends:now-600};
 const later={...lesson,id:randomUUID(),starts:now+1200,ends:now+2400};
 state.files=[{...state.file,id:randomUUID(),lesson_id:lesson.id,name:'同课次练习.pdf'},
   {...state.file,lesson_id:lesson.id}];
 const show=async(label,...rows)=>{
   state.lessons.splice(0,state.lessons.length,...rows);
   await page.goto('/courses');
   await expect(page.locator('.lh-state strong')).toHaveText(label);
 };
 await show('正在上课',lesson);
 await expect(page.locator('.lh-slot')).toContainText('11:55');
 await expect(page.locator('.lh-slot')).toContainText('12:10');
 await button(page,'打开课件').click();
 await expect(page).toHaveURL(new RegExp('asset='+state.asset));
 await show('正在上课',{...lesson,material_id:null});
 await expect(button(page,'打开课件')).toHaveCount(0);
 await show('课间休息',earlier,{...lesson,cancelled:true},later);
 await show('今天的课都结束了',earlier);
 await show('今天没有课',{...lesson,starts:now+86400,ends:now+88200});
 await show('还没有课表',{...lesson,cancelled:true});
 await page.route('**/api/classroom/lessons',route=>route.fulfill({status:503,json:{detail:'课表暂时无法同步'}}));
 await show('课表暂时不可用');
 await expect(page.locator('.lh-slot')).toHaveCount(0);
 expect(state.errors).toEqual([]);
});

test('课程内只回听本门课的原声',async({page})=>{
 const state=await prepare(page);
 for(const [index,course] of state.courses.entries()){
   const rec=state.recordings[index];
   Object.assign(rec,{audio_available:true,status:'ready',error:null});
   await page.goto('/courses?course='+course.id);
   await page.getByText('课堂记录 (1)',{exact:true}).click();
   await button(page,'录音与转写').click();
   const audio=page.locator('.workspace-audio audio');
   await expect(audio).toHaveAttribute('src','/api/classroom/recordings/'+rec.id+'/audio');
   await audio.evaluate(el=>{el.muted=true;return el.play()});
   await expect.poll(()=>audio.evaluate(el=>el.currentTime)).toBeGreaterThan(0);
 }
 expect(state.errors).toEqual([]);
});

test('当前课、下一节、排列和周次返回，课程封面与成果入口',async({page})=>{
 const state=await prepare(page);
 await page.goto('/courses');
 await expect(page.locator('.lh-slot')).toHaveCount(2);
 await expect(page.locator('.lh-slot').first()).toContainText('甲101');
 await expect(page.locator('.lh-slot').last()).toContainText('乙202');
 await expect(button(page,'打开课件')).toBeVisible();
 await expect(page.locator('.lh-recent')).toHaveCount(0);
 for(const layout of ['书架','列表','紧凑']){
   await button(page,layout).click();
   await expect(page.locator('.lh-cover strong')).toHaveText(['理科导论','艺术史']);
 }
 await page.reload();await expect(button(page,'紧凑')).toHaveAttribute('aria-pressed','true');
 await page.locator('.lh-state').click();await button(page,'下一周').click();
 const week=page.getByRole('dialog',{name:'周课表'});
 await week.getByText('艺术史',{exact:true}).first().click();
 await expect(page.locator('.desktop-breadcrumb strong')).toHaveText('艺术史');
 await page.locator('.workspace-back').click();
 await expect(week).toContainText('丙303');
 await button(week,'收起').click();
 await page.locator('.lh-cover').first().click();
 await button(page,'更多课程选项').click();await button(page,'编辑课程信息').click();
 await page.locator('input[name=category]').fill('人文');await page.locator('select[name=cover]').selectOption('pages');
 await button(page,'保存课程').click();await expect.poll(()=>state.courses[0].category).toBe('人文');expect(state.courses[0].cover).toBe('pages');
 await page.getByText('课堂记录 (1)',{exact:true}).click();
 await expect(page.getByRole('link',{name:'批量导出原声 ZIP'})).toHaveAttribute('href','/api/classroom/courses/'+state.course+'/audio.zip');
 await button(page,'录音与转写').waitFor();
 await page.getByText('作业与成果',{exact:true}).click();
 await expect(button(page,'打开作业')).toBeVisible();
 await page.getByPlaceholder('按题号或标题查找作业、试算与报告').fill('8题');
 await expect(button(page,'打开作业')).toHaveCount(0);
 await button(page,'打开试算').click();await expect(button(page,'收起试算')).toBeVisible();
 await button(page,'更多课程选项').click();await button(page,'删除课程').click();
 await expect(page.getByText(/1 条课堂原声会解除课程关联并归档/)).toBeVisible();
 await expect(page.getByRole('link',{name:'批量导出此课全部原声'})).toHaveAttribute('href','/api/classroom/courses/'+state.course+'/audio.zip');
 await button(page,'取消').click();
 expect(state.errors).toEqual([]);
});

test('课件上传断网重试仍对准原课程和上传编号',async({page})=>{
 const state=await prepare(page);
 await page.goto('/courses?course='+state.course);
 const chooser=page.waitForEvent('filechooser');await button(page,'上传课件').click();
 await (await chooser).setFiles({name:state.file.name,mimeType:'application/pdf',buffer:readFileSync('tests/reader.pdf')});
 await button(page,'重试上传').click();await expect.poll(()=>state.uploads.length).toBe(2);
 expect(state.uploads[0]).toEqual(state.uploads[1]);
 expect(state.uploads[1].course_id).toBe(state.course);
 expect(state.uploads[1].upload_id).toBeTruthy();
 await expect(page.locator('iframe[title="课件原页"]')).toBeVisible();
 await expect(button(page,'重试上传')).toHaveCount(0);
 expect(state.errors).toEqual([]);
});

test('云端原声核验、下载、释放、归档和删除确认',async({page})=>{
 const state=await prepare(page);
 await page.goto('/courses');await button(page,'课堂录音').click();
 const dialog=room(page);
 await expect(dialog.locator('.calm-recordings>div')).toHaveCount(2);
 await expect(dialog).toContainText('本机和云端均无可用原声');
 await expect(dialog).toContainText('标记 0:00');
 await dialog.getByPlaceholder('按课程或日期筛选录音').fill('理科导论');
 await expect(dialog.locator('.calm-recordings>div')).toHaveCount(1);
 await button(dialog,'重试转写').click();
 await expect.poll(()=>state.calls.filter(s=>s.endsWith('/process')).length).toBe(1);
 expect(state.calls.some(s=>s.includes('/chunk'))).toBe(false);
 Object.assign(state.recordings[0],{segments:[{start_ms:0,end_ms:950,text:'已转写'}],error:'整理超时'});
 await button(dialog,'刷新云端').click();
 await expect(dialog).toContainText('整理超时');await button(dialog,'重试整理').click();
 await expect.poll(()=>state.calls.filter(s=>s.endsWith('/process')).length).toBe(2);
 expect(state.calls.some(s=>s.includes('/chunk'))).toBe(false);
 await button(dialog,'下载原声到本机').click();
 await expect(dialog.getByLabel('回听本机原声')).toBeVisible();
 page.on('dialog',dialog=>dialog.accept());
 await button(dialog,'释放本机副本').click();
 await expect(dialog).toContainText('本机和云端原声不符');
 await expect(dialog.getByLabel('回听本机原声')).toBeVisible();
 state.validHash=true;await button(dialog,'释放本机副本').click();
 await expect(dialog.getByLabel('回听云端原声')).toBeVisible();
 await button(dialog,'归档原声').click();
 await expect(button(dialog,'永久删除云端原声')).toBeVisible();
 expect(state.calls.some(s=>s.startsWith('DELETE '))).toBe(false);
 await button(dialog,'永久删除云端原声').click();
 await expect(dialog.locator('.calm-recordings>div')).toHaveCount(0);
 expect(state.errors).toEqual([]);
});

async function syntheticMic(page){
 await page.addInitScript(()=>{
  window.micCalls=0;
  Object.defineProperty(navigator.mediaDevices,'getUserMedia',{value:async()=>{
   window.micCalls++;
   if(window.deny)throw new DOMException('Denied','NotAllowedError');
   const ctx=new AudioContext({sampleRate:16000}),source=ctx.createOscillator(),out=ctx.createMediaStreamDestination();
   source.frequency.value=440;source.connect(out);source.start();
   await ctx.resume();window.syntheticContext=ctx;
   return out.stream;
  }});
  Object.defineProperty(navigator.storage,'estimate',{value:async()=>({quota:(window.testMB||40)*1024*1024,usage:0})});
 });
}

test('拒绝权限与离线暂停，核对 10 + 5 暂停 + 10 秒的 WAV、回听和标记',async({page})=>{
 test.setTimeout(68000);
 const state=await prepare(page,{scheduled:false,cloud:false});
 await syntheticMic(page);await page.goto('/courses');
 await button(page,'课堂录音').click();
 const dialog=room(page);
 await expect(dialog).toContainText('空间较少');
 expect(await page.evaluate(()=>window.micCalls)).toBe(0);
 await page.evaluate(()=>window.deny=true);await button(dialog,'开始').click();
 await expect(dialog).toContainText('未获得麦克风权限');
 await page.evaluate(()=>window.deny=false);await page.context().setOffline(true);
 await button(dialog,'开始').click();await expect(button(dialog,'暂停')).toBeVisible();
 await page.waitForTimeout(10000);
 await button(dialog,'标记此刻疑点').click();await button(dialog,'暂停').click();await page.waitForTimeout(500);
 const frozen=await dialog.locator('.calm-record-clock').innerText();
 await page.waitForTimeout(4500);
 expect(await dialog.locator('.calm-record-clock').innerText()).toBe(frozen);
 await button(dialog,'继续').click();await page.waitForTimeout(10000);await button(dialog,'结束').click();
 const player=dialog.getByLabel('回听本机原声');
 await expect(player).toBeVisible();await player.evaluate(el=>el.load());
 await expect.poll(()=>player.evaluate(el=>el.duration)).toBeGreaterThan(18);
 expect(await player.evaluate(el=>el.duration)).toBeLessThan(22);
 await expect(button(dialog,'释放本机副本')).toHaveCount(0);
 const download=page.waitForEvent('download');await dialog.getByRole('link',{name:'导出原声'}).click();
 const wav=readFileSync(await (await download).path());
 expect(wav.byteLength).toBeGreaterThan(18*32000);
 expect(wav.byteLength).toBeLessThan(22*32000);
 expect(wav.readUInt32LE(40)).toBe(wav.byteLength-44);expect(wav.subarray(1000).some(v=>v!==0)).toBe(true);
 await player.evaluate(el=>{el.currentTime=1;el.currentTime=3;el.currentTime=4});
 await dialog.getByLabel('回听倍速').selectOption('1.5');
 expect(await player.evaluate(el=>el.playbackRate)).toBe(1.5);
 await button(dialog,'前进 5 秒').click();expect(await player.evaluate(el=>el.currentTime)).toBeCloseTo(9,0);
 await button(dialog,'后退 5 秒').click();expect(await player.evaluate(el=>el.currentTime)).toBeCloseTo(4,0);
 await dialog.getByRole('button',{name:/^听 /}).click();
 await expect.poll(()=>player.evaluate(el=>el.currentTime)).toBeGreaterThan(8);
 await dialog.getByRole('button',{name:/^回到 /}).click();await player.evaluate(el=>el.pause());
 expect(await player.evaluate(el=>el.currentTime)).toBeCloseTo(4,0);
 await button(dialog,'标记此刻').click();
 await expect(dialog.getByRole('button',{name:/^听 /})).toHaveCount(2);
 await dialog.getByRole('button',{name:/^移除 /}).first().click();
 await expect(dialog.getByRole('button',{name:/^听 /})).toHaveCount(1);
 await page.context().setOffline(false);
 await page.reload();await button(page,'课堂录音').click();
 await expect(dialog.getByRole('button',{name:/^听 /})).toHaveCount(1);
 expect(state.errors).toEqual([]);
});

test('当前账号缺块时拒绝清理，另一条完整录音可正常恢复',async({page})=>{
 await prepare(page,{scheduled:false,cloud:false});
 await page.addInitScript(()=>{
   const req=indexedDB.open('learning-audio',1);
   req.onupgradeneeded=()=>{
    const db=req.result,recordings=db.createObjectStore('recordings',{keyPath:'id'}),chunks=db.createObjectStore('chunks',{keyPath:'id'});
    for(const [id,indexes] of [['broken',[0,2]],['whole',[0,1]],['tail',[0]]]){
      recordings.put({id,owner:'student',state:'recording',frames:32000,created:Date.now()+({broken:9000,whole:4000,tail:1000})[id]});
      for(const i of indexes)chunks.put({id:id+':0000000'+i,recording:id,pcm:new Int16Array(16000).buffer});
    }
   };
   req.onsuccess=()=>req.result.close();
 });
 await page.goto('/courses');await button(page,'课堂录音').click();
 const dialog=room(page),restore=button(dialog,'恢复录音');
 await expect(restore).toHaveCount(3);
 await restore.first().click();await expect(dialog).toContainText('音频分块不完整');
 await restore.last().click();await expect(dialog).toContainText('分块与采样时长不一致');
 await restore.nth(1).click();
 const player=dialog.getByLabel('回听本机原声');await player.evaluate(el=>el.load());
 await expect.poll(()=>player.evaluate(el=>el.duration)).toBeCloseTo(2,1);
 const keys=await page.evaluate(()=>new Promise(resolve=>{
  const req=indexedDB.open('learning-audio');req.onsuccess=()=>{
   const ids=req.result.transaction('chunks').objectStore('chunks').getAllKeys();ids.onsuccess=()=>resolve(ids.result);
  };
 }));
 expect(keys).toEqual(['broken:00000000','broken:00000002','tail:00000000']);
});

test('离线采集 30 秒后关闭页面，重开仅保留并恢复一份录音',async({page})=>{
 test.setTimeout(65000);
 await prepare(page,{scheduled:false,cloud:false});await syntheticMic(page);
 await page.goto('/courses');await button(page,'课堂录音').click();
 const dialog=room(page);
 await page.context().setOffline(true);await button(dialog,'开始').click();await expect(button(dialog,'暂停')).toBeVisible();
 await page.waitForTimeout(30000);await page.close();
 const other=await page.context().newPage();await prepare(other,{scheduled:false,cloud:false});await page.context().setOffline(false);
 await other.goto('/courses');await button(other,'课堂录音').click();
 const d=room(other);await expect(button(d,'恢复录音')).toHaveCount(1);await button(d,'恢复录音').click();
 const player=d.getByLabel('回听本机原声');
 await expect(player).toHaveCount(1);await player.evaluate(el=>el.load());
 await expect.poll(()=>player.evaluate(el=>el.duration)).toBeGreaterThan(28);
 expect(await player.evaluate(el=>el.duration)).toBeLessThan(32);
 await expect(d.getByRole('link',{name:'导出原声'})).toBeVisible();
 await other.close();
});


async function selectPhrase(page){
 const phrase=pdf(page).locator('.page[data-page-number="2"] .textLayer span').filter({hasText:'Instantaneous'}).first();
 await phrase.evaluate(el=>{
   const range=document.createRange();range.selectNodeContents(el);
   const selection=window.getSelection();selection.removeAllRanges();selection.addRange(range);
 });
}

test('PDF 原文选段关联预览、移除、摘录与返回目标区域',async({page})=>{
 const state=await prepare(page);
 await page.goto('/workspace?asset='+state.asset+'&page=2');
 await selectPhrase(page);await button(pdf(page),'问选段').click();
 await page.locator('.reader-chip-label').click();
 await expect(page.getByLabel('选区在原页内的位置')).toBeVisible();
 await expect(page.locator('.desktop-notice').filter({hasText:'Instantaneous'})).toBeVisible();
 await button(page,'移除当前关联').click();
 await expect(page.locator('.reader-chip-label')).toHaveCount(0);
 await button(page,'收起对话').click();
 await selectPhrase(page);await button(pdf(page),'摘录到笔记').click();
 await expect.poll(()=>state.notes.length).toBe(1);
 const note=state.notes[0];
 expect(note.source).toMatchObject({asset_id:state.asset,page:2,snapshot_id:state.snapshots.at(-1).workspace_ref});
 expect(note.content).toContain('Instantaneous');
 await expect(page.locator('.desktop-paper')).toContainText('Instantaneous');
 await page.getByRole('link',{name:'查看原课件 · 第 2 页'}).click();
 await expect(pdf(page).getByLabel('跳到页码')).toHaveValue('2');
 await expect(pdf(page).locator('.reference-focus span').first()).toBeVisible();
 expect(state.errors).toEqual([]);
});

test('短批注两稿冲突和写入后按原页撤销',async({page})=>{
 const state=await prepare(page);
 await page.goto('/workspace?asset='+state.asset+'&page=2');
 const edit=()=>page.locator('.page-annotation-button').click();
 await edit();const box=page.getByLabel('批注内容');await expect(box).toHaveValue('原来的批注');
 await box.fill('我在第 2 页写下的结论');
 Object.assign(state.annotation,{annotation:'另一端写的批注',annotation_version:'6'.repeat(64)});
 await button(page,'保存批注').click();
 await expect(page.getByLabel('比较两份批注')).toContainText('另一端写的批注');
 await expect(box).toHaveValue('我在第 2 页写下的结论');
 await button(page,'保留我的，继续编辑').click();await button(page,'保存批注').click();
 await expect(box).toHaveCount(0);expect(state.annotation.annotation).toBe('我在第 2 页写下的结论');
 await edit();await page.getByText('上一次写入前的批注').click();
 await button(page,'撤销上次写入').click();await expect(box).toHaveCount(0);
 expect(state.annotation).toMatchObject({page:2,asset_id:state.asset,annotation:'另一端写的批注'});
 expect(state.errors).toEqual([]);
});

test('AI 建议预览与撤销，费曼讲述和笔记草稿都保留自己的原话',async({page})=>{
 const state=await prepare(page),id=randomUUID();
 state.notes.push({id,title:'物理',revision:5,content:'一篇旧笔记',source:{course_id:state.course}});
 await page.goto('/workspace?note='+id);
 await button(page,'编辑').click();const body=page.getByLabel('笔记正文');
 await body.fill('这是我的原话');await body.selectText();
 await button(page,'AI 编辑').click();await button(page,'生成建议').click();
 await expect(page.getByText('替换后的建议')).toBeVisible();
 await expect(body).toHaveValue('这是我的原话');
 await button(page,'应用到选区').click();await expect(body).toHaveValue('替换后的建议');
 await button(page,'撤销 AI 编辑').click();await expect(body).toHaveValue('这是我的原话');
 await page.getByLabel('更多笔记操作',{exact:true}).click();
  await button(page,'让阿蓝听我讲').click();
 await expect(page.getByLabel('向阿蓝提问')).toHaveValue('这是我的原话');
 await expect(page.getByLabel('学习方法',{exact:true})).toHaveValue('feynman');
 await expect(body).toHaveValue('这是我的原话');expect(state.lastWrite).toBeUndefined();
 expect(state.errors).toEqual([]);
});

test('编辑甲时插入乙，保存只修改原笔记',async({page})=>{
 const state=await prepare(page);
 const a={id:randomUUID(),title:'笔记甲',revision:1,content:'甲原文',source:{course_id:state.course}};
 state.notes.push(a);
 await page.goto('/workspace?note='+a.id);
 await button(page,'编辑').click();
 await page.getByLabel('笔记正文').fill('甲新稿');
 const b={...a,id:randomUUID(),title:'笔记乙',content:'乙原文'};state.notes.unshift(b);
 await button(page,'保存').click();
 await expect.poll(()=>a.content).toBe('甲新稿');
 expect(state.lastWrite.path).toBe('workspace/notes/'+a.id);
 expect(b.content).toBe('乙原文');
 expect(state.errors).toEqual([]);
});

test('更新按固定 ID，发生并发改稿后显示对照并在刷新后保留草稿',async({page})=>{
 const state=await prepare(page),id=randomUUID();
 const a={id,title:'笔记甲',revision:5,content:'笔记甲第一稿',source:{course_id:state.course}};
 state.notes.push(a);
 await page.goto('/workspace?note='+id);
 await button(page,'编辑').click();const body=page.getByLabel('笔记正文');
 await body.fill('这一端的新稿');
 const b={...a,id:randomUUID(),title:'笔记乙',content:'独立的乙'};state.notes.unshift(b);
 Object.assign(a,{revision:6,content:'另一端的原稿'});
 await button(page,'保存').click();
 await button(page,'对照两稿').click();
 expect(state.lastWrite.path).toBe('workspace/notes/'+id);expect(b.content).toBe('独立的乙');
 const dialog=page.getByRole('dialog');await expect(dialog).toContainText('这一端的新稿');await expect(dialog).toContainText('另一端的原稿');
 page.on('dialog',dialog=>dialog.accept());await page.reload();
 await expect(body).toHaveValue('这一端的新稿');await expect(button(page,'保存')).toBeDisabled();
 expect(state.errors).toEqual([]);
});


test('43:21 原声受阻后手动播放，跨三句显示对应页并按原时间追问',async({page})=>{
 test.setTimeout(50000);
 const state=await prepare(page);
 // Small 8-bit PCM WAV, 43:27. The long silence is followed by three distinct test tones.
 const audio=Buffer.alloc(44+2607*8000);
 audio.write('RIFF');audio.writeUInt32LE(audio.length-8,4);audio.write('WAVEfmt ',8);audio.writeUInt32LE(16,16);
 audio.writeUInt16LE(1,20);audio.writeUInt16LE(1,22);audio.writeUInt32LE(8000,24);audio.writeUInt32LE(8000,28);
 audio.writeUInt16LE(1,32);audio.writeUInt16LE(8,34);audio.write('data',36);audio.writeUInt32LE(audio.length-44,40);
 audio.fill(128,44);const start=2601*8000+44;
 for(let i=start;i<audio.length;i++)audio[i]=128+12*Math.sin(2*Math.PI*(330+110*Math.floor((i-start)/12800))*i/8000);
 state.audio=audio;
 state.recordings[0]={id:state.rec,lesson_id:state.lessons[0].id,status:'ready',size:audio.length,received:audio.length,
  segments:['甲测量','乙修正','丙复核'].map((text,i)=>({text,start_ms:2601000+i*1600,end_ms:2602600+i*1600})),
  evidence:[1,2,2].map((num,i)=>({segment:i,page:num,material_id:state.asset,topic:'回听'}))};
 await page.goto('/workspace?recording='+state.rec);
 const player=page.locator('.workspace-audio audio');
 await player.evaluate(el=>{
   el.muted=true;
   el.play=()=>{delete el.play;return Promise.reject(new DOMException('blocked','NotAllowedError'))};
 });
 await page.getByText('甲测量',{exact:true}).click();
 await expect(page.getByText(/已定位到原声，请点播放器继续回听/)).toBeVisible();
 await expect.poll(()=>player.evaluate(el=>el.currentTime)).toBeCloseTo(2601,1);
 const row=page.locator('.desktop-transcript-row[aria-current="true"]');
 await expect(row).toContainText('甲测量');await expect(button(page,'查看第 1 页')).toBeVisible();
 // Observe each rendered sentence inside the tab. A slow cross-process
 // Playwright poll can miss the entire 1.6 s active interval.
 const transitions=await player.evaluate(async el=>{
   const seen=[];
   const record=()=>{
     const line=document.querySelector('.desktop-transcript-row[aria-current="true"] button:first-child span')?.textContent;
     const link=[...document.querySelectorAll('.workspace-audio button')].find(b=>b.textContent.startsWith('查看第 '));
     if(line&&link&&seen.at(-1)?.line!==line)seen.push({line,page:link.textContent});
   };
   const observer=new MutationObserver(record);
   observer.observe(document.querySelector('main'),{subtree:true,attributes:true,childList:true,characterData:true});
   const pause=()=>{if(el.currentTime>=2604.4)el.pause()};
   const stopped=new Promise(resolve=>el.addEventListener('pause',()=>resolve(),{once:true}));
   el.addEventListener('timeupdate',pause);
   try{record();await el.play();await stopped;record();return seen}
   finally{observer.disconnect();el.removeEventListener('timeupdate',pause)}
 });
 expect(transitions).toEqual([{line:'甲测量',page:'查看第 1 页'},{line:'乙修正',page:'查看第 2 页'},{line:'丙复核',page:'查看第 2 页'}]);
 const at=await player.evaluate(el=>el.currentTime);
 expect(at).toBeGreaterThanOrEqual(2604.4);expect(at).toBeLessThan(2605.8);
 await expect(row).toContainText('丙复核');await expect(button(page,'查看第 2 页')).toBeVisible();
 await button(row,'问这一段').click();
 const field=page.getByLabel('向阿蓝提问');
 await field.fill('老师这里改了什么？');await button(page,'发送').click();
 await expect.poll(()=>state.turn?.source?.segment).toBe(2);
 expect(state.turn.source).toMatchObject({recording_id:state.rec,asset_id:state.asset,page:2});
 await button(page,'收起对话').click();
 await button(page,'查看第 2 页').click();
 await expect(pdf(page).getByLabel('跳到页码')).toHaveValue('2');
 await button(page,'对照笔记').click();
 await page.getByLabel('伴读笔记正文').fill('这一句改用另一个系数。');
 await button(page,'保存笔记').click();await expect.poll(()=>state.notes.length).toBe(1);
 expect(state.notes[0].source).toMatchObject({recording_id:state.rec,segment:2,asset_id:state.asset,page:2});
 expect(state.errors).toEqual([]);
});


test('伴读笔记绑定开始写作时的原页，重新打开课程笔记可返回',async({page})=>{
 const state=await prepare(page);
 await page.goto('/workspace?asset='+state.asset+'&course='+state.course+'&page=2');
 await expect(pdf(page).getByLabel('跳到页码')).toHaveValue('2');
 await button(page,'对照笔记').click();
 await page.getByLabel('伴读笔记正文').fill('第2页开始写作，翻页继续');
 await pdf(page).getByLabel('跳到页码').fill('1');
 await pdf(page).getByLabel('跳到页码').press('Enter');
 await expect(page).toHaveURL(/page=1/);
 await button(page,'保存笔记').click();
 await expect.poll(()=>state.notes.length).toBe(1);
 expect(state.notes[0].source).toMatchObject({asset_id:state.asset,course_id:state.course,page:2});
 await page.goto('/courses?course='+state.course);
 await page.getByText(state.notes[0].title,{exact:true}).first().click();
 await expect(page.locator('.desktop-paper')).toContainText('第2页开始写作，翻页继续');
 await page.getByRole('link',{name:'查看原课件 · 第 2 页'}).click();
 await expect(pdf(page).getByLabel('跳到页码')).toHaveValue('2');
 expect(state.errors).toEqual([]);
});

test('预览和恢复旧版后删除笔记再撤销，同一 ID、内容及来源仍可读',async({page})=>{
 const state=await prepare(page),id=randomUUID(),origin={course_id:state.course,asset_id:state.asset,page:2};
 state.notes.push({id,title:'第二版',revision:2,content:'最新内容',source:origin});
 await page.goto('/workspace?note='+id);
 await button(page,'历史版本').click();await button(page,'预览').click();
 await expect(page.locator('.desktop-history-preview')).toContainText('较早的版本');
 await button(page,'恢复此版本').click();
 await expect(page.locator('.desktop-paper')).toContainText('较早的版本');
 expect(state.restore).toEqual({revision:1,expected_revision:2});
 await button(page,'管理笔记').click();await button(page,'删除笔记').click();
 await button(page,'确认删除').click();await button(page,'撤销删除').click();
 await expect.poll(()=>state.notes.length).toBe(1);
 expect(state.notes[0]).toMatchObject({id,source:origin,content:'较早的版本',revision:3});
 await expect(page).toHaveURL(new RegExp('note='+id));
 await expect(page.locator('.desktop-paper')).toContainText('较早的版本');
 expect(state.errors).toEqual([]);
});

test('临时原声补归课，中断多块上传可续传且处理失败保留原件',async({page})=>{
 const state=await prepare(page,{cloud:false}),key=randomUUID(),size=32000*72+44;
 await page.addInitScript(({key,size})=>{
  const req=indexedDB.open('learning-audio',2);
  req.onupgradeneeded=()=>{
   const db=req.result,rows=db.createObjectStore('recordings',{keyPath:'id'});
   rows.createIndex('owner','owner');
   db.createObjectStore('chunks',{keyPath:'id'});
   const data=new ArrayBuffer(size),view=new DataView(data);
   const word=(at,text)=>[...text].forEach((s,i)=>view.setUint8(at+i,s.charCodeAt(0)));
   word(0,'RIFF');view.setUint32(4,size-8,true);word(8,'WAVEfmt ');view.setUint32(16,16,true);
   view.setUint16(20,1,true);view.setUint16(22,1,true);view.setUint32(24,16000,true);view.setUint32(28,32000,true);
   view.setUint16(32,2,true);view.setUint16(34,16,true);word(36,'data');view.setUint32(40,size-44,true);
   rows.put({owner:'student',id:key,lesson:'',state:'saved',created:Date.now(),blob:new Blob([data],{type:'audio/wav'})});
  };
 },{key,size});
 const pieces=[],offsets=[];let received=0,interrupted=false,metadata;
 await page.route('**/api/classroom/recordings/'+key+'**',async route=>{
  const req=route.request(),url=new URL(req.url());
  if(url.pathname.endsWith('/chunk')){
   const offset=Number(url.searchParams.get('offset'));offsets.push(offset);
   if(!interrupted&&offset>0){interrupted=true;return route.abort('connectionfailed')}
   expect(offset).toBe(received);const data=req.postDataBuffer();pieces.push(data);received+=data.length;
   if(received===size)state.recordings.push({...metadata,id:key,received,status:'failed',segments:null,audio_available:true,error:'转写超时'});
  }else metadata=req.postDataJSON();
  return route.fulfill({json:{received}});
 });
 await page.goto('/courses');await button(page,'课堂录音').click();
 const dialog=room(page);
 await dialog.getByLabel('关联课次').selectOption(state.lessons[0].id);
 await button(dialog,'关联并上传').click();
 await expect(dialog).toContainText('上传失败');
 await button(dialog,'重试上传').click();
 await expect(dialog).toContainText('转写超时');
 expect(offsets).toEqual([0,1048576,1048576,2097152]);
 expect(metadata.lesson_id).toBe(state.lessons[0].id);
 expect(createHash('sha256').update(Buffer.concat(pieces)).digest('hex')).toBe(metadata.sha256);
 await expect(dialog.locator('.calm-recordings>div')).toHaveCount(1);
 await expect(dialog).toContainText('上次同步');
 await page.context().setOffline(true);
 const player=dialog.getByLabel('回听本机原声');await player.evaluate(el=>el.load());
 await expect.poll(()=>player.evaluate(el=>el.duration)).toBeCloseTo(72,1);
 const download=page.waitForEvent('download');await dialog.getByRole('link',{name:'导出原声'}).click();
 const wav=readFileSync(await (await download).path());
 expect(wav.byteLength).toBe(size);
 expect(createHash('sha256').update(wav).digest('hex')).toBe(metadata.sha256);
 expect(state.errors).toEqual([]);
});


// A tiny searchable PDF with a unique marker on each physical page.
function numberedPdf(){
 const objects=['<< /Type /Catalog /Pages 2 0 R >>',
   '<< /Type /Pages /Count 19 /Kids ['+Array.from({length:19},(_,i)=>(4+i*2)+' 0 R').join(' ')+'] >>',
   '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>'];
 for(let i=0;i<19;i++){
   objects.push('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 360] /Resources << /Font << /F1 3 0 R >> >> /Contents '+(5+i*2)+' 0 R >>');
   const text='BT /F1 14 Tf 25 250 Td (LOAD_'+(i+1)+') Tj ET';
   objects.push('<< /Length '+text.length+' >>\nstream\n'+text+'\nendstream');
 }
 let src='%PDF-1.4\n';const offsets=[];
 objects.forEach((obj,i)=>{offsets.push(src.length);src+=(i+1)+' 0 obj\n'+obj+'\nendobj\n'});
 const xref=src.length;
 src+='xref\n0 '+(objects.length+1)+'\n0000000000 65535 f \n'+offsets.map(n=>String(n).padStart(10,'0')+' 00000 n \n').join('');
 src+='trailer\n<< /Size '+(objects.length+1)+' /Root 1 0 R >>\nstartxref\n'+xref+'\n%%EOF\n';
 return Buffer.from(src,'ascii');
}

test('S39 S42 录音时在第 18 和 19 页标记，上传保留毫秒和原页，结束后可直接回听',async({page})=>{
 const state=await prepare(page,{cloud:false});
 state.pdf=numberedPdf();
 await syntheticMic(page);
 let metadata,recording,received=0;
 await page.route('**/api/classroom/recordings/**',async route=>{
  const req=route.request(),url=new URL(req.url());
  if(req.method()!=='PUT')return route.fallback();
  if(url.pathname.endsWith('/chunk')){
   expect(Number(url.searchParams.get('offset'))).toBe(received);
   received+=req.postDataBuffer().length;
  }else{
   recording=url.pathname.split('/').at(-1);
   metadata=req.postDataJSON();
  }
  return route.fulfill({json:{received}});
 });
 await page.goto('/courses');await button(page,'课堂录音').click();
 const dialog=room(page),filter=dialog.getByPlaceholder('按课程或日期筛选录音');
 await dialog.getByLabel('关联课次').selectOption(state.lessons[0].id);
 await filter.fill('非本课');
 await button(dialog,'开始').click();await expect(button(dialog,'暂停')).toBeVisible();
 await button(dialog,'收起').click();await button(page,'打开课件').click();
 const jump=pdf(page).getByLabel('跳到页码');
 await expect(jump).toHaveAttribute('max','19');
 for(const number of [18,19]){
  await jump.fill(String(number));await jump.press('Enter');
  await expect(pdf(page).locator('.page[data-page-number="'+number+'"] .textLayer')).toContainText('LOAD_'+number);
  await expect.poll(()=>state.current?.source?.page,{timeout:14000}).toBe(number);
  await page.getByLabel('更多阅读操作',{exact:true}).click();
  await button(page,'这步没跟上').click();
  await expect(page.locator('.desktop-notice').filter({hasText:'疑点已保存在本机'})).toBeVisible();
 }
 await page.locator('.calm-recording-live').click();
 await expect(filter).toHaveValue('非本课');await button(dialog,'结束').click();
 await expect(filter).toHaveValue('');
 await expect(dialog.getByLabel('回听本机原声')).toBeInViewport();
 await expect.poll(()=>received>0&&received===metadata?.size).toBeTruthy();
 expect(metadata.lesson_id).toBe(state.lessons[0].id);
 expect(metadata.marks).toHaveLength(2);
 expect(metadata.marks.map(t=>t.page)).toEqual([18,19]);
 expect(metadata.marks_ms).toEqual(metadata.marks.map(t=>t.offset_ms));
 expect(metadata.marks_ms[0]).toBeGreaterThan(0);
 expect(metadata.marks_ms[1]).toBeGreaterThan(metadata.marks_ms[0]);
 expect(metadata.marks_ms[1]).toBeLessThanOrEqual((metadata.size-44)/32);
 for(const mark of metadata.marks)expect(mark).toMatchObject({recording_id:recording,material_id:state.asset,file_revision:state.asset});
 expect(state.errors).toEqual([]);
});

test('S34 从消息回到写入的第 18 页，初版可撤销，其他端改稿和编辑回执不可误删',async({page})=>{
 const state=await prepare(page),id=randomUUID(),source={course_id:state.course,asset_id:state.asset,page:18};
 state.pdf=numberedPdf();
 const note={id,title:'课堂结论',revision:1,content:'最初的结论',source};
 state.notes.push(note);
 const receipt={kind:'note',note_id:id,page:18,revision:1,created:true};
 state.messages.push({id:randomUUID(),role:'assistant',text:'已记录。',data:{receipts:[
   receipt,{kind:'annotation',asset_id:state.asset,page:18,version:'6'.repeat(64)}]}});
 const attempts=[];
 await page.route('**/api/workspace/notes/'+id+'**',async route=>{
  if(route.request().method()!=='DELETE')return route.fallback();
  const revision=new URL(route.request().url()).searchParams.get('expected_revision');
  attempts.push(revision);
  if(revision!==String(note.revision))return route.fulfill({status:409,json:{detail:'另一端已修改，未删除笔记。'}});
  return route.fallback();
 });
 await page.goto('/');await button(page,'查看原页批注 · 第 18 页').click();
 const jump=pdf(page).getByLabel('跳到页码');await expect(jump).toHaveValue('18');
 await jump.fill('19');await jump.press('Enter');await expect(jump).toHaveValue('19');
 const open=async()=>{
  await page.goto('/');await button(page,'查看已保存的笔记 · 第 18 页').click();
  await expect(page.locator('.desktop-paper')).toContainText(note.content);
 };
 const undo=button(page,'撤销保存');
 delete receipt.created;await open();await expect(undo).toHaveCount(0);
 receipt.created=true;await open();await expect(undo).toBeVisible();
 Object.assign(note,{revision:2,content:'后来自己补写'});
 await undo.click();await expect.poll(()=>attempts.length).toBe(1);
 expect(attempts).toEqual(['1']);expect(state.notes).toHaveLength(1);
 await open();await expect(undo).toHaveCount(0);
 Object.assign(note,{revision:1,content:'最初的结论'});
 await open();await undo.click();await expect.poll(()=>state.notes.length).toBe(0);
 expect(attempts).toEqual(['1','1']);expect(state.errors).toEqual([]);
});

test('上课打开对应课件，第18页进度同步、继续阅读、最近笔记与上一份资料',async({page})=>{
 const state=await prepare(page);
 state.pdf=numberedPdf();
 const prior={...state.file,id:randomUUID(),name:'上一节讲义.pdf'};
 state.files=[state.file,prior];
 state.current={title:prior.name,source:{asset_id:prior.id,name:prior.name,page:1,course_id:state.course}};
 const note={id:randomUUID(),title:'最新理解',source:{course_id:state.course},content:'最近的想法',revision:1};
 state.notes.push(note);
 await page.goto('/courses');await expect(page.locator('.lh-read')).toContainText(prior.name);
 await button(page,'打开课件').click();await expect(page).toHaveURL(new RegExp('asset='+state.asset));
 const jump=pdf(page).getByLabel('跳到页码');
 await jump.fill('18');await jump.press('Enter');
 await expect.poll(()=>state.current?.source?.page,{timeout:14000}).toBe(18);
 await page.goto('/courses');await expect(page.locator('.lh-read')).toContainText('第 18 页');
 await page.locator('.lh-read').click();await expect(jump).toHaveValue('18');
 await expect(pdf(page).locator('.page[data-page-number="18"] .textLayer')).toContainText('LOAD_18');
 await page.goto('/courses');
 await page.getByText('最近查看',{exact:true}).click();await expect(page).toHaveURL(new RegExp('asset='+prior.id));
 await page.goto('/courses');
 await page.getByText('最近笔记',{exact:true}).click();await expect(page.locator('.desktop-paper')).toContainText(note.content);
 expect(state.errors).toEqual([]);
});

test('无课次时同名资料按课筛选和归类，正文在途刷新后打开第18页',async({page})=>{
 const state=await prepare(page,{scheduled:false,cloud:false});
 state.pdf=numberedPdf();
 const duplicate={...state.file,id:randomUUID(),course_id:state.courses[1].id,course:state.courses[1].name};
 state.files=[state.file,duplicate,{id:randomUUID(),name:'未归课.pdf',size:510}];
 await page.goto('/library');
 const selection=page.getByLabel('资料所属课程');
 await selection.selectOption(state.course);
 const manager=button(page,'管理资料 '+state.file.name);
 await expect(manager).toHaveCount(1);await manager.click();
 await page.locator('select[name=course]').selectOption(duplicate.course_id);
 await button(page,'保存归属').click();await expect(manager).toHaveCount(0);
 await page.reload();await selection.selectOption(duplicate.course_id);await expect(manager).toHaveCount(2);
 await selection.selectOption('');
 await page.getByLabel('搜索资料与笔记').fill('LOAD_18');
 await expect(page.getByText(/正在提取正文/)).toBeVisible();
 await button(page,'刷新结果').click();
 await page.getByLabel('正文匹配').getByRole('button').filter({hasText:'LOAD_18'}).click();
 await expect(pdf(page).getByLabel('跳到页码')).toHaveValue('18');
 await expect(pdf(page).locator('.page[data-page-number="18"] .textLayer')).toContainText('LOAD_18');
 expect(state.errors).toEqual([]);
});

test('接近配额时提前结束录音，旧 WAV 可用且新录音有可播放片段',async({page})=>{
 const state=await prepare(page,{scheduled:false,cloud:false});
 await syntheticMic(page);
 await page.addInitScript(()=>{
   window.testMB=4.25;
   const request=indexedDB.open('learning-audio',1);
   request.onupgradeneeded=()=>{
     const db=request.result,rows=db.createObjectStore('recordings',{keyPath:'id'}),chunks=db.createObjectStore('chunks',{keyPath:'id'});
     rows.put({id:'old',owner:'student',state:'recording',created:Date.now()-5000});
     chunks.put({id:'old:00000000',recording:'old',pcm:new Int16Array(16000).buffer});
   };
   request.onsuccess=()=>request.result.close();
 });
 await page.goto('/courses');await button(page,'课堂录音').click();const dialog=room(page);
 await expect(dialog).toContainText('空间较少');await button(dialog,'恢复录音').click();
 const players=dialog.getByLabel('回听本机原声');await expect(players).toHaveCount(1);
 await button(dialog,'开始').click();
 await expect(button(dialog,'暂停')).toBeVisible();
 await expect(players).toHaveCount(2,{timeout:15000});
 await players.evaluateAll(nodes=>nodes.forEach(el=>el.load()));
 await expect.poll(()=>players.last().evaluate(el=>el.duration)).toBeCloseTo(1,1);
 await expect.poll(()=>players.first().evaluate(el=>el.duration)).toBeGreaterThan(3);
 expect(state.errors).toEqual([]);
});

test('S17 跨页选段拒绝',async({page})=>{
 const state=await prepare(page);
 await page.goto('/workspace?asset='+state.asset+'&page=2');
 const frame=pdf(page);
 await expect(frame.locator('.page[data-page-number="2"] .textLayer')).toContainText('Instantaneous');
 await frame.locator('.page[data-page-number="1"] .textLayer span').first().evaluate(el=>{
    const next=document.querySelector('.page[data-page-number="2"] .textLayer span');
    const range=document.createRange();range.setStartBefore(el);range.setEndAfter(next);
    const selection=window.getSelection();selection.removeAllRanges();selection.addRange(range);
 });
 await button(frame,'问选段').click();
 await expect(page.getByText('请在同一页内选中文字。')).toBeVisible();
 expect(state.snapshots.length).toBe(0);expect(state.turns.length).toBe(0);
});
test('S19 只保留新选区，移除后不再发送旧引用',async({page})=>{
 const state=await prepare(page);
 await page.goto('/workspace?asset='+state.asset+'&page=2');
 const frame=pdf(page);
 for(const num of [2,1]){
    if(num===1){
      await button(page,'收起对话').click();
      await frame.getByLabel('跳到页码').fill('1');await frame.getByLabel('跳到页码').press('Enter');
      await expect(page).toHaveURL(/page=1/);
    }
    const text=await frame.locator('.page[data-page-number="'+num+'"] .textLayer span').filter({hasText:/[a-zA-Z]/}).first().evaluate(el=>{
       const range=document.createRange();range.selectNodeContents(el);
       const selection=window.getSelection();selection.removeAllRanges();selection.addRange(range);
       return el.textContent.trim().slice(0,30)
    });
    await button(frame,'问选段').click();
    await expect(page.locator('.reader-chip-label')).toContainText(text);
    await expect(page.locator('.reader-chip-label')).toContainText(String(num));
 }
 await button(page,'移除当前关联').click();await expect(page.locator('.reader-chip-label')).toHaveCount(0);
 await page.getByLabel('向阿蓝提问').fill('不引用上文');
 await button(page,'发送').click();
 await expect.poll(()=>state.turns.length).toBe(1);
 expect(state.turns[0].workspace_ref).toBeFalsy();
 expect(state.turns[0].source?.asset_id).toBeFalsy();
 expect(state.snapshots.length).toBe(0);
});
test('S24 保存带附注高亮，重开后删除',async({page})=>{
 const state=await prepare(page),{errors}=state;
 const annotations=new Map();
 await page.route('**/api/workspace/materials/*/highlights**',async route=>{
   const req=route.request(),id=new URL(req.url()).pathname.split('/').at(-1);
   if(req.method()==='PUT'){const data={id,...req.postDataJSON()};annotations.set(id,data);return route.fulfill({json:data})}
   if(req.method()==='DELETE'){annotations.delete(id);return route.fulfill({status:204})}
   await route.fulfill({json:[...annotations.values()]});
 });
 await page.goto('/workspace?asset='+state.asset+'&page=2');
 const frame=pdf(page);
 const phrase=frame.locator('.page[data-page-number="2"] .textLayer span').filter({hasText:'Instantaneous'}).first();
 const choose=()=>phrase.evaluate(el=>{
   const range=document.createRange();range.selectNodeContents(el);
   const selection=window.getSelection();selection.removeAllRanges();selection.addRange(range);
 });
 await choose();await button(frame,'高亮选区').click();await button(frame,'关闭').click();
 expect(annotations.size).toBe(0);
 await choose();await button(frame,'高亮选区').click();await frame.locator('#highlights textarea').fill('要记住差分');
 await button(frame,'保存高亮').click();
 await expect(frame.locator('.page[data-page-number="2"] .saved-highlights span').first()).toBeVisible();
 await page.reload();
 await expect(frame.locator('.page[data-page-number="2"] .saved-highlights span').first()).toBeVisible();
 await frame.locator('#list-highlights').click();
 await expect(frame.locator('#highlights ol')).toContainText('要记住差分');
 page.once('dialog',d=>d.accept());
 await button(frame,'删除').click();
 await expect.poll(()=>annotations.size).toBe(0);
 await expect(frame.locator('.saved-highlights')).toHaveCount(0);expect(errors).toEqual([]);
});
test('S18 S20 第18页框选，转到19页放大，发送后回看并恢复当前视口',async({page})=>{
 const {turns,snapshots,errors,asset}=await prepare(page),revision='9'.repeat(64);
 await page.route('**/api/**/pdf',r=>r.fulfill({contentType:'application/pdf',body:numberedPdf()}));
 await page.goto('/workspace?asset='+asset+'&page=18');
 const frame=pdf(page);
 const start=frame.locator('.page[data-page-number="18"] .textLayer span').filter({hasText:'LOAD_18'}).first();
 await expect(start).toBeVisible();
 await button(frame,'手写与圈选').click();await button(frame,'框选').click();
 await start.evaluate(el=>el.scrollIntoView({block:'center'}));
 await expect(frame.locator('.page[data-page-number="18"] .ink-layer')).toBeVisible();
 const box=await start.boundingBox();
 await page.mouse.move(box.x-8,box.y-10);await page.mouse.down();
 await page.mouse.move(box.x+box.width+10,box.y+box.height+10,{steps:8});await page.mouse.up();
 await frame.locator('#ink-ask').click();
 await button(page,'引用原页区域到对话（不含手写）').click();
 await expect(page.locator('.reader-chip-label')).toContainText('原页区域');
 await button(page,'收起对话').click();await button(frame,'收起').click();
 await frame.getByLabel('跳到页码').fill('19');await frame.getByLabel('跳到页码').press('Enter');
 await expect(page).toHaveURL(/page=19/);
 await button(page,'问这一页').click();
 await page.getByLabel('向阿蓝提问').fill('刚才的框选内容是什么？');await button(page,'发送').click();
 await expect.poll(()=>turns.length).toBe(1);
 expect(snapshots[0].target).toMatchObject({page:18,id:asset,revision});
 expect(snapshots[0].selection.kind).toBe('region');
 expect(snapshots[0].selection.rects[0].length).toBe(4);
 expect(turns[0].source.page).toBe(18);
 const page19=frame.locator('.page[data-page-number="19"]');
 await expect(page19.locator('.textLayer')).toContainText('LOAD_19');
 await frame.locator('#larger').click();await frame.locator('#larger').click();
 await page19.evaluate(el=>el.scrollIntoView({block:'center',inline:'center'}));
 const geometry=()=>page19.evaluate(el=>{
   const r=el.getBoundingClientRect(),v=document.getElementById('viewerContainer').getBoundingClientRect();
   return [r.width,r.height,r.left-v.left,r.top-v.top].map(x=>Math.round(x))
 });
 await expect(page.locator('button.message-source').first()).toBeVisible();
 await page19.evaluate(()=>new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(()=>ok()))));
 const before=await geometry();
 await page.locator('button.message-source').first().click();
 await expect(frame.getByLabel('跳到页码')).toHaveValue('18');
 await expect(frame.locator('.reference-focus span').first()).toBeVisible();
 await button(page,'返回第 19 页').click();
 await expect(frame.getByLabel('跳到页码')).toHaveValue('19');
 await expect.poll(async()=>(await geometry()).map((x,i)=>Math.abs(x-before[i])).every(z=>z<=2)).toBeTruthy();
 expect(errors).toEqual([]);
});

test('S33 等待建议期间正文已变，旧建议只能查看不能覆盖',async({page})=>{
 const {errors}=await prepare(page);
 const note={id:randomUUID(),title:'实验笔记',content:'未编辑',revision:1,source:{}};
 await page.route('**/api/workspace/notes',r=>r.fulfill({json:[note]}));
 await page.route('**/api/workspace/notes/'+note.id,r=>r.fulfill({json:note}));
 let ready;
 const wait=new Promise(resolve=>ready=resolve);
 await page.route('**/api/workspace/selection-edit',async r=>{await wait;await r.fulfill({json:{replacement:'等待前计算的旧建议'}})});
 await page.goto('/workspace?note='+note.id);
 await button(page,'编辑').click();
 const body=page.getByLabel('笔记正文');
 await body.fill('这是我原来的内容');await body.selectText();await button(page,'AI 编辑').click();
 await button(page,'生成建议').click();await expect(button(page,'正在生成…')).toBeVisible();
 await body.fill('我在生成期间另作修改');ready();
 await expect(page.getByText('等待前计算的旧建议')).toBeVisible();
 await expect(page.getByText('笔记已发生变化，请重新选择原文。')).toBeVisible();
 await expect(button(page,'应用到选区')).toBeDisabled();await button(page.getByRole('dialog'),'取消').click();
 await expect(body).toHaveValue('我在生成期间另作修改');expect(errors).toEqual([]);
});
test('S12 课程成果打开原报告和参数',async({page})=>{
 const {errors,cid}=await prepare(page);
 const id=randomUUID(),term=randomUUID(),report=randomUUID();
 await page.route('**/api/classroom/courses',r=>r.fulfill({json:[{id,term_id:term,name:'电磁学',term:'秋季'}]}));
 await page.route('**/api/classroom/terms',r=>r.fulfill({json:[{id:term,name:'秋季'}]}));
 await page.route('**/api/classroom/courses/'+id+'/products',r=>r.fulfill({json:[
   {kind:'report',id:report,conversation:cid,title:'第 2 题 传输线研究'},
   {kind:'wave',id:randomUUID(),conversation:cid,title:'第 3 题 波反射',state:{kind:'wave',z0:75,zl:24,voltage:3,phase:.1}}
 ]}));
 await page.route('**/api/agent/conversations/'+cid+'/messages/'+report+'/report',r=>r.fulfill({json:{title:'第 2 题 传输线研究',markdown:'## 研究结论\n\n记录实验数据 AW24',references:[],private_materials:[]}}));
 await page.goto('/courses?course='+id);
 await page.getByText('作业与成果',{exact:true}).click();
 await button(page,'打开试算').click();
 await expect(page.getByLabel('Z₀ / Ω')).toHaveValue('75');
 await expect(page.getByLabel('ZL / Ω')).toHaveValue('24');
 await page.getByPlaceholder('按题号或标题查找作业、试算与报告').fill('第 2 题');
 await page.getByText('打开完整报告').click();
 await expect(page.frameLocator('iframe[title="研究报告"]').locator('body')).toContainText('记录实验数据 AW24');
 expect(errors).toEqual([]);
});

test('S12 从课程按题号重开作业，恢复指定作业末笔',async({page})=>{
 const {errors}=await prepare(page);
 const id=randomUUID(),term=randomUUID();
 await page.route('**/api/classroom/courses',r=>r.fulfill({json:[{id,term_id:term,name:'电磁学',term:'秋季'}]}));
 await page.route('**/api/classroom/terms',r=>r.fulfill({json:[{id:term,name:'秋季'}]}));
 await page.goto('/workbook');
 const f=page.frameLocator('iframe[title="阿蓝作业本"]'),canvas=f.locator('#right');
 await f.getByRole('button',{name:/新建作业/}).first().click();
 await expect(canvas).toBeVisible();
 await f.locator('#assignmentTitle').click();await f.locator('#assignCourse').selectOption(id);await f.locator('#submit').click();
 const box=await canvas.boundingBox();
 await page.mouse.move(box.x+130,box.y+180);await page.mouse.down();
 await page.mouse.move(box.x+200,box.y+250,{steps:15});await page.mouse.up();
 await expect(f.locator('#save span')).toHaveText(/已保存|待同步/);
 const read=()=>canvas.evaluate(()=>typeof book!=='undefined'&&book&&({id:book.id,course:book.courseId,stroke:book.pages[book.at].strokes.at(-1)?.id}));
 const original=await read();expect(original.stroke).toBeTruthy();expect(original.course).toBe(id);
 await page.route('**/api/classroom/courses/'+id+'/products',r=>r.fulfill({json:[
   {kind:'book',id:randomUUID(),title:'第 7 题 传输线'},
   {kind:'book',id:original.id,title:'第 8 题 驻波'}
 ]}));
 await page.goto('/courses?course='+id);await page.getByText('作业与成果',{exact:true}).click();
 await page.getByPlaceholder('按题号或标题查找作业、试算与报告').fill('第 8 题');
 await button(page,'打开作业').click();
 await expect(canvas).toBeVisible();await expect.poll(read).toEqual(original);expect(errors).toEqual([]);
});

for(const kind of ['text','region'])test('M05 · 课件第 18 页带入选文或圈题并重开原页 '+kind,async({page})=>{
 const state=await prepare(page);
 state.pdf=numberedPdf();
 const frame=pdf(page);
 await page.goto('/workspace?asset='+state.asset+'&page=18');
 const label=frame.locator('.page[data-page-number="18"] .textLayer span').filter({hasText:'LOAD_18'}).first();
 await expect(label).toBeVisible();
 if(kind==='text'){
   await label.evaluate(el=>{
     const range=document.createRange();range.selectNodeContents(el);
     getSelection().removeAllRanges();getSelection().addRange(range);
   });
 }else{
   await button(frame,'手写与圈选').click();await button(frame,'框选').click();
   await label.evaluate(el=>el.scrollIntoView({block:'center'}));
   const box=await label.boundingBox();
   await page.mouse.move(box.x-4,box.y-5);await page.mouse.down();
   await page.mouse.move(box.x+box.width+4,box.y+box.height+6,{steps:6});await page.mouse.up();
   await frame.locator('#ink-ask').click();
   await expect(button(page,'引用原页区域到对话（不含手写）')).toBeVisible();
 }
 await page.getByLabel('更多阅读操作',{exact:true}).click();
 await button(page,'放进作业').click();
 const b=page.frameLocator('iframe[title="阿蓝作业本"]').locator('#right');
 await expect(b).toBeVisible();
 // The workbook canvas is mounted before it has consumed the selected page.
 await expect.poll(()=>b.evaluate(()=>typeof book!=='undefined'&&book?.sources?.[0]?.asset_id)).toBe(state.asset);
 const data=await b.evaluate(()=>({sources:book.sources,question:book.assignment.question,
   image:!!book.assignment.image,course:book.courseId}));
 expect(data.course).toBe(state.course);
 expect(data.sources).toHaveLength(1);
 expect(data.sources[0]).toMatchObject({asset_id:state.asset,page:18,selection:{kind}});
 expect(data.sources[0].selection.rects[0]).toHaveLength(4);
 if(kind==='text')expect(data.question).toBe('LOAD_18');
 else expect(data.image).toBe(true);
 await button(page.frameLocator('iframe.workspace-workbook'),'作业依据').click();
 await page.locator('.book-source button').first().click();
 await expect(label).toBeVisible();
 await expect(frame.locator('.page[data-page-number="18"] .reference-focus span').first()).toBeVisible();
 expect(state.turns).toHaveLength(0);expect(state.errors).toEqual([]);
});

test('资料库窄屏切换分类时清空批量选择，成果不提供批量操作',async({page})=>{
 const state=await prepare(page);
 state.notes.push({id:randomUUID(),title:'期中总结',revision:1,excerpt:'主要结论',content:'主要结论',source:{course_id:state.course}});
 await page.setViewportSize({width:390,height:844});
 await page.goto('/library');
 await button(page,'批量整理').click();
 await page.getByRole('checkbox',{name:'选择 期中总结'}).check();
 await expect(button(page,'批量删除')).toBeEnabled();
 await page.getByRole('tab',{name:/^学习成果/}).click();
 await expect(page.locator('.batch-bar')).toHaveCount(0);
 await expect(button(page,'批量整理')).toHaveCount(0);
 await page.getByRole('tab',{name:/^笔记/}).click();
 await button(page,'批量整理').click();
 await expect(button(page,'批量删除')).toBeDisabled();
 await expect(page.getByRole('checkbox',{name:'选择 期中总结'})).not.toBeChecked();
 expect(state.errors).toEqual([]);
});

test('长转写直接定位到指定句，切换窄屏仍可见原句和追问按钮',async({page})=>{
 const state=await prepare(page);
 Object.assign(state.recordings[0],{status:'ready',error:null,marks_ms:[],segments:
   Array.from({length:90},(_,i)=>({start_ms:i*10,end_ms:i*10+10,text:'段落'+i+' 观察实验条件改变后电场的分布与边界条件'}))});
 await page.goto('/workspace?recording='+state.rec+'&start=815');
 const row=page.locator('.desktop-transcript-row[aria-current="true"]');
 await expect(row).toContainText('段落81');
 await expect(row).toBeInViewport();
 await page.setViewportSize({width:390,height:844});
 await expect(row).toBeInViewport();
 await expect(button(row,'问这一段')).toBeInViewport();
 await row.locator('.segment-actions').click();
 await page.setViewportSize({width:1366,height:880});
 await expect(button(row,'标为疑问')).toBeInViewport();
 await page.locator('.workspace-audio audio').evaluate(a=>{a.currentTime=.055});
 await expect(row).toContainText('段落5 ');
 await expect(row).toBeInViewport();
 await expect(button(page,'标为疑问')).toHaveCount(0);
 expect(state.errors).toEqual([]);
});
