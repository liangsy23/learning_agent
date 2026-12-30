import {test,expect} from '@playwright/test';
import {readFileSync} from 'node:fs';
import {randomUUID} from 'node:crypto';
import {setTimeout as wait} from 'node:timers/promises';

const button=(parent,name)=>parent.getByRole('button',{name,exact:true});
const nav=(page,name)=>button(page.getByRole('navigation',{name:'主导航'}),name);
const asset=randomUUID(),cid=randomUUID();
const file={id:asset,name:'微波实验课件.pdf',size:3584};

async function prepare(page,intercept){
  const errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  await page.route('**/api/**',async route=>{
    const req=route.request(),path=new URL(req.url()).pathname.slice(5);
    const json=value=>route.fulfill({json:value});
    const result=intercept({req,path,json,route});
    if(result!==undefined)return result;
    if(path==='me')return json({id:'student',name:'同学'});
    if(path==='agent/current'||path==='agent/conversations/'+cid)return json({id:cid,title:'学习对话',active_run:null,messages:[]});
    if(path==='agent/study-now')return json({muted:[]});
    if(path==='agent/assessment'||path==='workspace/reading-state')return json(null);
    if(path==='workspace/methods')return json({items:[]});
    if(path==='files')return json([file]);
    if(path.startsWith('workspace/annotation'))return json({content:'',version:0});
    if(path.endsWith('/revision'))return json({revision:'9'.repeat(64)});
    if(path.endsWith('/pdf'))return route.fulfill({contentType:'application/pdf',body:readFileSync('tests/reader.pdf')});
    return json([]);
  });
  return errors;
}

test('M48 设置页实等一分钟，开考后切到学习实等 20 秒，回来继续同一份卷',async({page})=>{
  test.setTimeout(125000);
  const topic='传输线终端条件，简答 1 题',answer='负载等于特性阻抗';
  const secret='匹配时无反射',rubric='写出匹配条件';
  const created=[];
  let paper,submits=0;
  const serverTime=()=>Date.now()/1000+180;
  const errors=await prepare(page,({req,path,json})=>{
    if(path==='workspace/exams'){
      if(req.method()==='GET')return json(paper?[paper]:[]);
      const data=req.postDataJSON(),now=serverTime();
      created.push(data);
      paper={...data,state:'active',revision:1,server_now:now,ends_at:now+data.minutes*60,
        questions:[{prompt:'何时负载端的反射系数为零？',points:4}],answers:['']};
      return json(paper);
    }
    if(!paper)return;
    const route='workspace/exams/'+paper.id;
    if(path===route+'/draft'){
      paper={...paper,answers:req.postDataJSON().answers,revision:paper.revision+1,server_now:serverTime()};
      return json(paper);
    }
    if(path===route+'/submit'){
      submits++;
      paper={...paper,state:'graded',server_now:serverTime(),result:{total:4,max_points:4,next_step:'试算一次',
        items:[{points:4,max_points:4,feedback:'正确',explanation:secret,criteria:[{description:rubric,points:4,earned:true}]}]}};
      return json(paper);
    }
    if(path===route)return json({...paper,server_now:serverTime()});
  });
  await page.goto('/');
  await page.getByLabel('向阿蓝提问').fill(topic);
  await page.getByLabel('学习方法',{exact:true}).selectOption('exam');
  const exam=page.locator('.timed-exam'),clock=exam.locator('header span');
  await expect(exam.getByLabel('考什么')).toHaveValue(topic);
  await exam.getByLabel('时长（分钟）').fill('2');
  const start=button(exam,'开始考试');
  await expect(start).toBeEnabled();
  const seconds=async()=>{
    const match=(await clock.innerText()).match(/剩余 (\d+) 分 (\d+) 秒/);
    expect(match).toBeTruthy();
    return Number(match[1])*60+Number(match[2]);
  };
  const idle=performance.now();
  await wait(60000);
  const setupMs=performance.now()-idle;
  expect(created).toEqual([]);
  await expect(clock).toHaveCount(0);
  await expect(exam.locator('.exam-question')).toHaveCount(0);
  await start.click();
  const field=exam.getByLabel('第 1 题答案');
  await expect(field).toBeEditable();
  expect(created).toHaveLength(1);
  expect(created[0]).toMatchObject({topic,minutes:2});
  const full=await seconds();
  expect(full).toBeGreaterThanOrEqual(118);
  expect(full).toBeLessThanOrEqual(120);
  await expect(exam).not.toContainText(secret);
  await expect(exam).not.toContainText('评分点');
  await field.fill(answer);
  await expect(exam).toContainText('草稿已保存');
  const before=await seconds(),left=performance.now();
  await nav(page,'学习').click();
  await expect(button(page,'课表与课程管理')).toBeVisible();
  await expect(exam).toBeHidden();
  await wait(20000);
  await page.goBack();
  await expect(field).toHaveValue(answer);
  await expect(field).toBeEditable();
  const after=await seconds(),awayMs=performance.now()-left;
  console.info('M48',JSON.stringify({setupMs,full,before,after,awayMs,delta:before-after}));
  expect(Math.abs((before-after)-awayMs/1000)).toBeLessThan(2);
  expect(Math.abs(after-(paper.ends_at-serverTime()))).toBeLessThan(2);
  expect(created).toHaveLength(1);
  expect(submits).toBe(0);
  await expect(exam).not.toContainText(secret);
  await expect(exam).not.toContainText(rubric);
  await button(exam,'交卷并批改').click();
  await expect(exam.getByText(secret)).toBeVisible();
  await exam.getByText('评分点').click();
  await expect(exam.getByText(new RegExp(rubric))).toBeVisible();
  expect(submits).toBe(1);
  expect(errors).toEqual([]);
});

