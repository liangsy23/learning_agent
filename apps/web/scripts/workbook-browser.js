// Browser host for the same locally editable notebook used by the Android app.
(()=>{
  'use strict';
  const params=new URLSearchParams(location.search),scope=params.get('scope');
  if(!scope||params.get('embedded')!=='1'||scope!==window.frameElement?.dataset.alanScope){
    // Clear any supplied scope before the shared deferred scripts can run.
    history.replaceState(null,'','/workbook?embedded=1');
    location.replace('/workbook');
    return;
  }
  let lastPosition='';
  function publishPosition(){
    if(!book || !book.pages?.[book.at] || !window.AlanHub?.is('write'))return;
    const position={type:'book-position',id:book.id,title:book.name,pageId:book.pages[book.at].id,number:book.at+1};
    const key=JSON.stringify(position);
    if(lastPosition!==key){lastPosition=key;parent.postMessage(position,location.origin)}
  }
  addEventListener('alan-workbook-view',()=>{lastPosition='';queueMicrotask(publishPosition)});
  addEventListener('alan-book-position',publishPosition);
  addEventListener('alan-workbook-view',event=>parent.postMessage({type:'workbook-view',view:event.detail.view},location.origin));
  addEventListener('message',event=>{
    if(event.origin!==location.origin||event.source!==parent||!book)return;
    if(event.data?.type==='book-view'){
      const view=event.data.writing?'write':'tasks';
      if(!AlanHub.is(view))void AlanHub.go(view);
      return;
    }
    if(!AlanHub.is('write'))return;
    if(event.data?.type==='book-set-sources'){
      if(event.data.id!==book.id||!Array.isArray(event.data.sources))return;
      book.sources=event.data.sources;save();
    }else if(event.data?.type!=='book-get-sources')return;
    parent.postMessage({type:'book-sources',id:book.id,sources:book.sources||[]},location.origin);
  });
  const database=new Promise((ok,no)=>{
    const request=indexedDB.open('alan-problems:'+scope,1);
    request.onupgradeneeded=()=>request.result.createObjectStore('documents');
    request.onsuccess=()=>ok(request.result);
    request.onerror=()=>no(request.error);
  });
  async function fileFor(id,file){
    const db=await database;
    return new Promise((ok,no)=>{
      const tx=db.transaction('documents',file?'readwrite':'readonly');
      const object=tx.objectStore('documents');
      const read=file?object.put(file,id):object.get(id);
      tx.oncomplete=()=>read.result?ok(read.result):no(Error('没有找到本机题目，请重新打开原件。'));
      tx.onabort=()=>no(tx.error);
    });
  }
  let pdf;
  async function pdfDocument(id,file){
    if(pdf?.id===id)return pdf.doc;
    const {getDocument,GlobalWorkerOptions}=await import('/pdfjs/build/pdf.min.js');
    GlobalWorkerOptions.workerSrc='/pdfjs/build/pdf.worker.min.js';
    const doc=await getDocument({data:new Uint8Array(await file.arrayBuffer()),isEvalSupported:false,
      cMapUrl:'/pdfjs/cmaps/',cMapPacked:true,standardFontDataUrl:'/pdfjs/standard_fonts/',
      wasmUrl:'/pdfjs/wasm/',iccUrl:'/pdfjs/iccs/'}).promise;
    pdf={id,doc};
    return doc;
  }
  async function pick(camera=false){
    const file=await new Promise(resolve=>{
      const picker=document.createElement('input');
      picker.type='file';picker.accept='.pdf,.ppt,.pptx,.jpg,.jpeg,.png,.webp';
      if(camera){picker.accept='image/*';picker.setAttribute('capture','environment')}
      picker.onchange=()=>resolve(picker.files[0]);
      picker.oncancel=()=>resolve(null);
      picker.click();
    });
    if(!file)return null;
    const id=crypto.randomUUID(),kind=file.name.split('.').pop().toLowerCase();
    if(!['pdf','ppt','pptx','jpg','jpeg','png','webp'].includes(kind))throw Error('请选择 PDF、课件或图片。');
    const count=kind==='pdf'?(await pdfDocument(id,file)).numPages:1;
    await fileFor(id,file);
    return {id,name:file.name,kind,count};
  }
  async function pageImage({id,page,width}){
    const file=await fileFor(id);
    if(!/\.pdf$/i.test(file.name)){
      const url=URL.createObjectURL(file);setTimeout(()=>URL.revokeObjectURL(url),60000);return {url};
    }
    const doc=await pdfDocument(id,file),p=await doc.getPage(page);
    const viewport=p.getViewport({scale:width/p.getViewport({scale:1}).width});
    const canvas=document.createElement('canvas');
    canvas.width=viewport.width;canvas.height=viewport.height;
    await p.render({canvas,viewport}).promise;
    return {url:canvas.toDataURL('image/jpeg',.94)};
  }
  async function exportPdf({name,pages}){
    // Reuse the notebook renderer for the exact paper, highlighter and ink.
    // Render one page at a time and track byte offsets instead of concatenating
    // a base64 copy of the entire file in memory.
    const parts=[],offsets=[0],canvas=document.createElement('canvas');
    let length=0;
    function add(chunk){parts.push(chunk);length+=typeof chunk==='string'?chunk.length:chunk.size;}
    function object(id,body){offsets[id]=length;add(id+' 0 obj\n'+body+'\nendobj\n');}
    add('%PDF-1.4\n');
    object(1,'<< /Type /Catalog /Pages 2 0 R >>');
    object(2,'<< /Type /Pages /Count '+pages.length+' /Kids ['+pages.map((_,i)=>(i*3+3)+' 0 R').join(' ')+'] >>');
    canvas.width=1680;canvas.height=2376;
    const ctx=canvas.getContext('2d');
    ctx.scale(2,2);
    for(const [index,page] of pages.entries()){
      paintPage(ctx,page,true,true);
      const image=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',.94));
      if(!image)throw Error('浏览器无法生成页面，请分批导出。');
      const id=index*3+3;
      object(id,'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /XObject << /Im '+(id+2)+' 0 R >> >> /Contents '+(id+1)+' 0 R >>');
      const display='q 595 0 0 842 0 0 cm /Im Do Q\n';
      object(id+1,'<< /Length '+display.length+' >>\nstream\n'+display+'endstream');
      offsets[id+2]=length;
      add((id+2)+' 0 obj\n<< /Type /XObject /Subtype /Image /Width 1680 /Height 2376 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length '+image.size+' >>\nstream\n');
      add(image);add('\nendstream\nendobj\n');
    }
    const xref=length;
    add('xref\n0 '+offsets.length+'\n0000000000 65535 f \n');
    for(const offset of offsets.slice(1))add(String(offset).padStart(10,'0')+' 00000 n \n');
    add('trailer\n<< /Size '+offsets.length+' /Root 1 0 R >>\nstartxref\n'+xref+'\n%%EOF\n');
    const a=document.createElement('a');
    a.download=name;a.href=URL.createObjectURL(new Blob(parts,{type:'application/pdf'}));a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),60000);
    return {name};
  }
  const headers={'Content-Type':'application/json','X-Learning-Client':'1','X-Alan-Account-Scope':scope};
  const jobs=new Map();
  async function handle(method,params){
    if(method==='bookOpened'){
      await fetch('/api/workspace/continuations/book/opened',{method:'POST',headers,body:JSON.stringify({id:params.id})});return {}
    }
    if(method==='cancelAsk'){jobs.get(params.job)?.abort();return {}}
    if(method==='config'||method==='settings')return {enabled:true,embedded:true};
    if(['listBooks','readBook','saveBook'].includes(method)){
      const path='/api/workbook/books'+(method==='listBooks'?'':'/'+encodeURIComponent(params.id));
      const response=await fetch(path,{method:method==='saveBook'?(params.edits?'PATCH':'PUT'):'GET',
        headers,
        body:method==='saveBook'?JSON.stringify(params):undefined});
      if(response.status===409)throw Error('revision_conflict');
      const result=await response.json().catch(()=>null);
      if(!response.ok||!result)throw Error(typeof result?.detail==='string'?result.detail:'作业同步暂时不可用，已保存的本机笔迹不受影响。');
      return result;
    }
    if(method==='openSource'&&params.note_id || method==='dictate'){
      parent.postMessage({type:'book-'+method,note:params.note_id,id:params.id},location.origin);
      return {};
    }
    if(method==='pick')return pick(params.camera);
    if(method==='page')return pageImage(params);
    if(method==='binary'){
      const url=URL.createObjectURL(await fileFor(params.id));
      setTimeout(()=>URL.revokeObjectURL(url),60000);
      return {url};
    }
    if(method==='exportPdf')return exportPdf(params);
    if(method!=='ask')throw Error('当前浏览器不支持此操作。');
    const controller=new AbortController();if(params.job)jobs.set(params.job,controller);
    try{
    const response=await fetch('/api/workbook/ask',{method:'POST',signal:controller.signal,
      headers,
      body:JSON.stringify({mode:params.grade?'grade':params.recheck?'recheck':'ask',prompt:params.prompt,images:params.images||[],sources:params.sources||[],focus:params.focus,book_id:params.book_id})});
    const result=await response.json().catch(()=>({}));
    if(!response.ok)throw Error(typeof result.detail==='string'?result.detail:'未收到完整回答，请稍后重试。');
    return result;
    }finally{if(params.job)jobs.delete(params.job)}
  }
  window.AlanNative={call(raw){
    const {id,method,params}=JSON.parse(raw);
    handle(method,params).then(value=>window.alanResult(id,true,value),err=>window.alanResult(id,false,err.message));
  }};
})();
