/* 用 Node 构建单页，也供可选的本机评分预览使用。无 npm 依赖。 */
const fs = require('node:fs');
const path = require('node:path');
const read = name=>fs.readFileSync(path.resolve(__dirname,name),'utf8');
const skills=require('./skills.cjs').discover();
const book=JSON.parse(read('课程样本.json'));
const bank=JSON.parse(read('合成题库.json'));
function html(local=true) {
  const data={
    ICON:'data:image/png;base64,'+fs.readFileSync(path.join(__dirname,'../../../../apps/web/public/brand/alan-avatar.png')).toString('base64'),
    CONNECT:local?"'none'":"'self'",
    CSS:read('style.css'), DATA:JSON.stringify(book).replace(/</g,'\\u003c'), CORE:read('study.js'),
    ROUTER:read('router.js'), PACKS:JSON.stringify(skills).replace(/</g,'\\u003c'),
    GRADE:local?read('grade.js'):'',
    CLIENT:local?
      'window.ALAN_MODE="offline";window.ALAN_SEND=(()=>{const v=AlanGrade.makeVault('+JSON.stringify(bank).replace(/</g,'\\u003c')+',ALAN_BOOK);return async r=>v.handle("preview",r)})();':
      'window.ALAN_MODE="server";window.ALAN_SEND=async r=>{const res=await fetch("/api",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(r),signal:AbortSignal.timeout(6000)});const p=await res.json();if(!res.ok)throw Error(p.error);return p};',
    APP:read('app.js')
  };
  return read('shell.html').replace(/@@([A-Z]+)@@/g,(_,name)=>data[name]);
}
if(require.main===module){
  const pathOut=path.resolve(__dirname,'../主对话学习实验室.html');
  fs.writeFileSync(pathOut,html());
  console.log('生成',pathOut);
}
module.exports={html,book,bank,skills};