test('N44 确认提纲后从跟进看进度，取消并重试，失败再试，打开报告和课件再原路返回',async({page})=>{
  const plan=randomUUID(),report=randomUUID(),topic='微波实验的匹配条件';
  const outline=[{title:'核对失配量'}],origin={asset_id:asset,page:2};
  const progress={scope:'course',stage:'核对材料',effort:'inherit',materials:['课件第 2 页'],
    tools:[{name:'rag_search',status:'材料检索返回'}]};
  const conversation={id:cid,title:'主对话',active_run:null,research_run:null,
    messages:[{id:plan,role:'assistant',text:'研究提纲',data:{products:[{research_outline:{topic,
      sub_topics:outline,progress:{...progress,stage:'提纲',tools:[]}}}]}}]};
  const document={title:topic,markdown:'## 核对结果\n\n'+('阅读笔记\n\n'.repeat(30))+
    '核实负载条件。【本课依据1】\n\n'+('补充说明\n\n'.repeat(20)),references:[],
    private_materials:[{source:origin,label:'课件第 2 页',match:'第2页',marker:'【本课依据1】'}]};
  const states={running:'正在研究',cancelled:'已取消',failed:'研究失败',completed:'报告已生成'};
  const turns=[],ops=[],read=[],reports=[];
  let card,run;
  function update(id,state){
    const failure=state==='failed';
    run={id,state,capability:'deep_research',conversation_id:cid,background_research:true,
      error:failure?'读取课件失败，请稍后重试。':'',research_progress:failure?{...progress,tools:[{name:'rag_search',status:'失败'}]}:progress};
    conversation.research_run=state==='running'?run:null;
    // The continuations API can carry an assistant message ID even when a run fails.
    card={key:id.replaceAll('-','').repeat(2),kind:'research',title:topic,status:'active',reason:states[state],
      run:id,state,conversation:cid,report:state==='completed'?report:state==='running'?null:randomUUID(),updated:Date.now()/1000};
    if(state==='completed')conversation.messages.push({id:report,run_id:id,role:'assistant',text:'研究完成',
      data:{research_origin:origin,research_from:plan,research_state:state,products:[{research_report:{}}]}});
    return run;
  }
  const errors=await prepare(page,({path,req,json,route})=>{
    if(path==='agent/current'||path==='agent/conversations/'+cid)return json(conversation);
    if(path==='agent/conversations/'+cid+'/turns'){
      const turn=req.postDataJSON();turns.push(turn);
      return json(update(turn.id,'running'));
    }
    if(path==='workspace/continuations')return json(card?[card]:[]);
    if(run&&path==='agent/runs/'+run.id){read.push(run.id);return json(run)}
    if(card&&path==='workspace/continuations/'+card.key){
      const {op}=req.postDataJSON();ops.push({op,id:card.run});
      if(op==='cancel'){update(card.run,'cancelled');return json({accepted:true})}
      if(op==='retry'){
        if(ops.length===2)return json(update(randomUUID(),'failed'));
        if(ops.length===3)return route.fulfill({status:503,json:{detail:'本次恢复请求受阻，请重试。'}});
        return json(update(randomUUID(),'completed'));
      }
    }
    if(path.endsWith('/report')){reports.push(path);return json(document)}
  });
  await page.goto('/');
  await button(page,'开始研究').click();
  await expect(button(page,'停止研究')).toBeVisible();
  expect(turns).toHaveLength(1);
  expect(turns[0]).toMatchObject({research_from:plan,config:{background_research:true,research_scope:'course',confirmed_outline:outline}});
  await nav(page,'跟进').click();
  const task=page.locator('.fq-item').filter({hasText:topic});
  await expect(task).toContainText('正在研究');
  const show=task.getByText('材料与进度',{exact:true});
  await expect(show).toBeVisible();
  await show.click();
  await expect(task.getByText(/只用本课资料.*核对材料/)).toBeVisible();
  await expect(task.getByText('课件第 2 页',{exact:true})).toBeVisible();
  await expect(task.getByText('rag_search · 材料检索返回')).toBeVisible();
  expect(read).toContain(turns[0].id);
  await button(task,'取消研究').click();
  await expect(task).toContainText('已取消');
  await expect(task.getByText('打开完整报告')).toHaveCount(0);
  await button(task,'重试研究').click();
  await expect(task).toContainText('研究失败');
  await expect(task.getByText('打开完整报告')).toHaveCount(0);
  const failed=card.run;
  expect(failed).not.toBe(turns[0].id);
  await show.click();
  await expect(task.getByText('读取课件失败，请稍后重试。')).toBeVisible();
  await expect(task.getByText('rag_search · 失败')).toBeVisible();
  await button(task,'重试研究').click();
  await expect(page.getByText('本次恢复请求受阻，请重试。')).toBeVisible();
  await button(task,'重试研究').click();
  await expect(task).toContainText('报告已生成');
  expect(card.run).not.toBe(failed);
  expect(ops).toEqual([{id:turns[0].id,op:'cancel'},{id:turns[0].id,op:'retry'},
    {id:failed,op:'retry'},{id:failed,op:'retry'}]);
  await expect(button(task,'重试研究')).toHaveCount(0);
  await task.getByText('打开完整报告').click();
  const frame=page.frameLocator('iframe[title="研究报告"]:visible');
  const link=frame.getByText('查看 · 课件第 2 页');
  await link.scrollIntoViewIfNeeded();
  const position=()=>link.evaluate(el=>el.ownerDocument.defaultView.scrollY);
  const before=await position();
  expect(before).toBeGreaterThan(100);
  await expect(button(page,'返回跟进')).toBeVisible();
  await link.click();
  await expect(page.frameLocator('iframe[title="课件原页"]').getByLabel('跳到页码')).toHaveValue('2');
  await button(page,'返回研究报告').click();
  await expect(link).toBeInViewport();
  await expect.poll(position).toBe(before);
  await button(page,'返回跟进').click();
  await expect(page.locator('iframe[title="研究报告"]:visible')).toHaveCount(0);
  await expect(task.getByText('打开完整报告')).toBeVisible();
  await task.getByText('打开完整报告').click();
  await expect(link).toBeVisible();
  await page.goBack();
  await expect(task.getByText('打开完整报告')).toBeVisible();
  await expect(page.locator('iframe[title="研究报告"]:visible')).toHaveCount(0);
  expect(reports).toEqual(Array(2).fill('agent/conversations/'+cid+'/messages/'+report+'/report'));
  expect(turns).toHaveLength(1);
  expect(errors).toEqual([]);
});
