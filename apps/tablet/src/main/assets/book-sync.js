'use strict';
// Shared by the Android WebView and the browser. Local writes always finish first.
// Only editable sheets and authorized source references travel, never local files.
window.AlanSync = (() => {
  const timers = new Map(), active = new Set(), queued = new Set();
  const stateKey = id => 'sync:' + id;
  const localState = async id => await cache.read('prefs', stateKey(id)) || {id:stateKey(id),revision:0};
  const nextId = () => {
    if (crypto.randomUUID) return crypto.randomUUID();
    const a = crypto.getRandomValues(new Uint8Array(16));
    a[6] = (a[6] & 15) | 64; a[8] = (a[8] & 63) | 128;
    return [...a].map((x,i) => ([4,6,8,10].includes(i)?'-':'') + x.toString(16).padStart(2,'0')).join('');
  };
  const canSync = () => embedded && !!scopeId && !!db && !!window.AlanNative;
  const status = (meta, text, error=false) => {
    if (book?.id === meta.id && book.updated === meta.updated) saveStatus(text, error);
  };
  const store = (meta, pages, sync) => new Promise((resolve,reject) => {
    const tx=db.transaction(['books','notes','prefs'],'readwrite');
    tx.objectStore('books').put(meta);
    for(const p of pages)tx.objectStore('notes').put(p);
    tx.objectStore('prefs').put(sync);
    tx.oncomplete=resolve;
    tx.onabort=()=>reject(tx.error);
  });
  async function restore(remote, local) {
    const {pages, ...meta} = remote.book;
    if (!pages?.length || !Array.isArray(pages) || pages.some(p=>!p.id||!Array.isArray(p.strokes))) throw Error('缺少作业页面');
    const record = {...meta, pageIds:pages.map(p=>p.id), docs:local?.docs||[],
                    active:local?.active||demo.id, locations:local?.locations||{}};
    if (!("courseId" in meta)&&local?.courseId) record.courseId=local.courseId;
    const sync = {id:stateKey(meta.id),revision:remote.revision,updated:meta.updated,base:remote.book};
    await store(record,pages,sync);
    return record;
  }
  // A deep link can arrive after startup, or while the bulk sync is offline.
  async function findBook(id) {
    if (!canSync()) return null;
    const local=await cache.read('books',id);
    if (local) return local;
    const account=scopeId, storage=db;
    const remote=await native('readBook',{id});
    if (!canSync() || scopeId!==account || storage!==db || remote?.book?.id!==id) return null;
    const current=await cache.read('books',id);
    if (scopeId!==account || storage!==db) return null;
    return current || restore(remote);
  }
  async function pull() {
    if (!canSync()) return;
    try {
      const list=await Promise.race([native('listBooks'),new Promise(resolve=>setTimeout(()=>resolve([]),2400))]);
      for (const row of list) {
        try {
        const old=await cache.read('books',row.id), s=await localState(row.id);
        if (s.revision>=row.revision || (old && old.updated!==s.updated)) continue;
        const remote=await native('readBook',{id:row.id});
        if (remote.book.id!==row.id) continue;
        const current=await cache.read('books',row.id);
        if(current?.updated===old?.updated) await restore(remote,current);
        } catch { /* A missing or incomplete notebook does not block the rest. */ }
      }
    } catch { /* A network failure cannot prevent opening the local workbook. */ }
  }
  function schedule(id, delay=850) {
    if (!canSync()) return;
    clearTimeout(timers.get(id));
    timers.set(id,setTimeout(()=>{timers.delete(id);flush(id)},delay));
  }
  async function flush(id) {
    if (active.has(id)) {queued.add(id);return}
    active.add(id);
    let meta;
    try {
      meta=await cache.read('books',id);
      if (!meta || !meta.pageIds?.length) return;
      const s=await localState(id);
      if (s.updated===meta.updated) return;
      const pages=await Promise.all(meta.pageIds.map(k=>cache.read('notes',k)));
      if (pages.some(p=>!p)) throw Error('无法读取作业页');
      if ((await cache.read('books',id))?.updated!==meta.updated) {queued.add(id);return}
      const {name,at,updated,split,sources,done,doneAt,courseId="",assignment={},derivedFrom="",legacyId=""}=meta;
      const copy={id,name,pages,at,updated,split,courseId,assignment,derivedFrom,legacyId,sources:sources||[],done:!!done,doneAt:doneAt||0};
      const op=s.sending===updated && s.operation_id || nextId();
      await cache.write('prefs',{...s,sending:updated,operation_id:op});
      try {
        const payload=s.base&&s.revision?InkSync.delta(s.base,copy):{book:copy};
        const reply=await native('saveBook',{id,revision:s.revision,operation_id:op,...payload});
        if (!Number.isInteger(reply?.revision)) throw Error('无有效版本');
        await cache.write('prefs',{id:s.id,revision:reply.revision,updated,base:copy});
        status(meta,'已同步');
      } catch (e) {
        if (!String(e.message).includes('revision_conflict')) throw e;
        const cloud=await native('readBook',{id});
        if (cloud.book.id!==id) throw Error('版本不匹配');
        // Fork the local revision before restoring the server version. Page keys
        // must also differ: IndexedDB keeps all the sheets in one object store.
        const latest=await cache.read('books',id);
        const draft=await Promise.all(latest.pageIds.map(k=>cache.read('notes',k)));
        if(draft.some(p=>!p)) throw Error('无法读取作业页');
        if ((await cache.read('books',id))?.updated!==latest.updated) {queued.add(id);return}
        if(latest.updated!==updated||book?.id===id&&(book.updated!==updated||right.editing())){queued.add(id);return}
        const merged=s.base&&InkSync.merge(s.base,copy,cloud.book);
        if(merged){
          const {pages:mergedPages,...fields}=merged;
          const combined={...latest,...fields,pageIds:mergedPages.map(p=>p.id)};
          if(book?.id===id){
            Object.assign(book,merged);
            undo.length=redo.length=0;drawInk();updateBar()
          }
          books=books.map(b=>b.id===id?combined:b);
          await store(combined,mergedPages,{id:s.id,revision:cloud.revision,updated:cloud.book.updated,base:cloud.book});
          queued.add(id);status(combined,'已合并，待同步');
          window.AlanHub?.changed?.();return
        }
        const newId=uid(), ids=draft.map(()=>uid());
        const fork={...latest,id:newId,pageIds:ids,name:latest.name.slice(0,96)+' · 本机稿'};
        if(book?.id===id){
          if(book.updated!==latest.updated){queued.add(id);return}
          book.id=newId;book.name=fork.name;book.pages.forEach((p,i)=>p.id=ids[i]);updateBar()
        }
        books=books.filter(b=>b.id!==id);books.unshift(fork);
        await store(fork,draft.map((p,i)=>({...p,id:ids[i]})),{id:stateKey(newId),revision:0});
        const pref=await cache.read('prefs','current');
        if(pref?.key===id) await cache.write('prefs',{...pref,key:newId});
        schedule(newId);
        books.push(await restore(cloud,latest));
        window.AlanHub?.changed?.();
        notify('另一端也有改动，两份作业都已保留。你正在编辑“本机稿”。',5500);
      }
    } catch {
      if(meta)status(meta,'已存本机，待同步',true);
    } finally {
      active.delete(id);
      if (queued.delete(id)) schedule(id);
    }
  }
  async function resume() {
    if(!canSync())return;
    for (const b of await cache.read('books')) {
      const s=await localState(b.id);
      if (b.updated!==s.updated) schedule(b.id);
    }
  }
  addEventListener('online',()=>resume().catch(()=>{}));
  addEventListener('pagehide',()=>{for(const id of timers.keys())schedule(id,0)});
  return {pull,resume,schedule,findBook};
})();
