/* BUPT adapter. Runs in the authenticated school page, never reads cookies/password fields. */
async function learningCollectBupt() {
  const docs = [document];
  for (const f of document.querySelectorAll('iframe')) { try { if (f.contentDocument) docs.push(f.contentDocument); } catch {} }
  let doc = docs.find(d => d.querySelector('#xkzc'));
  const prefix = location.href.split('/jsxsd/')[0];
  const root = prefix + '/jsxsd/framework/xsdPerson.jsp';
  if (!doc) {
    const r = await fetch(root, {credentials:'include'});
    doc = new DOMParser().parseFromString(await r.text(), 'text/html');
  }
  if (!doc.querySelector('#xkzc')) throw Error('请先登录北邮教务系统，打开个人中心课表页后重试');
  const term = (document.body.innerText.match(/20\d{2}-20\d{2}-[12]/) || [])[0];
  const anchor_date = doc.querySelector('#xzrq')?.getAttribute('value');
  const anchor_week = Number(doc.querySelector('#showzc')?.textContent.match(/\d+/)?.[0]);
  if (!term || !anchor_date || !anchor_week) throw Error('无法确定学期和当前教学周，请从教务系统首页导入');
  const semesterResponse = await fetch(prefix+'/jsxsd/xskb/xskb_list.do?xnxq01id='+encodeURIComponent(term)+'&zc=',{credentials:'include'});
  if (semesterResponse.ok) {
    const semester = new DOMParser().parseFromString(await semesterResponse.text(),'text/html');
    const table = semester.querySelector('.kbcontent')?.closest('table');
    const selectedTerm=semester.querySelector('#xnxq01id option[selected]')?.value;
    if (table && selectedTerm === term) {
      table.querySelectorAll('script,iframe,input').forEach(n=>n.remove());
      return {school:'bupt',term,anchor_date,anchor_week,pages:[{html:table.outerHTML}],complete:true};
    }
  }
  const mode = doc.querySelector('#kbjcmsid')?.value || doc.querySelector('#kbjcmsid option')?.value;
  const weeks = [...doc.querySelectorAll('#xkzc option')].map(o=>Number(o.value)).filter(n=>n>=1&&n<=24);
  if (!weeks.length) throw Error('没有读到教学周列表');
  const pages=[];
  for (const w of weeks) {
    const r=await fetch(root+'?kbjcmsid='+encodeURIComponent(mode || '')+'&xkzc='+w,{credentials:'include'});
    if (!r.ok) throw Error('读取第 '+w+' 周失败，请重试');
    const d=new DOMParser().parseFromString(await r.text(),'text/html');
    const table=d.querySelector('.classTable');
    if (!table || !d.querySelector('#xkzc')) throw Error('教务登录已失效，请重新登录');
    // Copy only timetable data. No profile photo, student ID, cookies, or scripts.
    table.querySelectorAll('script,template,svg,iframe').forEach(n=>n.remove());
    pages.push({html:table.outerHTML});
  }
  return {school:'bupt',term,anchor_date,anchor_week,pages,complete:true};
}
