import {test,expect} from '@playwright/test';
import {fileURLToPath} from 'node:url';

const asset='11111111-2222-4333-8444-555555555555';
const prefix='alan-ink:student:'+asset+':';
const url='http://127.0.0.1:41774/course-pdf.html?asset='+asset+'&page=2&ink=student';
const file=p=>fileURLToPath(new URL(p,import.meta.url));
const lines=(page,n=2)=>page.evaluate(k=>JSON.parse(localStorage.getItem(k)||'[]'),prefix+n);
const canvas=(p,n=2)=>p.locator('[data-page-number="'+n+'"] .ink-layer');
const button=(p,name)=>p.getByRole('button',{name,exact:true});

// Use the actual reader and PDF.js, but never start an application or touch an account.
test.use({hasTouch:true,...(process.env.ALAN_CHROMIUM_PATH?
  {launchOptions:{executablePath:process.env.ALAN_CHROMIUM_PATH}}:{})});
test.beforeEach(async({context})=>{
  await context.addInitScript(()=>{
    window.crops=[];
    window.addEventListener('message',e=>{if(e.data?.type==='course-crop')window.crops.push(e.data)});
  });
  await context.route('**/*',async route=>{
    const path=new URL(route.request().url()).pathname;
    if(path==='/api/workspace/materials/'+asset+'/pdf')return route.fulfill({path:file('./reader.pdf')});
    if(path.endsWith('/highlights'))return route.fulfill({json:[]});
    if(path.startsWith('/course-'))return route.fulfill({path:file('../public'+path)});
    if(path.startsWith('/pdfjs/')){
      const resource=path.slice(7).replace(/\.js$/,'.mjs');
      return route.fulfill({path:file('../node_modules/pdfjs-dist/'+resource)});
    }
    return route.abort();
  });
});
async function open(p){
  await p.bringToFront();
  await p.goto(url);
  await button(p,'手写与圈选').click();
  await canvas(p).waitFor();
}
async function draw(p,x=60,y=60,n=2){
  await p.bringToFront();
  const r=await canvas(p,n).boundingBox();
  await p.mouse.move(r.x+x,r.y+y);
  await p.mouse.down();
  await p.mouse.move(r.x+x+72,r.y+y+50,{steps:6});
  await p.mouse.up();
}
async function crop(p){
  await p.bringToFront();
  await button(p,'框选').click();
  await draw(p,48,48);
  await p.locator('#ink-ask').click();
  await expect.poll(()=>p.evaluate(()=>window.crops.length)).toBeGreaterThan(0);
  return p.evaluate(()=>window.crops.pop());
}

test('同一页两标签在同一把锁后排队，重载和截图均保留两笔',async({page,context})=>{
  const other=await context.newPage();
  await open(page);await open(other);
  await page.evaluate(k=>new Promise(done=>{
    navigator.locks.request(k,()=>new Promise(release=>{window.unlock=release;done()}));
  }),prefix+2);
  await draw(page);
  await draw(other,95);
  await expect.poll(()=>page.evaluate(async()=> (await navigator.locks.query()).pending.length)).toBe(2);
  expect(await lines(page)).toHaveLength(0);
  await page.evaluate(()=>window.unlock());
  await expect.poll(()=>lines(page)).toHaveLength(2);
  const stored=await lines(page);
  expect(stored[0].id).not.toBe(stored[1].id);
  expect((await crop(page)).strokes).toEqual(stored);
  await open(other);
  expect((await crop(other)).strokes).toEqual(stored);
});

