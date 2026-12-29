'use strict';
// Browser hosts render their own source picker. Keep Android actions on the writing surface.
if(embedded&&workbookParams.get('client')==='android'){
 const waiting=new Set();
 const tools=document.createElement('div'),status=document.createElement('span'),toggle=document.createElement('button');
 tools.id='bookSources';tools.append(status,toggle);$('#paperPane').append(tools);
 toggle.textContent='作业依据';toggle.setAttribute('aria-label','作业依据');
 const refresh=()=>{
  status.textContent=$('#save span').textContent;
  status.classList.toggle('danger',$('#save').classList.contains('fail'));
  toggle.textContent='作业依据'+(book?.sources?.length?' · '+book.sources.length:'')
 };
 new MutationObserver(refresh).observe($('#save'),{subtree:true,childList:true,attributes:true});
 addEventListener('alan-workbook-view',refresh);
 const time=ms=>Math.floor(ms/60000)+':'+String(Math.floor(ms/1000)%60).padStart(2,'0');
 const option=(field,value,label)=>field.add(new Option(label,value));
 toggle.onclick=async()=>{
  const target=book;
  dialog('作业依据','<div id="linked"></div>'+
   '<button id="verifySources" class="wide primary">核对本次作业要求</button>'+
   '<div id="requirementResult" role="status"></div>'+
   '<details id="requirementArchive"><summary>历次核对记录</summary><div id="requirementRows"></div></details>'+
   '<p id="readingSources">正在读取当前账号的资料…</p>'+
   '<div id="available" hidden><select aria-label="选择题目资料或课堂录音" id="docSource"></select>'+
   '<input id="pageNumber" type="number" min="1" step="1" value="1" aria-label="原件页码">'+
   '<select id="segmentPoint" aria-label="原声位置"></select>'+
   '<button class="wide tint" id="bindSource">关联到这份作业</button></div>'+
   '<p>在线批改与提问会读取关联的原页和转写。移除关联会保留原件。</p>');
  const links=$('#linked'),doc=$('#docSource'),pageNo=$('#pageNumber'),point=$('#segmentPoint');
  let records=[],files=[];
  const verify=$('#verifySources'),result=$('#requirementResult'),archive=$('#requirementArchive'),rows=$('#requirementRows');
  function sourceButton(source){
    const open=document.createElement('button');
    const item=records.find(r=>r.recording_id===source.recording_id);
    open.textContent=source.recording_id?(item?.name||'课堂原声')+' · '+time(source.start_ms||0):
     (source.name||'课程资料')+' · 第 '+source.page+' 页';
    if(source.status){open.textContent+=' · '+source.status+'，请重新选择';open.disabled=true}
    open.onclick=async()=>{
     try{await native('openSource',source);closeDialog()}catch(e){fail(e)}
    };
    return open
  }
  async function history(){
   rows.textContent='正在读取…';
   try{
    const entries=await native('listRequirements',{id:target.id});
    if(!rows.isConnected||book!==target)return;
    rows.replaceChildren();
    if(!entries.length)rows.textContent='还没有核对记录。';
    for(const entry of entries){
     const group=document.createElement('details'),when=document.createElement('summary'),body=document.createElement('div');
     when.textContent=new Date(entry.created).toLocaleString('zh-CN',{hour12:false});
     formula(body,entry.text);group.append(when,body);
     for(const item of entry.sources||[]){
      const ref=item.source||item;
      if(ref.recording_id||ref.asset_id)group.append(sourceButton(ref))
     }
     rows.append(group)
    }
   }catch(e){rows.textContent='核对记录暂时无法加载，收起后可重新打开。'}
  }
  archive.ontoggle=()=>{if(archive.open)history()};
  verify.onclick=async()=>{
   if(book!==target||waiting.has(target.id)||!target.sources?.length)return;
   const sent=JSON.stringify(target.sources);
   waiting.add(target.id);
   verify.disabled=true;result.textContent='正在对照原件…';
   try{
    const response=await native('ask',{mode:'ask',book_id:target.id,images:[],sources:target.sources,
     prompt:'结合每一条作业依据，核对这一次作业与原题的差异、实际要求、条件和仍缺的信息。按来源编号标明出处。'});
    if(!result.isConnected||book!==target){notify('本次核对已完成，可在原作业的历次核对记录中查看。');return}
    if(!response?.text)throw Error('暂未收到有效结果，请稍后重试。');
    result.replaceChildren();
    if(sent!==JSON.stringify(target.sources))result.append('依据已改变，以下为上次核对结果。');
    if(sent===JSON.stringify(target.sources)){
     if(response.requirements?.length>target.sources.length){target.sources=response.requirements;render()}
     Assignment.setRequirement(response.text)
    }
    formula(result,response.text);
    if(archive.open)history()
   }catch(e){result.textContent=e.message||'核对未完成，请稍后重试。'}
   finally{
    waiting.delete(target.id);
    if(book===target&&$('#verifySources'))$('#verifySources').disabled=false;
   }
  };
  function render(){
   links.replaceChildren();refresh();
   verify.hidden=!target.sources?.length;
   verify.disabled=waiting.has(target.id);
   (target.sources||[]).forEach((source,i)=>{
    const row=document.createElement('div'),open=sourceButton(source),remove=document.createElement('button');
    row.className='book-source-row';
    remove.textContent='移除';
    remove.onclick=()=>{if(book===target){target.sources.splice(i,1);result.replaceChildren();save();render()}};
    row.append(open,remove);links.append(row)
   })
  }
  render();
  try{
   const all=await native('availableSources');
   if(!links.isConnected||book!==target)return;
   files=all.files||[];records=all.recordings||[];render();
   const choices=[...files,...records];
   if(!choices.length){$('#readingSources').textContent='还没有可关联的课件或已上传的录音。';return}
   $('#readingSources').textContent='选择课件页码或课堂原声位置';
   $('#available').hidden=false;
   choices.forEach((item,i)=>option(doc,i,item.recording_id?'原声 · '+item.name:item.name));
   doc.onchange=()=>{
    const record=choices[Number(doc.value)];
    pageNo.hidden=!!record.recording_id;point.hidden=!record.recording_id;pageNo.value='1';
    if(point.hidden)return;
    point.replaceChildren();
    option(point,'whole','从头播放');
    for(const ms of record.marks)option(point,'mark-'+ms,'标记 · '+time(ms));
    record.segments.forEach((p,i)=>option(point,i,time(p.start_ms)+' '+p.text))
   };
   doc.onchange();
   on('#bindSource',()=>{
    if(book!==target)return;
    const item=choices[Number(doc.value)];
    let source;
    if(item.recording_id){
     const selected=item.segments[Number(point.value)];
     const ms=point.value.startsWith('mark-')?Number(point.value.slice(5)):selected?.start_ms||0;
     const segment=selected||item.segments.filter(p=>p.start_ms<=ms).at(-1);
     source={recording_id:item.recording_id,course_id:item.course_id,segment:segment?.segment,start_ms:ms}
    }else{
     const page=Number(pageNo.value);
     if(!Number.isInteger(page)||page<1)return notify('请输入有效页码');
     source={...item,page}
    }
    const sources=target.sources||[];
    target.sources=[...sources.filter(s=>s.asset_id!==source.asset_id||s.recording_id!==source.recording_id||
     s.page!==source.page||s.start_ms!==source.start_ms),source];
    result.replaceChildren();save();render()
   })
  }catch(e){if(links.isConnected)$('#readingSources').textContent='暂时无法加载，请检查网络。已有的关联已保留。'}
 };
}
