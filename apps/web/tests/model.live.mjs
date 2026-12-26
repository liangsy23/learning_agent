// Opt in via python dev/local.py --test-model. Leave the generated lesson and links for inspection.
import {test,expect} from '@playwright/test';
import {readFileSync} from 'node:fs';
import {randomUUID} from 'node:crypto';

const headers={'X-Learning-Client':'1'};
const lesson=[
  '导数的几何意义','',
  '导数表示函数在某一点的瞬时变化率。',
  '导数在几何上表示曲线在该点的切线斜率。',
  '导数为正时，曲线在该点的切线向右上方倾斜。',
  '导数为负时，曲线在该点的切线向右下方倾斜。',
  '导数为零时，曲线在该点的切线水平。',
  '平均变化率等于函数增量与自变量增量的比值。',
  '切线斜率等于倾斜角的正切值。',
  '例如，函数 f(x) = x² 在 x = 3 处的切线斜率是 6。'
].join('\n');

test('本机 Qwen 真实学习流程',async({page,baseURL})=>{
  test.setTimeout(720000);
  expect(baseURL).toBe('http://127.0.0.1:5173');
  const api=page.request, errors=[];
  const button=(name,host=page)=>host.getByRole('button',{name,exact:true});
  const json=async response=>{
    if(!response.ok())throw Error(response.status()+' '+(await response.text()).slice(0,150));
    return response.json();
  };
  const run=async(suffix,name,method='POST')=>{
    const response=page.waitForResponse(r=>r.request().method()===method&&r.url().endsWith(suffix),{timeout:210000});
    await button(name).click();
    return json(await response);
  };
  page.on('pageerror',e=>errors.push(e.message));
  const password=readFileSync('../../.local/login-password','utf8').trim();
  const login=await api.post('/api/login',{headers,data:{name:'workspace',password}});
  expect(login.ok()).toBeTruthy();
  try{
    const me=await json(await api.get('/api/me'));
    expect(me.local_model,'请先安装本机模型并重启开发服务').toBe('qwen3-4b-instruct-2507');
    const tag=randomUUID().slice(0,6);
    const name=encodeURIComponent('本机实测 · 导数 '+tag+'.md');
    const asset=await json(await api.post('/api/files?name='+name,{headers,data:Buffer.from(lesson)}));
    const source={asset_id:asset.id,page:1};
    const open=async(kind,label)=>{
      await page.goto('/tools?kind='+kind+'&asset='+asset.id+'&page=1');
      await expect(page.getByRole('combobox',{name:'学习资料',exact:true})).toHaveValue(asset.id);
      const activity=await run('/activities',label);
      expect(activity.kind).toBe(kind);
      expect(activity.source).toMatchObject(source);
      console.log(label,baseURL+'/tools?activity='+activity.id);
      return activity;
    };
    await test.step('纠错只应用到选区，保存后重读',async()=>{
      const error='导数就是函数在整个区间上的平均变化率。';
      const prefix='原说法\n\n'+error+'\n\n订正\n\n';
      const content=prefix+error;
      const path='/api/workspace/notes';
      const note=await json(await api.post(path,{headers,data:{
        id:randomUUID(),source,title:'导数订正 · '+tag,content
      }}));
      console.log('选区编辑',baseURL+'/workspace?note='+note.id);
      await page.goto('/workspace?note='+note.id);
      await button('编辑').click();
      const text=page.getByLabel('笔记正文',{exact:true});
      await expect(text).toHaveValue(content);
      await text.evaluate((el,start)=>{el.focus();el.setSelectionRange(start,el.value.length)},prefix.length);
      await button('AI 编辑').click();
      const dialog=page.getByRole('dialog');
      await dialog.getByRole('combobox').selectOption('纠错');
      const {replacement}=await run('/selection-edit','生成建议');
      expect(replacement).toMatch(/瞬时|某一?点/);
      expect((await json(await api.get(path+'/'+note.id))).content).toBe(content);
      await button('应用到选区',dialog).click();
      await expect(text).toHaveValue(prefix+replacement);
      await run(path+'/'+note.id,'保存','PUT');
      await page.reload();
      await expect(page.locator('article.desktop-paper')).toContainText(replacement);
      await button('历史版本').click();
      await expect(dialog).toContainText(note.title);
    });
    await test.step('三层讲解和迁移',async()=>{
      const {product}=await open('layers','分层讲解');
      for(const k of ['intuition','principle','summary','transfer'])expect(product[k].trim().length).toBeGreaterThan(4);
      expect(product.summary).toMatch(/导数|瞬时|斜率/);
      for(const sentence of product.principle.split('\n\n'))expect(lesson).toContain(sentence);
      expect(product.transfer).toMatch(/[?？]/);
      for(const label of ['直观理解','概念原理','一句话总结','迁移应用'])
        await expect(page.getByText(label,{exact:true}).first()).toBeVisible();
    });
    await test.step('带着两次作答追问，刷新后保留',async()=>{
      const start=await open('socratic','开始讨论');
      let last=start.product.question;
      expect(last.match(/[?？]/g)).toHaveLength(1);
      const replies=['我想把函数值直接当成导数，比如 f(3)=9。','现在我会先求导，得到 2x，在 x=3 时切线斜率是 6。'];
      for(const [index,reply] of replies.entries()){
        await page.getByLabel('你的想法').fill(reply);
        const {answer}=await run('/reply','继续讨论');
        expect(answer).toHaveLength(index+1);
        expect(answer[index].text).toBe(reply);
        expect(answer[index].feedback).toMatch(/变化|斜率|导数|求导|函数|切线/);
        expect(answer[index].question.match(/[?？]/g)).toHaveLength(1);
        expect(answer[index].question).not.toBe(last);
        last=answer[index].question;
      }
      await page.reload();
      await expect(page.locator('.study-discussion blockquote')).toHaveText(replies);
    });
    await test.step('交卷前隐藏答案，独立判分后分析思路',async()=>{
      const quiz=await open('quiz','开始练习');
      expect(quiz.product.correct).toBeUndefined();
      expect(quiz.product.explanation).toBeUndefined();
      expect([3,4]).toContain(quiz.product.options.length);
      await page.locator('.practice-choices button').first().click();
      await button('＋ 写下思路').click();
      const reason='我尝试通过切线的方向和斜率来判断瞬时变化率。';
      await page.getByLabel('我的思路').fill(reason);
      const graded=await run('/answer','提交 A');
      expect(graded.answer.correct).toBe(graded.product.correct===0);
      expect(graded.answer.reason).toBe(reason);
      await expect(page.locator('.practice-choices [data-status="right"]')).toHaveCount(1);
      const {product}=await run('/coaching','分析我的思路');
      expect(product.coaching.feedback).toMatch(/变化|函数|切线|导数|斜率/);
      expect(product.coaching.next_step.trim().length).toBeGreaterThan(4);
      await page.reload();
      await expect(page.getByRole('region',{name:'思路分析'})).toBeVisible();
    });
    await test.step('图谱逐边核对原文，笔记可回到关系',async()=>{
      const graph=await open('graph','梳理概念关系');
      const edges=graph.product.edges;
      expect(edges.length).toBeGreaterThanOrEqual(2);
      for(const e of edges){
        expect(lesson).toContain(e.evidence);
        expect(e.start+e.relation+e.end).toBe(e.evidence);
      }
      await page.getByText('核对原句',{exact:true}).click();
      await expect(page.locator('.concept-evidence blockquote')).toHaveText(edges[0].evidence);
      const note=await run('/workspace/notes','记入笔记');
      expect(note.source).toMatchObject({activity_id:graph.id,edge_index:0});
      await expect(page.locator('article.desktop-paper')).toContainText(edges[0].start);
      await page.reload();
      await button('回到这条关系 ↗').click();
      await expect(page.getByText('核对原句',{exact:true})).toBeVisible();
    });
    await test.step('DeepTutor 建库后从原文取回未在问题中透露的编号',async()=>{
      const code=String(Math.floor(100000+Math.random()*900000));
      const file=await json(await api.post('/api/files?name=reading-'+tag+'.txt',{headers,
        data:Buffer.from('本周学习安排\n导数专题的复习编号是'+code+'。请用本编号查找切线斜率练习。')}));
      const collection='/api/agent/knowledge', title='检索实测 · '+tag;
      const kb=await json(await api.post(collection,{headers,data:{id:randomUUID(),title,asset_ids:[file.id]}}));
      await expect.poll(async()=>{
        const items=await json(await api.get(collection));
        return items.find(i=>i.id===kb.id)?.state;
      },{timeout:180000,intervals:[1000,2000,3000]}).toBe('ready');
      const chats='/api/agent/conversations';
      const thread=await json(await api.post(chats,{headers,data:{id:randomUUID(),title}}));
      const path=chats+'/'+thread.id;
      const run=await json(await api.post(path+'/turns',{headers,data:{
        id:randomUUID(),text:'只按本周学习安排回答，导数专题的复习编号是多少？只写编号。',
        knowledge_ids:[kb.id],config:{auto_route:true}
      }}));
      await expect.poll(async()=>{
        const chat=await json(await api.get(path));
        return !chat.active_run&&chat.messages.some(m=>m.run_id===run.id&&m.role==='assistant'&&m.text.includes(code));
      },{timeout:180000,intervals:[1000,2000]}).toBeTruthy();
      console.log('DeepTutor 资料检索与本机问答通过',title);
    });
    expect(errors).toEqual([]);
  }finally{
    await api.post('/api/logout',{headers});
  }
});