test('迟到的同版本写入通知会合并两笔，显式覆盖则以新版为准',async({page})=>{
  await open(page);await draw(page);
  await expect.poll(()=>lines(page)).toHaveLength(1);
  const [mine]=await lines(page);
  const remote={tool:'arrow',points:[[.2,.2],[.3,.3]]};
  // Reproduce delayed renderer notification even if Chromium propagated promptly.
  await page.evaluate(({key,remote})=>{
    window.dispatchEvent(new StorageEvent('storage',{
      key,storageArea:localStorage,oldValue:null,newValue:JSON.stringify([remote]),
    }));
  },{key:prefix+2,remote});
  await expect.poll(()=>lines(page)).toEqual([remote,mine]);
  await page.evaluate(key=>{
    const oldValue=localStorage.getItem(key);
    localStorage.setItem(key,'[]');
    window.dispatchEvent(new StorageEvent('storage',{key,storageArea:localStorage,oldValue,newValue:'[]'}));
  },prefix+2);
  expect((await crop(page)).strokes).toEqual([]);
});

test('整页快照无需圈选，复杂扫描页自动缩图且不发出提问或同步请求',async({page})=>{
  const writes=[];
  page.on('request',r=>{if(r.method()!=='GET'||r.url().includes('visual-question'))writes.push(r.url())});
  await open(page);await draw(page);
  await expect.poll(()=>lines(page)).toHaveLength(1);
  await expect(page.locator('#ink-ask')).toBeDisabled();
  // A noisy scan forces the PNG size fallback, unlike the small PDF text fixture.
  const dimensions=await page.locator('[data-page-number="2"] .canvasWrapper canvas').first().evaluate(c=>{
    const ctx=c.getContext('2d'),img=ctx.createImageData(c.width,c.height);
    let seed=43;
    for(let i=0;i<img.data.length;i+=4){
      seed^=seed<<13;seed^=seed>>>17;seed^=seed<<5;
      img.data[i]=seed&255;img.data[i+1]=(seed>>>8)&255;img.data[i+2]=(seed>>>16)&255;img.data[i+3]=255;
    }
    ctx.putImageData(img,0,0);
    return {ratio:c.width/c.height,size:c.toDataURL().length};
  });
  expect(dimensions.size).toBeGreaterThan(2800000);
  await button(page,'整页快照').click();
  await expect.poll(()=>page.evaluate(()=>window.crops.length)).toBe(1);
  const snap=await page.evaluate(async()=>{
    const {image,...state}=window.crops[0],img=new Image();
    img.src=image;await img.decode();
    return {...state,size:image.length,width:img.width,height:img.height};
  });
  expect(snap).toMatchObject({page:2,selection:{tool:'rect',points:[[0,0],[1,1]]},strokes:await lines(page)});
  expect(snap.size).toBeLessThanOrEqual(2800000);
  expect(snap.width).toBeLessThan(1500);
  expect(snap.width/snap.height).toBeCloseTo(dimensions.ratio,2);
  expect(writes).toEqual([]);
});

test('存储空间耗尽后截图仍包含全部笔迹，腾出空间再保存不重复已恢复的笔迹',async({page,context})=>{
  await open(page);await draw(page);
  await expect.poll(()=>lines(page)).toHaveLength(1);
  await page.evaluate(()=>{
    for(let n=1024*1024;n>=1;n=Math.floor(n/2)){
      for(let i=0;i<12;i++){
        try { localStorage.setItem('fixture-'+n+'-'+i,'x'.repeat(n)); } catch { break; }
      }
    }
  });
  await draw(page,95);
  await expect(page.locator('#ink-warning')).toBeVisible();
  expect(await lines(page)).toHaveLength(1);
  const snap=await crop(page);
  expect(snap.strokes).toHaveLength(2);
  expect(snap.image).toMatch(/^data:image\/png;base64,/);
  await page.evaluate(()=>{
    for(const k of Object.keys(localStorage))if(k.startsWith('fixture-'))localStorage.removeItem(k);
  });
  const other=await context.newPage();
  await other.goto(url);
  await other.evaluate(({key,strokes})=>localStorage.setItem(key,JSON.stringify(strokes)),
    {key:prefix+2,strokes:snap.strokes});
  await page.bringToFront();
  await button(page,'重试保存').click();
  await expect(page.locator('#ink-warning')).toBeHidden();
  expect(await lines(page)).toEqual(snap.strokes);
});

