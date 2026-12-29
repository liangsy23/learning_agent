'use strict';
// A previous, acknowledged snapshot stays in owner-scoped IndexedDB. Compare by
// stable ID, not array index (erasing the first stroke shifts all later indexes).
window.InkSync=(()=>{
 const keyed=rows=>new Map(rows.map(row=>[row.id,row]));
 const ids=rows=>rows.map(row=>row.id);
 const stable=x=>JSON.stringify(x,(_,v)=>v&&typeof v==='object'&&!Array.isArray(v)
   ?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v);
 const same=(a,b)=>a===b||stable(a)===stable(b);
 const diff=(a,b,skip)=>Object.fromEntries(Object.entries(b).filter(([k,v])=>k!=='id'&&!skip.includes(k)&&!same(v,a[k])));
 function delta(old,now){
  const pages=keyed(old.pages), change={fields:diff(old,now,['pages']),edits:[]};
  if(!same(ids(old.pages),ids(now.pages)))change.order=ids(now.pages);
  for(const p of now.pages){
   const before=pages.get(p.id)||{strokes:[]}, prev=keyed(before.strokes), next=keyed(p.strokes);
   const fields=diff(before,p,['strokes','events']);
   const events=diff(before.events||{},p.events||{},[]);
   const put=p.strokes.filter(s=>!same(prev.get(s.id),s));
   const remove=ids(before.strokes).filter(id=>!next.has(id));
   const order=[...prev.keys()].filter(id=>next.has(id)).concat(ids(put).filter(id=>!prev.has(id)));
   const reorder=!same(order,ids(p.strokes));
   if(put.length||remove.length||reorder||Object.keys(fields).length||Object.keys(events).length)
    change.edits.push({id:p.id,fields,put,remove,events,...(reorder?{order:ids(p.strokes)}:{})});
  }
  return change
 }
 function choose(base,mine,theirs){
  if(same(mine,base))return theirs;
  if(same(theirs,base)||same(mine,theirs))return mine;
  throw Error('overlap')
 }
 function fields(base,mine,theirs,skip=[]){
  const out={};
  for(const k of new Set([...Object.keys(mine),...Object.keys(theirs)])){
   if(!skip.includes(k))out[k]=choose(base[k],mine[k],theirs[k])
  }
  return out
 }
 function combine(base,mine,theirs,join=choose){
  const a=keyed(base),b=keyed(mine),c=keyed(theirs);
  const keys=new Set([...c.keys(),...b.keys()]);
  const shared=items=>ids(items).filter(k=>a.has(k)&&b.has(k)&&c.has(k));
  const order=choose(shared(base),shared(mine),shared(theirs));
  const rank=new Map(order.map((key,i)=>[key,i]));
  const merged=new Map();
  for(const k of keys){
   const item=a.has(k)&&b.has(k)&&c.has(k)?join(a.get(k),b.get(k),c.get(k)):choose(a.get(k),b.get(k),c.get(k));
   if(item)merged.set(k,item)
  }
  let i=0;
  return [...merged.keys()].map(k=>merged.get(rank.has(k)?order[i++]:k))
 }
 function merge(base,mine,theirs){
  try{
   const pages=combine(base.pages,mine.pages,theirs.pages,(a,b,c)=>({
    ...fields(a,b,c,['strokes','events']),
    events:{...c.events,...b.events},strokes:combine(a.strokes,b.strokes,c.strokes)
   }));
   if(!pages.length)return null;
   const at=Math.max(0,pages.findIndex(p=>p.id===mine.pages[mine.at].id));
   return {...fields(base,mine,theirs,['updated','at','split','pages']),at,pages,split:mine.split,
    updated:Math.max(Date.now(),mine.updated+1,theirs.updated+1)}
  }catch{return null}
 }
 return {delta,merge}
})();