test('画笔样式、橡皮和逐页撤销重做，缩放后重新圈选',async({page})=>{
  await open(page);
  await button(page,'红色').click();
  await page.getByLabel('笔迹粗细').selectOption({label:'粗'});
  await draw(page);
  await expect.poll(()=>lines(page)).toHaveLength(1);
  const [pen]=await lines(page);
  expect(pen).toMatchObject({color:'#cf392d',width:.006,tool:'pen'});
  const marked=()=>canvas(page).evaluate(c=>c.getContext('2d').getImageData(0,0,c.width,c.height).data.some(x=>x!==0));
  expect(await marked()).toBe(true);
  await button(page,'橡皮').click();await draw(page);
  await expect.poll(marked).toBe(false);
  await button(page,'撤销').click();await expect.poll(marked).toBe(true);
  await button(page,'重做').click();await expect.poll(marked).toBe(false);
  await page.keyboard.press('Control+z');await expect.poll(marked).toBe(true);
  const width=await canvas(page).evaluate(c=>c.clientWidth);
  await button(page,'放大').click();
  await expect.poll(()=>canvas(page).evaluate(c=>c.clientWidth)).toBeGreaterThan(width);
  await expect.poll(marked).toBe(true);
  expect((await crop(page)).strokes).toEqual([pen]);
  const number=page.getByLabel('跳到页码');
  await number.fill('3');await number.press('Enter');
  await expect(page.locator('#ink-ask')).toBeDisabled();
  await button(page,'箭头').click();await draw(page,90,90,3);
  await expect.poll(()=>lines(page,3)).toHaveLength(1);
  await button(page,'撤销').click();
  await expect.poll(()=>lines(page,3)).toEqual([]);
  expect(await lines(page)).toEqual([pen]);
});

test('触摸及触控笔书写，切到滚动后滑动不落笔',async({page,context,browserName})=>{
  test.skip(browserName!=='chromium','使用 Chrome 输入协议产生真实指针事件');
  await open(page);
  const cdp=await context.newCDPSession(page);
  const r=await canvas(page).boundingBox();
  const swipe=async()=>{
    for(const [type,y] of [['touchStart',240],['touchMove',150],['touchMove',60],['touchEnd',0]]){
      await cdp.send('Input.dispatchTouchEvent',{type,touchPoints:y?[{x:r.x+120,y:r.y+y}]:[]});
    }
  };
  await swipe();
  await expect.poll(()=>lines(page)).toHaveLength(1);
  for(const [type,x] of [['mousePressed',90],['mouseMoved',160],['mouseReleased',160]]){
    await cdp.send('Input.dispatchMouseEvent',{type,x:r.x+x,y:r.y+85,button:'left',buttons:type==='mouseReleased'?0:1,pointerType:'pen'});
  }
  await expect.poll(()=>lines(page)).toHaveLength(2);
  await button(page,'滚动').click();
  const top=()=>page.locator('#viewerContainer').evaluate(e=>e.scrollTop);
  const before=await top();
  await swipe();
  await expect.poll(top).toBeGreaterThan(before);
  expect(await lines(page)).toHaveLength(2);
});

test('旧版指针编号不上传，恢复圈选保留页码与样式',async({page})=>{
  await open(page);
  await page.evaluate(({asset,prefix})=>{
    localStorage.setItem(prefix+2,JSON.stringify([{page:2,tool:'pen',id:1,points:[[.1,.1],[.2,.2]]}]));
    sessionStorage.setItem('alan-restore:student:'+asset,JSON.stringify({page:2,selection:{tool:'rect',points:[[.05,.05],[.25,.25]]}}));
  },{asset,prefix});
  await page.reload();
  await expect(page.locator('#ink-ask')).toBeEnabled();
  await page.locator('#ink-ask').click();
  await expect.poll(()=>page.evaluate(()=>window.crops.length)).toBe(1);
  expect(await page.evaluate(()=>window.crops[0])).toMatchObject({page:2,selection:{tool:'rect'}});
  expect(await page.evaluate(()=>window.crops[0].strokes)).toEqual([{tool:'pen',points:[[.1,.1],[.2,.2]]}]);
});
